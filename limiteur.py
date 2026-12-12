"""Limiteur de débit montant / descendant par application (Windows, droits admin)."""
import ctypes
import heapq
import itertools
import json
import os
import queue
import sys
import threading
import time
from collections import defaultdict

import psutil

from noms import nom_affiche

CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "limites.json")
JOURNAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "erreur.log")
MAX_ATTENTE = 1.0  # s de file d'attente avant de jeter le paquet (TCP ralentit alors)
RAFALE = 0.05      # s de crédit accumulable
DEFAUT = 50        # Mbit/s proposés pour une application sans limite


def noter(erreur):
    """Garde une trace : sous pythonw, aucune console n'affiche les erreurs."""
    try:
        with open(JOURNAL, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%d/%m %H:%M:%S')}  {erreur!r}\n")
    except OSError:
        pass


def filtre_ports(cles):
    """Filtre WinDivert limité aux ports locaux donnés {(proto, port)} ; None si aucun.

    Le reste du trafic (dont le VPN) n'est jamais intercepté. WinDivert limite la longueur
    d'un filtre : au-delà, les ports les plus proches sont fusionnés en plages (les paquets
    en trop sont simplement réémis sans limite).
    """
    plages = [[proto, port, port] for proto, port in sorted(cles)]
    cout = lambda: sum(1 if a == b else 2 for _, a, b in plages)
    while cout() > 100:
        i = min((i for i in range(len(plages) - 1) if plages[i][0] == plages[i + 1][0]),
                key=lambda i: plages[i + 1][1] - plages[i][2])
        plages[i][2] = plages.pop(i + 1)[2]
    if not plages:
        return None

    def cote(sens, champ):
        tests = [f"{p}.{champ} == {a}" if a == b else f"({p}.{champ} >= {a} and {p}.{champ} <= {b})"
                 for p, a, b in plages]
        return f"({sens} and ({' or '.join(tests)}))"

    return f"not loopback and ({cote('outbound', 'SrcPort')} or {cote('inbound', 'DstPort')})"


class Shaper:
    """Calcule l'heure de départ de chaque paquet, par (application, sens)."""

    def __init__(self):
        self.limites = {}                 # {app: [down, up]} en Mbit/s, 0 = illimité
        self.prochain = defaultdict(float)

    def depart(self, app, sortant, taille, maintenant):
        """Retourne l'heure d'envoi, ou None si le paquet doit être jeté."""
        debit = self.limites.get(app, (0, 0))[1 if sortant else 0]
        if not debit:
            return maintenant
        cle = (app, sortant)
        debut = max(self.prochain[cle], maintenant - RAFALE)
        if debut - maintenant > MAX_ATTENTE:
            return None
        self.prochain[cle] = debut + taille * 8 / (debit * 1e6)
        return max(debut, maintenant)


class Moteur:
    def __init__(self):
        self.shaper = Shaper()
        self.ports = {}                    # (proto, port local) -> nom de l'exe
        self.octets = defaultdict(int)     # (app, sortant) -> octets envoyés
        self.actif = False
        self.erreur = None
        self.exes = defaultdict(set)       # nom affiché -> exes vus
        self.connus = {}                   # pid -> (date de création, nom affiché)

    def identifier(self, proc):
        """Nom affiché de l'application d'un processus."""
        cle = proc.create_time()
        connu = self.connus.get(proc.pid)
        if connu and connu[0] == cle:
            return connu[1]
        exe = proc.name()
        try:
            chemin = proc.exe()
        except psutil.Error:
            chemin = ""
        nom = nom_affiche(chemin, exe)
        self.connus[proc.pid] = (cle, nom)
        self.exes[nom].add(exe)
        # ancien réglage enregistré sous le nom de l'exe : on le rattache à l'application
        limites = self.shaper.limites
        ancien = exe.lower()
        if ancien in limites and ancien != nom:
            limites = dict(limites)
            limites.setdefault(nom, limites.pop(ancien))
            self.shaper.limites = limites
        return nom

    def demarrer(self):
        import pydivert
        self.pydivert = pydivert
        # poignée d'émission seule, de priorité basse : ses paquets ne sont pas recapturés
        self.emetteur = pydivert.WinDivert("false", priority=-1000, flags=pydivert.Flag.SEND_ONLY)
        self.emetteur.open()
        self.w = None                      # capture, ouverte seulement s'il y a des ports à limiter
        self.filtre = None
        self.actif = True
        self.erreur = None
        self.file = []
        self.ordre = itertools.count()
        self.cond = threading.Condition()
        self.threads = [threading.Thread(target=f, daemon=True)
                        for f in (self._suivre_ports, self._emettre)]
        for t in self.threads:
            t.start()

    def arreter(self):
        if not self.actif:
            return
        self.actif = False
        with self.cond:
            self.cond.notify_all()
        for t in self.threads:             # vide la file avant de fermer
            if t is not threading.current_thread():
                t.join(timeout=3)
        ancienne, self.w = self.w, None
        if ancienne:
            ancienne.close()               # débloque recv()
        self.emetteur.close()

    def actualiser_capture(self):
        """Rouvre la capture quand les ports des applications limitées changent."""
        limites = self.shaper.limites
        filtre = filtre_ports({c for c, app in self.ports.copy().items() if app in limites})
        if filtre == self.filtre or not self.actif:
            return
        nouvelle = None
        if filtre:
            nouvelle = self.pydivert.WinDivert(filtre)
            nouvelle.open()
        ancienne, self.w, self.filtre = self.w, nouvelle, filtre
        if nouvelle:
            threading.Thread(target=self._recevoir, args=(nouvelle,), daemon=True).start()
        if ancienne:
            ancienne.close()

    def _suivre_ports(self):
        while self.actif:
            table = {}
            try:
                for c in psutil.net_connections(kind="inet"):
                    if not c.pid or not c.laddr:
                        continue
                    try:
                        nom = self.identifier(psutil.Process(c.pid))
                    except psutil.Error:
                        continue
                    table[("tcp" if c.type == 1 else "udp", c.laddr.port)] = nom
                # on garde les anciens ports : les derniers paquets arrivent après la fermeture
                self.ports.update(table)
                self.actualiser_capture()
            except psutil.Error:
                pass
            except Exception as e:
                self.erreur = str(e)
                noter(e)
                self.arreter()
            time.sleep(0.3)

    def _recevoir(self, capture):
        try:
            while self.actif:
                p = capture.recv()
                sortant = p.is_outbound
                proto = "tcp" if p.tcp else "udp"
                port = p.src_port if sortant else p.dst_port
                app = self.ports.get((proto, port), "?")
                taille = len(p.raw)
                maintenant = time.monotonic()
                heure = self.shaper.depart(app, sortant, taille, maintenant)
                if heure is None:
                    continue
                with self.cond:
                    if heure <= maintenant:
                        self._envoyer(p, app, sortant, taille)
                    else:
                        heapq.heappush(self.file, (heure, next(self.ordre), p, app, sortant, taille))
                        self.cond.notify()
        except Exception as e:
            if self.actif and capture is self.w:   # sinon : capture remplacée
                self.erreur = str(e)
                noter(e)
                self.arreter()

    def _envoyer(self, p, app, sortant, taille):
        try:
            self.emetteur.send(p)
            self.octets[(app, sortant)] += taille
        except OSError:
            pass  # interface disparue, paquet perdu

    def _emettre(self):
        with self.cond:
            while self.actif:
                attente = self.file[0][0] - time.monotonic() if self.file else None
                if attente is None or attente > 0:
                    self.cond.wait(attente)
                    continue
                _, _, *paquet = heapq.heappop(self.file)
                self._envoyer(*paquet)
            while self.file:
                _, _, *paquet = heapq.heappop(self.file)
                self._envoyer(*paquet)


def charger():
    try:
        with open(CONFIG, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def lire_debit(texte):
    v = float(texte.strip().replace(",", ".") or 0)
    if not 0 <= v < float("inf"):
        raise ValueError(texte)
    return v


def creer_icone(actions):
    """Icône près de l'horloge ; les clics sont transmis à la fenêtre par la file."""
    import pystray
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.ellipse((0, 0, 63, 63), fill=(30, 110, 200))
    d.polygon([(14, 30), (32, 10), (32, 30)], fill="white")
    d.polygon([(50, 34), (32, 54), (32, 34)], fill="white")
    menu = pystray.Menu(
        pystray.MenuItem("Ouvrir", lambda: actions.put("ouvrir"), default=True),
        pystray.MenuItem("Quitter (retire les limites)", lambda: actions.put("quitter")),
    )
    icone = pystray.Icon("limiteur", image, "Limiteur de débit", menu)
    icone.run_detached()
    return icone


def interface(moteur):
    import tkinter as tk
    from tkinter import messagebox, ttk

    moteur.shaper.limites = charger()
    racine = tk.Tk()
    racine.title("Limiteur de débit par application")
    racine.geometry("940x520")

    colonnes = ("lim_down", "lim_up", "down", "up", "exes")
    haut = ttk.Frame(racine)
    haut.pack(fill="x", padx=8, pady=(8, 0))
    ttk.Label(haut, text="Rechercher").pack(side="left", padx=(0, 6))
    recherche = tk.StringVar()
    champ = ttk.Entry(haut, textvariable=recherche)
    champ.pack(side="left", fill="x", expand=True)
    champ.focus_set()
    lignes = []                            # toutes les applis, dans l'ordre, même masquées
    arbre = ttk.Treeview(racine, columns=colonnes)
    arbre.heading("#0", text="Application")
    for c, titre in zip(colonnes, ("Limite ↓ (Mbit/s)", "Limite ↑ (Mbit/s)", "↓ actuel", "↑ actuel")):
        arbre.heading(c, text=titre)
        arbre.column(c, width=105, anchor="e", stretch=False)
    arbre.column("#0", width=240)
    arbre.heading("exes", text="Programmes")
    arbre.column("exes", width=260, anchor="w")
    arbre.pack(fill="both", expand=True, padx=8, pady=8)

    bas = ttk.Frame(racine)
    bas.pack(fill="x", padx=8, pady=(0, 8))
    nom, down, up = tk.StringVar(), tk.StringVar(value=str(DEFAUT)), tk.StringVar(value=str(DEFAUT))
    for i, (titre, var, largeur) in enumerate((("Application", nom, 24), ("↓ Mbit/s", down, 8), ("↑ Mbit/s", up, 8))):
        ttk.Label(bas, text=titre).grid(row=0, column=i, sticky="w")
        ttk.Entry(bas, textvariable=var, width=largeur,
                  state="readonly" if var is nom else "normal").grid(row=1, column=i, padx=(0, 6))
    etat = ttk.Label(racine, text="Arrêté")

    def choisir(_):
        sel = arbre.selection()
        if sel:
            nom.set(sel[0])
            d, u = moteur.shaper.limites.get(sel[0], (DEFAUT, DEFAUT))
            down.set(f"{d:g}")
            up.set(f"{u:g}")

    def appliquer():
        app = nom.get().strip()
        try:
            d, u = lire_debit(down.get()), lire_debit(up.get())
        except ValueError:
            return messagebox.showerror("Valeur invalide", "Entrez un nombre positif (0 = illimité).")
        if not app or app == "?":
            return
        limites = dict(moteur.shaper.limites)
        if d or u:
            limites[app] = [d, u]
        else:
            limites.pop(app, None)
        moteur.shaper.limites = limites
        with open(CONFIG, "w", encoding="utf-8") as f:
            json.dump(limites, f, indent=2)
        if limites:
            lancer()

    def lancer():
        if moteur.actif:
            return
        try:
            moteur.demarrer()
        except Exception as e:
            noter(e)
            moteur.erreur = str(e)
            messagebox.showerror("Impossible de démarrer", str(e))

    def basculer():
        if moteur.actif:
            moteur.arreter()
        else:
            lancer()

    ttk.Button(bas, text="Appliquer", command=appliquer).grid(row=1, column=3)
    bouton = ttk.Button(bas, command=basculer)
    bouton.grid(row=1, column=4, padx=(20, 0))
    etat.pack(anchor="w", padx=8, pady=(0, 6))
    arbre.bind("<<TreeviewSelect>>", choisir)

    def filtrer(*_):
        texte = recherche.get().strip().casefold()
        visibles = [a for a in lignes
                    if texte in f"{a} {arbre.set(a, 'exes')}".casefold()]
        arbre.set_children("", *visibles)

    recherche.trace_add("write", filtrer)

    avant = {}
    dernier = [time.monotonic()]

    def rafraichir():
        maintenant = time.monotonic()
        duree = maintenant - dernier[0]
        dernier[0] = maintenant
        total = dict(moteur.octets)
        apps = set(moteur.ports.copy().values()) | set(moteur.shaper.limites)
        apps |= {a for a, _ in total}
        for p in psutil.process_iter():
            try:
                apps.add(moteur.identifier(p))
            except psutil.Error:
                pass
        apps.discard("")
        # retire les lignes renommées ou devenues inutiles
        for ancienne in set(lignes) - apps:
            arbre.delete(ancienne)
        for app in sorted(apps):
            d, u = moteur.shaper.limites.get(app, (0, 0))
            vals = [f"{d:g}" if d else "—", f"{u:g}" if u else "—"]
            for sortant in (False, True):
                delta = total.get((app, sortant), 0) - avant.get((app, sortant), 0)
                # seul le trafic des applications limitées est mesuré
                mesure = moteur.actif and app in moteur.shaper.limites
                vals.append(f"{delta * 8 / 1e6 / duree:.2f}" if mesure else "")
            vals.append(", ".join(sorted(moteur.exes.get(app, set()).copy(), key=str.lower)))
            if arbre.exists(app):
                arbre.item(app, values=vals)
            else:
                arbre.insert("", "end", iid=app, text=app, values=vals)
        # applications limitées en tête, puis les plus actives
        def rang(a):
            trafic = sum(total.get((a, s), 0) - avant.get((a, s), 0) for s in (False, True))
            return (a not in moteur.shaper.limites, -trafic, a.lower())
        lignes[:] = sorted(apps, key=rang)
        filtrer()
        avant.clear()
        avant.update(total)
        bouton.config(text="Arrêter" if moteur.actif else "Démarrer")
        etat.config(text="Actif : limites appliquées" if moteur.actif
                    else f"ARRÊTÉ, aucune limite appliquée{' : ' + moteur.erreur if moteur.erreur else ''}")
        racine.after(1000, rafraichir)

    actions = queue.Queue()
    icone = creer_icone(actions)

    def ecouter():
        while not actions.empty():
            if actions.get() == "quitter":
                moteur.arreter()
                icone.stop()
                racine.destroy()
                return
            racine.deiconify()
            racine.lift()
        racine.after(200, ecouter)

    # fermer la fenêtre la cache seulement
    racine.protocol("WM_DELETE_WINDOW", racine.withdraw)
    ecouter()
    if moteur.shaper.limites:
        racine.after(100, lancer)          # réglages enregistrés : actifs dès l'ouverture
    rafraichir()
    racine.mainloop()


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("Windows uniquement.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        # se relance en administrateur (fenêtre UAC)
        ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, f'"{os.path.abspath(__file__)}"', None, 1)
        sys.exit()
    verrou = ctypes.windll.kernel32.CreateMutexW(None, False, "LimiteurDebitApps")
    if ctypes.windll.kernel32.GetLastError() == 183:  # déjà lancé
        ctypes.windll.user32.MessageBoxW(
            None, "Le limiteur tourne déjà : icône près de l'horloge.", "Limiteur de débit", 0x40)
        sys.exit()
    ctypes.windll.winmm.timeBeginPeriod(1)  # temporisations précises
    interface(Moteur())

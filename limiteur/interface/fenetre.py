"""Interface : tableau des applications, recherche et saisie des limites."""
import queue
import time
import tkinter as tk
from tkinter import messagebox, ttk

from ..reglages import DEFAUT, lire_debit

COLONNES = {  # identifiant: (titre, largeur, alignement)
    "lim_down": ("Limite ↓ (Mbit/s)", 105, "e"),
    "lim_up": ("Limite ↑ (Mbit/s)", 105, "e"),
    "down": ("↓ actuel", 105, "e"),
    "up": ("↑ actuel", 105, "e"),
    "exes": ("Programmes", 260, "w"),
}


class Fenetre:
    def __init__(self, reglages, annuaire, moteur, journal, creer_icone=None):
        if creer_icone is None:
            from .icone import creer_icone
        self.reglages = reglages
        self.annuaire = annuaire
        self.moteur = moteur
        self.journal = journal
        self.lignes = []      # toutes les applications, dans l'ordre, même masquées
        self._avant = {}
        self._dernier = time.monotonic()

        self.racine = tk.Tk()
        self.racine.title("Limiteur de débit par application")
        self.racine.geometry("940x540")
        self._construire_recherche()
        self._construire_tableau()
        self._construire_saisie()
        self.etat = ttk.Label(self.racine, text="Arrêté")
        self.etat.pack(anchor="w", padx=8, pady=(0, 6))

        self._actions = queue.Queue()
        self._icone = creer_icone(self._actions)
        # fermer la fenêtre la cache seulement
        self.racine.protocol("WM_DELETE_WINDOW", self.racine.withdraw)

    def executer(self):
        self._ecouter_icone()
        if self.reglages.actives():
            self.racine.after(100, self._lancer)  # réglages enregistrés : actifs dès l'ouverture
        self._rafraichir()
        self.racine.mainloop()

    # --- construction ---------------------------------------------------------

    def _construire_recherche(self):
        cadre = ttk.Frame(self.racine)
        cadre.pack(fill="x", padx=8, pady=(8, 0))
        ttk.Label(cadre, text="Rechercher").pack(side="left", padx=(0, 6))
        self.recherche = tk.StringVar()
        champ = ttk.Entry(cadre, textvariable=self.recherche)
        champ.pack(side="left", fill="x", expand=True)
        champ.focus_set()
        self.recherche.trace_add("write", self._filtrer)

    def _construire_tableau(self):
        self.tableau = ttk.Treeview(self.racine, columns=tuple(COLONNES))
        self.tableau.heading("#0", text="Application")
        self.tableau.column("#0", width=240)
        for cle, (titre, largeur, alignement) in COLONNES.items():
            self.tableau.heading(cle, text=titre)
            self.tableau.column(cle, width=largeur, anchor=alignement, stretch=False)
        self.tableau.pack(fill="both", expand=True, padx=8, pady=8)
        self.tableau.bind("<<TreeviewSelect>>", self._choisir)

    def _construire_saisie(self):
        cadre = ttk.Frame(self.racine)
        cadre.pack(fill="x", padx=8, pady=(0, 8))
        self.nom = tk.StringVar()
        self.down = tk.StringVar(value=str(DEFAUT))
        self.up = tk.StringVar(value=str(DEFAUT))
        champs = (("Application", self.nom, 24, "readonly"),
                  ("↓ Mbit/s", self.down, 8, "normal"),
                  ("↑ Mbit/s", self.up, 8, "normal"))
        for i, (titre, variable, largeur, etat) in enumerate(champs):
            ttk.Label(cadre, text=titre).grid(row=0, column=i, sticky="w")
            ttk.Entry(cadre, textvariable=variable, width=largeur, state=etat).grid(
                row=1, column=i, padx=(0, 6))
        ttk.Button(cadre, text="Appliquer", command=self._appliquer).grid(row=1, column=3)
        self.bouton_suspendre = ttk.Button(cadre, width=22, command=self._suspendre_selection)
        self.bouton_suspendre.grid(row=1, column=4, padx=(6, 0))
        self.bouton_reinitialiser = ttk.Button(cadre, text="Réinitialiser", command=self._reinitialiser)
        self.bouton_reinitialiser.grid(row=1, column=5, padx=(6, 0))
        self.bouton = ttk.Button(cadre, width=14, command=self._basculer)
        self.bouton.grid(row=1, column=6, padx=(30, 0))
        self._afficher_boutons_selection()

    # --- actions --------------------------------------------------------------

    def _choisir(self, _):
        selection = self.tableau.selection()
        if selection:
            app = selection[0]
            down, up = self.reglages.limites.get(app, (DEFAUT, DEFAUT))
            self.nom.set(app)
            self.down.set(f"{down:g}")
            self.up.set(f"{up:g}")
        self._afficher_boutons_selection()

    def _appliquer(self):
        app = self.nom.get()
        try:
            down, up = lire_debit(self.down.get()), lire_debit(self.up.get())
        except ValueError:
            return messagebox.showerror("Valeur invalide", "Entrez un nombre positif (0 = illimité).")
        if not app or app == "?":
            return
        self.reglages.definir(app, down, up)
        if self.reglages.actives():
            self._lancer()
        self._actualiser_affichage()

    def _suspendre_selection(self):
        app = self.nom.get()
        reprendre = app in self.reglages.suspendues
        self.reglages.suspendre(app, not reprendre)
        if reprendre:
            self._lancer()
        self._actualiser_affichage()

    def _reinitialiser(self):
        self.reglages.retirer(self.nom.get())
        self.down.set(str(DEFAUT))
        self.up.set(str(DEFAUT))
        self._actualiser_affichage()

    def _lancer(self):
        try:
            self.moteur.demarrer()
        except Exception as e:
            self.journal.noter(e)
            self.moteur.erreur = str(e)
            messagebox.showerror("Impossible de démarrer", str(e))

    def _basculer(self):
        if self.moteur.actif:
            self.moteur.arreter()
        else:
            self._lancer()
        self._actualiser_affichage()

    def _ecouter_icone(self):
        while not self._actions.empty():
            if self._actions.get() == "quitter":
                self.moteur.arreter()
                self._icone.stop()
                self.racine.destroy()
                return
            self.racine.deiconify()
            self.racine.lift()
        self.racine.after(200, self._ecouter_icone)

    # --- affichage ------------------------------------------------------------

    def _filtrer(self, *_):
        texte = self.recherche.get().strip().casefold()
        self.tableau.set_children("", *[
            app for app in self.lignes
            if texte in f"{app} {self.tableau.set(app, 'exes')}".casefold()])

    def _actualiser_affichage(self):
        """Répercute un clic sans attendre le prochain rafraîchissement."""
        for app in self.lignes:
            limites = self._limites_affichees(app)
            self.tableau.set(app, "lim_down", limites[0])
            self.tableau.set(app, "lim_up", limites[1])
        self._afficher_etat()
        self._afficher_boutons_selection()

    def _limites_affichees(self, app):
        suffixe = " (arrêtée)" if app in self.reglages.suspendues else ""
        return [f"{d:g}{suffixe}" if d else "—" for d in self.reglages.limites.get(app, (0, 0))]

    def _afficher_boutons_selection(self):
        app = self.nom.get()
        etat = "normal" if app in self.reglages.limites else "disabled"
        texte = "Reprendre la sélection" if app in self.reglages.suspendues else "Arrêter la sélection"
        self.bouton_suspendre.config(text=texte, state=etat)
        self.bouton_reinitialiser.config(state=etat)

    def _rafraichir(self):
        maintenant = time.monotonic()
        duree, self._dernier = maintenant - self._dernier, maintenant
        total = dict(self.moteur.octets)
        recents = {cle: n - self._avant.get(cle, 0) for cle, n in total.items()}
        self._avant = total

        applications = self.annuaire.en_cours() | set(self.reglages.limites)
        applications |= {app for app, _ in total}
        for disparue in set(self.lignes) - applications:
            self.tableau.delete(disparue)
        for app in applications:
            valeurs = self._valeurs(app, recents, duree)
            if self.tableau.exists(app):
                self.tableau.item(app, values=valeurs)
            else:
                self.tableau.insert("", "end", iid=app, text=app, values=valeurs)

        # applications limitées en tête, puis les plus actives
        def rang(app):
            trafic = recents.get((app, False), 0) + recents.get((app, True), 0)
            return (app not in self.reglages.limites, -trafic, app.lower())

        self.lignes = sorted(applications, key=rang)
        self._filtrer()
        self._afficher_etat()
        self.racine.after(1000, self._rafraichir)

    def _valeurs(self, app, recents, duree):
        valeurs = self._limites_affichees(app)
        # seul le trafic des applications limitées est mesuré
        mesure = self.moteur.actif and app in self.reglages.actives()
        for sortant in (False, True):
            debit = recents.get((app, sortant), 0) * 8 / 1e6 / duree
            valeurs.append(f"{debit:.2f}" if mesure else "")
        valeurs.append(", ".join(self.annuaire.exes(app)))
        return valeurs

    def _afficher_etat(self):
        self.bouton.config(text="Tout arrêter" if self.moteur.actif else "Tout démarrer")
        if self.moteur.actif:
            texte = "Actif : limites appliquées"
        else:
            cause = f" : {self.moteur.erreur}" if self.moteur.erreur else ""
            texte = "ARRÊTÉ, aucune limite appliquée" + cause
        self.etat.config(text=texte)

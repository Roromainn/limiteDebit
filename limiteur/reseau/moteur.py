"""Capture les paquets des applications limitées et les confie à l'émetteur."""
import threading
import time
from collections import defaultdict

from .emetteur import Emetteur
from .filtre import filtre_ports
from .regulateur import Regulateur

PERIODE = 0.3  # s entre deux relevés des ports


class Moteur:
    def __init__(self, reglages, annuaire, journal, pydivert=None):
        self.reglages = reglages
        self.annuaire = annuaire
        self.journal = journal
        self.actif = False
        self.erreur = None
        self.octets = defaultdict(int)  # (application, sortant) -> octets envoyés
        self._pydivert = pydivert       # remplaçable dans les tests

    def demarrer(self):
        if self.actif:
            return
        if self._pydivert is None:
            import pydivert
            self._pydivert = pydivert
        # poignée d'émission seule, de priorité basse : ses paquets ne sont pas recapturés
        self._sortie = self._pydivert.WinDivert(
            "false", priority=-1000, flags=self._pydivert.Flag.SEND_ONLY)
        self._sortie.open()
        self._capture = None            # ouverte seulement s'il y a des ports à limiter
        self._filtre = None
        self._regulateur = Regulateur(self.reglages)
        self._emetteur = Emetteur(self._envoyer)
        self._arret = threading.Event()
        self.erreur = None
        self.actif = True
        self._suivi = threading.Thread(target=self._suivre, daemon=True)
        self._suivi.start()

    def arreter(self):
        if not self.actif:
            return
        self.actif = False
        self._arret.set()
        if self._suivi is not threading.current_thread():
            self._suivi.join(timeout=3)
        self._emetteur.arreter()        # vide la file avant de fermer
        capture, self._capture = self._capture, None
        if capture:
            capture.close()             # débloque recv()
        self._sortie.close()

    def actualiser_capture(self):
        """Rouvre la capture quand les ports des applications limitées changent."""
        filtre = filtre_ports(self.annuaire.ports_de(self.reglages.actives()))
        if filtre == self._filtre or not self.actif:
            return
        nouvelle = None
        if filtre:
            nouvelle = self._pydivert.WinDivert(filtre)
            nouvelle.open()
        ancienne, self._capture, self._filtre = self._capture, nouvelle, filtre
        if nouvelle:
            threading.Thread(target=self._recevoir, args=(nouvelle,), daemon=True).start()
        if ancienne:
            ancienne.close()

    def _suivre(self):
        while not self._arret.is_set():
            try:
                self.annuaire.actualiser_ports()
                self.actualiser_capture()
            except Exception as e:
                self._echec(e)
            self._arret.wait(PERIODE)

    def _recevoir(self, capture):
        try:
            while self.actif:
                paquet = capture.recv()
                sortant = paquet.is_outbound
                app = self.annuaire.application(
                    "tcp" if paquet.tcp else "udp",
                    paquet.src_port if sortant else paquet.dst_port)
                taille = len(paquet.raw)
                maintenant = time.monotonic()
                heure = self._regulateur.depart(app, sortant, taille, maintenant)
                if heure is None:
                    continue
                # même les paquets sans délai passent par l'émetteur : un seul fil envoie
                self._emetteur.programmer(heure, paquet, app, sortant, taille)
        except Exception as e:
            if self.actif and capture is self._capture:  # sinon : capture remplacée
                self._echec(e)

    def _envoyer(self, paquet, app, sortant, taille):
        try:
            self._sortie.send(paquet)
            self.octets[(app, sortant)] += taille
        except OSError:
            pass  # interface disparue, paquet perdu

    def _echec(self, erreur):
        self.erreur = str(erreur)
        self.journal.noter(erreur)
        self.arreter()

"""Calcul pur de l'heure de départ des paquets, par (application, sens)."""
from collections import defaultdict

MAX_ATTENTE = 1.0  # s de file d'attente avant de jeter le paquet (TCP ralentit alors)
RAFALE = 0.05      # s de crédit accumulable


class Regulateur:
    def __init__(self, reglages):
        self.reglages = reglages
        self._prochain = defaultdict(float)

    def depart(self, app, sortant, taille, maintenant):
        """Heure d'envoi du paquet, ou None s'il faut le jeter."""
        debit = self.reglages.limite(app, sortant)
        if not debit:
            return maintenant
        cle = (app, sortant)
        debut = max(self._prochain[cle], maintenant - RAFALE)
        if debut - maintenant > MAX_ATTENTE:
            return None
        self._prochain[cle] = debut + taille * 8 / (debit * 1e6)
        return max(debut, maintenant)

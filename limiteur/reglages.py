"""Limites choisies par l'utilisateur et leur enregistrement."""
import json
import threading

DEFAUT = 50  # Mbit/s proposés pour une application sans limite


def lire_debit(texte):
    valeur = float(texte.strip().replace(",", ".") or 0)
    if not 0 <= valeur < float("inf"):
        raise ValueError(texte)
    return valeur


class Reglages:
    """{application: (descendant, montant)} en Mbit/s, 0 = illimité.

    Une limite suspendue reste enregistrée mais n'est plus appliquée. Le dictionnaire et
    l'ensemble sont remplacés à chaque changement, jamais modifiés : les autres fils
    d'exécution peuvent les lire sans verrou.
    """

    def __init__(self, chemin):
        self.chemin = chemin
        self._verrou = threading.Lock()
        try:
            with open(chemin, encoding="utf-8") as f:
                contenu = json.load(f)
        except (OSError, ValueError):
            contenu = {}
        # [descendant, montant] ou [descendant, montant, "suspendue"]
        self.limites = {app: tuple(v[:2]) for app, v in contenu.items()}
        self.suspendues = frozenset(app for app, v in contenu.items() if "suspendue" in v)

    def actives(self):
        suspendues = self.suspendues
        return {app: v for app, v in self.limites.items() if app not in suspendues}

    def limite(self, app, sortant):
        return self.actives().get(app, (0, 0))[1 if sortant else 0]

    def definir(self, app, descendant, montant):
        """Enregistre et active une limite ; deux zéros la retirent."""
        with self._verrou:
            limites = dict(self.limites)
            if descendant or montant:
                limites[app] = (descendant, montant)
            else:
                limites.pop(app, None)
            self.limites = limites
            self.suspendues = self.suspendues - {app}
            self._enregistrer()

    def retirer(self, app):
        self.definir(app, 0, 0)

    def suspendre(self, app, suspendue=True):
        with self._verrou:
            if app in self.limites:
                self.suspendues = self.suspendues | {app} if suspendue else self.suspendues - {app}
                self._enregistrer()

    def rattacher(self, exe, app):
        """Un ancien réglage enregistré sous le nom de l'exe passe à son application."""
        ancien = exe.lower()
        with self._verrou:
            if ancien != app and ancien in self.limites:
                limites = dict(self.limites)
                limites.setdefault(app, limites.pop(ancien))
                if ancien in self.suspendues:
                    self.suspendues = self.suspendues - {ancien} | {app}
                self.limites = limites

    def _enregistrer(self):
        contenu = {app: [*v, "suspendue"] if app in self.suspendues else list(v)
                   for app, v in self.limites.items()}
        with open(self.chemin, "w", encoding="utf-8") as f:
            json.dump(contenu, f, indent=2)

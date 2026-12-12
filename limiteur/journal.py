"""Trace des erreurs : sous pythonw, aucune console ne les affiche."""
import time


class Journal:
    def __init__(self, chemin):
        self.chemin = chemin

    def noter(self, erreur):
        try:
            with open(self.chemin, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%d/%m %H:%M:%S')}  {erreur!r}\n")
        except OSError:
            pass

"""Réémission des paquets à l'heure prévue."""
import heapq
import itertools
import threading
import time


class Emetteur:
    def __init__(self, envoyer):
        self._envoyer = envoyer
        self._file = []
        self._ordre = itertools.count()
        self._cond = threading.Condition()
        self._actif = True
        self._fil = threading.Thread(target=self._boucle, daemon=True)
        self._fil.start()

    def programmer(self, heure, *paquet):
        with self._cond:
            heapq.heappush(self._file, (heure, next(self._ordre), paquet))
            self._cond.notify()

    def arreter(self):
        """Envoie ce qui reste en file puis termine."""
        with self._cond:
            self._actif = False
            self._cond.notify()
        self._fil.join(timeout=3)

    def _boucle(self):
        with self._cond:
            while self._actif:
                attente = self._file[0][0] - time.monotonic() if self._file else None
                if attente is None or attente > 0:
                    self._cond.wait(attente)
                    continue
                self._envoyer(*heapq.heappop(self._file)[2])
            while self._file:
                self._envoyer(*heapq.heappop(self._file)[2])

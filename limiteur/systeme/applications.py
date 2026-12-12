"""Quels programmes tournent, à quelle application ils appartiennent, sur quels ports."""
from collections import defaultdict

import psutil

from .noms import nom_affiche


class Annuaire:
    def __init__(self, au_programme_trouve=lambda exe, app: None):
        self._au_programme_trouve = au_programme_trouve
        self._ports = {}                # (proto, port local) -> application
        self._exes = defaultdict(set)   # application -> exes vus
        self._connus = {}               # pid -> (date de création, application)

    def application(self, proto, port):
        return self._ports.get((proto, port), "?")

    def ports_de(self, applications):
        return {cle for cle, app in self._ports.copy().items() if app in applications}

    def exes(self, app):
        return sorted(self._exes.get(app, set()).copy(), key=str.lower)

    def actualiser_ports(self):
        table = {}
        for c in psutil.net_connections(kind="inet"):
            if not c.pid or not c.laddr:
                continue
            try:
                app = self._identifier(psutil.Process(c.pid))
            except psutil.Error:
                continue
            table[("tcp" if c.type == 1 else "udp", c.laddr.port)] = app
        # on garde les anciens ports : les derniers paquets arrivent après la fermeture
        self._ports.update(table)

    def en_cours(self):
        """Applications de tous les processus actuels."""
        applications = set()
        for processus in psutil.process_iter():
            try:
                applications.add(self._identifier(processus))
            except psutil.Error:
                pass
        applications.discard("")
        return applications

    def _identifier(self, processus):
        creation = processus.create_time()
        connu = self._connus.get(processus.pid)
        if connu and connu[0] == creation:
            return connu[1]
        exe = processus.name()
        try:
            chemin = processus.exe()
        except psutil.Error:
            chemin = ""
        app = nom_affiche(chemin, exe)
        self._connus[processus.pid] = (creation, app)
        self._exes[app].add(exe)
        self._au_programme_trouve(exe, app)
        return app

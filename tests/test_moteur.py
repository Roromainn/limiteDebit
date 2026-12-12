import queue
import time
import types
import unittest

from limiteur.reseau.moteur import Moteur


class FauxDivert:
    def __init__(self):
        self.entrants = queue.Queue()
        self.envoyes = []
        faux = self

        class WinDivert:
            def __init__(self, filtre, **_):
                self.ferme = False

            def open(self):
                pass

            def recv(self):
                while not self.ferme:
                    try:
                        return faux.entrants.get(timeout=0.01)
                    except queue.Empty:
                        pass
                raise OSError

            def send(self, paquet):
                faux.envoyes.append(paquet)

            def close(self):
                self.ferme = True

        self.WinDivert = WinDivert
        self.Flag = types.SimpleNamespace(SEND_ONLY=8)


class TestMoteur(unittest.TestCase):
    def test_capture_puis_reemet(self):
        faux = FauxDivert()
        annuaire = types.SimpleNamespace(
            actualiser_ports=lambda: None,
            ports_de=lambda apps: {("tcp", 5)} if apps else set(),
            application=lambda proto, port: "a")
        reglages = types.SimpleNamespace(actives=lambda: {"a": (8, 8)}, limite=lambda app, sortant: 8)
        erreurs = []
        moteur = Moteur(reglages, annuaire, types.SimpleNamespace(noter=erreurs.append), faux)
        moteur.demarrer()
        for _ in range(5):
            faux.entrants.put(types.SimpleNamespace(
                is_outbound=False, tcp=True, src_port=1, dst_port=5, raw=bytes(1000)))
        time.sleep(0.3)
        moteur.arreter()
        self.assertEqual(len(faux.envoyes), 5)
        self.assertEqual(moteur.octets[("a", False)], 5000)
        self.assertEqual(erreurs, [])

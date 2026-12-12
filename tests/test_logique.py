import os
import tempfile
import unittest

from limiteur.reseau.filtre import filtre_ports
from limiteur.reglages import Reglages, lire_debit
from limiteur.reseau.regulateur import Regulateur


class TestReglages(unittest.TestCase):
    def setUp(self):
        dossier = tempfile.TemporaryDirectory()
        self.addCleanup(dossier.cleanup)
        self.chemin = os.path.join(dossier.name, "limites.json")

    def test_enregistre_et_retire(self):
        Reglages(self.chemin).definir("Steam", 20, 5)
        relu = Reglages(self.chemin)
        self.assertEqual(relu.limite("Steam", False), 20)
        self.assertEqual(relu.limite("Steam", True), 5)
        relu.definir("Steam", 0, 0)
        self.assertEqual(Reglages(self.chemin).limites, {})

    def test_suspendre_garde_les_valeurs(self):
        r = Reglages(self.chemin)
        r.definir("Steam", 20, 5)
        r.suspendre("Steam")
        relu = Reglages(self.chemin)
        self.assertEqual(relu.limites, {"Steam": (20, 5)})
        self.assertEqual(relu.limite("Steam", False), 0)
        relu.suspendre("Steam", False)
        self.assertEqual(relu.limite("Steam", False), 20)
        relu.retirer("Steam")
        self.assertEqual(Reglages(self.chemin).limites, {})

    def test_rattache_un_ancien_reglage(self):
        r = Reglages(self.chemin)
        r.definir("steam.exe", 20, 5)
        r.rattacher("Steam.exe", "Steam")
        self.assertEqual(r.limites, {"Steam": (20, 5)})

    def test_lecture_des_debits(self):
        self.assertEqual(lire_debit("1,5"), 1.5)
        for invalide in ("-1", "inf", "abc"):
            with self.assertRaises(ValueError):
                lire_debit(invalide)


class TestRegulateur(unittest.TestCase):
    def test_respecte_le_debit_et_jette_le_surplus(self):
        r = Reglages("inexistant.json")
        r.limites = {"a": (8, 0)}  # 1 Mo/s en descendant
        regulateur = Regulateur(r)
        heures = [regulateur.depart("a", False, 100_000, 10.0) for _ in range(20)]
        self.assertAlmostEqual(heures[5] - heures[4], 0.1)
        self.assertIsNone(heures[-1])
        self.assertEqual(regulateur.depart("a", True, 100_000, 10.0), 10.0)


class TestFiltre(unittest.TestCase):
    def test_aucun_port(self):
        self.assertIsNone(filtre_ports(set()))

    def test_ports(self):
        f = filtre_ports({("tcp", 5)})
        self.assertIn("tcp.SrcPort == 5", f)
        self.assertIn("tcp.DstPort == 5", f)

    def test_beaucoup_de_ports_reste_court(self):
        f = filtre_ports({("tcp", p) for p in range(1000, 60000, 137)})
        self.assertLessEqual(f.count("Port"), 200)  # 100 par sens

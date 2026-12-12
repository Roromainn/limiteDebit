"""Point d'entrée : droits administrateur, instance unique, assemblage des composants."""
import ctypes
import os
import sys

RACINE = os.path.dirname(os.path.abspath(__file__))


def main():
    if sys.platform != "win32":
        sys.exit("Windows uniquement.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        # se relance en administrateur (fenêtre UAC)
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, f'"{os.path.abspath(__file__)}"', None, 1)
        return
    verrou = ctypes.windll.kernel32.CreateMutexW(None, False, "LimiteurDebitApps")  # noqa: F841
    if ctypes.windll.kernel32.GetLastError() == 183:  # déjà lancé
        ctypes.windll.user32.MessageBoxW(
            None, "Le limiteur tourne déjà : icône près de l'horloge.", "Limiteur de débit", 0x40)
        return
    ctypes.windll.winmm.timeBeginPeriod(1)  # temporisations précises

    from limiteur.systeme.applications import Annuaire
    from limiteur.interface.fenetre import Fenetre
    from limiteur.journal import Journal
    from limiteur.reseau.moteur import Moteur
    from limiteur.reglages import Reglages

    journal = Journal(os.path.join(RACINE, "erreur.log"))
    reglages = Reglages(os.path.join(RACINE, "limites.json"))
    annuaire = Annuaire(au_programme_trouve=reglages.rattacher)
    Fenetre(reglages, annuaire, Moteur(reglages, annuaire, journal), journal).executer()


if __name__ == "__main__":
    main()

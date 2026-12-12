# Limiteur de débit par application (Windows)

Choisir une limite descendante et montante pour chaque application. La limite est
partagée entre tous les programmes d'une même application.

## Lancer

Windows 64 bits avec Python : double-cliquer sur `lancer.bat` (droits administrateur demandés).
Rechercher une application, la sélectionner, ajuster les limites en Mbit/s
(50 proposés par défaut, 0 = illimité), puis **Appliquer** : la limitation démarre aussitôt, et à chaque ouverture tant qu'il
reste des limites enregistrées.

Fermer la fenêtre la cache ; l'icône près de l'horloge permet de la rouvrir ou de quitter.

## Boutons

- **Appliquer** : enregistre et active la limite de l'application choisie.
- **Arrêter / Reprendre la sélection** : suspend sa limite en gardant les valeurs.
- **Réinitialiser** : retire sa limite.
- **Tout arrêter / Tout démarrer** : coupe ou relance toute la limitation.

## Architecture

```
main.py               droits administrateur, instance unique, assemblage
limiteur/
  reglages.py         limites choisies, enregistrées dans limites.json
  journal.py          erreur.log
  interface/
    fenetre.py        interface Tk
    icone.py          icône près de l'horloge
  systeme/
    applications.py   processus -> application, ports utilisés
    noms.py           nom affiché d'une application (Windows)
  reseau/
    moteur.py         capture des paquets via WinDivert (pydivert)
    filtre.py         filtre limité aux ports des applications bridées
    regulateur.py     heure de départ de chaque paquet (calcul pur)
    emetteur.py       réémission différée
tests/                logique et moteur, sans Windows ni droits admin
```

Tests : `py -m unittest discover -s tests -t .`

Seules les connexions des applications limitées sont interceptées : le reste du trafic, VPN
compris, n'est pas touché. Le débit affiché ne concerne que ces applications.

## Limites connues

- Certains antivirus et anti-triche signalent ou refusent WinDivert.
- Avec un VPN, le trafic peut être attribué au VPN.
- Les premiers paquets d'une nouvelle connexion peuvent passer avant la limite.

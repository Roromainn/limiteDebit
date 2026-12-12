# Limiteur de débit par application (Windows)

Choisir une limite descendante et montante pour chaque application. La limite est
partagée entre tous les programmes d'une même application.

## Lancer

Windows 64 bits avec Python : double-cliquer sur `lancer.bat` (droits administrateur demandés).
Rechercher une application, la sélectionner, ajuster les limites en Mbit/s
(50 proposés par défaut, 0 = illimité), puis **Appliquer** : la limitation démarre aussitôt, et à chaque ouverture tant qu'il
reste des limites enregistrées.

Fermer la fenêtre la cache ; l'icône près de l'horloge permet de la rouvrir ou de quitter.

## Fonctionnement

- `limiteur.py` : interface et limitation des paquets via le pilote [WinDivert](https://reqrypt.org/windivert.html) (pydivert).
- `noms.py` : nom affiché de chaque application et regroupement de ses programmes.

Seules les connexions des applications limitées sont interceptées : le reste du trafic, VPN
compris, n'est pas touché. Le débit affiché ne concerne que ces applications.

## Limites connues

- Certains antivirus et anti-triche signalent ou refusent WinDivert.
- Avec un VPN, le trafic peut être attribué au VPN.
- Les premiers paquets d'une nouvelle connexion peuvent passer avant la limite.

<img src="app/v2xprobe/web/icon.svg" width="96" alt="">

# wuff's v2x probe

[Deutsch](README.md) · [English](README.en.md)

Affiche sur une carte ce que les feux tricolores, tramways, bus et voitures des environs émettent sur 5,9 GHz
(802.11p, ITS-G5, C-ITS). Un ESP32-C5 reçoit, un programme pour Ubuntu fait le reste. **Réception seule** : rien
n’est émis sur la bande des 5,9 GHz.

© 2026 Christian Wolf

## Fonctions

- Carte en direct : état des feux et temps restant, véhicules, alertes, trajets des 120 dernières minutes
- Un contact devient gris après 5 minutes sans réception ; « Tous les contacts » montre aussi les anciens
- Tous les contacts dans un fichier CSV : rechercher, commenter, importer, exporter, nettoyer
- Si un véhicule change d’identifiant en roulant, il reste une seule entrée avec plusieurs identités
- Terminal en direct, statistiques, profils de véhicules, apparence claire et sombre
- Partage en direct facultatif avec [OpenTrafficMap](https://opentrafficmap.org)
- Français, anglais et allemand : selon la langue du système ou au choix sur la page « À propos »

## Installation (Ubuntu 24.04 ou plus récent)

Télécharger le paquet dans les [Releases](https://github.com/wwwuff/v2x-probe/releases), puis dans le même dossier :

    sudo apt install ./v2x-probe_0.2.1_all.deb

« wuff's v2x probe » apparaît alors dans le menu. Pour essayer sans récepteur : `v2x-probe --demo`

## Installer le firmware

Compatible : ESP32-C5 avec 16 Mo de flash (module N16R8), conçu pour la carte XH-C5E V2.0.

1. Brancher l’ESP32-C5 avec un câble USB (prise « USB » ou « UART »).
2. Cliquer en haut sur le bouton de connexion, puis « Installer le firmware ». Ou au terminal : `v2x-probe --flash`
3. En cas d’échec : maintenir BOOT, appuyer brièvement sur REST (redémarrage), relâcher BOOT et réessayer.

Le voyant : bleu faible = en attente, vert à turquoise = connecté, bref éclat rouge = paquet reçu.

En Bluetooth, le module alterne entre écoute et transfert et manque une partie des paquets. Par la prise « USB »,
il écoute en continu.

## Vie privée

Les voitures changent volontairement d’identifiant pour ne pas être suivies. wuff's v2x probe ne relie deux identifiants
que si le changement est clairement visible pendant une réception continue, et ne reconnaît pas une voiture un
autre jour. Commentaires, trajets, identifiants reliés et votre position restent sur votre ordinateur. Si
l’interrupteur est activé, OpenTrafficMap reçoit les paquets et l’identifiant du récepteur.

Le droit de recevoir et d’enregistrer ces paquets dépend du pays. À vérifier par vous-même.

## Limites

- La réception utilise des fonctions non documentées d’Espressif et n’est prévue que pour ESP-IDF 6.1.
- Les signatures ne sont pas vérifiées ; des paquets pourraient être falsifiés.
- La correspondance avec des modèles de voitures est une supposition fondée sur la longueur et la largeur.
- Ne convient pas pour prendre des décisions de conduite.

Compilation, liste des fichiers et tous les détails : voir le [README allemand](README.md). Les noms de colonnes du
fichier CSV sont en allemand dans toutes les langues, pour que les fichiers restent échangeables.

## Licence

Logiciel libre : chacun peut utiliser, modifier et partager wuff's v2x probe, même à des fins commerciales. Quiconque
redistribue le programme doit fournir le code source sous la même licence. Sans garantie. Programme : GPL-3.0 ou
ultérieure ([LICENSE](LICENSE)), firmware : MIT ([firmware/LICENSE](firmware/LICENSE)). Les composants inclus sont
listés dans le README allemand.

<img src="app/v2xprobe/web/icon.svg" width="96" alt="">

# wuff's v2x probe

[Deutsch](README.md) · [English](README.en.md)

Affiche sur une carte ce que les feux tricolores, tramways, bus et voitures des environs émettent sur 5,9 GHz
(802.11p, ITS-G5, C-ITS). Un ESP32-C5 reçoit, un programme pour Ubuntu, Raspberry Pi et Windows fait le reste. **Réception seule** : rien
n’est émis sur la bande des 5,9 GHz.

© 2026 Christian Wolf

**[Installation rapide](#installation)** · **[Télécharger](https://github.com/wwwuff/v2x-probe/releases/latest)** · **[Installer le firmware](#installer-le-firmware)**

![Carte avec feux, véhicules et vue d’ensemble des signaux d’un carrefour](bilder/ueberblick-fr.png)

*Toutes les images montrent le mode démo intégré autour de la gare de Dammtor à Hambourg : les carrefours existent, le trafic est
inventé. Dans le programme, le plan des rues s’affiche en dessous.*

## Fonctions

- Carte en direct : état des feux et temps restant, véhicules, alertes, trajets des 120 dernières minutes
- Un contact devient gris après 5 minutes sans réception ; « Tous les contacts » montre aussi les anciens
- Tous les contacts dans un fichier CSV : rechercher, commenter, importer, exporter, nettoyer
- Si un véhicule change d’identifiant en roulant, il reste une seule entrée avec plusieurs identités
- Plan détaillé du carrefour d’après MAPEM : chaque voie avec largeur, ligne d’arrêt, passages piétons et mouvements
  dans la couleur actuelle du feu, avec un tableau des voies, directions et groupes de feux
- Un clic sur un feu montre qui a quel signal, avec compte à rebours. Les plans sont conservés et affichés en gris
  quand le feu est hors de portée
- GPS : votre position sous forme de flèche dans le sens de la marche, ou de point à l’arrêt, distances, envoi facultatif à OpenTrafficMap
- Portée en carte de chaleur d’après les niveaux mesurés
- Page web en consultation seule sur votre réseau, port au choix
- En-tête avec état du GNSS, nombre de satellites, systèmes utilisés (GPS, GLONASS, Galileo…), charge du processeur et mémoire
- Terminal en direct, statistiques, profils de véhicules, apparence claire et sombre
- Partage en direct facultatif avec [OpenTrafficMap](https://opentrafficmap.org)
- Français, anglais et allemand : selon la langue du système ou au choix sur la page « Réglages »

## Installation

Ces commandes récupèrent toujours la dernière version. Les relancer suffit pour mettre à jour.

**Ubuntu et Raspberry Pi :** ouvrir un terminal (Ctrl+Alt+T), coller, appuyer sur Entrée. Le système demande votre mot de passe.

```bash
wget -O /tmp/v2x-probe.deb https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb
sudo apt install /tmp/v2x-probe.deb
```

**Windows 10 et 11 :** ouvrir PowerShell, coller, appuyer sur Entrée. Windows demande une fois l’autorisation.

```powershell
$ProgressPreference = 'SilentlyContinue'
$f = "$env:TEMP\V2X-Probe-Windows.msi"
Invoke-WebRequest https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows.msi -OutFile $f -UseBasicParsing
Start-Process $f
```

« wuff's v2x probe » se trouve ensuite dans le menu. Pour essayer sans récepteur : `v2x-probe --demo` (Ubuntu et Raspberry Pi).

### Ou télécharger à la main

| Système | Fichier |
|---|---|
| Ubuntu 24.04 ou plus récent | [V2X-Probe-Linux.deb](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb) |
| Raspberry Pi OS 12 ou plus récent | [V2X-Probe-Linux.deb](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb) |
| Windows 10 et 11, 64 bits, installation | [V2X-Probe-Windows.msi](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows.msi) |
| Windows 10 et 11, 64 bits, sans installation | [V2X-Probe-Windows-portable.exe](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows-portable.exe) |

La version portable range tout dans le dossier `v2x-probe-daten` à côté d’elle. La fenêtre utilise Microsoft Edge.

### Si Windows affiche un avertissement

Les fichiers ne portent pas de signature payante, Windows peut donc signaler un éditeur inconnu. Cliquer d’abord sur
« Informations complémentaires », le bouton « Exécuter quand même » apparaît alors.

<img src="bilder/windows-warnung.png" width="400" alt="Avertissement de Windows avec le bouton Exécuter quand même, version allemande">

*Exemple tiré d’un Windows allemand et d’un autre programme : le bouton de gauche est « Exécuter quand même », celui de
droite « Ne pas exécuter ». À côté de « App » figure le nom du fichier que vous avez téléchargé.*

### Raspberry Pi sans écran

`--no-install-recommends` laisse de côté les éléments de fenêtre. La carte est alors une page web, ici sur le port 8080 :

```bash
wget -O /tmp/v2x-probe.deb https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb
sudo apt install --no-install-recommends /tmp/v2x-probe.deb
v2x-probe --server 8080 --connect usb
```

Le programme retient toutes les options. Pour un fonctionnement permanent, même après un redémarrage :

```bash
systemctl --user enable --now v2x-probe
sudo loginctl enable-linger $USER
```

## Captures d’écran

**Plan du carrefour avec voies et couleurs des feux**

![Plan du carrefour avec voies et couleurs des feux](bilder/kreuzung-fr.png)

**Portée en carte de chaleur**

![Portée en carte de chaleur](bilder/reichweite-fr.png)

**Page web sur téléphone**

<img src="bilder/webseite-fr.png" width="300" alt="Page web sur téléphone">

## Exemple de montage

<img src="bilder/aufbau.jpg" width="600" alt="ESP32-C5 sur une platine d’essai à côté d’un récepteur GPS USB">

Un ESP32-C5 (carte XH-C5E avec module N16R8) sur la prise « USB », à côté un récepteur GPS USB avec u-blox 7, tous deux sur
un concentrateur USB. Le voyant est vert à turquoise : le module est connecté. Le récepteur GPS est facultatif : sans lui,
cliquez votre position sur la carte.

## Installer le firmware

Compatible : ESP32-C5 avec 16 Mo de flash (module N16R8), conçu pour la carte XH-C5E V2.0.

1. Brancher l’ESP32-C5 avec un câble USB (prise « USB » ou « UART »).
2. Cliquer en haut sur le bouton de connexion, puis « Installer le firmware ». Ou au terminal : `v2x-probe --flash`
3. En cas d’échec : maintenir BOOT, appuyer brièvement sur REST (redémarrage), relâcher BOOT et réessayer.

Le voyant : bleu faible = en attente, vert à turquoise = connecté, bref éclat rouge = paquet reçu.

En Bluetooth, le module alterne entre écoute et transfert et manque une partie des paquets. Par la prise « USB »,
il écoute en continu.

## GPS, portée et page web

- **GPS** (« Réglages ») : récepteurs USB (NMEA), `gpsd`, ou NMEA par le réseau, par exemple depuis un téléphone. Sans GPS,
  cliquez votre position sur la carte.
- **Portée** (case sur la carte) : où se trouvaient les émetteurs lorsqu’ils ont été reçus, et avec quel niveau. Données
  regroupées en cases d’environ 22 × 22 m, sans identifiants.
- **Page web** (« Réglages ») : carte des contacts actuels et anciens, en consultation seule. Votre position, la portée et les
  commentaires n’apparaissent que si vous l’autorisez, les adresses MAC et identifiants de véhicules jamais. Sans mot de
  passe ni chiffrement : prévue pour votre propre réseau.

## Vie privée

Les voitures changent volontairement d’identifiant pour ne pas être suivies. wuff's v2x probe ne relie deux identifiants
que si le changement est clairement visible pendant une réception continue, et ne reconnaît pas une voiture un
autre jour. Commentaires, trajets et identifiants reliés ne sont jamais envoyés à OpenTrafficMap. Si
l’interrupteur est activé, il reçoit les paquets et l’identifiant du récepteur, et votre position seulement si vous
l’activez séparément (champs `lat` et `lon` ajoutés, non documentés par OpenTrafficMap).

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

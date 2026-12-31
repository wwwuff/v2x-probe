<img src="app/v2xprobe/web/icon.svg" width="96" alt="">

# wuff's v2x probe

Zeigt auf einer Karte, was Ampeln, Straßenbahnen, Busse und Autos in der Umgebung auf 5,9 GHz
aussenden (802.11p, ITS-G5, C-ITS). Ein ESP32-C5 empfängt, ein Programm für Ubuntu, Raspberry Pi und Windows
macht den Rest.
Es wird **nur empfangen**, auf dem 5,9-GHz-Band wird nichts gesendet.

*wuff's v2x probe turns an ESP32-C5 into a receive-only ITS-G5 sniffer (Bluetooth LE or USB) with a map,
contact database and optional OpenTrafficMap uplink for Ubuntu, Raspberry Pi and Windows. User interface in English, French and German:
[English](README.en.md) · [Français](README.fr.md)*

© 2026 Christian Wolf

**[Schnell installieren](#installieren)** · **[Herunterladen](https://github.com/wwwuff/v2x-probe/releases/latest)** · **[Firmware aufspielen](#firmware-aufspielen)**

![Karte mit Ampeln, Fahrzeugen und Lagebild der Kreuzung](bilder/ueberblick-de.png)

*Alle Bilder zeigen den eingebauten Beispielbetrieb rund um den Bahnhof Dammtor in Hamburg: Die Kreuzungen gibt es, der
Verkehr ist erfunden. Im Programm liegt darunter die Straßenkarte.*

## Was es kann

- Live-Karte mit Ampelzustand und Restzeit, Fahrzeugen, Warnungen und Spuren der letzten 120 Minuten
- Nach 5 Minuten ohne Empfang wird ein Kontakt grau, „Alle je gesehenen“ zeigt auch die früheren
- Alle Kontakte in einer CSV-Datei: suchen, kommentieren, importieren, exportieren, aufräumen
- Wechselt ein Fahrzeug während der Fahrt seine Kennung, bleibt es ein Datensatz mit mehreren Identitäten
- Deutsch, Englisch und Französisch, nach der Sprache des Systems oder von Hand gewählt (Seite „Einstellungen“)
- Helles und dunkles Design, auf Wunsch wie im System eingestellt
- Genauer Kreuzungsplan aus MAPEM: jede Spur mit Breite, Haltelinie, Schutzwegen und Abbiegebeziehungen in der
  aktuellen Ampelfarbe, dazu eine Tabelle „Spur, Richtung, Gruppe, Ampel“
- Beim Anklicken einer Ampel zeigt ein Lagebild rechts, wer gerade welches Lichtzeichen hat, mit Countdown. Pläne
  bleiben gespeichert und erscheinen grau, wenn die Ampel nicht mehr zu hören ist
- GPS: eigene Position auf der Karte als Pfeil in Fahrtrichtung, im Stand als Punkt, Entfernungen, auf Wunsch auch an OpenTrafficMap
- Reichweite als Heatmap aus den gemessenen Pegeln, mit weitester Verbindung je Himmelsrichtung
- Webseite im Netzwerk: die Karte zum Mitschauen in jedem Browser, Port frei wählbar
- Terminal mit dem Datenverkehr zwischen Programm und Modul in Echtzeit
- Kopfzeile mit GNSS-Zustand, Satellitenzahl, benutzten Systemen (GPS, GLONASS, Galileo …), CPU-Last und Arbeitsspeicher
- Statistik und Fahrzeugmuster (Gruppen nach Zertifikatsaussteller, Maßen und Nachrichtenversion)
- Schalter für die Weitergabe in Echtzeit an [OpenTrafficMap](https://opentrafficmap.org)

## Installieren

Die Befehle holen immer die neueste Fassung. Mit denselben Befehlen wird später auch aktualisiert.

**Ubuntu und Raspberry Pi:** Terminal öffnen (Strg+Alt+T), einfügen, Eingabetaste. Das System fragt nach deinem Passwort.

```bash
wget -O /tmp/v2x-probe.deb https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb
sudo apt install /tmp/v2x-probe.deb
```

**Windows 10 und 11:** PowerShell öffnen, einfügen, Eingabetaste. Windows fragt einmal um Erlaubnis.

```powershell
$ProgressPreference = 'SilentlyContinue'
$f = "$env:TEMP\V2X-Probe-Windows.msi"
Invoke-WebRequest https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows.msi -OutFile $f -UseBasicParsing
Start-Process $f
```

Danach steht „wuff's v2x probe“ im Menü. Ohne Empfänger ausprobieren: `v2x-probe --demo` (Ubuntu und Raspberry Pi).

### Oder von Hand herunterladen

| System | Datei |
|---|---|
| Ubuntu 24.04 oder neuer | [V2X-Probe-Linux.deb](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb) |
| Raspberry Pi OS 12 oder neuer | [V2X-Probe-Linux.deb](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb) |
| Windows 10 und 11, 64 Bit, zum Installieren | [V2X-Probe-Windows.msi](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows.msi) |
| Windows 10 und 11, 64 Bit, ohne Installation | [V2X-Probe-Windows-portable.exe](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows-portable.exe) |

Die tragbare EXE legt alles in den Ordner `v2x-probe-daten` neben sich. Das Fenster nutzt Microsoft Edge.

### Wenn Windows warnt

Die Dateien tragen keine gekaufte Signatur, deshalb kann Windows vor einem unbekannten Herausgeber warnen. Zuerst auf
„Weitere Informationen“ klicken, dann erscheint der Knopf „Trotzdem ausführen“.

<img src="bilder/windows-warnung.png" width="400" alt="Warnung von Windows mit dem Knopf Trotzdem ausführen">

*Beispiel mit einem anderen Programm. Bei dir steht unter „App“ der Name der Datei, die du geladen hast.*

### Raspberry Pi ohne Bildschirm

Mit `--no-install-recommends` bleiben die Fensterteile weg. Die Karte gibt es dann als Webseite, im Beispiel auf Port 8080:

```bash
wget -O /tmp/v2x-probe.deb https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb
sudo apt install --no-install-recommends /tmp/v2x-probe.deb
v2x-probe --server 8080 --connect usb
```

Alle Angaben merkt sich das Programm. Für den Dauerbetrieb, auch nach einem Neustart:

```bash
systemctl --user enable --now v2x-probe
sudo loginctl enable-linger $USER
```

## Bilder

**Kreuzungsplan mit Spuren und Ampelfarben**

![Kreuzungsplan mit Spuren und Ampelfarben](bilder/kreuzung-de.png)

**Reichweite als Heatmap**

![Reichweite als Heatmap](bilder/reichweite-de.png)

**Webseite am Handy**

<img src="bilder/webseite-de.png" width="300" alt="Webseite am Handy">

## Beispielaufbau

<img src="bilder/aufbau.jpg" width="600" alt="ESP32-C5 auf einem Steckbrett, daneben eine GPS-Maus">

So kann es aussehen: ein ESP32-C5 (Platine XH-C5E mit Modul N16R8) an der Buchse „USB“, daneben eine GPS-Maus mit
u-blox 7, beide an einem USB-Verteiler. Die Leuchte zeigt Grün bis Türkis, das Modul ist also verbunden. Ohne GPS-Maus
geht es auch, dann den Standort auf der Karte anklicken.

## Firmware aufspielen

Unterstützt: ESP32-C5 mit 16 MB Flash (Modul N16R8), gebaut für die Platine XH-C5E V2.0.

1. ESP32-C5 per USB-Kabel anstecken (Buchse „USB“ oder „UART“).
2. Im Programm oben auf den Verbindungsknopf, dann „Firmware aufspielen“.
   Oder im Terminal: `v2x-probe --flash`
3. Klappt es nicht: BOOT gedrückt halten, REST (Neustart) antippen, BOOT loslassen, nochmals versuchen.

| Leuchte | Bedeutung |
|---|---|
| schwaches Blau, atmet langsam | wartet auf eine Verbindung |
| sanfter Wechsel von Grün zu Türkis | verbunden, über Bluetooth oder USB |
| kurz rot | Paket empfangen, höchstens zweimal pro Sekunde |

Beim Einschalten zeigt sie Rot, Grün und Blau. Helligkeit und „Ausschalten“ stehen hinter dem Verbindungsknopf.

## Bluetooth oder USB?

Der ESP32-C5 hat nur eine Funkeinheit. Mit Bluetooth lauscht er etwa 350 ms und überträgt dann mindestens
60 ms lang, er verpasst also einen Teil der Pakete. Über die Buchse „USB“ lauscht er durchgehend.
Den wirklichen Anteil zeigt das Programm unten an.

## GPS

Unter „Einstellungen“ einen GPS-Empfänger wählen. Es gehen USB-Empfänger (NMEA), der Dienst `gpsd` und NMEA über das
Netzwerk, zum Beispiel von einer Handy-App. Ohne GPS lässt sich der Standort auf der Karte anklicken.

## Reichweite als Heatmap

Das Kästchen „Reichweite als Heatmap“ auf der Karte zeigt, wo Sender standen, als sie zu hören waren, und wie stark.
Gesammelt wird in Feldern von rund 22 × 22 m, ohne Kennungen. Wer den Empfänger bewegt, bekommt je Standort eigene
Werte; „Alle Standorte zusammen“ legt sie übereinander.

## Webseite im Netzwerk

Unter „Einstellungen“ Port wählen und einschalten. Die Seite zeigt die Karte mit aktuellen und früheren Kontakten,
ändern lässt sich dort nichts. Eigener Standort, Reichweite und Kommentare erscheinen nur, wenn du sie freigibst.
MAC-Adressen und Kennungen von Fahrzeugen zeigt sie nie. Sie hat weder Passwort noch Verschlüsselung und ist für das
eigene Netz gedacht. Die Kartenbilder lädt der Browser der Besucher direkt von OpenStreetMap.

## Dateien

Alles liegt in `~/.local/share/v2x-probe`, unter Windows in `%LOCALAPPDATA%\v2x-probe`:

| Datei | Inhalt |
|---|---|
| `v2x-kontakte.csv` | alle Kontakte |
| `v2x-statistik.json` | Begegnungen je Stunde, auch von aufgeräumten Kontakten |
| `v2x-kreuzungen.json` | empfangene Kreuzungspläne |
| `v2x-reichweite.csv` | Messwerte für die Heatmap |
| `v2x-archiv-*.csv` | beim Aufräumen gesicherte Kontakte |
| `v2x-kontakte-sicherung-*.csv` | Sicherung vor einem Import |
| `protokoll.txt` | Start, Ende und Fehler des Programms, zum Klären von Abstürzen |
| `mitschnitt-*.pcap` | Mitschnitte für Wireshark, wenn eingeschaltet |

## Privatsphäre

Autos wechseln ihre Kennung absichtlich, damit man sie nicht verfolgen kann. wuff's v2x probe verknüpft zwei
Kennungen nur, wenn der Wechsel während des laufenden Empfangs eindeutig zu sehen ist. An einem anderen
Tag wird ein Auto bewusst nicht wiedererkannt. Kommentare, Spuren und verknüpfte Kennungen gehen nie an OpenTrafficMap.
Dort kommen bei eingeschaltetem Schalter die empfangenen Pakete und die Kennung des Empfängers an, der eigene Standort
nur, wenn du „Eigene Position mitsenden“ einschaltest.

Ob und wie solche Pakete empfangen und gespeichert werden dürfen, hängt vom Land ab. Bitte selbst klären.

## Weitergabe an OpenTrafficMap

Gesendet wird per MQTT mit TLS an `cits1.opentrafficmap.org`, Port 8883, Thema `its/<Kennung>/packet`. Zum
Senden ist keine Anmeldung nötig. Damit der Empfänger selbst auf der dortigen Karte erscheint, muss der Verein
die Kennung [freischalten](https://wiki.opentrafficmap.org/node-registration). Zustand, Fehlergrund und Kennung
stehen unter „Empfänger verbinden“. Hat der Verein einen Node-Namen vergeben, kann er dort statt der Kennung
eingetragen werden.

„Eigene Position mitsenden“ ergänzt die Meldung `its/<Kennung>/info` um `lat` und `lon`. OpenTrafficMap beschreibt
dafür kein Feld; ob es dort ausgewertet wird, ist offen. Verlässlich sind die Koordinaten im Portal des Vereins.

## Grenzen

- Der Empfang nutzt nicht dokumentierte Funktionen von Espressif und ist nur mit ESP-IDF 6.1 vorgesehen.
- Signaturen werden nicht geprüft, Pakete könnten also gefälscht sein.
- CAM, DENM, SPATEM, MAPEM und SREM werden ausgewertet. Andere Nachrichten werden nur weitergereicht.
- Die Zuordnung zu Automodellen ist eine Vermutung aus Länge und Breite.
- Nicht für Fahrentscheidungen geeignet.

## Selbst bauen

    packaging/build-deb.sh                    # Paket, landet in dist/
    packaging/windows/build-windows.sh        # EXE und MSI, ebenfalls unter Linux
    python3 -m unittest discover tests        # Tests; mit tshark und mosquitto vollständig

Firmware mit [ESP-IDF 6.1](https://docs.espressif.com/projects/esp-idf/en/v6.1/esp32c5/get-started/):

    cd firmware
    idf.py set-target esp32c5 build
    idf.py merge-bin -o v2x-probe.bin && cp build/v2x-probe.bin fertig/

Alle Texte stehen in `app/v2xprobe/web/texte.js`, dort lassen sich Übersetzungen verbessern. Die CSV-Datei hat in
jeder Sprache dieselben deutschen Spaltennamen, damit sich Dateien immer austauschen lassen.

Der Datenstrom zwischen Gerät und Programm steht in [docs/PROTOKOLL.md](docs/PROTOKOLL.md).

## Lizenzen

Freie Software: Jeder darf wuff's v2x probe verwenden, ändern und weitergeben, auch gewerblich. Wer das Programm
weitergibt, muss den Quelltext unter derselben Lizenz mitgeben. Ohne Gewähr.

- Programm: GPL-3.0 oder neuer ([LICENSE](LICENSE))
- Firmware: MIT ([firmware/LICENSE](firmware/LICENSE)). Sie enthält ESP-IDF (Apache-2.0). Dessen
  Funkbibliotheken gibt Espressif nur in übersetzter Form heraus.
- Mitgeliefert: [pycrate](https://github.com/pycrate-org/pycrate) (LGPL-2.1+), [esptool](https://github.com/espressif/esptool)
  (GPL-2.0+), [Leaflet](https://leafletjs.com) (BSD-2-Clause)
- Zusätzlich in den Windows-Fassungen: Python (PSF), bleak und PyWinRT (MIT), pyserial (BSD), Eclipse Paho (EDL),
  IntelHex (BSD), certifi (MPL-2.0). Die Lizenztexte liegen bei.
- Karten und Straßennamen: © OpenStreetMap-Mitwirkende, ODbL

Dank an [OpenTrafficMap](https://opentrafficmap.org): Von dort stammt das Wissen, wie der ESP32-C5 auf
802.11p hört. Quelltext wurde nicht übernommen.

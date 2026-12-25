<img src="app/v2xprobe/web/icon.svg" width="96" alt="">

# wuff's v2x probe

Zeigt auf einer Karte, was Ampeln, Straßenbahnen, Busse und Autos in der Umgebung auf 5,9 GHz
aussenden (802.11p, ITS-G5, C-ITS). Ein ESP32-C5 empfängt, ein Programm für Ubuntu macht den Rest.
Es wird **nur empfangen**, auf dem 5,9-GHz-Band wird nichts gesendet.

*wuff's v2x probe turns an ESP32-C5 into a receive-only ITS-G5 sniffer (Bluetooth LE or USB) with a map,
contact database and optional OpenTrafficMap uplink for Ubuntu. User interface in English, French and German:
[English](README.en.md) · [Français](README.fr.md)*

© 2026 Christian Wolf

## Was es kann

- Live-Karte mit Ampelzustand und Restzeit, Fahrzeugen, Warnungen und Spuren der letzten 120 Minuten
- Nach 5 Minuten ohne Empfang wird ein Kontakt grau, „Alle je gesehenen“ zeigt auch die früheren
- Alle Kontakte in einer CSV-Datei: suchen, kommentieren, importieren, exportieren, aufräumen
- Wechselt ein Fahrzeug während der Fahrt seine Kennung, bleibt es ein Datensatz mit mehreren Identitäten
- Deutsch, Englisch und Französisch, nach der Sprache des Systems oder von Hand gewählt (Seite „Info“)
- Helles und dunkles Design, auf Wunsch wie in Ubuntu eingestellt
- Terminal mit dem Datenverkehr zwischen Programm und Modul in Echtzeit
- Statistik und Fahrzeugmuster (Gruppen nach Zertifikatsaussteller, Maßen und Nachrichtenversion)
- Schalter für die Weitergabe in Echtzeit an [OpenTrafficMap](https://opentrafficmap.org)

## Installieren (Ubuntu 24.04 oder neuer)

Das Paket unter [Releases](https://github.com/wwwuff/v2x-probe/releases) herunterladen, dann im selben Ordner:

    sudo apt install ./v2x-probe_0.2.1_all.deb

Danach steht „wuff's v2x probe“ im Menü. Ohne Empfänger ausprobieren: `v2x-probe --demo`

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

## Dateien

Alles liegt in `~/.local/share/v2x-probe`:

| Datei | Inhalt |
|---|---|
| `v2x-kontakte.csv` | alle Kontakte |
| `v2x-statistik.json` | Begegnungen je Stunde, auch von aufgeräumten Kontakten |
| `v2x-archiv-*.csv` | beim Aufräumen gesicherte Kontakte |
| `v2x-kontakte-sicherung-*.csv` | Sicherung vor einem Import |
| `mitschnitt-*.pcap` | Mitschnitte für Wireshark, wenn eingeschaltet |

## Privatsphäre

Autos wechseln ihre Kennung absichtlich, damit man sie nicht verfolgen kann. wuff's v2x probe verknüpft zwei
Kennungen nur, wenn der Wechsel während des laufenden Empfangs eindeutig zu sehen ist. An einem anderen
Tag wird ein Auto bewusst nicht wiedererkannt. Kommentare, Spuren, verknüpfte Kennungen und der eigene
Standort verlassen den Rechner nicht. An OpenTrafficMap gehen bei eingeschaltetem Schalter die empfangenen
Pakete und die Kennung des Empfängers.

Ob und wie solche Pakete empfangen und gespeichert werden dürfen, hängt vom Land ab. Bitte selbst klären.

## Weitergabe an OpenTrafficMap

Gesendet wird per MQTT mit TLS an `cits1.opentrafficmap.org`, Port 8883, Thema `its/<Kennung>/packet`. Zum
Senden ist keine Anmeldung nötig. Damit der Empfänger selbst auf der dortigen Karte erscheint, muss der Verein
die Kennung [freischalten](https://wiki.opentrafficmap.org/node-registration). Zustand, Fehlergrund und Kennung
stehen unter „Empfänger verbinden“. Hat der Verein einen Node-Namen vergeben, kann er dort statt der Kennung
eingetragen werden.

## Grenzen

- Der Empfang nutzt nicht dokumentierte Funktionen von Espressif und ist nur mit ESP-IDF 6.1 vorgesehen.
- Signaturen werden nicht geprüft, Pakete könnten also gefälscht sein.
- CAM, DENM, SPATEM, MAPEM und SREM werden ausgewertet. Andere Nachrichten werden nur weitergereicht.
- Die Zuordnung zu Automodellen ist eine Vermutung aus Länge und Breite.
- Nicht für Fahrentscheidungen geeignet.

## Selbst bauen

    packaging/build-deb.sh                    # Paket, landet in dist/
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
- Karten und Straßennamen: © OpenStreetMap-Mitwirkende, ODbL

Dank an [OpenTrafficMap](https://opentrafficmap.org): Von dort stammt das Wissen, wie der ESP32-C5 auf
802.11p hört. Quelltext wurde nicht übernommen.

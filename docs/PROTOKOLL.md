# Datenstrom des Empfängers

USB und Bluetooth liefern denselben Bytestrom. Zahlen stehen mit dem kleinsten Byte zuerst.

    'V' '2' | Art u8 | Länge u16 | Inhalt | CRC16-CCITT u16 (Start 0xFFFF, über Art bis Inhalt)

| Art | Inhalt |
|---|---|
| 1 Empfang | Nummer u16, Alter in ms u16, Signal i8 (dBm), Rate u8, 802.11-Rahmen ohne FCS |
| 2 Status | JSON: `v` Fassung, `id` Kennung, `up` Laufzeit s, `mhz` Frequenz, `rx` empfangen, `drop` verworfen, `wait` wartend, `listen` Lauschanteil in Promille, `led` Leuchte an (1) oder aus (0), `hell` Helligkeit in Prozent, `start` Grund des letzten Neustarts (`esp_reset_reason`), `link` Weg |

## Bluetooth LE

Name `v2x probe`, Dienst `7e5a0001-4c2b-4f3a-9d61-76327870726f`

- `7e5a0002-…` Benachrichtigung: Datenstrom, beliebig zerteilt
- `7e5a0003-…` Schreiben: Befehle

Ohne Anmeldung an der Benachrichtigung ruht der Empfang.

## USB

Buchse „USB“ (303a:1001). Befehle als Zeile `V2:<Befehl>\n`. Daten fließen, solange mindestens alle 6 Sekunden
`V2:S` kommt. Solange USB aktiv ist, ruht Bluetooth.

## Befehle

`S` Lebenszeichen, `Q` abmelden (nur USB), `I` Status sofort, `F5900` Frequenz in MHz (5860 bis 5920),
`L20` Helligkeit der Leuchte in Prozent, `P1` Leuchte ein mit
Farbprobe, `P0` Leuchte aus

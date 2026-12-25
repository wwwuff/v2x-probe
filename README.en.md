<img src="app/v2xprobe/web/icon.svg" width="96" alt="">

# wuff's v2x probe

[Deutsch](README.md) · [Français](README.fr.md)

Shows on a map what traffic lights, trams, buses and cars nearby transmit on 5.9 GHz (802.11p, ITS-G5, C-ITS).
An ESP32-C5 receives, a program for Ubuntu does the rest. It **only receives**; nothing is transmitted on the
5.9 GHz band.

© 2026 Christian Wolf

## Features

- Live map with signal state and time left, vehicles, warnings and tracks of the last 120 minutes
- Contacts turn grey after 5 minutes without reception; "All ever seen" also shows earlier ones
- All contacts in one CSV file: search, comment, import, export, clean up
- If a vehicle changes its ID while driving, it stays one entry with several identities
- Live terminal, statistics, vehicle patterns, light and dark appearance
- Optional live sharing with [OpenTrafficMap](https://opentrafficmap.org)
- English, French and German: follows the system language, or choose it on the "About" page

## Install (Ubuntu 24.04 or later)

Download the package from [Releases](https://github.com/wwwuff/v2x-probe/releases), then in the same folder:

    sudo apt install ./v2x-probe_0.2.1_all.deb

"wuff's v2x probe" then appears in the menu. To try it without a receiver: `v2x-probe --demo`

## Install the firmware

Supported: ESP32-C5 with 16 MB flash (N16R8 module), built for the XH-C5E V2.0 board.

1. Plug in the ESP32-C5 with a USB cable (port "USB" or "UART").
2. Click the connection button at the top, then "Install firmware". Or in a terminal: `v2x-probe --flash`
3. If it fails: hold BOOT, tap REST (reset), release BOOT and try again.

The light: faint blue means waiting, green to turquoise means connected, a short red flash means packet received.

Over Bluetooth the module alternates between listening and transferring, so it misses some packets. Through the
port marked "USB" it listens without interruption.

## Privacy

Cars change their ID on purpose so that they cannot be tracked. wuff's v2x probe links two IDs only if the change is
clearly visible during continuous reception, and does not recognize a car again on another day. Comments, tracks,
linked IDs and your location stay on your computer. With the switch turned on, OpenTrafficMap receives the packets
and the receiver's ID.

Whether you may receive and store such packets depends on your country. Please check for yourself.

## Limits

- Reception uses undocumented Espressif functions and is only intended for ESP-IDF 6.1.
- Signatures are not verified, so packets could be forged.
- Matching cars to models is a guess based on length and width.
- Not suitable for driving decisions.

Building, file overview and all details: see the [German README](README.md). The column names in the CSV file are
German in every language so that files can always be exchanged.

## License

Free software: anyone may use, change and share wuff's v2x probe, also commercially. If you pass the program on, you must
provide the source code under the same license. No warranty. Program: GPL-3.0 or later ([LICENSE](LICENSE)),
firmware: MIT ([firmware/LICENSE](firmware/LICENSE)). Included components are listed in the German README.

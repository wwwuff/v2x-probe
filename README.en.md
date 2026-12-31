<img src="app/v2xprobe/web/icon.svg" width="96" alt="">

# wuff's v2x probe

[Deutsch](README.md) · [Français](README.fr.md)

Shows on a map what traffic lights, trams, buses and cars nearby transmit on 5.9 GHz (802.11p, ITS-G5, C-ITS).
An ESP32-C5 receives, a program for Ubuntu, Raspberry Pi and Windows does the rest. It **only receives**; nothing is transmitted on the
5.9 GHz band.

© 2026 Christian Wolf

**[Quick install](#install)** · **[Download](https://github.com/wwwuff/v2x-probe/releases/latest)** · **[Install the firmware](#install-the-firmware)**

![Map with traffic lights, vehicles and the signal overview of an intersection](bilder/ueberblick-en.png)

*All pictures show the built-in demo around Dammtor station in Hamburg: the intersections are real, the traffic is made up. In
the program, the street map appears underneath.*

## Features

- Live map with signal state and time left, vehicles, warnings and tracks of the last 120 minutes
- Contacts turn grey after 5 minutes without reception; "All ever seen" also shows earlier ones
- All contacts in one CSV file: search, comment, import, export, clean up
- If a vehicle changes its ID while driving, it stays one entry with several identities
- Detailed intersection plan from MAPEM: every lane with width, stop line, crosswalks and turning movements in the
  current signal color, plus a table of lanes, directions and signal groups
- Click a traffic light to see who currently has which signal, with countdown. Plans are kept and shown in grey when
  the light is out of range
- GPS: your position as an arrow in the direction of travel, or a dot when stationary, distances, optionally also sent to OpenTrafficMap
- Range heatmap from the measured signal levels
- View-only web page on your network, on a port of your choice
- Header with GNSS status, number of satellites, systems in use (GPS, GLONASS, Galileo …), CPU load and memory
- Live terminal, statistics, vehicle patterns, light and dark appearance
- Optional live sharing with [OpenTrafficMap](https://opentrafficmap.org)
- English, French and German: follows the system language, or choose it on the "Settings" page

## Install

These commands always fetch the latest version. Run them again to update.

**Ubuntu and Raspberry Pi:** open a terminal (Ctrl+Alt+T), paste, press Enter. The system asks for your password.

```bash
wget -O /tmp/v2x-probe.deb https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb
sudo apt install /tmp/v2x-probe.deb
```

**Windows 10 and 11:** open PowerShell, paste, press Enter. Windows asks for permission once.

```powershell
$ProgressPreference = 'SilentlyContinue'
$f = "$env:TEMP\V2X-Probe-Windows.msi"
Invoke-WebRequest https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows.msi -OutFile $f -UseBasicParsing
Start-Process $f
```

You then find "wuff's v2x probe" in the menu. To try it without a receiver: `v2x-probe --demo` (Ubuntu and Raspberry Pi).

### Or download by hand

| System | File |
|---|---|
| Ubuntu 24.04 or later | [V2X-Probe-Linux.deb](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb) |
| Raspberry Pi OS 12 or later | [V2X-Probe-Linux.deb](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb) |
| Windows 10 and 11, 64-bit, installer | [V2X-Probe-Windows.msi](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows.msi) |
| Windows 10 and 11, 64-bit, no installation | [V2X-Probe-Windows-portable.exe](https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Windows-portable.exe) |

The portable EXE keeps everything in the folder `v2x-probe-daten` next to it. The window uses Microsoft Edge.

### If Windows shows a warning

The files carry no purchased signature, so Windows may warn about an unknown publisher. Click "More info" first, then the
button "Run anyway" appears.

<img src="bilder/windows-warnung.png" width="400" alt="Windows warning with the button Run anyway, German version">

*Example from a German Windows and another program: the left button is "Run anyway", the right one "Don't run". Next to
"App" you will see the name of the file you downloaded.*

### Raspberry Pi without a screen

`--no-install-recommends` leaves out the window parts. The map is then a web page, here on port 8080:

```bash
wget -O /tmp/v2x-probe.deb https://github.com/wwwuff/v2x-probe/releases/latest/download/V2X-Probe-Linux.deb
sudo apt install --no-install-recommends /tmp/v2x-probe.deb
v2x-probe --server 8080 --connect usb
```

The program remembers all options. To run it permanently, also after a restart:

```bash
systemctl --user enable --now v2x-probe
sudo loginctl enable-linger $USER
```

## Screenshots

**Intersection plan with lanes and signal colors**

![Intersection plan with lanes and signal colors](bilder/kreuzung-en.png)

**Range as a heatmap**

![Range as a heatmap](bilder/reichweite-en.png)

**Web page on a phone**

<img src="bilder/webseite-en.png" width="300" alt="Web page on a phone">

## Example setup

<img src="bilder/aufbau.jpg" width="600" alt="ESP32-C5 on a breadboard next to a USB GPS receiver">

An ESP32-C5 (XH-C5E board with N16R8 module) on the port marked "USB", next to it a USB GPS receiver with u-blox 7, both on
one USB hub. The light is green to turquoise, so the module is connected. The GPS receiver is optional: without it, click your
location on the map.

## Install the firmware

Supported: ESP32-C5 with 16 MB flash (N16R8 module), built for the XH-C5E V2.0 board.

1. Plug in the ESP32-C5 with a USB cable (port "USB" or "UART").
2. Click the connection button at the top, then "Install firmware". Or in a terminal: `v2x-probe --flash`
3. If it fails: hold BOOT, tap REST (reset), release BOOT and try again.

The light: faint blue means waiting, green to turquoise means connected, a short red flash means packet received.

Over Bluetooth the module alternates between listening and transferring, so it misses some packets. Through the
port marked "USB" it listens without interruption.

## GPS, range and web page

- **GPS** ("Settings"): USB receivers (NMEA), `gpsd`, or NMEA over the network, for example from a phone app. Without GPS,
  click your location on the map.
- **Range heatmap** (checkbox on the map): where senders were when they were heard, and how strong. Collected in cells of
  about 22 × 22 m, without any IDs.
- **Web page** ("Settings"): map with current and earlier contacts, view-only. Your location, range and comments appear
  only if you allow it; MAC addresses and vehicle IDs never do. No password, no encryption: meant for your own network.

## Privacy

Cars change their ID on purpose so that they cannot be tracked. wuff's v2x probe links two IDs only if the change is
clearly visible during continuous reception, and does not recognize a car again on another day. Comments, tracks and
linked IDs are never sent to OpenTrafficMap. With the switch turned on, it receives the packets and the receiver's ID,
and your position only if you turn that on separately (extra fields `lat` and `lon`, not documented by OpenTrafficMap).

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

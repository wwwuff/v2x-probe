# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Eigene Position von einem GPS-Empfaenger: USB/seriell (NMEA), gpsd oder NMEA ueber das Netz."""
import json
import math
import re
import socket
import threading
import time

MOVING = 0.7                                # m/s; darunter ist es meist nur das Rauschen der Ortung
FRESH = 15                                  # so lange gilt eine Position nach dem letzten Satz
GPS_VID = {0x1546, 0x067B, 0x091E}          # u-blox, Prolific (viele GPS-Maeuse), Garmin
SYSTEM = {1: "GPS", 2: "GLONASS", 3: "Galileo", 4: "BeiDou", 5: "QZSS", 6: "NavIC"}        # Kennung ab NMEA 4.10
TALKER = {"GP": "GPS", "GL": "GLONASS", "GA": "Galileo", "GB": "BeiDou", "BD": "BeiDou", "GQ": "QZSS", "GI": "NavIC"}
GPSD = {0: "GPS", 1: "SBAS", 2: "Galileo", 3: "BeiDou", 5: "QZSS", 6: "GLONASS", 7: "NavIC"}
BAUDS = (9600, 4800, 38400, 115200)


def serial_ports():
    """Alle seriellen Anschluesse ausser der Datenbuchse eines ESP32"""
    try:
        from serial.tools import list_ports
        found = list(list_ports.comports())
    except Exception:
        return []
    out = []
    for p in found:
        if (p.vid, p.pid) == (0x303A, 0x1001) or (p.vid is None and not re.search("ACM|USB|AMA|serial|rfcomm|COM", p.device)):
            continue
        text = " ".join(str(x) for x in (p.description, p.manufacturer, p.product) if x)
        out.append({"port": p.device, "name": text[:60] or p.device,
                    "gps": p.vid in GPS_VID or bool(re.search("gps|gnss|u-?blox|garmin", text, re.I))})
    return sorted(out, key=lambda x: not x["gps"])


def _deg(v, h):
    """ddmm.mmmm -> Grad"""
    x = float(v)
    d = int(x / 100)
    d += (x - 100 * d) / 60
    return -d if h in "SW" else d


def step(a, b):
    """(Meter, Richtung in Grad) von Ort a nach Ort b"""
    y = (b[0] - a[0]) * 111320
    x = (b[1] - a[1]) * 111320 * math.cos(math.radians(a[0]))
    return math.hypot(x, y), math.degrees(math.atan2(x, y)) % 360


def nmea(line):
    """Ein Satz -> Woerterbuch; None bei falscher Pruefsumme oder unbekanntem Satz"""
    m = re.fullmatch(r"\$([A-Z0-9]{2})([A-Z]{3}),([^*]*)\*([0-9A-Fa-f]{2})", line.strip())
    if not m:
        return None
    c = 0
    for b in line.strip()[1:].split("*")[0].encode():
        c ^= b
    if c != int(m[4], 16):
        return None
    f = m[3].split(",")
    out = {"kind": m[2]}
    try:
        if m[2] == "GGA":
            out["fix"] = f[5] not in ("", "0")
            out["sbas"] = f[5] == "2"               # mit Korrekturdaten gerechnet
            if out["fix"]:
                out.update(lat=_deg(f[1], f[2]), lon=_deg(f[3], f[4]), sats=int(f[6] or 0))
                if f[7]:
                    out["acc"] = max(2.0, float(f[7]) * 4)      # grob aus der Geometrie geschaetzt
        elif m[2] == "RMC":
            out["fix"] = f[1] == "A"
            if out["fix"]:
                out.update(lat=_deg(f[2], f[3]), lon=_deg(f[4], f[5]))
                if f[6]:
                    out["speed"] = float(f[6]) * 0.514444
                if f[7]:
                    out["heading"] = float(f[7])
        elif m[2] == "GSA":                         # benutzte Satelliten, je System ein eigener Satz
            used = [int(x) for x in f[2:14] if x]
            out["used"] = {}
            for n in used:
                s = (SYSTEM.get(int(f[17], 16)) if len(f) > 17 and f[17] else None) or TALKER.get(m[1]) or (
                    "GLONASS" if 65 <= n <= 96 else "QZSS" if 193 <= n <= 202 else "GPS")
                if s == "GPS" and (33 <= n <= 64 or 120 <= n <= 158):
                    s = "SBAS"
                elif s == "GPS" and 65 <= n <= 96:
                    s = "GLONASS"
                out["used"][s] = out["used"].get(s, 0) + 1
        elif m[2] == "GSV":
            out["seen"] = int(f[2] or 0)
    except (ValueError, IndexError):
        return None
    if "lat" in out and not (abs(out["lat"]) <= 90 and abs(out["lon"]) <= 180):
        return None
    return out


class Gnss:
    """state: aus, sucht, da (gueltige Position) oder fehler"""

    def __init__(self, log=lambda kind, text: None):
        self.log = log
        self.state, self.text = "aus", "Ausgeschaltet"
        self.pos, self.pos_t = {}, 0.0
        self._rest()
        self._stop, self._thread = threading.Event(), None

    def _rest(self):
        self.course, self.move_t = None, 0.0    # letzte Fahrtrichtung und wann zuletzt in Bewegung
        self.used = {}                          # System -> (Anzahl benutzter Satelliten, Zeit)
        self.mark, self.speeds = None, False    # Vergleichsort; ob der Empfaenger Tempo liefert

    def _motion(self, d, now):
        """Fahrtrichtung bestimmen: aus Tempo und Kurs des Empfaengers, sonst aus dem zurueckgelegten Weg"""
        here = (self.pos["lat"], self.pos["lon"])
        self.speeds |= "speed" in d
        if not self.mark or now - self.mark[1] > 15:
            self.mark = (here, now)
        far, way = step(self.mark[0], here)
        if "speed" in d and d["speed"] >= MOVING:
            self.move_t = now
            if "heading" in d:
                self.course = d["heading"]
            elif far > 5:
                self.course, self.mark = way, (here, now)
        elif not self.speeds and far > 10:
            self.course, self.move_t, self.mark = way, now, (here, now)

    def start(self, source, busy=lambda: None):
        """source: 'auto', 'gpsd', 'rechner:port' oder ein serieller Anschluss; busy() nennt den belegten Anschluss"""
        self.stop()
        if not source:
            return
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(source, busy, self._stop), daemon=True)
        self._set("sucht", "Suche GPS-Empfänger")
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(4)
        self._thread, self.pos, self.pos_t = None, {}, 0.0
        self._rest()
        self._set("aus", "Ausgeschaltet")

    def _set(self, state, text):
        if text != self.text and state != "aus":
            self.log("fehler" if state == "fehler" else "info", "GPS: " + text)
        self.state, self.text = state, text

    def fix(self, now=None):
        """gueltige Position oder None"""
        return self.pos if self.pos and (now or time.time()) - self.pos_t < FRESH else None

    def systems(self, now=None):
        """benutzte Systeme mit Satellitenzahl, z. B. {"GPS": 7, "SBAS": 1}"""
        now = now or time.time()
        return {s: n for s, (n, t) in sorted(self.used.items(), key=lambda x: (x[0] == "SBAS", -x[1][0])) if n is not None and now - t < 6}

    def _take(self, d, name):
        t = time.time()
        for s, n in (d.get("used") or {}).items():
            self.used[s] = n, t
        if d.get("sbas"):
            self.used["SBAS"] = max(1, self.systems().get("SBAS", 1)), t
        if d.get("kind") in ("GSA", "GSV"):
            return
        if d.get("fix") and "lat" in d:
            self.pos = {**{k: self.pos[k] for k in ("sats", "acc", "speed", "heading") if k in self.pos},
                        **{k: d[k] for k in ("lat", "lon", "sats", "acc", "speed", "heading") if k in d}}
            self.pos_t = time.time()
            self._motion(d, self.pos_t)
            self._set("da", "Position über %s" % name)
        elif not self.fix():
            self._set("sucht", "%s verbunden, wartet auf Satelliten" % name)

    def _run(self, source, busy, stop):
        while not stop.is_set():
            try:
                if source == "auto":
                    if self._gpsd(stop):
                        continue
                    used = busy()
                    ps = [p["port"] for p in serial_ports() if p["gps"] and p["port"] != used]
                    if not any(self._serial(p, stop) for p in ps):
                        self._set("sucht", "Kein GPS-Empfänger gefunden")
                elif source == "gpsd":
                    if not self._gpsd(stop):
                        self._set("fehler", "Der Dienst gpsd läuft auf diesem Rechner nicht.")
                elif m := re.fullmatch(r"([\w.-]+):(\d{1,5})", source):
                    if not self._net(m[1], int(m[2]), stop):
                        self._set("fehler", "%s liefert keine GPS-Daten" % source)
                elif source == busy():
                    self._set("fehler", "An %s hängt schon der V2X-Empfänger." % source)
                elif not self._serial(source, stop):
                    self._set("fehler", "%s liefert keine GPS-Daten" % source)
            except Exception as e:                  # Faden darf nie still sterben
                self._set("fehler", str(e) or type(e).__name__)
            stop.wait(5)

    # -- Quellen: True, wenn wirklich GPS-Daten kamen ----------------------------
    def _lines(self, read, stop, name, patience):
        """NMEA-Saetze verarbeiten, bis nichts mehr kommt"""
        buf, last, ok = b"", time.time(), False
        while not stop.is_set():
            b = read()
            if b is None:
                break
            buf = (buf + b)[-4096:]
            *full, buf = buf.split(b"\n")
            for ln in full:
                d = nmea(ln.decode("ascii", "replace"))
                if d:
                    last, ok = time.time(), True
                    self._take(d, name)
            if time.time() - last > (FRESH if ok else patience):
                break
        return ok

    def _serial(self, port, stop):
        import serial
        for baud in BAUDS:
            if stop.is_set():
                return False
            s = serial.Serial()
            s.port, s.baudrate, s.timeout = port, baud, 0.3
            s.dtr = s.rts = False                   # nichts am anderen Ende neu starten
            try:
                s.open()
            except (OSError, serial.SerialException):
                return False
            with s:
                def read():
                    try:
                        return s.read(512)
                    except (OSError, serial.SerialException):
                        return None
                if self._lines(read, stop, port, 2.5):
                    return True
        return False

    def _net(self, host, port, stop):
        try:
            with socket.create_connection((host, port), 4) as s:
                s.settimeout(0.5)

                def read():
                    try:
                        return s.recv(4096) or None
                    except TimeoutError:
                        return b""
                    except OSError:
                        return None
                return self._lines(read, stop, host, 10)
        except OSError:
            return False

    def _gpsd(self, stop, addr=("127.0.0.1", 2947)):
        try:
            s = socket.create_connection(addr, 1)
        except OSError:
            return False
        with s:
            s.settimeout(1)
            s.sendall(b'?WATCH={"enable":true,"json":true};\n')
            buf, ok, device, t0 = b"", False, False, time.time()
            while not stop.is_set():
                try:
                    b = s.recv(8192)
                    if not b:
                        break
                except TimeoutError:
                    b = b""
                except OSError:
                    break
                buf += b
                *full, buf = buf.split(b"\n")
                for ln in full:
                    try:
                        d = json.loads(ln)
                    except ValueError:
                        continue
                    c = d.get("class")
                    device = device or c == "DEVICES" and bool(d.get("devices")) or c == "DEVICE"
                    if c == "TPV":
                        ok = True
                        fix = d.get("mode", 0) >= 2 and "lat" in d
                        self._take({"fix": fix, **({"lat": d["lat"], "lon": d["lon"]} if fix else {}), **{
                            a: float(d[k]) for a, k in (("speed", "speed"), ("heading", "track"), ("acc", "eph")) if k in d
                            and math.isfinite(float(d[k]))}}, "gpsd")
                    elif c == "SKY":
                        if "uSat" in d and self.pos:
                            self.pos["sats"] = d["uSat"]
                        used = [GPSD.get(x.get("gnssid"), "GPS") for x in d.get("satellites", ()) if x.get("used")]
                        self.used.update({s: (used.count(s), time.time()) for s in set(used)})
                if not device and time.time() - t0 > 3:         # gpsd laeuft, hat aber keinen Empfaenger
                    break
        return ok

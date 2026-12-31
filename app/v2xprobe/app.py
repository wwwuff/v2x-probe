# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Kern des Programms: verbindet Empfaenger, Kontakte, Weitergabe und Oberflaeche."""
import json
import os
import queue
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque

from . import HERE, __firmware__, __version__, decode, lang, patterns
from .coverage import Coverage
from .gnss import Gnss, serial_ports
from .links import Link, usb_ports
from .osm import Osm
from .otm import Uplink
from .public import Public, addresses
from .store import KINDS, Store
from .system import Load

DEFAULTS = {"how": "ble", "address": "", "auto": True, "otm": False, "node_name": "", "home": None, "names": True,
            "pattern_names": {}, "source": "", "node": "", "record": False, "design": "system", "lang": "system",
            "gps": "", "otm_pos": False, "web": False, "web_port": 8080, "web_home": False, "web_comments": False}
WIN = os.name == "nt"


def xdg(var, fallback):
    """Ordner fuer Dateien; V2X_DATEN legt alles an einen festen Ort (tragbare Windows-Fassung)"""
    own = os.environ.get("V2X_DATEN")
    if own:
        return os.path.join(own, "zwischenspeicher") if "CACHE" in var else own
    if WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), *(["Temp"] if "CACHE" in var else []))
    return os.environ.get(var) or os.path.join(os.path.expanduser("~"), fallback)


def firmware():
    for p in ("/usr/share/v2x-probe/firmware/v2x-probe.bin", os.path.join(HERE, "..", "firmware", "v2x-probe.bin"),
              os.path.join(HERE, "..", "..", "firmware", "fertig", "v2x-probe.bin")):
        if os.path.exists(p):
            return os.path.abspath(p)
    return None


class App:
    def __init__(self, mode="normal", target=None):
        self.mode = mode
        self.dark = None                        # None: der Browser entscheidet; sonst sagt es das Fenster
        self.on_design = lambda: None
        if mode == "normal":
            self.folder = os.path.join(xdg("XDG_DATA_HOME", ".local/share"), "v2x-probe")
        else:                                   # Beispiel und Mitschnitt ruehren die echte Datei nie an
            self.folder = tempfile.mkdtemp(prefix="v2x-probe-")
        os.makedirs(self.folder, mode=0o700, exist_ok=True)
        self.set_path = os.path.join(self.folder, "einstellungen.json")
        self.settings = dict(DEFAULTS)
        try:
            with open(self.set_path, encoding="utf-8") as f:
                self.settings.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
        except (OSError, ValueError, AttributeError):
            pass
        if not self.settings["source"]:
            self.settings["source"] = secrets.token_hex(4)
            self.save_settings()
        self.store = Store(self.folder, self.settings["source"])
        self.osm = Osm(os.path.join(xdg("XDG_CACHE_HOME", ".cache"), "v2x-probe"))
        self.osm.names_on = self.settings["names"]
        self._speak()
        self.uplink = Uplink(self.log)
        self.uplink.where = lambda: self.here() if self.settings["otm_pos"] else None
        self.gnss = Gnss(self.log)
        self.load, self.ticks = Load(), 0
        self.coverage = Coverage(self.folder)
        self.public = Public(self)
        self.bye = 0.0                          # Fenster hat sich verabschiedet
        self.asked = 0.0                        # letzte Anfrage des Fensters
        self.windows, self.opened, self.win_lock = 0, False, threading.Lock()     # offene Fenster; ob es je eines gab
        self.q = queue.Queue(5000)
        self.lines, self.line_no, self.line_lock = deque(maxlen=400), 0, threading.Lock()
        self.link = Link(self._on_frame, self.log)
        self.seen = self.other = self.undecoded = self.overrun = 0
        self.rate = 0.0
        self.pcap = None
        self.flash = {"run": False, "log": "", "ok": None}
        self.imports = {}
        self.stop = threading.Event()
        for f in (self._decoder, self._clock, self._names):
            threading.Thread(target=f, daemon=True).start()
        if mode == "normal":
            if self.settings["otm"]:
                self._send()
            if self.settings["auto"]:
                self.link.start(self.settings["how"], self.settings["address"] or None)
            self._gps()
            if self.settings["web"]:
                self.public.start(self.settings["web_port"])
        else:
            if mode == "demo":
                from .demo import HOME
                self.settings["home"] = list(HOME)
            self.link.start(mode, target)

    def _gps(self):
        self.gnss.start(self.settings["gps"], lambda: self.link.port)

    def here(self):
        """eigene Position: GPS, sonst der von Hand gesetzte Standort"""
        f = self.gnss.fix()
        if f:
            return f["lat"], f["lon"]
        h = self.settings["home"]
        return (h[0], h[1]) if h else None

    @property
    def lang(self):
        s = self.settings["lang"]
        return s if s in lang.LANGS else lang.detect()

    def _speak(self):
        self.store.tr = lambda s, now=self.lang: lang.tr(s, now)
        self.osm.lang = self.lang

    def _send(self):
        """Weitergabe (neu) starten: vergebener Name, sonst die Kennung des Moduls"""
        s = self.settings
        self.uplink.start(s["node"] and (s["node_name"] or s["node"]), mac=s["node"])

    def save_settings(self):
        tmp = self.set_path + ".neu"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.set_path)

    # -- Terminal ---------------------------------------------------------------
    def log(self, kind, text, t=None):
        """kind: info, tx, rx, paket, fremd oder fehler"""
        with self.line_lock:
            self.line_no += 1
            self.lines.append((self.line_no, t or time.time(), kind, text))

    def _log_packet(self, raw, rssi, m, t):
        if m is None:
            return self.log("fremd", "kein C-ITS, %d Byte" % len(raw), t)
        kind = m["msg"] == "CAM" and KINDS.get(m.get("type")) or ""
        what = " ".join(x for x in (m["msg"], kind, str(m.get("station", "")), "unlesbar" if "undecoded" in m else "") if x)
        self.log("paket", "%s | %d dBm | %d B | %s" % (what, rssi, len(raw), raw[34:46].hex(" ")), t)

    def terminal(self, after):
        with self.line_lock:
            if after > self.line_no:                # Programm wurde neu gestartet
                after = 0
            return [x for x in self.lines if x[0] > after]

    # -- Datenweg --------------------------------------------------------------
    def _on_frame(self, raw, t, rssi):
        try:
            self.q.put_nowait((raw, t, rssi))
        except queue.Full:
            self.overrun += 1

    def _decoder(self):
        while not self.stop.is_set():
            try:
                raw, t, rssi = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                m = decode.decode(raw)
            except decode.NotIts:
                self.other += 1
                self._log_packet(raw, rssi, None, t)
                continue
            except Exception:
                self.undecoded += 1
                continue
            self.seen += 1
            self._log_packet(raw, rssi, m, t)
            self.undecoded += "undecoded" in m
            if self.mode == "normal":
                self.uplink.push(raw, t)
            try:
                self.store.add(m, t, rssi)
                self.coverage.add(m, rssi, t, self.here())
                self._record(raw, t)
            except Exception as e:              # ein seltsames Paket darf nichts anhalten
                self.undecoded += 1
                print("Paket nicht verarbeitet:", type(e).__name__, e, file=sys.stderr)

    def _record(self, raw, t):
        if not self.settings["record"] or self.mode != "normal":
            if self.pcap:
                self.pcap.close()
                self.pcap = None
            return
        import struct
        if not self.pcap:
            p = os.path.join(self.folder, time.strftime("mitschnitt-%Y-%m-%d-%H%M%S.pcap"))
            self.pcap = open(p, "wb")
            self.pcap.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 105))
        self.pcap.write(struct.pack("<IIII", int(t), int(t % 1 * 1e6), len(raw), len(raw)) + raw)

    def _clock(self):
        last, last_t, saved = 0, time.time(), time.time()
        while not self.stop.wait(1):
            now = time.time()
            self.rate = 0.6 * self.rate + 0.4 * (self.seen - last) / max(0.1, now - last_t)
            last, last_t = self.seen, now
            self.ticks += 1
            if self.ticks % 2 == 0:
                self.load.measure()
            try:
                self.store.tick(now)
                nid = self.link.info.get("id", "")
                if re.fullmatch("[0-9a-f]{12}", nid) and nid != self.settings["node"]:
                    self.settings["node"] = nid
                    self.save_settings()
                    if self.uplink.on:
                        self._send()
                self.uplink.move()
                if now - saved > 30:
                    saved = now
                    self.store.save()
                    self.coverage.save()
                    if self.pcap:
                        self.pcap.flush()
            except Exception as e:
                self.store.warning = "Speichern fehlgeschlagen: %s" % e

    def _names(self):
        while not self.stop.wait(1):
            if self.mode == "normal":
                try:
                    self.osm.name_one(self.store)
                except Exception:
                    pass

    def close(self):
        self.stop.set()
        self.public.stop()
        self.link.stop()
        self.gnss.stop()
        self.uplink.stop()
        self.store.save()
        self.coverage.save()
        if self.pcap:
            self.pcap.close()

    # -- Oberflaeche --------------------------------------------------------------
    def state(self):
        now, i = time.time(), self.link.info
        fresh = now - self.link.info_t < 10
        return {"mode": self.mode, "link": self.link.state, "link_text": self.link.text, "how": self.link.how,
                "rate": round(self.rate, 1), "packets": self.seen, "total": len(self.store.all),
                "undecoded": self.undecoded, "lost": self.link.lost,
                "listen": round(i["listen"] / 10) if fresh and "listen" in i else None,
                "fw": i.get("v"), "fw_new": __firmware__ if firmware() else None, "led": i.get("led"), "led_level": i.get("hell"), "up": i.get("up"), "start": i.get("start"),
                "design": self.settings["design"], "dark": self.dark, "otm": self.uplink.on, "otm_ready": self.uplink.ready, "otm_text": self.uplink.text,
                "otm_sent": self.uplink.sent, "otm_why": self.uplink.why, "otm_acked": self.uplink.acked, "node": self.settings["node"], "home": self.settings["home"], "gps": self._gps_view(now), "load": self.load.info, "web": self.public.port or None, "coverage": True, "warning": self.store.warning,
                "record": self.settings["record"], "live": self.store.live(now)}

    def _gps_view(self, now):
        f = self.gnss.fix(now)
        return {"state": self.gnss.state, "text": self.gnss.text, **({"lat": round(f["lat"], 6), "lon": round(f["lon"], 6), **{
            k: round(f[k], 1) for k in ("sats", "acc", "speed") if k in f}, "systems": self.gnss.systems(now),
            "still": round(now - self.gnss.move_t) if self.gnss.move_t else None, "course": self.gnss.course} if f else {})}

    def act(self, name, d):
        """Anfragen der Oberflaeche. ValueError/KeyError werden als Meldung gezeigt."""
        st = self.store
        if name == "search":
            now = time.time()
            days = float(d.get("days") or 0)
            older = float(d.get("older") or 0)
            n, rows = st.search(str(d.get("text", "")), d.get("group", ""), now - days * 86400 if days else 0,
                                now - older * 86400 if older else 0, d.get("sort", "last"),
                                min(3000, int(d.get("limit", 300))))
            return {"n": n, "rows": rows, "groups": st.groups(), "file": st.path}
        if name == "contact":
            with st.lock:
                return st.view(st.all[d["key"]], time.time(), full=True)
        if name == "map":
            with st.lock:
                c = st.all[d["key"]]
                return {"key": c.key, "lat": c.lat, "lon": c.lon, "width": c.plan.get("width") or 0,
                        "rev": c.plan.get("rev"), "lanes": c.lanes}
        if name == "plans":                     # alle je empfangenen Kreuzungsplaene, auch von verstummten Ampeln
            with st.lock:
                return [{"key": c.key, "lat": c.lat, "lon": c.lon, "plan": st.stamp(c)} for c in st.all.values()
                        if c.lanes and c.lat is not None]
        if name == "coverage":
            return self.coverage.view(self.here(), bool(d.get("all")))
        if name == "coverage_clear":
            return self.coverage.clear()
        if name == "comment":
            return st.comment(d["key"], str(d["text"]))
        if name == "split":
            return {"key": st.split(d["key"])}
        if name == "remove":
            return st.remove(d["key"])
        if name == "main_light":
            with st.lock:
                st.all[d["key"]].main = int(d["group"])
            return None
        if name == "cleanup":
            days = float(d["days"])
            if not 0 < days < 36500:
                raise ValueError("Bitte eine Anzahl Tage größer als 0 angeben.")
            return st.cleanup(days, set(d["groups"]), bool(d["keep"]), d["mode"])
        if name == "import_check":
            try:
                cs, info = st.import_check(d["text"])
            except Exception as e:
                raise ValueError("Diese Datei lässt sich nicht lesen: %s" % e)
            ident = secrets.token_hex(8)
            self.imports = {ident: cs}
            return dict(info, id=ident)
        if name == "import_apply":
            return st.import_apply(self.imports.pop(d["id"]), bool(d.get("backup", True)))
        if name == "export":
            folder = self._downloads()
            path = os.path.join(folder, time.strftime("v2x-kontakte-%Y-%m-%d-%H%M%S.csv"))
            from .store import write_csv
            with st.lock:
                write_csv(path, st.all.values())
            return {"file": path}
        if name == "stats":
            days = float(d.get("days") or 0)
            return st.stats(time.time() - days * 86400 if days else 0)
        if name == "patterns":
            fs = [f for f in d.get("features", []) if f in patterns.FEATURES] or list(patterns.DEFAULT)
            days = float(d.get("days") or 0)
            since = time.time() - days * 86400 if days else 0
            with st.lock:
                cs = [c for c in st.all.values() if c.last >= since]
                rows = patterns.table(cs, {} if since else st.old_patterns, fs, self.settings["pattern_names"])
            return {"rows": rows, "features": [{"id": k, "name": v, "on": k in fs} for k, v in patterns.FEATURES.items()],
                    "n": sum(r["n"] for r in rows)}
        if name == "pattern_name":
            text = " ".join(str(d["text"]).split())[:60]
            if text:
                self.settings["pattern_names"][d["id"]] = text
            else:
                self.settings["pattern_names"].pop(d["id"], None)
            return self.save_settings()
        if name == "scan":
            busy = self.link.state == "sucht" and self.link.how == "ble"
            if busy:
                self.link.stop()
            return self.link.scan()
        if name == "connect":
            if self.mode != "normal":
                raise ValueError("Im Beispielbetrieb ist kein Empfänger nötig.")
            self.settings.update(how="usb" if d["how"] == "usb" else "ble", address=str(d.get("address") or ""))
            self.save_settings()
            self.link.start(self.settings["how"], self.settings["address"] or None)
            return None
        if name == "disconnect":
            return self.link.stop()
        if name == "otm":
            if self.mode != "normal":
                raise ValueError("Beispieldaten werden nicht an OpenTrafficMap gesendet.")
            self.settings["otm"] = bool(d["on"])
            self.save_settings()
            self._send() if d["on"] else self.uplink.stop()
            return None
        if name == "node_name":
            new = str(d.get("name", "")).strip()
            if new and not re.fullmatch("[A-Za-z0-9_-]{1,40}", new):
                raise ValueError("Erlaubt sind Buchstaben ohne Umlaute, Ziffern, - und _, höchstens 40 Zeichen.")
            self.settings["node_name"] = new
            self.save_settings()
            if self.uplink.on:
                self._send()
            return None
        if name == "settings":
            for k in ("auto", "names", "record", "otm_pos", "web_home", "web_comments"):
                if k in d:
                    self.settings[k] = bool(d[k])
            if d.get("design") in ("system", "hell", "dunkel"):
                self.settings["design"] = d["design"]
                self.on_design()
            if d.get("lang") in ("system",) + lang.LANGS:
                self.settings["lang"] = d["lang"]
                self._speak()
            if "gps" in d:
                g = str(d["gps"]).strip()[:80]
                if self.mode != "normal":
                    raise ValueError("Im Beispielbetrieb ist kein Empfänger nötig.")
                self.settings["gps"] = g
                self._gps()
            if "web" in d or "web_port" in d:
                p = d.get("web_port", self.settings["web_port"])
                if not isinstance(p, int) or not 1 <= p <= 65535:
                    raise ValueError("Bitte einen Port zwischen 1 und 65535 angeben.")
                self.settings.update(web_port=p, web=bool(d.get("web", self.settings["web"])))
                self.public.start(p) if self.settings["web"] else self.public.stop()
            if "home" in d:
                h = d["home"]
                self.settings["home"] = [float(h[0]), float(h[1])] if h else None
            self.osm.names_on = self.settings["names"]
            self.save_settings()
            if self.settings["web"] and not self.public.srv:
                raise ValueError(self.public.text)
            return None
        if name == "options":
            return {k: self.settings[k] for k in ("auto", "names", "record", "home", "how", "node", "design", "lang", "gps", "otm_pos",
                                                  "web", "web_port", "web_home", "web_comments")} | {
                "windows": WIN, "serial": serial_ports(), "web_text": self.public.text,
                "web_urls": addresses(self.public.port) if self.public.port else [],
                "node_name": self.settings["node_name"], "version": __version__, "folder": self.folder, "firmware": bool(firmware()), "ports": usb_ports()}
        if name == "led":
            return self.link.send("L%d" % max(1, min(100, int(d["level"]))) if "level" in d else
                                  "P1" if d["on"] else "P0")
        if name == "flash":
            return self._flash(d["port"])
        if name == "flash_state":
            return self.flash
        if name == "bye":
            self.bye = time.time()
            return None
        if name == "dismiss":
            st.warning = ""
            return None
        if name == "open_folder":
            if WIN:
                os.startfile(self.folder)
                return None
            subprocess.Popen(["xdg-open", self.folder], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return None
        raise KeyError(name)

    @staticmethod
    def _downloads():
        p = os.path.join(os.path.expanduser("~"), "Downloads")
        if WIN and os.path.isdir(p):
            return p
        try:
            p = subprocess.run(["xdg-user-dir", "DOWNLOAD"], capture_output=True, text=True, timeout=3).stdout.strip()
            if p and os.path.isdir(p):
                return p
        except (OSError, subprocess.SubprocessError):
            pass
        return os.path.expanduser("~")

    # -- Firmware aufspielen ----------------------------------------------------------
    def _flash(self, port):
        if port not in [p["port"] for p in usb_ports()]:
            raise ValueError("Dieser Anschluss ist nicht mehr da.")
        fw = firmware()
        if not fw:
            raise ValueError("Die Firmware-Datei fehlt.")
        if self.flash["run"]:
            raise ValueError("Es wird bereits aufgespielt.")
        self.flash = {"run": True, "log": "", "ok": None}
        self.link.stop()
        threading.Thread(target=self._flash_run, args=(port, fw), daemon=True).start()

    def _flash_run(self, port, fw):
        try:
            p = subprocess.Popen(flash_command(port, fw), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                                 creationflags=0x08000000 if WIN else 0,         # kein schwarzes Fenster
                                 env=dict(os.environ, PYTHONPATH=os.path.join(HERE, "vendor"), PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8"))
            for line in p.stdout:
                self.flash["log"] = (self.flash["log"] + line)[-4000:]
            self.flash["ok"] = p.wait() == 0
        except OSError as e:
            self.flash.update(log=str(e), ok=False)
        self.flash["run"] = False
        if self.flash["ok"] and self.mode == "normal":
            self.link.start(self.settings["how"], self.settings["address"] or None)


def flash_command(port, fw):
    exe = sys.executable
    if WIN and exe.lower().endswith("pythonw.exe"):
        exe = exe[:-5] + ".exe"
    return [exe, "-m", "esptool", "--chip", "esp32c5", "--port", port, "--baud", "460800",
            "--before", "default_reset", "--after", "hard_reset", "write_flash", "--flash_mode", "keep",
            "--flash_freq", "keep", "--flash_size", "keep", "0x0", fw]

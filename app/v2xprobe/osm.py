# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Kartenbilder und Strassennamen von OpenStreetMap, sparsam und zwischengespeichert."""
import json
import os
import re
import ssl
import threading
import time
import urllib.request

from . import __version__

AGENT = {"User-Agent": "V2XProbe/%s (+https://github.com/wwwuff/v2x-probe)" % __version__}
KEEP = 30 * 86400


def tls():
    """Windows holt Stammzertifikate erst bei Bedarf in seinen Speicher; dort liegt certifi bei."""
    c = ssl.create_default_context()
    if os.name == "nt":
        try:
            import certifi
            c.load_verify_locations(certifi.where())
        except (ImportError, OSError):
            pass
    return c


class Osm:
    def __init__(self, cache):
        self.dir = cache
        self.names_on = True
        self.tls = tls()
        self.lang = "de"
        self.gate = threading.Semaphore(2)      # hoechstens zwei Verbindungen, wie dort gewuenscht
        self.last_name = 0.0
        self.tried = {}
        self.fail_until = 0.0

    def tile(self, z, x, y):
        if not (0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            return None
        p = os.path.join(self.dir, "karte", str(z), str(x), "%d.png" % y)
        try:
            old = time.time() - os.path.getmtime(p)
            if old < KEEP or time.time() < self.fail_until:
                with open(p, "rb") as f:
                    return f.read()
        except OSError:
            if time.time() < self.fail_until:
                return None
        try:
            with self.gate:
                rq = urllib.request.Request("https://tile.openstreetmap.org/%d/%d/%d.png" % (z, x, y), headers=AGENT)
                with urllib.request.urlopen(rq, timeout=8, context=self.tls) as r:
                    b = r.read(2_000_000)
            if b[:4] != b"\x89PNG":
                return None
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = "%s.%d" % (p, threading.get_ident())
            with open(tmp, "wb") as f:
                f.write(b)
            os.replace(tmp, p)
            return b
        except OSError:
            self.fail_until = time.time() + 5
            try:                                # lieber alt als leer
                with open(p, "rb") as f:
                    return f.read()
            except OSError:
                return None

    def name_one(self, store):
        """Einem fest stehenden Sender den Strassennamen geben. Nie fuer Fahrzeuge, nie fuer den
        eigenen Standort; hoechstens eine Anfrage je 2 Sekunden."""
        now = time.time()
        if not self.names_on or now - self.last_name < 2 or now < self.fail_until:
            return
        with store.lock:
            c = next((c for c in store.all.values() if c.kind in ("Ampel", "Straßenrand") and not c.auto
                      and c.lat is not None and "strasse" not in c.extra
                      and (c.kind != "Ampel" or c.extra.get("mapem")) and now > self.tried.get(c.key, 0)), None)
            if not c:
                return
            lat, lon = c.lat, c.lon
        self.last_name = now
        self.tried[c.key] = now + 3600
        try:
            rq = urllib.request.Request("https://nominatim.openstreetmap.org/reverse?format=jsonv2&zoom=17&lat=%.5f"
                                        "&lon=%.5f&accept-language=%s" % (lat, lon, self.lang), headers=AGENT)
            with urllib.request.urlopen(rq, timeout=10, context=self.tls) as r:
                a = json.load(r).get("address", {})
        except (OSError, ValueError):
            self.fail_until = time.time() + 30
            return
        road = next((a[k] for k in ("road", "square", "pedestrian", "motorway", "neighbourhood") if a.get(k)), "")
        if road:
            with store.lock:
                same = sum(o.extra.get("strasse") == road and o.kind == c.kind for o in store.all.values())
                c.extra["strasse"] = road
                c.auto = "%s %s%s" % (c.kind if c.kind == "Ampel" else "Sender", road, " %d" % (same + 1) if same else "")
                store.dirty = True


def valid_tile(path):
    m = re.fullmatch(r"/tiles/(\d{1,2})/(\d{1,6})/(\d{1,6})\.png", path)
    return tuple(int(x) for x in m.groups()) if m else None

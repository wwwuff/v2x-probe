# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Alle Kontakte: laufender Empfang, Spuren, Identitaetswechsel, CSV-Datei, Statistik."""
import csv
import io
import json
import math
import os
import threading
import time
from collections import Counter
from datetime import datetime

from . import patterns
from .decode import CAUSES, ROLES

GREY_AFTER = 300            # nach 5 min ohne Empfang grau; dann endet auch die Begegnung
TRACK_KEEP = 7200           # Spur der letzten 120 min vor dem letzten Empfang
LINK_GAP = 6.0              # so lange darf der Empfang beim Identitaetswechsel aussetzen
LINK_WAIT = 2.0             # so lange muss die alte Kennung danach schweigen

KINDS = {1: "Fußgänger", 2: "Fahrrad", 3: "Moped", 4: "Motorrad", 5: "Pkw", 6: "Bus", 7: "Lkw", 8: "Lkw",
         9: "Anhänger", 10: "Einsatzfahrzeug", 11: "Straßenbahn", 15: "Straßenrand"}
GROUPS = {"Ampel": "ampel", "Straßenrand": "sender", "Warnung": "warnung", "Straßenbahn": "oeffi", "Bus": "oeffi",
          "Einsatzfahrzeug": "einsatz", "Pkw": "auto", "Motorrad": "auto", "Lkw": "auto", "Moped": "auto",
          "Anhänger": "auto"}
GROUP_NAMES = {"auto": "Autos", "oeffi": "Straßenbahnen und Busse", "ampel": "Ampeln",
               "warnung": "Baustellen und Warnungen", "sender": "Sender am Straßenrand",
               "einsatz": "Einsatzfahrzeuge", "andere": "Andere"}
ORDER = ("ampel", "oeffi", "einsatz", "auto", "andere", "sender", "warnung")
FIXED = ("ampel", "sender", "warnung")

COLUMNS = ["kennung", "art", "name", "kommentar", "erstmals", "zuletzt", "begegnungen", "tage", "pakete",
           "breitengrad", "laengengrad", "signal_bestes", "signal_letztes", "laenge_m", "breite_m", "richtung",
           "tempo_kmh", "linie", "identitaeten", "aussteller", "merkmale", "nachrichten", "zusatz", "zaehler", "spur"]


def group(kind):
    return GROUPS.get(kind, "andere")


def dist(a, b, c, d):
    """Entfernung in Metern (auf kurze Strecken genau genug)"""
    k = math.cos(math.radians((a + c) / 2))
    return math.hypot((c - a) * 111320, (d - b) * 111320 * k)


def iso(t):
    return datetime.fromtimestamp(t).astimezone().isoformat(timespec="seconds") if t else ""


def from_iso(s):
    try:
        return datetime.fromisoformat(s).timestamp() if s else 0.0
    except ValueError:
        return 0.0


def day(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def angle(a, b):
    return abs((a - b + 180) % 360 - 180)


class Contact:
    __slots__ = ("key", "kind", "name", "auto", "comment", "first", "last", "days", "packets", "lat", "lon",
                 "best", "rssi", "length", "width", "heading", "speed", "line", "ids", "issuer", "feat", "msgs",
                 "extra", "counts", "track", "cand", "lanes", "plan", "lights", "main", "ended", "expires", "cams", "live")

    def __init__(self, key, kind, t):
        self.key, self.kind, self.first, self.last = key, kind, t, t
        self.name = self.auto = self.comment = self.issuer = self.line = ""
        self.days, self.ids, self.msgs, self.extra = set(), [], set(), {}
        self.feat, self.counts, self.track = {}, {}, []
        self.packets = self.cams = 0
        self.lat = self.lon = self.length = self.width = self.heading = self.speed = None
        self.best = self.rssi = None
        self.cand = None
        self.lanes, self.plan, self.lights, self.main = [], {}, {}, None
        self.ended, self.expires, self.live = False, 0.0, False

    @property
    def group(self):
        return group(self.kind)

    @property
    def meets(self):
        return sum(self.counts.values())

    @property
    def title(self):
        if self.name:
            return self.name
        if self.auto:
            return self.auto
        if self.line:
            return "%s Linie %s" % (self.kind, self.line)
        if self.group in FIXED:
            return "%s %s" % (self.kind, self.extra.get("kreuzung") or self.key.split(":", 1)[-1])
        return self.kind

    # -- CSV ---------------------------------------------------------------
    def row(self):
        def n(v, f="%g"):
            return "" if v is None else f % v
        return [self.key, self.kind, self.title if self.group in FIXED else "", self.comment, iso(self.first),
                iso(self.last), self.meets, " ".join(sorted(self.days)), self.packets, n(self.lat, "%.7f"),
                n(self.lon, "%.7f"), n(self.best), n(self.rssi), n(self.length), n(self.width), n(self.heading, "%.0f"),
                n(None if self.speed is None else self.speed * 3.6, "%.0f"), self.line,
                "; ".join("%d %s %s %s" % (i["id"], i["mac"], iso(i["from"]), iso(i["to"])) for i in self.ids),
                self.issuer, " ".join("%s=%s" % kv for kv in sorted(self.feat.items())), " ".join(sorted(self.msgs)),
                json.dumps(self.extra, ensure_ascii=False, sort_keys=True) if self.extra else "",
                " ".join("%s=%d" % kv for kv in sorted(self.counts.items())), pack_track(self.track)]

    @classmethod
    def from_row(cls, r):
        """ValueError bei unbrauchbarer Zeile"""
        first, last = from_iso(r.get("erstmals", "")), from_iso(r.get("zuletzt", ""))
        if not r.get("kennung") or not r.get("art") or not last:
            raise ValueError("Kennung, Art oder Zeit fehlt")

        def f(k):
            v = (r.get(k) or "").strip()
            x = float(v) if v else None
            if x is not None and not math.isfinite(x):
                raise ValueError(k)
            return x
        c = cls(r["kennung"], r["art"], first or last)
        c.last, c.lat, c.lon = last, f("breitengrad"), f("laengengrad")
        if c.lat is None or c.lon is None or abs(c.lat) > 90 or abs(c.lon) > 180:
            raise ValueError("keine gültige Position")
        c.comment, c.line, c.issuer = r.get("kommentar") or "", r.get("linie") or "", r.get("aussteller") or ""
        if c.kind == "Warnung" or '"strasse"' in (r.get("zusatz") or ""):
            c.auto = r.get("name") or ""
        c.days = set((r.get("tage") or day(last)).split())
        c.packets, c.best, c.rssi = int(f("pakete") or 0), f("signal_bestes"), f("signal_letztes")
        c.length, c.width, c.heading = f("laenge_m"), f("breite_m"), f("richtung")
        v = f("tempo_kmh")
        c.speed = None if v is None else v / 3.6
        for part in (r.get("identitaeten") or "").split(";"):
            p = part.split()
            if len(p) == 4:
                c.ids.append({"id": int(p[0]), "mac": p[1], "from": from_iso(p[2]), "to": from_iso(p[3])})
        c.feat = dict(p.split("=", 1) for p in (r.get("merkmale") or "").split() if "=" in p)
        c.msgs = set((r.get("nachrichten") or "").split())
        x = json.loads(r["zusatz"]) if r.get("zusatz") else {}
        c.extra = x if isinstance(x, dict) else {}
        for p in (r.get("zaehler") or "").split():
            k, _, n = p.partition("=")
            c.counts[k] = int(n)
        if not c.counts:
            c.counts["import"] = max(1, int(f("begegnungen") or 1))
        c.track = unpack_track(r.get("spur") or "", last)
        return c

    def absorb(self, o):
        """Denselben Kontakt aus einer anderen Datei uebernehmen. Mehrfaches Einlesen schadet nicht,
        weil je Aufnahmegeraet der hoehere Zaehler gilt."""
        newer = o.last > self.last
        for k, n in o.counts.items():
            self.counts[k] = max(n, self.counts.get(k, 0))
        self.first = min(self.first, o.first)
        self.days |= o.days
        self.msgs |= o.msgs
        self.packets = max(self.packets, o.packets)
        if o.best is not None:
            self.best = o.best if self.best is None else max(self.best, o.best)
        if o.comment and o.comment != self.comment:
            self.comment = "%s / %s" % (self.comment, o.comment) if self.comment and o.comment not in self.comment \
                else self.comment or o.comment
        have = {(i["id"], i["mac"]) for i in self.ids}
        self.ids += [i for i in o.ids if (i["id"], i["mac"]) not in have]
        if newer:
            for a in ("last", "lat", "lon", "rssi", "heading", "speed", "track"):
                setattr(self, a, getattr(o, a))
        for a in ("length", "width", "line", "issuer", "auto"):
            if not getattr(self, a):
                setattr(self, a, getattr(o, a))


def pack_track(tr):
    """Spur platzsparend: Sekunden vor dem Ende, Ort"""
    if len(tr) < 2:
        return ""
    end = tr[-1][0]
    return " ".join("%d,%.5f,%.5f" % (end - t, a, o) for t, a, o in thin(tr))


def unpack_track(s, end):
    out = []
    for p in s.split():
        try:
            t, a, o = p.split(",")
            out.append((end - float(t), float(a), float(o)))
        except ValueError:
            continue
    return out


def thin(tr, tol=3.0):
    """Punkte weglassen, die auf der Linie zwischen den Nachbarn liegen (Douglas-Peucker)"""
    if len(tr) < 3:
        return list(tr)
    k = math.cos(math.radians(tr[0][1])) * 111320
    p = [(o * k, a * 111320) for _, a, o in tr]
    keep = {0, len(tr) - 1}
    todo = [(0, len(tr) - 1)]
    while todo:
        i, j = todo.pop()
        (x1, y1), (x2, y2) = p[i], p[j]
        dx, dy = x2 - x1, y2 - y1
        n = dx * dx + dy * dy
        best, at = tol, None
        for m in range(i + 1, j):
            px, py = p[m][0] - x1, p[m][1] - y1
            f = max(0.0, min(1.0, (px * dx + py * dy) / n)) if n else 0.0
            d = math.hypot(px - f * dx, py - f * dy)
            if d > best:
                best, at = d, m
        if at:
            keep.add(at)
            todo += [(i, at), (at, j)]
    return [tr[i] for i in sorted(keep)]


def write_csv(path, contacts):
    tmp = path + ".neu"
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLUMNS)
        for c in contacts:
            r = c.row()
            # Tabellenprogramme wuerden solche Texte als Formel ausfuehren
            r[2], r[3] = ["'" + x if x[:1] in "=+-@" and x else x for x in r[2:4]]
            w.writerow(r)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_csv(f):
    """-> (Kontakte, fehlerhafte Zeilen [(Nummer, Grund)])"""
    csv.field_size_limit(10 ** 7)
    rd = csv.DictReader(f)
    if not rd.fieldnames or "kennung" not in rd.fieldnames or "zuletzt" not in rd.fieldnames:
        raise ValueError("Das ist keine Kontaktdatei von wuff's v2x probe.")
    out, bad = [], []
    for r in rd:
        for k in ("name", "kommentar"):
            if (r.get(k) or "")[:2] in ("'=", "'+", "'-", "'@"):
                r[k] = r[k][1:]
        try:
            out.append(Contact.from_row(r))
        except (ValueError, TypeError, KeyError, OverflowError) as e:
            bad.append((rd.line_num, str(e) or type(e).__name__))
    return out, bad


class Store:
    def __init__(self, folder, source="lokal"):
        self.dir, self.source = folder, source
        os.makedirs(folder, exist_ok=True)
        self.path = os.path.join(folder, "v2x-kontakte.csv")
        self.stat_path = os.path.join(folder, "v2x-statistik.json")
        self.plan_path = os.path.join(folder, "v2x-kreuzungen.json")
        self.plans_new = False
        self.lock = threading.RLock()
        self.all = {}
        self.by_station = {}        # Stationsnummer -> Kontakt, nur laufender Betrieb
        self.issuer = {}            # Zertifikat -> Aussteller
        self.routes = {}            # Stationsnummer -> Linie aus einer Ampelanforderung
        self.hours = Counter()      # "2026-12-25T15|auto" -> Begegnungen
        self.removed = Counter()    # aufgeraeumte Kontakte je Gruppe
        self.old_patterns = {}      # Merkmale aufgeraeumter Autos -> Anzahl
        self.dirty = False
        self.warning = ""
        self.tr = lambda s: s       # Uebersetzung fuer Suche und Sortierung
        self.load()

    # -- Dateien -----------------------------------------------------------
    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, newline="", encoding="utf-8") as f:
                    cs, bad = read_csv(f)
                for c in cs:
                    self.all[c.key] = c
                if bad:             # nichts still verlieren: Original aufheben
                    keep = "%s.beschaedigt-%s" % (self.path, time.strftime("%Y%m%d-%H%M%S"))
                    with open(self.path, "rb") as a, open(keep, "wb") as b:
                        b.write(a.read())
                    self.warning = "%d Zeilen der Kontaktdatei waren unlesbar. Das Original liegt als %s daneben." % (
                        len(bad), os.path.basename(keep))
            except (OSError, ValueError, csv.Error) as e:
                keep = "%s.beschaedigt-%s" % (self.path, time.strftime("%Y%m%d-%H%M%S"))
                os.replace(self.path, keep)
                self.warning = "Die Kontaktdatei war unlesbar (%s) und liegt jetzt als %s daneben." % (
                    e, os.path.basename(keep))
        try:
            with open(self.stat_path, encoding="utf-8") as f:
                d = json.load(f)
            self.hours.update(d["stunden"])
            self.removed.update(d["entfernt"])
            self.old_patterns = d["muster"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        try:
            with open(self.plan_path, encoding="utf-8") as f:
                for k, p in json.load(f).items():
                    if k in self.all and all(isinstance(p[x], t) for x, t in (("rev", int), ("lanes", list))):
                        self.all[k].plan, self.all[k].lanes = {"rev": p["rev"], "width": p["width"]}, p["lanes"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def save(self, force=False):
        with self.lock:
            if not (self.dirty or force):
                return
            write_csv(self.path, self.all.values())
            tmp = self.stat_path + ".neu"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"stunden": self.hours, "entfernt": self.removed, "muster": self.old_patterns}, f,
                          ensure_ascii=False)
            os.replace(tmp, self.stat_path)
            if self.plans_new:
                tmp = self.plan_path + ".neu"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({k: dict(c.plan, lanes=c.lanes) for k, c in self.all.items() if c.lanes}, f)
                os.replace(tmp, self.plan_path)
                self.plans_new = False
            self.dirty = False

    # -- Empfang -----------------------------------------------------------
    def _meet(self, c, t):
        c.counts[self.source] = c.counts.get(self.source, 0) + 1
        self.hours["%s|%s" % (time.strftime("%Y-%m-%dT%H", time.localtime(t)), c.group)] += 1

    def _hear(self, c, m, t, rssi):
        """gemeinsamer Teil fuer jede Art"""
        if not c.packets or t - c.last > GREY_AFTER:
            self._meet(c, t)
        c.live = True
        c.last = max(c.last, t)
        c.days.add(day(t))
        c.packets += 1
        c.msgs.add(m["msg"])
        if rssi:
            c.rssi = rssi
            c.best = rssi if c.best is None else max(c.best, rssi)
        self.dirty = True

    def _get(self, key, kind, t):
        c = self.all.get(key)
        if c is None:
            c = self.all[key] = Contact(key, kind, t)
        return c

    def add(self, m, t, rssi):
        """Eine dekodierte Nachricht einarbeiten"""
        with self.lock:
            if m.get("issuer") and m.get("cert"):
                if len(self.issuer) > 5000:
                    self.issuer.clear()
                self.issuer[m["cert"]] = m["issuer"]
            msg = m["msg"]
            if msg == "SPATEM":
                for x in m.get("lights", ()):
                    c = self._light(x, m, t, rssi)
                    c.lights = {"t": t, "g": x["groups"]}
            elif msg == "MAPEM":
                for x in m.get("maps", ()):
                    c = self._light(x, m, t, rssi)
                    c.lat, c.lon = x["lat"], x["lon"]
                    c.extra["mapem"] = 1
                    if c.plan.get("rev") != x["rev"]:
                        c.lanes = []            # neuer Plan
                    # grosse Kreuzungen kommen in mehreren Teilen
                    have = {ln["id"]: ln for ln in c.lanes}
                    new = {ln["id"]: ln for ln in x["lanes"]}
                    if any(have.get(k) != v for k, v in new.items()) or not c.plan:
                        have.update(new)
                        c.lanes = [have[k] for k in sorted(have)]
                        c.plan = {"rev": x["rev"], "width": x["width"]}
                        self.plans_new = True
            elif msg == "DENM" and "action" in m:
                self._warning(m, t, rssi)
            elif "station" in m and m.get("type", m.get("gn_typ")) == 15:
                self._sender(m, t, rssi)
            elif msg == "CAM" and "type" in m:
                self._vehicle(m, t, rssi)
            elif msg == "SREM":
                if m.get("route"):
                    if len(self.routes) > 5000:
                        self.routes.clear()
                    self.routes[m["station"]] = m["route"]
                c = self.by_station.get(m["station"])
                if c:
                    self._hear(c, m, t, rssi)
                    if m.get("route") and c.group == "oeffi":
                        c.line = m["route"][:20]

    def _light(self, x, m, t, rssi):
        c = self._get("K:%d-%d" % x["id"], "Ampel", t)
        self._hear(c, m, t, rssi)
        if x["name"]:
            c.extra["kreuzung"] = x["name"][:60]
        c.extra["station"] = m["station"]
        if c.lat is None and "lat" in m:
            c.lat, c.lon = m["lat"], m["lon"]
        return c

    def _sender(self, m, t, rssi):
        c = self._get("S:%d" % m["station"], "Straßenrand", t)
        self._hear(c, m, t, rssi)
        if "lat" in m:
            c.lat, c.lon = m["lat"], m["lon"]

    def _warning(self, m, t, rssi):
        c = self._get("W:%d-%d" % m["action"], "Warnung", t)
        self._hear(c, m, t, rssi)
        if "lat" in m:
            c.lat, c.lon = m["lat"], m["lon"]
        if "cause" in m:
            c.auto = CAUSES.get(m["cause"], "Warnung %d" % m["cause"])
            c.extra["ursache"] = "%d.%d" % (m["cause"], m.get("subcause", 0))
        c.ended = m["ended"]
        c.expires = t + min(m["valid"], 86400)

    def _vehicle(self, m, t, rssi):
        if "lat" not in m:
            return
        st = m["station"]
        kind = KINDS.get(m["type"], "Unbekannt")
        if kind != "Straßenbahn" and m.get("role") in ("emergency", "rescue"):
            kind = "Einsatzfahrzeug"
        c = self.by_station.get(st)
        if c is not None and t - c.last > GREY_AFTER and c.group != "oeffi":
            c = None                            # Autos werden spaeter bewusst nicht wiedererkannt
        fresh = c is None
        if fresh:
            if group(kind) == "oeffi":          # Linienverkehr darf wiederkehren, sein Kommentar auch
                c = next((o for o in self.all.values() if o.group == "oeffi" and
                          any(i["id"] == st for i in o.ids)), None)
            if c is None:
                key = "F:%d-%d" % (st, int(t))
                c = self._get(key, kind, t)
                c.cand = self._predecessor(c, m, t)
            self.by_station[st] = c
        if t - c.last > GREY_AFTER:
            c.track = []
        self._hear(c, m, t, rssi)
        c.cams += 1
        last = c.ids[-1] if c.ids else None
        if last and last["id"] == st and last["mac"] == m["mac"]:
            last["to"] = t
        else:
            c.ids.append({"id": st, "mac": m["mac"], "from": t, "to": t})
        for a, k in (("lat", "lat"), ("lon", "lon"), ("heading", "heading"), ("speed", "speed"),
                     ("length", "length"), ("width", "width")):
            if k in m and m[k] is not None:
                setattr(c, a, m[k])
        if m.get("line"):
            c.line = str(m["line"])
        elif st in self.routes and c.group == "oeffi":
            c.line = self.routes[st][:20]
        if m.get("role", "default") != "default":
            c.extra["rolle"] = ROLES.get(m["role"], m["role"])
        if "siren" in m:
            c.extra["blaulicht"] = "ja" if m["light"] or m["siren"] else "nein"
        iss = m.get("issuer") or self.issuer.get(m.get("cert"))
        if iss:
            c.issuer = iss
        c.feat["version"] = str(m["ver"])
        c.feat["felder"] = ",".join(sorted(x[:4] for x in m["extras"])) or "keine"
        if c.cams >= 10:
            span = c.last - c.ids[-1]["from"]
            if span > 5:
                c.feat["takt"] = str(max(1, min(10, round((c.cams - 1) / span))))
        self._track(c, t)

    def _track(self, c, t):
        tr = c.track
        if tr:
            d = dist(tr[-1][1], tr[-1][2], c.lat, c.lon)
            if t <= tr[-1][0] or (d < 4 and t - tr[-1][0] < 30):
                return
        tr.append((t, c.lat, c.lon))
        while tr and t - tr[0][0] > TRACK_KEEP:
            tr.pop(0)
        if len(tr) > 1500:
            c.track = thin(tr)

    # -- Identitaetswechsel ------------------------------------------------
    def _predecessor(self, new, m, t):
        """Welches eben verstummte Fahrzeug muesste jetzt genau hier sein? Nur eindeutige Faelle."""
        fits = []
        for st, o in self.by_station.items():
            gap = t - o.last
            if o is new or not 0 <= gap <= LINK_GAP or o.kind != new.kind and o.group != new.group:
                continue
            if o.lat is None or o.speed is None or o.heading is None or "speed" not in m or "heading" not in m:
                continue
            if (o.length, o.width) != (m.get("length"), m.get("width")):
                continue
            k = math.cos(math.radians(o.lat))
            la = o.lat + math.cos(math.radians(o.heading)) * o.speed * gap / 111320
            lo = o.lon + math.sin(math.radians(o.heading)) * o.speed * gap / 111320 / k
            d = dist(la, lo, m["lat"], m["lon"])
            if d > 5 + 0.35 * o.speed * gap or abs(o.speed - m["speed"]) > 2 + 2 * gap:
                continue
            if max(o.speed, m["speed"]) > 1.5 and angle(o.heading, m["heading"]) > 15 + 10 * gap:
                continue
            fits.append((o, gap, d))
        if len(fits) != 1:
            return None
        o, gap, d = fits[0]
        return {"old": o.key, "t": t, "old_last": o.last, "gap": round(gap, 1), "dist": round(d, 1)}

    def tick(self, now):
        """einmal je Sekunde: offene Wechsel entscheiden, Vergessenes ausraeumen"""
        with self.lock:
            for c in [c for c in self.by_station.values() if c.cand]:
                x = c.cand
                if now - x["t"] < LINK_WAIT:
                    continue
                c.cand = None
                old = self.all.get(x["old"])
                # Die alte Kennung sendet noch? Dann sind es zwei Fahrzeuge.
                if old and old is not c and old.last <= x["old_last"] + 0.05:
                    self._merge(old, c, x)
            for st in [s for s, c in self.by_station.items() if now - c.last > TRACK_KEEP]:
                del self.by_station[st]

    def _merge(self, old, new, x):
        for i in new.ids:
            old.ids.append(i)
        old.extra.setdefault("wechsel", []).append({"t": round(x["t"], 1), "pause": x["gap"], "abstand": x["dist"],
                                                    "ort": list(new.track[0][1:]) if new.track else None})
        old.track += new.track
        old.days |= new.days
        old.msgs |= new.msgs
        old.packets += new.packets
        old.cams = new.cams
        old.feat.update(new.feat)
        for a in ("last", "lat", "lon", "heading", "speed", "rssi"):
            setattr(old, a, getattr(new, a))
        if new.best is not None:
            old.best = new.best if old.best is None else max(old.best, new.best)
        for a in ("line", "issuer"):
            if getattr(new, a):
                setattr(old, a, getattr(new, a))
        if new.comment:
            old.comment = old.comment or new.comment
        self.hours["%s|%s" % (time.strftime("%Y-%m-%dT%H", time.localtime(new.first)), new.group)] -= 1
        for st, c in self.by_station.items():
            if c is new:
                self.by_station[st] = old
        self.all.pop(new.key, None)
        self.dirty = True

    def split(self, key):
        """letzte Identitaet wieder als eigenes Fahrzeug fuehren"""
        with self.lock:
            c = self.all[key]
            w = c.extra.get("wechsel") or []
            if len(c.ids) < 2 or not w:
                raise ValueError("Hier gibt es nichts zu trennen.")
            t = w[-1]["t"]
            i = next(n for n, x in enumerate(c.ids) if x["from"] >= t - 0.2)
            n = Contact("F:%d-%d" % (c.ids[i]["id"], int(t)), c.kind, t)
            n.ids, c.ids = c.ids[i:], c.ids[:i]
            n.track, c.track = [p for p in c.track if p[0] >= t - 0.2], [p for p in c.track if p[0] < t - 0.2]
            for a in ("last", "lat", "lon", "heading", "speed", "rssi", "best", "length", "width", "line", "issuer",
                      "live", "cams"):
                setattr(n, a, getattr(c, a))
            n.feat, n.msgs, n.days = dict(c.feat), set(c.msgs), {day(t)}
            n.extra = {k: v for k, v in c.extra.items() if k != "wechsel"}
            n.packets, n.counts = 1, {self.source: 1}
            w.pop()
            if not w:
                del c.extra["wechsel"]
            c.last = c.ids[-1]["to"]
            if c.track:
                c.lat, c.lon = c.track[-1][1:]
            for x in n.ids:
                self.by_station[x["id"]] = n
            self.all[n.key] = n
            self.dirty = True
            return n.key

    # -- Ansichten ---------------------------------------------------------
    @staticmethod
    def _rest(mark, now):
        """Zeitangabe der Ampel (Zehntelsekunden in der Stunde) -> verbleibende Sekunden"""
        if mark is None or mark > 36000:
            return None
        r = (mark / 10 - now % 3600) % 3600
        return 0 if r > 3590 else round(r) if r < 600 else None

    def _light_view(self, c, now):
        g = c.lights.get("g", {})
        if not g or now - c.lights["t"] > 5:
            return None
        n = Counter(x for ln in c.lanes if ln["type"] == "vehicle" for x in ln["groups"])
        main = c.main if c.main in g else next((k for k, _ in n.most_common() if k in g), min(g))
        return {"main": main, "groups": {k: {"s": v["s"], "rest": self._rest(
            v["likely"] if v["likely"] is not None and v["likely"] <= 36000 else v["min"], now)} for k, v in g.items()}}

    @staticmethod
    def _stops(c):
        """Haltelinien je Fahrspur fuer die Karte"""
        out, seen = [], set()
        for ln in c.lanes:
            if not ln["in"] or not ln["groups"] or not ln["geo"]:
                continue
            a = ln["geo"][0]
            k = (round(a[0], 5), round(a[1], 5), ln["groups"][0])
            if k not in seen:
                seen.add(k)
                out.append([round(a[0], 6), round(a[1], 6), ln["groups"][0], ln["type"]])
        return out

    @staticmethod
    def stamp(c):
        """aendert sich, wenn die Oberflaeche den Plan neu laden soll"""
        return "%s.%d" % (c.plan.get("rev"), len(c.lanes))

    def view(self, c, now, full=False, track=True):
        d = {"key": c.key, "kind": c.kind, "group": c.group, "title": c.title, "comment": c.comment,
             "lat": c.lat, "lon": c.lon, "last": round(c.last, 1), "rssi": c.rssi, "meets": c.meets,
             "fresh": c.live and now - c.last <= GREY_AFTER and not c.ended,
             "ids": len(c.ids), "station": c.ids[-1]["id"] if c.ids else None, "line": c.line}
        if c.heading is not None and c.group not in FIXED:
            d["heading"], d["speed"] = round(c.heading), None if c.speed is None else round(c.speed * 3.6)
        if c.group == "ampel" and d["fresh"]:
            d["light"] = self._light_view(c, now)
            d["stops"] = self._stops(c)
        if c.lanes:
            d["plan"] = self.stamp(c)
        if track and len(c.track) > 1:
            d["track"] = [[round(a, 6), round(o, 6)] for _, a, o in thin(c.track)]
        if full:
            d.update(first=c.first, best=c.best, packets=c.packets, length=c.length, width=c.width,
                     msgs=sorted(c.msgs), days=len(c.days), issuer=c.issuer, extra=c.extra, all_ids=c.ids[::-1],
                     feat=c.feat, guess=patterns.guess(c) if c.group == "auto" else None,
                     track_s=round(c.track[-1][0] - c.track[0][0]) if len(c.track) > 1 else 0,
                     track_m=round(sum(dist(p[1], p[2], q[1], q[2]) for p, q in zip(c.track, c.track[1:]))))
        return d

    def live(self, now):
        """alles, was in den letzten 120 min zu hoeren war"""
        with self.lock:
            out = [self.view(c, now) for c in self.all.values()
                   if c.live and now - c.last < TRACK_KEEP and c.lat is not None and not c.ended
                   and not (c.expires and c.expires < now and now - c.last > 60)]
        out.sort(key=lambda d: (not d["fresh"], ORDER.index(d["group"]) if d["fresh"] else -d["last"],
                                d["key"]))
        return out

    def search(self, text="", grp="", since=0.0, before=0.0, sort="last", limit=500, public=False):
        words = text.lower().split()
        with self.lock:
            hit = []
            for c in self.all.values():
                if grp and c.group != grp or c.last < since or before and c.last >= before:
                    continue
                if words:
                    s = " ".join([c.title, c.kind, self.tr(c.title), self.tr(c.kind), c.line] if public else [c.title, c.kind, self.tr(c.title), self.tr(c.kind), c.comment, c.line, c.key, str(c.extra.get("kreuzung", "")),
                                  " ".join("%d %s" % (i["id"], i["mac"]) for i in c.ids)]).lower()
                    if not all(w in s for w in words):
                        continue
                hit.append(c)
            hit.sort(key={"last": lambda c: -c.last, "meets": lambda c: (-c.meets, -c.last),
                          "name": lambda c: self.tr(c.title).lower(), "kind": lambda c: (self.tr(c.kind), -c.last),
                          "best": lambda c: -(c.best if c.best is not None else -200)}.get(sort, lambda c: -c.last))
            now = time.time()
            return len(hit), [self.view(c, now, track=False) for c in hit[:limit]]

    def groups(self):
        with self.lock:
            n = Counter(c.group for c in self.all.values())
        return [{"id": g, "name": t, "n": n[g]} for g, t in GROUP_NAMES.items() if n[g]]

    # -- Aendern -----------------------------------------------------------
    def comment(self, key, text):
        with self.lock:
            self.all[key].comment = " ".join(text.split())[:300]
            self.dirty = True
        self.save()

    def remove(self, key):
        with self.lock:
            self._drop([self.all[key]])
        self.save()

    def _drop(self, cs):
        gone = {id(c) for c in cs}
        for c in cs:
            self.removed[c.group] += 1
            if c.group == "auto":
                k = patterns.dump(c)
                self.old_patterns[k] = self.old_patterns.get(k, 0) + 1
            del self.all[c.key]
        self.by_station = {s: c for s, c in self.by_station.items() if id(c) not in gone}
        self.dirty = True

    def cleanup(self, days, groups, keep_comment, mode, now=None):
        """mode: 'zaehlen', 'sichern' (in eigene CSV auslagern) oder 'loeschen'"""
        limit = (now or time.time()) - days * 86400
        with self.lock:
            old = [c for c in self.all.values() if c.last < limit]
            per = Counter(c.group for c in old)
            hit = [c for c in old if c.group in groups]
            kept = [c for c in hit if keep_comment and c.comment]
            hit = [c for c in hit if not (keep_comment and c.comment)]
            res = {"per": dict(per), "hit": len(hit), "kept": len(kept), "total": len(self.all)}
            if mode == "zaehlen" or not hit:
                return res
            if mode == "sichern":
                base = os.path.join(self.dir, "v2x-archiv-" + time.strftime("%Y-%m-%d"))
                path, n = base + ".csv", 2
                while os.path.exists(path):
                    path, n = "%s-%d.csv" % (base, n), n + 1
                write_csv(path, hit)
                res["file"] = path
            elif mode != "loeschen":
                raise ValueError(mode)
            self._drop(hit)
        self.save()
        return res

    def import_check(self, text):
        cs, bad = read_csv(io.StringIO(text))
        with self.lock:
            known = sum(c.key in self.all for c in cs)
        return cs, {"rows": len(cs) + len(bad), "new": len(cs) - known, "known": known, "bad": bad[:200],
                    "bad_n": len(bad), "first": min((c.first for c in cs), default=0),
                    "last": max((c.last for c in cs), default=0)}

    def import_apply(self, cs, backup=True):
        self.save(True)
        res = {}
        if backup:
            res["backup"] = os.path.join(self.dir, time.strftime("v2x-kontakte-sicherung-%Y-%m-%d-%H%M%S.csv"))
            with self.lock:
                write_csv(res["backup"], self.all.values())
        with self.lock:
            for c in cs:
                have = self.all.get(c.key)
                if have:
                    have.absorb(c)
                else:
                    self.all[c.key] = c
                    self.hours["%s|%s" % (time.strftime("%Y-%m-%dT%H", time.localtime(c.first)), c.group)] += c.meets
            self.dirty = True
        self.save()
        res["n"] = len(cs)
        return res

    def stats(self, since=0.0):
        """Uebersicht; since=0 heisst seit Beginn"""
        with self.lock:
            cs = [c for c in self.all.values() if c.last >= since]
            per = Counter(c.group for c in cs)
            if not since:
                per.update(self.removed)
            by_hour, by_group, days = [0] * 24, Counter(), set()
            for k, n in self.hours.items():
                h, _, g = k.partition("|")
                try:
                    t = time.mktime(time.strptime(h, "%Y-%m-%dT%H"))
                except ValueError:
                    continue
                if t >= since - 3600:
                    by_hour[int(h[11:13])] += n
                    by_group[g] += n
                    if n:
                        days.add(h[:10])
            top = sorted((c for c in cs if c.meets), key=lambda c: (-c.meets, -len(c.days), -c.packets))[:12]
            return {"kinds": [{"id": g, "name": t, "n": per[g], "meets": max(0, by_group[g])}
                              for g, t in GROUP_NAMES.items() if per[g]],
                    "hours": [max(0, n) for n in by_hour], "days": len(days),
                    "first": min((c.first for c in cs), default=0),
                    "top": [{"key": c.key, "title": c.title, "kind": c.kind, "comment": c.comment, "meets": c.meets,
                             "days": len(c.days), "best": c.best} for c in top]}

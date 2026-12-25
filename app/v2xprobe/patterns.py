# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Fahrzeugmuster: Gruppen mit gleichen technischen Merkmalen. Bewusst keine einzelnen Autos."""
import json
import math
from collections import defaultdict

FEATURES = {"aussteller": "Aussteller des Zertifikats", "masse": "Länge und Breite",
            "version": "Version der Nachrichten", "takt": "Sendetakt", "felder": "Mitgesendete Zusatzfelder"}
DEFAULT = ("aussteller", "masse", "version")

# Modelle mit 802.11p in Europa (Liste: Wiki von OpenTrafficMap, Dezember 2026), Laenge und Breite
# ohne Spiegel in Metern, ungefaehre Herstellerangaben. Die Autos senden auf 10 cm aufgerundet.
MODELS = [("VW Golf 8", 4.28, 1.79), ("VW Golf 8 Variant", 4.63, 1.79), ("VW ID.3", 4.26, 1.81),
          ("VW ID.4", 4.58, 1.85), ("VW ID.5", 4.60, 1.85), ("VW ID.7", 4.96, 1.86), ("VW ID. Buzz", 4.71, 1.98),
          ("VW ID. Buzz lang", 4.96, 1.98), ("VW Multivan T7", 4.97, 1.94), ("VW Multivan T7 lang", 5.17, 1.94),
          ("VW Tiguan III", 4.54, 1.84), ("VW Passat B9", 4.92, 1.85), ("VW Tayron", 4.79, 1.86),
          ("VW T-Roc II", 4.37, 1.83), ("Cupra Born", 4.32, 1.81), ("Cupra Tavascan", 4.64, 1.86),
          ("Cupra Terramar", 4.52, 1.86)]


def models(length, width):
    if not length or not width:
        return []
    def up(v):
        return math.ceil(round(v * 10, 3)) / 10
    exact = [n for n, a, b in MODELS if abs(up(a) - length) < .01 and abs(up(b) - width) < .01]
    return exact or [n for n, a, b in MODELS if abs(a - length) < .06 and abs(b - width) < .06]


def _judge(ms):
    """Text und Sicherheit. Mehr als eine Vermutung ist aus den Massen nicht zu holen."""
    if not ms:
        return "Unbekannt", "offen"
    ms = [m.removeprefix("VW ") for m in ms]
    if len(ms) == 1:
        return "VW-Konzern, etwa " + ms[0], "wahrscheinlich"
    return "VW-Konzern, etwa " + ", ".join(ms[:3]) + (" …" if len(ms) > 3 else ""), "mehrere"


def guess(c):
    if c.kind != "Pkw":
        return None
    return dict(zip(("text", "sure"), _judge(models(c.length, c.width))))


def _sig(c):
    return {"art": c.kind, "aussteller": c.issuer[-6:] if c.issuer else "", "l": c.length, "b": c.width,
            "version": c.feat.get("version", ""), "takt": c.feat.get("takt", ""), "felder": c.feat.get("felder", "")}


def dump(c):
    return json.dumps(_sig(c), sort_keys=True)


def table(contacts, old, features, names):
    """Gruppen bilden; old = Merkmale bereits aufgeraeumter Autos mit Anzahl"""
    features = [f for f in FEATURES if f in features]
    n = defaultdict(int)
    def add(s, k):
        if s.get("art") != "Pkw":
            return
        n[tuple("%s×%s" % (s["l"], s["b"]) if f == "masse" and s["l"] and s["b"] else
                "" if f == "masse" else s.get(f, "") for f in features)] += k
    for c in contacts:
        add(_sig(c), 1)
    for k, v in old.items():
        try:
            add(json.loads(k), v)
        except (ValueError, KeyError):
            continue
    out = []
    for key, k in sorted(n.items(), key=lambda x: (-x[1], x[0])):
        d = dict(zip(features, key))
        ident = json.dumps(d, sort_keys=True, ensure_ascii=False)
        ms = []
        if d.get("masse"):
            ms = models(*(float(x) for x in d["masse"].split("×")))
        text, sure = _judge(ms)
        if ident in names:
            text, sure = names[ident], "eigene"
        out.append({"id": ident, "values": d, "n": k, "text": text, "sure": sure})
    return out[:60]

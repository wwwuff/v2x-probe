# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Reichweite: Wo stand ein Sender, als er zu hoeren war, und wie stark? In kleinen Feldern gesammelt,
ohne Kennungen, damit daraus nichts ueber einzelne Fahrzeuge abzulesen ist."""
import csv
import math
import os
import threading
import time

LAT, LON = 0.0002, 0.0003                   # Feld des Senders, rund 22 x 22 m
RX = 0.002                                  # Feld des Empfaengers, rund 200 m
MOST = 200_000
USED = ("CAM", "SPATEM", "MAPEM")           # diese tragen den Ort des Senders selbst
COLUMNS = ["empfaenger_breite", "empfaenger_laenge", "breitengrad", "laengengrad", "pakete", "signal_mittel",
           "signal_bestes", "zuletzt"]


def _dist(a, b, c, d):
    k = math.cos(math.radians((a + c) / 2))
    return math.hypot((c - a) * 111320, (d - b) * 111320 * k)


class Coverage:
    def __init__(self, folder):
        self.path = os.path.join(folder, "v2x-reichweite.csv")
        self.lock = threading.Lock()
        self.cells = {}                     # (Empfaengerfeld, Senderfeld) -> [Pakete, Mittel, Bestes, Zeit]
        self.dirty = False
        self.load()

    def load(self):
        try:
            with open(self.path, newline="", encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    try:
                        rx = (round(float(r[COLUMNS[0]]) / RX), round(float(r[COLUMNS[1]]) / RX)) if r[COLUMNS[0]] else None
                        self.cells[rx, (round(float(r[COLUMNS[2]]) / LAT), round(float(r[COLUMNS[3]]) / LON))] = [
                            int(r["pakete"]), float(r["signal_mittel"]), int(r["signal_bestes"]), int(r["zuletzt"])]
                    except (ValueError, KeyError, TypeError):
                        continue
        except OSError:
            pass

    def save(self):
        with self.lock:
            if not self.dirty:
                return
            rows = [("%.4f" % (k[0][0] * RX) if k[0] else "", "%.4f" % (k[0][1] * RX) if k[0] else "",
                     "%.4f" % (k[1][0] * LAT), "%.4f" % (k[1][1] * LON), v[0], "%.1f" % v[1], v[2], v[3])
                    for k, v in self.cells.items()]
            self.dirty = False
        tmp = self.path + ".neu"
        with open(tmp, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(COLUMNS)
            w.writerows(rows)
        os.replace(tmp, self.path)

    def add(self, m, rssi, t, here):
        if m["msg"] not in USED or not rssi or m.get("relayed") or "tx" not in m:
            return
        la, lo = m["tx"]
        if here and _dist(*here, la, lo) > 20000:           # weiter reicht kein Funk; Ort ist wohl falsch
            return
        k = ((round(here[0] / RX), round(here[1] / RX)) if here else None, (round(la / LAT), round(lo / LON)))
        with self.lock:
            c = self.cells.get(k)
            if c is None:
                if len(self.cells) >= MOST:
                    for x in sorted(self.cells, key=lambda x: self.cells[x][3])[:MOST // 10]:
                        del self.cells[x]
                self.cells[k] = [1, float(rssi), rssi, int(t)]
            else:
                c[0] += 1
                c[1] += (rssi - c[1]) / min(c[0], 200)      # spaeter zaehlt eher das Juengere
                c[2], c[3] = max(c[2], rssi), int(t)
            self.dirty = True

    def view(self, here=None, everything=False):
        """Felder fuer die Karte; ohne everything nur, was vom jetzigen Standort aus zu hoeren war"""
        near = None
        if here and not everything:
            a, o = round(here[0] / RX), round(here[1] / RX)
            near = {(a + i, o + j) for i in (-1, 0, 1) for j in (-1, 0, 1)}
        out, far, ring = {}, None, [0] * 24
        with self.lock:
            for (rx, tx), (n, mean, best, _) in self.cells.items():
                if near is not None and rx not in near:
                    continue
                c = out.setdefault(tx, [0, 0.0, -200])
                c[1] = (c[0] * c[1] + n * mean) / (c[0] + n)
                c[0] += n
                c[2] = max(c[2], best)
                p = here if near is not None else (rx[0] * RX, rx[1] * RX) if rx else None
                if p:
                    la, lo = tx[0] * LAT, tx[1] * LON
                    d = _dist(*p, la, lo)
                    if not far or d > far["m"]:
                        far = {"m": round(d), "best": best, "lat": la, "lon": lo}
                    if near is not None:
                        s = int(math.degrees(math.atan2((lo - p[1]) * math.cos(math.radians(p[0])), la - p[0])) % 360 // 15)
                        ring[s] = max(ring[s], round(d))
        return {"cells": [[round(k[0] * LAT, 5), round(k[1] * LON, 5), round(v[1]), v[2], v[0]] for k, v in out.items()],
                "far": far, "ring": ring if near is not None else None, "here": list(here) if here else None}

    def clear(self):
        with self.lock:
            self.cells, self.dirty = {}, True
        self.save()

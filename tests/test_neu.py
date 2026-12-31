# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""GPS, Reichweite, Kreuzungsplan, Webseite im Netzwerk"""
import http.client
import json
import math
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "app"))
from v2xprobe import app, coverage, decode, demo, gnss, store


def sentence(body):
    c = 0
    for b in body.encode():
        c ^= b
    return ("$%s*%02X\r\n" % (body, c)).encode()


GGA = sentence("GNGGA,120000.00,4813.0260,N,01623.5440,E,1,09,0.9,170.0,M,43.0,M,,")
RMC = sentence("GNRMC,120000.00,A,4813.0260,N,01623.5440,E,10.0,45.0,251226,,,A")


def until(fn, s=8):
    t = time.time()
    while time.time() - t < s:
        if fn():
            return True
        time.sleep(0.05)
    return False

from v2xprobe import __main__ as M


class Gps(unittest.TestCase):
    def serve(self, *parts, wait=b""):
        s = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(s.close)

        def run():
            try:
                c, _ = s.accept()
                with c:
                    if wait:
                        c.recv(100)
                    for _ in range(40):
                        for p in parts:
                            c.sendall(p)
                        time.sleep(0.1)
            except OSError:
                pass
        threading.Thread(target=run, daemon=True).start()
        return s.getsockname()[1]

    def check(self, g):
        self.assertTrue(until(g.fix), g.text)
        f = g.fix()
        self.assertAlmostEqual(f["lat"], 48.2171, 5)
        self.assertAlmostEqual(f["lon"], 16.3924, 5)
        return f

    def test_sentences(self):
        d = gnss.nmea(RMC.decode())
        self.assertAlmostEqual(d["speed"], 5.144, 2)
        self.assertEqual(d["heading"], 45)
        self.assertIsNone(gnss.nmea(RMC.decode().replace("4813", "4814")))          # Pruefsumme
        self.assertFalse(gnss.nmea(sentence("GPGGA,,,,,,0,00,,,M,,M,,").decode())["fix"])
        self.assertLess(gnss.nmea(sentence("GPGGA,1,3351.0000,S,15112.0000,W,1,05,1.0,,M,,M,,").decode())["lat"], -33)
        for junk in ("", "$", "$GPGGA*00", "\x00\xff" * 50, sentence("GPGGA,1,x,N,y,E,1,,,").decode()):
            self.assertFalse((gnss.nmea(junk) or {}).get("lat"))

    def test_motion(self):
        g, t = gnss.Gnss(), 1000.0

        def at(lat, lon, **k):
            g.pos = {"lat": lat, "lon": lon}
            g._motion(dict(fix=True, lat=lat, lon=lon, **k), t)
        at(48.2, 16.4, speed=8.0, heading=270.0)
        self.assertEqual((g.course, g.move_t), (270.0, t))
        t += 40
        at(48.2, 16.4, speed=0.3, heading=13.0)                 # Rauschen im Stand dreht den Pfeil nicht
        self.assertEqual((g.course, g.move_t), (270.0, 1000.0))
        g._rest()                                               # Empfaenger ohne Tempo: aus dem Weg
        at(48.2, 16.4)
        t += 1
        at(48.20012, 16.4)
        self.assertAlmostEqual(g.course, 0, 1)
        self.assertEqual(g.move_t, t)
        g._rest()
        at(48.2, 16.4)
        for i in range(60):                                     # langsames Wandern der Ortung ist keine Fahrt
            t += 1
            at(48.2 + i * 2e-6, 16.4)
        self.assertIsNone(g.course)

    def test_network(self):
        g = gnss.Gnss()
        g.start("127.0.0.1:%d" % self.serve(b"Unsinn\r\n", GGA, RMC))
        f = self.check(g)
        self.assertEqual(f["sats"], 9)
        self.assertEqual(g.state, "da")
        g.stop()
        self.assertIsNone(g.fix())

    def test_gpsd(self):
        p = self.serve(b'{"class":"DEVICES","devices":[{"path":"/dev/x"}]}\n',
                       b'{"class":"TPV","mode":3,"lat":48.2171,"lon":16.3924,"speed":3.0,"track":90.0,"eph":4.5}\n', wait=True)
        g = gnss.Gnss()
        stop = threading.Event()
        threading.Thread(target=g._gpsd, args=(stop, ("127.0.0.1", p)), daemon=True).start()
        self.assertEqual(self.check(g)["acc"], 4.5)
        stop.set()

    @unittest.skipIf(os.name == "nt", "nur Linux")
    def test_serial(self):
        import pty
        a, b = pty.openpty()
        stop = threading.Event()

        def feed():
            while not stop.wait(0.1):
                os.write(a, GGA + RMC)
        threading.Thread(target=feed, daemon=True).start()
        g = gnss.Gnss()
        g.start(os.ttyname(b))
        self.check(g)
        g.stop()
        stop.set()


class Reichweite(unittest.TestCase):
    def test_cells(self):
        with tempfile.TemporaryDirectory() as d:
            c, here = coverage.Coverage(d), (48.2171, 16.3924)
            for i in range(10):
                c.add({"msg": "CAM", "tx": (48.2261, 16.3924)}, -80 - i % 2, 1000 + i, here)
            c.add({"msg": "SPATEM", "tx": (48.2171, 16.3951)}, -60, 1000, here)
            c.add({"msg": "CAM", "tx": (48.2171, 16.3951)}, -90, 1000, (48.30, 16.50))          # anderer Standort
            for bad in ({"msg": "DENM", "tx": (48.2, 16.3)}, {"msg": "CAM", "tx": (48.2, 16.3), "relayed": True}, {"msg": "CAM"},
                        {"msg": "CAM", "tx": (10.0, 10.0)}):
                c.add(bad, -50, 1000, here)
            v = c.view(here)
            self.assertEqual(len(v["cells"]), 2)
            self.assertAlmostEqual(v["far"]["m"], 1002, delta=25)
            self.assertEqual(v["far"]["best"], -80)
            self.assertAlmostEqual(v["ring"][0] or v["ring"][23], 1002, delta=25)       # Norden
            self.assertAlmostEqual(v["ring"][6] or v["ring"][5], 200, delta=25)         # Osten
            c.save()
            with open(c.path, encoding="utf-8") as f:
                self.assertNotRegex(f.read(), r"[0-9a-f]{2}:[0-9a-f]{2}")               # keine Kennungen
            self.assertEqual(coverage.Coverage(d).view(here, True)["cells"], c.view(here, True)["cells"])
            c.clear()
            self.assertEqual(coverage.Coverage(d).cells, {})


class Plan(unittest.TestCase):
    def test_geometry(self):
        lat, lon = 48.2, 16.4
        m = decode.decode(demo.frame("00:0d:41:12:00:10", demo.mapem(1, 77, "X", lat, lon, 0), 2003, lat, lon, gn_type=15))
        self.assertNotIn("undecoded", m)
        p = m["maps"][0]
        self.assertEqual((p["width"], len(p["lanes"])), (3.25, 16))
        by = {x["id"]: x for x in p["lanes"]}
        a = by[12]["geo"][0]                            # Zufahrt von Norden: 13 m noerdlich, 5 m rechts in Fahrtrichtung Sueden
        self.assertAlmostEqual((a[0] - lat) * 111320, 13, 1)
        self.assertAlmostEqual((a[1] - lon) * 111320 * math.cos(math.radians(lat)), -5, 1)
        self.assertTrue(by[12]["in"] and not by[12]["out"] and by[13]["out"])
        self.assertEqual(by[12]["conn"], [(33, 1), (43, 1)])            # geradeaus nach Sueden, rechts nach Westen
        self.assertEqual(by[11]["conn"], [(23, 3)])                     # links nach Osten

    def test_parallel(self):
        """Erzeugen und Lesen in zwei Faeden darf sich nicht vermischen (Beispielbetrieb)"""
        stop, bad = threading.Event(), []

        def noise():
            while not stop.is_set():
                demo.mapem(2, 88, "Y", 47.0, 15.0, 0)
                time.sleep(0.001)
        threading.Thread(target=noise, daemon=True).start()
        raw = demo.frame("00:0d:41:12:00:10", demo.mapem(1, 77, "X", 48.2, 16.4, 0), 2003, 48.2, 16.4, gn_type=15)
        for _ in range(40):
            m = decode.decode(raw)
            bad += [x["id"] for x in m.get("maps", [{"id": "leer"}]) if x["id"] != (49, 77)] + ([m["undecoded"]] if "undecoded" in m else [])
        stop.set()
        self.assertEqual(bad, [])

    def test_parts_and_file(self):
        with tempfile.TemporaryDirectory() as d:
            s = store.Store(d)
            m = decode.decode(demo.frame("00:0d:41:12:00:10", demo.mapem(1, 77, "X", 48.2, 16.4, 0), 2003, 48.2, 16.4, gn_type=15))
            for part in (slice(0, 9), slice(9, 16)):
                s.add(dict(m, maps=[dict(m["maps"][0], lanes=m["maps"][0]["lanes"][part])]), time.time(), -60)
            c = s.all["K:49-77"]
            self.assertEqual(len(c.lanes), 16)
            s.save()
            c = store.Store(d).all["K:49-77"]
            self.assertEqual((len(c.lanes), c.plan["rev"]), (16, 1))
            s.add(dict(m, maps=[dict(m["maps"][0], rev=2, lanes=m["maps"][0]["lanes"][:3])]), time.time(), -60)
            self.assertEqual(len(s.all["K:49-77"].lanes), 3)            # neuer Plan ersetzt den alten


class Webseite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = app.App("demo")
        until(lambda: len(cls.a.store.live(time.time())) > 8)
        cls.a.act("settings", {"web": True, "web_port": cls.free()})
        cls.key = next(k for k, c in cls.a.store.all.items() if c.group == "oeffi")
        cls.a.act("comment", {"key": cls.key, "text": "GEHEIM Linie"})

    @classmethod
    def tearDownClass(cls):
        cls.a.close()

    @staticmethod
    def free():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def ask(self, method, path, body=None, head=None):
        c = http.client.HTTPConnection("127.0.0.1", self.a.public.port, timeout=5)
        c.request(method, path, body, {"X-V2X": "1", **(head or {})})
        r = c.getresponse()
        return r.status, r.read().decode()

    def test_page(self):
        code, t = self.ask("GET", "/", head={"Accept-Language": "it,fr-CA;q=0.8"})
        self.assertEqual(code, 200)
        self.assertIn('<html lang="fr" data-design="" data-web="1">', t)
        for f in re.findall(r'(?:src|href)="([a-z]+\.(?:js|css|svg))"', t):
            self.assertEqual(self.ask("GET", "/" + f)[0], 200, f)

    def test_private(self):
        self.a.act("settings", {"web_home": False, "web_comments": False})
        time.sleep(1)
        everything = [self.ask("GET", "/api/state")[1], self.ask("POST", "/api/search", "{}")[1],
                      self.ask("POST", "/api/contact", json.dumps({"key": self.a.public.alias(self.key)}))[1]]
        self.assertIn('"meets"', everything[2])
        self.assertEqual(self.ask("POST", "/api/contact", json.dumps({"key": self.key}))[0], 404)
        ids = {str(i["id"]) for c in self.a.store.all.values() for i in c.ids}
        self.assertGreater(len(ids), 3)
        for t in everything:
            self.assertEqual([i for i in ids if i in t], [])
            self.assertNotIn("GEHEIM", t)
            self.assertNotRegex(t, r'"mac"|"station"|"all_ids": \[\{')
        s = json.loads(everything[0])
        self.assertIsNone(s["home"])
        self.assertIsNone(s["gps"])
        self.assertNotIn("node", s)
        self.assertEqual(json.loads(self.ask("POST", "/api/search", '{"text": "geheim"}')[1])["n"], 0)
        self.assertEqual(self.ask("POST", "/api/coverage", "{}")[0], 404)
        plans = json.loads(self.ask("POST", "/api/plans", "{}")[1])
        self.assertEqual({p["key"][:2] for p in plans}, {"K:"})
        self.a.act("settings", {"web_home": True, "web_comments": True})
        time.sleep(1)
        t = self.ask("GET", "/api/state")[1]
        self.assertIn("GEHEIM", t)
        self.assertTrue(json.loads(t)["home"])
        self.assertEqual(self.ask("POST", "/api/coverage", "{}")[0], 200)

    def test_readonly(self):
        for name in ("comment", "remove", "settings", "options", "led", "flash", "otm", "cleanup", "export", "connect", "log", "import_apply"):
            self.assertIn(self.ask("POST", "/api/" + name, json.dumps({"key": self.key, "text": "x"}))[0], (403, 404), name)
        for path in ("/api/log", "/../app.py", "/%2e%2e/app.py", "/tiles/1/1/1.png", "/einstellungen.json"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)
        self.assertEqual(self.ask("POST", "/api/search", "{}", {"X-V2X": "0"})[0], 403)
        self.assertEqual(self.ask("POST", "/api/search", "x" * 5000)[0], 403)
        self.assertIn(self.key, self.a.store.all)

    def test_port_taken(self):
        with socket.create_server(("0.0.0.0", 0)) as s:
            b = app.App("demo")
            try:
                with self.assertRaisesRegex(ValueError, "schon belegt"):
                    b.act("settings", {"web": True, "web_port": s.getsockname()[1]})
                self.assertRaises(ValueError, b.act, "settings", {"web_port": 70000})
            finally:
                b.close()


class Fenster(unittest.TestCase):
    """Das Programm darf nur enden, wenn das Fenster wirklich zu ist (0.3.1 beendete sich bei verdecktem Fenster)"""

    class Kern:
        windows, opened, bye, asked = 1, True, 0.0, 0.0

    def warte(self, k, running, secs):
        r = []
        t = threading.Thread(target=lambda: r.append(M.wait_closed(k, lambda: running, 0.0002)), daemon=True)
        t.start()
        t.join(secs)
        return r

    def test_verdeckt_bleibt_an(self):
        k = self.Kern()                             # keine Anfragen, Startprozess weg, Verbindung steht
        self.assertEqual(self.warte(k, False, 2), [])
        k.windows, k.bye = 0, 1.0
        time.sleep(0.5)

    def test_enden(self):
        k = self.Kern()
        k.windows, k.bye = 0, 1.0
        self.assertEqual(self.warte(k, True, 5), ["Fenster geschlossen"])
        k.bye = 0.0
        self.assertEqual(self.warte(k, False, 5), ["Browser beendet"])
        self.assertEqual(self.warte(k, True, 5), ["Fenster seit 15 Minuten weg"])
        k.opened = False
        self.assertEqual(self.warte(k, True, 5), ["Fenster ging nicht auf"])

    def test_verbindung(self):
        import http.client
        from v2xprobe import app, server
        a = app.App("demo")
        srv, url = server.serve(a)
        try:
            def weg(k):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_port)
                c.request("GET", "/api/alive", headers={"Cookie": k})
                return c, c.getresponse()
            c, r = weg("")
            self.assertEqual((r.status, a.windows), (403, 0))
            c, r = weg("v2x=" + url.split("k=")[1])
            self.assertEqual((r.status, a.windows, a.opened), (200, 1, True))
            r.close(); c.close()
            for _ in range(50):
                if not a.windows:
                    break
                time.sleep(0.1)
            self.assertEqual(a.windows, 0)
        finally:
            srv.shutdown(); srv.server_close(); a.close()

    def test_protokoll(self):
        with tempfile.TemporaryDirectory() as d:
            import faulthandler
            try:
                p = M.Protocol(d); self.assertFalse(p.crashed)
                p = M.Protocol(d); self.assertTrue(p.crashed); p.line("Ende: Test")
                p = M.Protocol(d); self.assertFalse(p.crashed)
            finally:
                faulthandler.disable()


class Anzeige(unittest.TestCase):
    def test_systeme(self):
        g = gnss.Gnss()
        for b in ("GPGGA,120000.00,5333.6042,N,00959.3532,E,2,09,0.9,17.0,M,45.0,M,,", "GPGSA,A,3,04,05,09,12,17,19,25,,,,,,1.8,0.9,1.5",
                  "GLGSA,A,3,70,71,,,,,,,,,,,1.8,0.9,1.5"):
            g._take(gnss.nmea(sentence(b).decode()), "COM5")
        self.assertEqual(g.systems(), {"GPS": 7, "GLONASS": 2, "SBAS": 1})
        self.assertEqual((g.state, g.pos["sats"]), ("da", 9))
        self.assertEqual(g.systems(time.time() + 10), {})
        n = gnss.nmea(sentence("GNGSA,A,3,02,07,,,,,,,,,,,1.8,0.9,1.5,3").decode())      # NMEA 4.10 mit Systemkennung
        self.assertEqual(n["used"], {"Galileo": 2})
        n = gnss.nmea(sentence("GNGSA,A,3,02,70,,,,,,,,,,,1.8,0.9,1.5").decode())        # aeltere Empfaenger: nach Nummern
        self.assertEqual(n["used"], {"GPS": 1, "GLONASS": 1})

    def test_last(self):
        from v2xprobe.system import Load
        x = Load()
        time.sleep(0.4)
        x.measure()
        self.assertTrue(0 <= x.info["cpu"] <= 100 and 0 < x.info["own_ram"] < x.info["ram"] <= x.info["ram_all"])


if __name__ == "__main__":
    unittest.main()

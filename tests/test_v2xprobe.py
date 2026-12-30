# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""python3 -m unittest discover tests"""
import ast
import http.client
import io
import json
import os
import pty
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tty
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from v2xprobe import app, decode, demo, lang, links, patterns, server, store, wire  # noqa: E402


def feed(s, w, t0, a, b):
    for i in range(a, b):
        for raw, r in w.step(i, t0 + i):
            s.add(decode.decode(raw), t0 + i, r)
        s.tick(t0 + i)


def car(st, lat, lon, v=10.0, h=0.0, mac=None, typ=5, dim=(4.3, 1.8), **k):
    return dict(decode.decode(demo.frame(mac or "02:00:00:00:%02x:%02x" % (st >> 8 & 255, st & 255), demo.cam(
        st, typ, lat, lon, v, h, *dim, **k), 2001, lat, lon, v, h)))


class Wire(unittest.TestCase):
    def test_split_noise_crc(self):
        a, b = wire.seal(1, b"\1\0\2\0\xc8\x0bABC"), wire.seal(2, b'{"rx":5}')
        bad = bytearray(a)
        bad[8] ^= 1
        p, got = wire.Parser(), []
        for x in b"xxV" + a + bytes(bad) + b"V2V2" + b + a:
            got += p.feed(bytes([x]))
        self.assertEqual([k for k, _ in got], [1, 2, 1])
        self.assertEqual(p.bad, 1)
        self.assertEqual(wire.frame(got[0][1]), (1, 0.002, -56, b"ABC"))

    def test_same_as_firmware(self):
        """seal() aus der Firmware auf diesem Rechner uebersetzen und vergleichen"""
        if not shutil.which("cc"):
            self.skipTest("kein C-Uebersetzer")
        src = open(os.path.join(os.path.dirname(__file__), "..", "firmware", "main", "main.c")).read()
        part = src[src.index("static uint16_t crc16"):src.index("static bool link_send")]
        with tempfile.TemporaryDirectory() as d:
            with open(d + "/t.c", "w") as f:
                f.write("#include <stdint.h>\n#include <stdio.h>\n#include <string.h>\n#define PKT_OVERHEAD 7\n" + part +
                        'int main(){static uint8_t o[900];for(int i=0;i<700;i++)o[5+i]=i*7;'
                        'size_t n=seal(o,1,700);fwrite(o,1,n,stdout);}')
            subprocess.run(["cc", "-o", d + "/t", d + "/t.c"], check=True)
            out = subprocess.run([d + "/t"], capture_output=True, check=True).stdout
        self.assertEqual(out, wire.seal(1, bytes(i * 7 & 255 for i in range(700))))


class Decode(unittest.TestCase):
    def test_fields(self):
        m = car(77, 48.2, 16.4, 13.9, 271.5, typ=11, dim=(35.5, 2.4), role="publicTransport", line=31)
        for k, v in dict(station=77, type=11, speed=13.9, heading=271.5, length=35.5, width=2.4, line=31).items():
            self.assertEqual(m[k], v)

    def test_garbage_never_crashes(self):
        import random
        r, good = random.Random(1), [f for i in range(6) for f, _ in demo.World().step(i, 1.7e9 + i)]
        for _ in range(4000):
            b = bytearray(r.choice(good))
            for _ in range(r.randrange(1, 6)):
                b[r.randrange(len(b))] = r.randrange(256)
            try:
                decode.decode(bytes(b[:r.randrange(len(b) + 1)] if r.random() < .3 else b))
            except decode.NotIts:
                pass

    def test_certificate_id(self):
        """volles Zertifikat und Kurzkennung muessen zum selben Auto passen"""
        x = [decode.decode(demo.frame("02:00:00:00:00:01", demo.cam(5, 5, 48.2, 16.4, 1, 0, 4.3, 1.8), 2001, 48.2, 16.4,
                                      cert=("a", demo.VW), full_cert=f)) for f in (True, False)]
        self.assertEqual(x[0]["issuer"], demo.VW)
        self.assertEqual(x[0]["cert"], x[1]["cert"])

    def test_against_wireshark(self):
        if not shutil.which("tshark"):
            self.skipTest("tshark fehlt")
        w, t0, fr = demo.World(), 1798300000.0, []
        for i in range(70):
            fr += [(t0 + i, f) for f, _ in w.step(i, t0 + i)]
        with tempfile.TemporaryDirectory() as d:
            demo.write_pcap(d + "/x.pcap", fr)
            out = subprocess.run(["tshark", "-r", d + "/x.pcap", "-T", "json"], capture_output=True).stdout

        def pairs(p):
            r = {}
            for k, v in p:
                r.setdefault(k, []).append(v)
            return r

        def find(o, name):
            if isinstance(o, dict):
                for k, vs in o.items():
                    for v in vs:
                        if k == name:
                            yield v
                        yield from find(v, name)
        rows = json.loads(out, object_pairs_hook=pairs)
        self.assertEqual(len(rows), len(fr))
        n = 0
        for row, (_, f) in zip(rows, fr):
            self.assertFalse(list(find(row, "_ws.malformed")))
            m = decode.decode(f)
            self.assertNotIn("undecoded", m)
            if m["msg"] == "CAM":
                g = lambda k: int(next(find(row, k)))
                self.assertEqual(g("its.stationId"), m["station"])
                self.assertAlmostEqual(g("its.latitude") / 1e7, m["lat"], 7)
                self.assertAlmostEqual(g("its.longitude") / 1e7, m["lon"], 7)
                self.assertAlmostEqual(g("its.speedValue") / 100, m["speed"], 2)
                self.assertAlmostEqual(g("its.vehicleLengthValue") / 10, m["length"], 1)
                n += 1
            if m["msg"] == "SPATEM":
                ev = {3: "rot", 4: "rotgelb", 6: "gruen", 8: "gelb"}
                self.assertEqual([ev[int(x)] for x in find(row, "dsrc.eventState")],
                                 [x["s"] for x in m["lights"][0]["groups"].values()])
        self.assertGreater(n, 300)


class Kontakte(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.s = store.Store(self.d, "a1")
        self.t = time.time() - 3600

    def tearDown(self):
        shutil.rmtree(self.d)

    def drive(self, st, a, b, x0=0.0, lon=16.4, **k):
        """faehrt mit 10 m/s nach Norden"""
        for i in range(a, b):
            self.s.add(car(st, 48.2 + (x0 + i * 10) / 111320, lon, **k), self.t + i, -70)
            self.s.tick(self.t + i)

    def cars(self):
        return [c for c in self.s.all.values() if c.group == "auto"]

    def test_identity_change_is_linked(self):
        self.drive(1, 0, 20)
        self.drive(2, 20, 40)
        c, = self.cars()
        self.assertEqual([i["id"] for i in c.ids], [1, 2])
        self.assertEqual(c.meets, 1)
        self.assertGreater(c.track[-1][0] - c.track[0][0], 35)
        k = self.s.split(c.key)
        self.assertEqual(len(self.cars()), 2)
        self.assertEqual(self.s.all[k].ids[0]["id"], 2)
        self.drive(2, 40, 45)
        self.assertEqual(len(self.cars()), 2)

    def test_two_cars_side_by_side_stay_two(self):
        self.drive(1, 0, 20)
        for i in range(20, 30):                     # zweites taucht daneben auf, erstes sendet weiter
            for st in (2, 1):
                self.s.add(car(st, 48.2 + i * 10 / 111320, 16.4), self.t + i + st * .1, -70)
            self.s.tick(self.t + i)
        self.assertEqual(len(self.cars()), 2)

    def test_other_size_direction_place_not_linked(self):
        for k in ({"dim": (4.6, 1.9)}, {"h": 180.0}, {"x0": 60.0}):
            self.s.all.clear()
            self.s.by_station.clear()
            self.drive(1, 0, 20)
            self.drive(2, 20, 26, **k)
            self.assertEqual(len(self.cars()), 2, k)

    def test_ambiguous_not_linked(self):
        for i in range(5):
            for st in (1, 3):
                self.s.add(car(st, 48.2 + i * 10 / 111320, 16.4), self.t + i, -70)
            self.s.tick(self.t + i)
        self.s.add(car(2, 48.2 + 50 / 111320, 16.4), self.t + 5, -70)
        self.s.tick(self.t + 9)
        self.assertEqual(len(self.cars()), 3)

    def test_cars_not_recognised_later_but_trams_are(self):
        self.drive(1, 0, 3)
        self.drive(1, 1000, 1003)
        self.assertEqual(len(self.cars()), 2)
        for a in (0, 1000):
            self.drive(9, a, a + 3, typ=11, dim=(35.5, 2.4))
        tram, = [c for c in self.s.all.values() if c.kind == "Straßenbahn"]
        self.assertEqual(tram.meets, 2)

    def test_grey_and_track_window(self):
        self.drive(1, 0, 10)
        now = self.t + 9
        self.assertTrue(self.s.live(now + 299)[0]["fresh"])
        self.assertFalse(self.s.live(now + 301)[0]["fresh"])
        c, = self.cars()
        for i in range(0, 9000, 60):
            c.last = self.t + 9 + i
            self.s.add(car(1, 48.2 + i / 111320, 16.4), self.t + 10 + i, -70)
        self.assertLessEqual(c.track[-1][0] - c.track[0][0], 7200)

    def test_roundtrip_comment_and_formula(self):
        feed(self.s, demo.World(), self.t, 0, 80)
        k = self.cars()[0].key
        self.s.comment(k, '=HYPERLINK("x"); "Zitat", Umlaut ä')
        z = store.Store(self.d, "a1")
        self.assertEqual({k: c.row() for k, c in z.all.items()}, {k: c.row() for k, c in self.s.all.items()})
        self.assertIn("\"'=HYPERLINK", open(self.s.path, encoding="utf-8").read())
        self.assertEqual(z.search("zitat umlaut")[0], 1)

    def test_import_twice_counts_once(self):
        feed(self.s, demo.World(), self.t, 0, 40)
        text = open(self.s.path, encoding="utf-8").read() if self.s.save(True) is None else ""
        with tempfile.TemporaryDirectory() as d:
            o = store.Store(d, "b2")
            for _ in range(2):
                cs, info = o.import_check(text + "murks,,,\n")
                self.assertEqual(info["bad_n"], 1)
                o.import_apply(cs)
            self.assertEqual({k: c.meets for k, c in o.all.items()}, {k: c.meets for k, c in self.s.all.items()})
            self.assertEqual(sum(o.hours.values()), sum(self.s.hours.values()))
        with self.assertRaises(ValueError):
            store.read_csv(io.StringIO("a;b\n1;2"))

    def test_cleanup_archive_and_stats(self):
        feed(self.s, demo.World(), self.t, 0, 40)
        before = self.s.stats()
        n = len(self.cars())
        self.s.comment(self.cars()[0].key, "behalten")
        later = self.t + 20 * 86400
        r = self.s.cleanup(14, {"auto"}, True, "zaehlen", later)
        self.assertEqual((r["hit"], r["kept"], len(self.cars())), (n - 1, 1, n))
        r = self.s.cleanup(14, {"auto"}, True, "sichern", later)
        self.assertEqual(len(self.cars()), 1)
        self.assertEqual(len(store.read_csv(open(r["file"], encoding="utf-8"))[0]), n - 1)
        self.assertEqual({k["id"]: k["n"] for k in before["kinds"]}, {k["id"]: k["n"] for k in self.s.stats()["kinds"]})
        self.assertEqual(sum(x["n"] for x in patterns.table(self.s.all.values(), self.s.old_patterns, patterns.DEFAULT, {})), n)

    def test_broken_file_is_kept(self):
        with open(self.s.path, "w") as f:
            f.write("kaputt\n\x00")
        z = store.Store(self.d, "a1")
        self.assertTrue(z.warning)
        self.assertTrue([f for f in os.listdir(self.d) if "beschaedigt" in f])

    def test_speed(self):
        w = demo.World()
        fr = [(decode.decode(f), r) for i in range(50) for f, r in w.step(i, self.t + i)]
        t = time.perf_counter()
        for m, r in fr:
            self.s.add(m, self.t, r)
        self.assertLess((time.perf_counter() - t) / len(fr), .002)


class Geraet(unittest.TestCase):
    def test_usb_link(self):
        """nachgebauter Empfaenger an einem Pseudo-Anschluss"""
        a, b = pty.openpty()
        tty.setraw(a)
        tty.setraw(b)
        got, name, seen = [], os.ttyname(b), bytearray()

        def dev():
            raw, n = demo.World().step(0, time.time())[0][0], 0
            try:
                while True:
                    seen.extend(os.read(a, 100))
                    n += 1
                    os.write(a, wire.seal(2, b'{"v":"0.1.0","id":"aabbccddeeff","listen":990}') + b"Muell"
                             + wire.seal(1, bytes([n, 0, 5, 0, 0xc0, 11]) + raw))
            except OSError:
                pass
        threading.Thread(target=dev, daemon=True).start()
        with mock.patch.object(links, "usb_ports", lambda: [{"port": name, "data": True, "name": ""}]):
            li = links.Link(lambda *x: got.append(x))
            li.start("usb")
            time.sleep(3)
            self.assertEqual(li.state, "da")
            li.send("P3")
            time.sleep(.6)
            li.stop()
            with self.assertRaises(ValueError):
                li.send("P3")
        self.assertTrue(got)
        self.assertEqual(got[0][2], -64)
        self.assertIn(b"V2:S\n", bytes(seen))
        self.assertIn(b"V2:P3\n", bytes(seen))
        time.sleep(.2)
        self.assertIn(b"V2:Q\n", bytes(seen))
        decode.decode(got[0][0])

    @unittest.skipUnless(shutil.which("mosquitto"), "mosquitto fehlt")
    def test_uplink(self):
        import paho.mqtt.client as mqtt
        from v2xprobe.otm import Uplink
        p = subprocess.Popen(["mosquitto", "-p", "18831"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(1)
            kw = {"callback_api_version": mqtt.CallbackAPIVersion.VERSION2} if hasattr(mqtt, "CallbackAPIVersion") else {}
            c, got = mqtt.Client(**kw), []
            c.on_message = lambda *x: got.append((x[2].topic, x[2].payload))
            c.connect("127.0.0.1", 18831)
            c.subscribe("its/#")
            c.loop_start()
            u = Uplink()
            u.start("aabbccddeeff", "127.0.0.1", 18831, False)
            for _ in range(30):
                time.sleep(.1)
                if u.acked:
                    break
            self.assertTrue(u.acked)
            u.push(b"\x88roh", time.time())
            u.push(b"alt", time.time() - 60)
            u.where, u.placed_t = (lambda: (48.2171, 16.3924)), 0
            u.move()
            u.move()                            # unveraendert: nicht noch einmal
            time.sleep(.5)
            u.stop()
            time.sleep(.5)
            c.loop_stop()
        finally:
            p.terminate()
            p.wait()
        t = [x for x in got if x[0].endswith("packet")]
        self.assertEqual(t, [("its/aabbccddeeff/packet", b"\x88roh")])
        self.assertEqual([x[1] for x in got if x[0].endswith("status")], [b"online", b"offline"])
        info = [json.loads(x[1]) for x in got if x[0].endswith("info")]
        self.assertEqual([(i["emac"], i.get("lat"), i.get("lon")) for i in info],
                         [("aa:bb:cc:dd:ee:ff", None, None), ("aa:bb:cc:dd:ee:ff", 48.2171, 16.3924)])


    def test_uplink_errors(self):
        from v2xprobe.otm import Uplink
        for host, port, word in (("127.0.0.1", 18999, "lehnt Verbindungen"), ("gibt.es.nicht.invalid", 8883, "nicht gefunden")):
            said = []
            u = Uplink(lambda k, t: said.append((k, t)))
            u.start("aabbccddeeff", host, port)
            time.sleep(3)
            self.assertIn(word, u.why)
            self.assertEqual(u.text, "Keine Verbindung")
            self.assertEqual(len(said), 1)          # Wiederholungen bleiben still
            u.stop()
            self.assertEqual(u.why, "")


class Sprache(unittest.TestCase):
    def test_detect(self):
        for want, env in (("de", {"LANG": "de_AT.UTF-8"}), ("fr", {"LANG": "fr_FR.UTF-8"}), ("en", {"LANG": "it_IT.UTF-8"}),
                          ("en", {}), ("en", {"LANG": "C.UTF-8", "LANGUAGE": "de"}), ("fr", {"LANG": "de_AT.UTF-8", "LC_ALL": "fr_CA"}),
                          ("en", {"LANG": "de_AT.UTF-8", "LANGUAGE": "en_GB:de"}), ("de", {"LANG": "it_IT.UTF-8", "LANGUAGE": "it:de:en"})):
            self.assertEqual(lang.detect(env), want, env)

    def test_translate(self):
        self.assertEqual(lang.tr("Ampel Praterstraße", "en"), "Traffic light Praterstraße")
        self.assertEqual(lang.tr("Straßenbahn Linie 5", "fr"), "Tramway ligne 5")
        self.assertEqual(lang.tr("Ampel X", "de"), "Ampel X")
        self.assertEqual(lang.tr("OpenTrafficMap: x.org nicht gefunden. Internetverbindung und DNS prüfen.", "en"),
                         "OpenTrafficMap: x.org not found. Check your internet connection and DNS.")

    def test_complete(self):
        """Jeder sichtbare Text muss in der Tabelle stehen, mit gleich vielen Platzhaltern."""
        t = lang.table()
        for part in ("ui", "dienst"):
            for k, v in t[part].items():
                self.assertEqual([x.count("{}") for x in v], [k.count("{}")] * 2, k)
                self.assertTrue(all(v), k)
        with open(os.path.join(app.HERE, "web", "app.js"), encoding="utf-8") as f:
            js = f.read()

        def text(p):                            # Vorlage ab p: Schluessel und Ende
            key = ""
            while js[p] != "`":
                if js[p:p + 2] == "${":
                    deep, p, key = 1, p + 2, key + "{}"
                    while deep:
                        if js[p] == "`":
                            p = text(p + 1)[1]
                        deep += {"{": 1, "}": -1}.get(js[p], 0)
                        p += 1
                else:
                    key, p = key + js[p], p + 1
            return key, p
        keys = {text(m.end())[0] for m in re.finditer(r"\bT`", js)}
        with open(os.path.join(app.HERE, "web", "index.html"), encoding="utf-8") as f:
            html = f.read()
        keys |= set(re.findall(r"data-t>([^<]+)<", html)) | set(re.findall(r'data-ta aria-label="([^"]+)"', html))
        self.assertGreater(len(keys), 230)
        self.assertEqual(sorted(keys - set(t["ui"])), [])
        self.assertEqual(sorted(set(t["ui"]) - keys), [])
        words = set(store.KINDS.values()) | set(store.GROUP_NAMES.values()) | set(decode.CAUSES.values()) \
            | set(decode.ROLES.values()) | set(patterns.FEATURES.values())
        self.assertEqual(sorted(words - set(t["dienst"])), [])

    def test_messages(self):
        """Meldungen aus dem Quelltext der uebrigen Teile"""
        miss = []
        for n in ("links", "otm", "app", "store", "server", "demo", "gnss", "public"):
            with open(os.path.join(app.HERE, n + ".py"), encoding="utf-8") as f:
                tree = ast.parse(f.read())
            for c in ast.walk(tree):
                if isinstance(c, ast.Call):
                    name = getattr(c.func, "attr", getattr(c.func, "id", ""))
                    if name not in ("ValueError", "_set", "log", "trouble"):
                        continue
                    for s in ast.walk(c):
                        if isinstance(s, ast.Constant) and isinstance(s.value, str) and re.search("[a-zäöü]{4}", s.value) \
                                and s.value not in ("fehler", "info", "paket", "fremd", "sucht", "utf-8", "replace", "OpenTrafficMap: "):
                            if lang.tr(re.sub("%[sd]", "7", s.value), "en") == re.sub("%[sd]", "7", s.value):
                                miss.append((n, s.value))
        self.assertEqual(miss, [])

    def test_search(self):
        a = app.App("demo")
        try:
            a.act("settings", {"lang": "en"})
            with a.store.lock:
                c = a.store._get("K:1-1", "Ampel", time.time())
                c.lat, c.lon = 48.2, 16.4
            n = a.store.search("ampel")[0]
            self.assertGreaterEqual(n, 1)
            self.assertEqual(a.store.search("traffic light")[0], n)
            self.assertEqual(a.act("options", {})["lang"], "en")
        finally:
            a.close()


class Dienst(unittest.TestCase):
    def test_node_name(self):
        a = app.App("demo")
        try:
            got = []
            a.uplink.start = lambda n, mac="": got.append((n, mac))
            a.save_settings = lambda: None
            a.uplink.on = True
            a.settings.update(node="aabbccddeeff", node_name="")
            a.act("node_name", {"name": " node789 "})
            a.act("node_name", {"name": ""})
            self.assertEqual(got, [("node789", "aabbccddeeff"), ("aabbccddeeff", "aabbccddeeff")])
            for bad in ("a/b", "a.b", "a+", "Ä", "x" * 41):
                self.assertRaises(ValueError, a.act, "node_name", {"name": bad})
            a.uplink.on = False
        finally:
            a.close()

    def test_access(self):
        a = app.App("demo")
        try:
            srv, url = server.serve(a)
            port, key = srv.server_port, url.split("=")[1]

            def ask(method, path, **h):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                c.request(method, path, "{}" if method == "POST" else None, h)
                r = c.getresponse()
                return r.status, r.read()
            self.assertEqual(ask("GET", "/api/state")[0], 403)
            self.assertEqual(ask("GET", "/?k=falsch")[0], 403)
            ok = {"Cookie": "v2x=" + key}
            self.assertEqual(ask("GET", "/api/state", **ok)[0], 200)
            self.assertEqual(ask("GET", "/api/state", Host="boese.example", **ok)[0], 403)
            self.assertEqual(ask("POST", "/api/search", **ok)[0], 403)
            self.assertEqual(ask("POST", "/api/search", **{"X-V2X": "1"}, **ok)[0], 200)
            self.assertEqual(ask("GET", "/../store.py", **ok)[0], 404)
            time.sleep(1.5)
            rows = json.loads(ask("GET", "/api/log?0", **ok)[1])
            self.assertTrue([r for r in rows if r[2] == "paket" and "SPATEM" in r[3]])
            last = rows[-1][0]
            self.assertTrue(all(r[0] > last for r in json.loads(ask("GET", "/api/log?%d" % last, **ok)[1])))
            self.assertEqual(ask("GET", "/api/log?x", **ok)[0], 400)
            self.assertEqual(ask("GET", "/api/log")[0], 403)
            self.assertEqual(ask("POST", "/api/otm", **{"X-V2X": "1"}, **ok)[0], 400)
        finally:
            a.close()
            shutil.rmtree(a.folder)


if __name__ == "__main__":
    unittest.main()

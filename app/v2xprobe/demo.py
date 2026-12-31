# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Beispielverkehr rund um den Bahnhof Dammtor in Hamburg: echte, vollstaendig kodierte Pakete zum Ausprobieren
ohne Empfaenger (v2x-probe --demo) und fuer die Tests. Kreuzungen und Strassen
gibt es wirklich (Lage nach OpenStreetMap), Verkehr, Ampelphasen und Kennungen sind frei erfunden."""
import functools
import hashlib
import math
import random
import struct
import time

from . import decode as D

from pycrate_asn1dir import ITS_IEEE1609_2      # nur zum Erzeugen; der Empfang liest die Huelle selbst

_SEC = ITS_IEEE1609_2.Ieee1609Dot2.Ieee1609Dot2Data
_CERT = ITS_IEEE1609_2.Ieee1609Dot2.Certificate

TAI_2004 = 1072915200 - 5           # Zeitrechnung von C-ITS: TAI ab 2004, derzeit 5 s Vorsprung
_CERT_PSID = {1: 37, 2: 36, 4: 137, 5: 138, 9: 140}


def _cert(name, issuer):
    h = hashlib.sha256(name.encode()).digest()
    return {"version": 3, "type": "explicit", "issuer": ("sha256AndDigest", bytes.fromhex(issuer)),
            "toBeSigned": {"id": ("none", 0), "cracaId": b"\0\0\0", "crlSeries": 0,
                           "validityPeriod": {"start": 700000000, "duration": ("hours", 168)},
                           "appPermissions": [{"psid": 36}],
                           "verifyKeyIndicator": ("verificationKey", ("ecdsaNistP256", ("compressed-y-0", h)))},
            "signature": ("ecdsaNistP256Signature", {"rSig": ("x-only", h), "sSig": h})}


def _alone(fn):
    """nicht gleichzeitig mit dem Dekoder, beide benutzen dieselben Bausteine"""
    @functools.wraps(fn)
    def run(*a, **k):
        with D.LOCK:
            return fn(*a, **k)
    return run


@_alone
def frame(mac, its, port, lat, lon, speed=0.0, heading=0.0, gn_type=5, cert=None, full_cert=False,
          area=None, now=None):
    """ITS-Nachricht in BTP-B, GeoNetworking, ggf. Signaturhuelle und 802.11 verpacken"""
    now = time.time() if now is None else now
    macb = bytes.fromhex(mac.replace(":", ""))
    tst = int((now - TAI_2004) * 1000) & 0xFFFFFFFF
    lpv = (bytes([0x80 | gn_type << 2, 0]) + macb + struct.pack(">Iii", tst, round(lat * 1e7), round(lon * 1e7))
           + struct.pack(">HH", 0x8000 | round(speed * 100) & 0x7FFF, round(heading * 10) % 3600))
    btp = struct.pack(">HH", port, 0) + its
    if area:
        ext = struct.pack(">HH", 1, 0) + lpv + struct.pack(">iiHHHH", round(lat * 1e7), round(lon * 1e7), area, 0, 0, 0)
        ht = 0x40
    else:
        ext, ht = lpv + b"\0" * 4, 0x50
    inner = struct.pack(">BBBBHBB", 0x20, ht, 2, 0x80, len(btp), 1, 0) + ext + btp
    nh = 1
    if cert:
        c = _cert(*cert)
        _CERT.set_val(c)
        dig = hashlib.sha256(_CERT.to_coer()).digest()
        _SEC.set_val({"protocolVersion": 3, "content": ("signedData", {
            "hashId": "sha256",
            "tbsData": {"payload": {"data": {"protocolVersion": 3, "content": ("unsecuredData", inner)}},
                        "headerInfo": {"psid": _CERT_PSID.get(its[1], 36),
                                       "generationTime": int((now - TAI_2004) * 1e6)}},
            "signer": ("certificate", [c]) if full_cert else ("digest", dig[-8:]),
            "signature": ("ecdsaNistP256Signature", {"rSig": ("x-only", dig), "sSig": dig})})})
        inner, nh = _SEC.to_coer(), 2
    gn = bytes([0x10 | nh, 0, 0x1A, 1 if not area else 3]) + inner
    return (b"\x88\x00\x00\x00" + b"\xff" * 6 + macb + b"\xff" * 6 + b"\0\0\x23\x00"
            + b"\xaa\xaa\x03\0\0\0\x89\x47" + gn)


def _hdr(mid, station, ver=2):
    return {"protocolVersion": ver, "messageID": mid, "stationID": station}


def _ref(lat, lon):
    return {"latitude": round(lat * 1e7), "longitude": round(lon * 1e7),
            "positionConfidenceEllipse": {"semiMajorConfidence": 100, "semiMinorConfidence": 100,
                                          "semiMajorOrientation": 0},
            "altitude": {"altitudeValue": 16000, "altitudeConfidence": "alt-005-00"}}


@_alone
def cam(station, typ, lat, lon, speed, heading, length, width, role=None, line=None, siren=None, now=None):
    now = time.time() if now is None else now
    p = {"basicContainer": {"stationType": typ, "referencePosition": _ref(lat, lon)},
         "highFrequencyContainer": ("basicVehicleContainerHighFrequency", {
             "heading": {"headingValue": round(heading * 10) % 3600, "headingConfidence": 10},
             "speed": {"speedValue": round(speed * 100), "speedConfidence": 50}, "driveDirection": "forward",
             "vehicleLength": {"vehicleLengthValue": round(length * 10),
                               "vehicleLengthConfidenceIndication": "noTrailerPresent"},
             "vehicleWidth": round(width * 10),
             "longitudinalAcceleration": {"longitudinalAccelerationValue": 0, "longitudinalAccelerationConfidence": 10},
             "curvature": {"curvatureValue": 0, "curvatureConfidence": "unavailable"},
             "curvatureCalculationMode": "yawRateUsed",
             "yawRate": {"yawRateValue": 0, "yawRateConfidence": "unavailable"}})}
    if role:
        p["lowFrequencyContainer"] = ("basicVehicleContainerLowFrequency", {
            "vehicleRole": role, "exteriorLights": (0, 8), "pathHistory": []})
    if line is not None:
        n = [int(c) for c in "%03d" % line]
        t = bytes([0x91, 0x06, 0, 0, n[0], n[1] << 4 | n[2], 0x07, 0x12, 0x30])
        p["specialVehicleContainer"] = ("publicTransportContainer", {
            "embarkationStatus": speed < 0.5, "ptActivation": {"ptActivationType": 1, "ptActivationData": t}})
    elif siren is not None:
        p["specialVehicleContainer"] = ("emergencyContainer", {"lightBarSirenInUse": (3 if siren else 0, 2)})
    pdu = D._PDU[2]
    pdu.set_val({"header": _hdr(2, station), "cam": {
        "generationDeltaTime": int((now - TAI_2004) * 1000) % 65536, "camParameters": p}})
    return pdu.to_uper()


@_alone
def denm(station, seq, lat, lon, cause, sub=0, ended=False, now=None):
    now = time.time() if now is None else now
    t = int((now - TAI_2004) * 1000)
    g = {"actionID": {"originatingStationID": station, "sequenceNumber": seq}, "detectionTime": t,
         "referenceTime": t, "eventPosition": _ref(lat, lon), "validityDuration": 600, "stationType": 15}
    d = {"management": g}
    if ended:
        g["termination"] = "isCancellation"
    else:
        d["situation"] = {"informationQuality": 3, "eventType": {"causeCode": cause, "subCauseCode": sub}}
    pdu = D._PDU[1]
    pdu.set_val({"header": _hdr(1, station), "denm": d})
    return pdu.to_uper()


@_alone
def spatem(station, iid, name, groups, now):
    """groups: Signalgruppe -> (Zustand, Restzeit in s)"""
    def mark(rest):
        return min(36000, round(((now % 3600) + rest) % 3600 * 10))
    pdu = D._PDU[4]
    pdu.set_val({"header": _hdr(4, station), "spat": {"intersections": [{
        "name": name, "id": {"region": 49, "id": iid}, "revision": 1, "status": (0, 16),
        "moy": 0, "timeStamp": int(now % 60 * 1000),
        "states": [{"signalGroup": g, "state-time-speed": [
            {"eventState": s, "timing": {"minEndTime": mark(r), "maxEndTime": mark(r), "likelyTime": mark(r),
                                         "confidence": 15}}]} for g, (s, r) in groups.items()]}]}})
    return pdu.to_uper()


@_alone
def mapem(station, iid, name, lat, lon, turn, rev=1):
    """Vierarmige Kreuzung, um turn Grad gedreht; oder turn als Liste von vier Armen im Uhrzeigersinn, je
    (Richtung, halber Abstand der Fahrbahnen, Abstand der Haltelinie von der Mitte) oder None. Je Arm zwei Zufahrten (links; geradeaus und rechts), eine Ausfahrt
    und ein Schutzweg. Signalgruppen: 1 und 2 die beiden Achsen, 3 und 4 deren Linksabbieger, 5 und 6 Schutzwege."""
    out = []

    def nodes(brg, side, a, b, bend=0.0):
        """Punkte von a bis b Meter vor der Mitte, side Meter rechts der Achse nach aussen gesehen"""
        r, pts = math.radians(brg), []
        for d, s in ((a, side), ((a + b) / 2, side + bend), (b, side + 3 * bend)):
            pts.append((round((math.sin(r) * d + math.cos(r) * s) * 100), round((math.cos(r) * d - math.sin(r) * s) * 100)))
        n = [pts[0]] + [(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts, pts[1:])]
        return ("nodes", [{"delta": ("node-XY6", {"x": x, "y": y})} for x, y in n])

    def lane(no, use, kind, geo, con=()):
        d = {"laneID": no, "laneAttributes": {"directionalUse": (use, 2), "sharedWith": (0, 10), "laneType": kind}, "nodeList": geo}
        if con:
            d["connectsTo"] = [{"connectingLane": {"lane": to}, "signalGroup": g} for to, g in con]
        out.append(d)
    car = ("vehicle", (0, 8))
    for arm in range(4):
        if not isinstance(turn, (int, float)):
            if not turn[arm]:
                continue
            brg, gap, stop = turn[arm]
        else:
            brg, gap, stop = turn + 90 * arm, 0, 13
        ax, base = arm % 2, 10 * arm
        def con(*ways):                             # nur zu Armen, die es gibt
            return [(exit_[k], g) for k, g in ways if isinstance(turn, (int, float)) or turn[(arm + k) % 4]]
        exit_ = [10 * ((arm + k) % 4) + 13 for k in range(4)]       # Ausfahrten: selbst, naechster Arm im Uhrzeigersinn ...
        lane(base + 11, 2, car, nodes(brg, -1.75 - gap, stop, stop + 42, 0.2), con((1, 3 + ax)))
        lane(base + 12, 2, car, nodes(brg, -5.0 - gap, stop, stop + 42, 0.2), con((2, 1 + ax), (3, 1 + ax)))
        lane(base + 13, 1, car, nodes(brg, 2.5 + gap, stop, stop + 42, 0.2))
        r = math.radians(brg)
        ends = [(round((math.sin(r) * (stop - 3) + math.cos(r) * s) * 100), round((math.cos(r) * (stop - 3) - math.sin(r) * s) * 100)) for s in (-8 - gap, 6 + gap)]
        lane(base + 14, 3, ("crosswalk", (0, 16)), ("nodes", [
            {"delta": ("node-XY6", {"x": ends[0][0], "y": ends[0][1]})},
            {"delta": ("node-XY6", {"x": ends[1][0] - ends[0][0], "y": ends[1][1] - ends[0][1]})}]), [(base + 14, 5 + ax)])
    pdu = D._PDU[5]
    pdu.set_val({"header": _hdr(5, station), "map": {"msgIssueRevision": rev, "intersections": [{
        "name": name, "id": {"region": 49, "id": iid}, "revision": rev, "laneWidth": 325,
        "refPoint": {"lat": round(lat * 1e7), "long": round(lon * 1e7)}, "laneSet": out}]}})
    return pdu.to_uper()


# ---------------------------------------------------------------- kleine Verkehrswelt (Namen in ASCII, wie im Paket)

VW, OTHER = "4f1c9a2be07d6635", "a90b13c4d2e87f10"
LIGHTS = [("Stephansplatz", 1181, 53.55823, 9.98911, [(20, 5, 24), (103, 7, 22), (197, 5, 24), (268, 7, 22)]),
          ("Theodor-Heuss-Platz", 1187, 53.56059, 9.99069, [(50, 3, 26), (148, 3, 26), (206, 4, 26), (337, 9, 28)]),
          ("Rothenbaumchaussee", 1190, 53.56143, 9.98994, [(0, 2, 26), None, (152, 9, 28), (303, 6, 26)]),
          ("Grindelallee", 1176, 53.56401, 9.98461, [(330, 9, 28), None, (123, 8, 28), (279, 1, 26)])]
HOME = (53.56007, 9.98922)                 # vor dem Bahnhof Dammtor
W = {"st": (53.55823, 9.98911), "dk": (53.56059, 9.99069), "gr": (53.56401, 9.98461), "rb": (53.56143, 9.98994), "dd":
     (53.55908, 9.98964), "br": (53.55985, 9.99021), "es": (53.56214, 9.98869), "es2": (53.56323, 9.98642), "gn":
     (53.56634, 9.98234), "gn2": (53.56485, 9.98377), "bw": (53.56428, 9.98009), "bw2": (53.56416, 9.98261), "rn":
     (53.56252, 9.9898), "rn2": (53.56339, 9.98954), "rn3": (53.565, 9.98925), "mw": (53.5616, 9.99232), "mw2":
     (53.56248, 9.99367), "mw3": (53.56354, 9.99443), "al": (53.55974, 9.99134), "al2": (53.55919, 9.9922), "al3":
     (53.55872, 9.99349), "al4": (53.55822, 9.99601), "ss": (53.55755, 9.98872), "ss2": (53.55664, 9.98829), "gw":
     (53.55818, 9.98752), "gw2": (53.55801, 9.9858), "gw3": (53.55775, 9.98414), "gw4": (53.55746, 9.98298), "ep":
     (53.5581, 9.99072), "ep2": (53.5578, 9.99281), "ep3": (53.5574, 9.99527)}


def _dist(a, b):
    k = math.cos(math.radians(a[0]))
    return math.hypot((b[0] - a[0]) * 111320, (b[1] - a[1]) * 111320 * k)


def _aside(path, side):
    """Strecke um side Meter nach rechts versetzen: von der Strassenmitte auf die eigene Fahrbahn"""
    out, k = [], math.cos(math.radians(path[0][0]))
    for i, (lat, lon) in enumerate(path):
        a, b = path[max(0, i - 1)], path[min(len(path) - 1, i + 1)]
        h = math.atan2((b[1] - a[1]) * k, b[0] - a[0]) + math.pi / 2
        out.append((lat + math.cos(h) * side / 111320, lon + math.sin(h) * side / 111320 / k))
    return out


class Car:
    def __init__(self, rnd, typ, path, v, dim, issuer=VW, role=None, line=None, siren=None, change_at=None, start=0.0, side=7.0):
        self.rnd, self.typ, self.path, self.v, self.dim = rnd, typ, _aside([W[p] for p in path], side), v, dim
        self.issuer, self.role, self.line, self.siren = issuer, role, line, siren
        self.change_at, self.go = change_at, start
        self.new_id()

    def new_id(self):
        r = self.rnd
        self.station = r.randrange(1, 2**32)
        self.mac = ":".join("%02x" % x for x in [r.randrange(256) & 0xFC | 2] + [r.randrange(256) for _ in range(5)])
        self.cert = ("auto%d" % self.station, self.issuer)

    def at(self, t):
        """Ort, Richtung nach t Sekunden; None am Ende der Strecke"""
        d = (t - self.go) * self.v
        if d < 0:
            return None
        for a, b in zip(self.path, self.path[1:]):
            n = _dist(a, b)
            if d <= n:
                f = d / n
                k = math.cos(math.radians(a[0]))
                h = math.degrees(math.atan2((b[1] - a[1]) * k, b[0] - a[0])) % 360
                return a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f, h
            d -= n
        return None


class World:
    def __init__(self, seed=7):
        r = self.rnd = random.Random(seed)
        self.cars = [                               # Buslinie 5 faehrt wirklich hier, der Rest ist ausgedacht
            Car(r, 6, ["gn", "gn2", "gr", "es2", "es", "rb", "dk", "br", "dd", "st", "ss", "ss2"], 8, (18.7, 2.6), OTHER,
                "publicTransport", line=5, start=-70, side=0),
            Car(r, 6, ["ep3", "ep2", "ep", "st", "gw", "gw2", "gw3", "gw4"], 7, (12.0, 2.6), OTHER, "publicTransport", line=112,
                start=-45, change_at=35),
            Car(r, 5, ["al4", "al3", "al2", "al", "dk", "rb", "es", "es2", "gr", "gn2", "gn"], 13, (4.3, 1.8), start=-15),
            Car(r, 5, ["mw3", "mw2", "mw", "dk", "br", "dd", "st", "ss", "ss2"], 9, (4.6, 1.9), start=-25, change_at=60),
            Car(r, 5, ["bw", "bw2", "gr", "es2", "es", "rb", "dk", "al", "al2", "al3", "al4"], 11, (4.3, 1.9), start=-30),
            Car(r, 5, ["rn3", "rn2", "rn", "rb", "dk", "br", "dd", "st", "gw", "gw2", "gw3"], 8, (5.0, 1.9), start=-15),
            Car(r, 10, ["gw4", "gw3", "gw2", "gw", "st", "dd", "br", "dk", "mw", "mw2", "mw3"], 16, (7.2, 2.2), OTHER, "emergency",
                siren=True, start=20)]
        self.n = 0

    def step(self, t, now):
        """Alle Pakete dieser Sekunde als (Rahmen, Signalstaerke)"""
        out, r, self.n = [], self.rnd, self.n + 1
        for i, (name, iid, lat, lon, arms) in enumerate(LIGHTS):
            mac, st, cert = "00:0d:41:12:00:%02x" % (16 + i), 900000 + iid, ("ampel%d" % iid, OTHER)
            c = (now + i * 17) % 60
            go, stop, warn, soon = "protected-Movement-Allowed", "stop-And-Remain", "protected-clearance", "pre-Movement"

            def lamp(green, yellow, until):          # Gruen von green bis yellow, dann 3 s Gelb
                x = (c - green) % 60
                n = (yellow - green) % 60
                return (go, n - x) if x < n else (warn, n + 3 - x) if x < n + 3 else (soon, 60 - x) if x > 58 and until else (stop, 60 - x)
            groups = {1: lamp(0, 20, 1), 3: lamp(4, 20, 1), 2: lamp(30, 48, 1), 4: lamp(34, 48, 1), 5: lamp(30, 44, 0), 6: lamp(0, 16, 0)}
            out.append((frame(mac, spatem(st, iid, name, groups, now), 2004, lat, lon, gn_type=15, cert=cert,
                              full_cert=self.n % 3 == 0, now=now), -56 - 3 * i + r.randrange(-2, 3)))
            if self.n % 5 == 1:
                out.append((frame(mac, mapem(st, iid, name, lat, lon, arms), 2003, lat, lon, gn_type=15, cert=cert,
                                  now=now), -57 - 3 * i))
        for c in self.cars:
            if c.change_at is not None and t >= c.change_at:
                c.change_at = None
                c.new_id()
            for k in (0, 0.5):
                p = c.at(t + k)
                if p:
                    its = cam(c.station, c.typ, p[0], p[1], c.v, p[2], *c.dim, role=c.role, line=c.line,
                              siren=c.siren, now=now + k)
                    d = _dist(p, HOME)
                    out.append((frame(c.mac, its, 2001, p[0], p[1], c.v, p[2], c.typ, c.cert, k == 0, now=now + k),
                                round(-52 - 20 * math.log10(max(d, 10) / 10) + r.randrange(-2, 3))))
        if self.n % 2 == 0:
            out.append((frame("00:0d:41:12:00:40", denm(910001, 12, 53.55863, 9.99416, 3, 4, now=now), 2002,
                              53.55863, 9.99416, gn_type=15, cert=("bau", OTHER), area=800, now=now), -82))
        return out


def write_pcap(path, frames):
    """frames: (Zeit, 802.11-Rahmen) -> Datei fuer Wireshark"""
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 105))
        for t, b in frames:
            f.write(struct.pack("<IIII", int(t), int(t % 1 * 1e6), len(b), len(b)) + b)


def read_pcap(path):
    """Liest pcap mit rohen 802.11-Rahmen (105) oder Radiotap (127): (Zeit, Rahmen, Signal)"""
    with open(path, "rb") as f:
        h = f.read(24)
        e = {b"\xd4\xc3\xb2\xa1": "<", b"\x4d\x3c\xb2\xa1": "<", b"\xa1\xb2\xc3\xd4": ">", b"\xa1\xb2\x3c\x4d": ">"}.get(h[:4])
        if not e:
            raise ValueError("Keine pcap-Datei")
        frac = 1e9 if b"\x3c" in h[:4] else 1e6
        link = struct.unpack(e + "I", h[20:24])[0] & 0xFFFF
        if link not in (105, 127):
            raise ValueError("Diese pcap-Datei enthält keine 802.11-Pakete")
        while len(r := f.read(16)) == 16:
            s, u, n, _ = struct.unpack(e + "IIII", r)
            b = f.read(n)
            if link == 127 and len(b) > 4:
                b = b[struct.unpack_from("<H", b, 2)[0]:]
            yield s + u / frac, b, 0

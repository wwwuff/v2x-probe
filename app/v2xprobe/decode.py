# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Vom 802.11-Rahmen bis zur Nachricht: LLC, GeoNetworking, Signaturhuelle, BTP, ITS."""
import hashlib
import math
import struct
import threading

from pycrate_asn1dir import ITS_CAM_2, ITS_DENM_3, ITS_IS

MSG_NAMES = {1: "DENM", 2: "CAM", 4: "SPATEM", 5: "MAPEM", 6: "IVIM", 7: "EV-RSR", 8: "TISTPG", 9: "SREM",
             10: "SSEM", 11: "EVCSN", 12: "SAEM", 13: "RTCMEM", 14: "CPM", 16: "VAM"}
_PDU = {
    1: ITS_DENM_3.DENM_PDU_Descriptions.DENM,
    2: ITS_CAM_2.CAM_PDU_Descriptions.CAM,
    4: ITS_IS.SPATEM_PDU_Descriptions.SPATEM,
    5: ITS_IS.MAPEM_PDU_Descriptions.MAPEM,
    9: ITS_IS.SREM_PDU_Descriptions.SREM,
}


class NotIts(ValueError):
    """Kein C-ITS-Paket oder unlesbar."""


def _mac(b):
    return ":".join("%02x" % x for x in b)


def _s32(b, o):
    return struct.unpack_from(">i", b, o)[0]


def _lpv(b, o):
    """Positionsangabe des Senders in GeoNetworking (24 Byte)"""
    if len(b) < o + 24:
        raise NotIts("zu kurz")
    lat, lon = _s32(b, o + 12) / 1e7, _s32(b, o + 16) / 1e7
    spd, hdg = struct.unpack_from(">HH", b, o + 20)
    v = spd & 0x7FFF
    v = (v - 0x8000 if v & 0x4000 else v) / 100.0
    d = {"gn_typ": (b[o] >> 2) & 0x1F, "gn_mac": _mac(b[o + 2:o + 8]),
         "speed": abs(v), "heading": hdg / 10.0 if hdg <= 3600 else None}
    if (lat or lon) and abs(lat) <= 90 and abs(lon) <= 180:
        d["lat"], d["lon"] = lat, lon
    return d


class _Oer:
    """Liest nur die paar Felder der Signaturhuelle, die gebraucht werden, und nie ueber das Ende hinaus."""

    def __init__(self, b):
        self.b, self.o = b, 0

    def take(self, n):
        if n < 0 or self.o + n > len(self.b):
            raise NotIts("Signaturhuelle unlesbar")
        self.o += n
        return self.b[self.o - n:self.o]

    def u8(self):
        return self.take(1)[0]

    def size(self):
        n = self.u8()
        return n if n < 0x80 else int.from_bytes(self.take(n & 0x7F), "big")

    def blob(self):
        return self.take(self.size())


def _unsecure(b):
    """IEEE 1609.2 / TS 103 097: Inhalt, Zertifikatskennung und Aussteller. Die Signatur wird NICHT geprueft."""
    r = _Oer(b)
    if r.u8() != 3:
        raise NotIts("Signaturhuelle unbekannt")
    kind = r.u8()
    if kind == 0x80:
        return r.blob(), {"signed": False}
    if kind != 0x81:
        raise NotIts("verschluesselt")
    info = {"signed": True}
    r.u8()                                      # Hashverfahren
    if not r.u8() & 0x40 or r.take(2) != b"\x03\x80":
        raise NotIts("leer")
    inner = r.blob()
    try:                                        # ab hier nur noch Zugaben
        have = r.u8()                           # Kopfangaben: Erweiterung + 6 freiwillige Felder
        r.blob()
        for bit, n in ((0x40, 8), (0x20, 8), (0x10, 10), (0x08, 3)):
            if have & bit:
                r.take(n)
        if have & 0x04:
            r.take(6)
        if have & 0x02:
            return inner, info
        if have & 0x80:
            bits = r.blob()
            for _ in range(bin(int.from_bytes(bits[1:], "big")).count("1")):
                r.blob()
        signer = r.u8()
        if signer == 0x80:
            info["cert"] = r.take(8).hex()
        elif signer == 0x81 and r.blob() == b"\x01":
            start = r.o
            r.take(3)
            if r.u8() in (0x80, 0x82):
                info["issuer"] = r.take(8).hex()
            for n, tags in ((66, (0x80, 0x81)), (98, (0x82,))):     # dahinter steht nur die Signatur
                if len(b) - n > r.o and b[-n] in tags and b[-n + 1] in (0x80, 0x82, 0x83):
                    info["cert"] = hashlib.sha256(b[start:-n]).digest()[-8:].hex()
                    break
    except NotIts:
        pass
    return inner, info


LOCK = threading.RLock()        # die Bausteine von pycrate merken sich den letzten Wert, also immer nur einer


def decode(raw):
    """802.11-Rahmen ohne FCS -> Woerterbuch mit den Angaben; NotIts, wenn es nicht passt."""
    if len(raw) < 40:
        raise NotIts("zu kurz")
    fc = raw[0]
    if fc & 0x0C != 0x08:
        raise NotIts("keine Daten")
    o = 26 if fc & 0x80 else 24
    if raw[o:o + 8] != b"\xaa\xaa\x03\x00\x00\x00\x89\x47":
        raise NotIts("kein GeoNetworking")
    m = {"mac": _mac(raw[10:16]), "signed": False}
    b = raw[o + 8:]
    if len(b) < 12 or b[0] >> 4 not in (0, 1):
        raise NotIts("unbekannte Version")
    nh, m["hops_left"] = b[0] & 0x0F, b[3]
    b = b[4:]
    if nh == 2:
        b, info = _unsecure(b)
        m.update(info)
    elif nh != 1:
        raise NotIts("unbekannter Aufbau")
    if len(b) < 8:
        raise NotIts("zu kurz")
    nh, ht, pl = b[0] >> 4, b[1], struct.unpack_from(">H", b, 4)[0]
    b = b[8:]
    kind = ht >> 4
    if kind == 1:                               # reines Lebenszeichen
        m.update(_lpv(b, 0), msg="GN")
        return m
    if ht == 0x50:
        m.update(_lpv(b, 0))
        n = 28
    elif ht == 0x51:
        m.update(_lpv(b, 4))
        n = 28
    elif kind in (3, 4):
        m.update(_lpv(b, 4))
        n = 44
    elif kind == 2:
        m.update(_lpv(b, 4))
        n = 48
    else:
        raise NotIts("unbekannter Kopf")
    m["relayed"] = ht == 0x51                   # der Ort gehoert dann nicht dem, der gerade zu hoeren war
    if "lat" in m:
        m["tx"] = (m["lat"], m["lon"])
    b = b[n:n + pl]
    if nh not in (1, 2) or len(b) < 10:
        raise NotIts("kein BTP")
    m["port"] = struct.unpack_from(">H", b)[0]
    its = b[4:]
    m["ver"], mid = its[0], its[1]
    m["station"] = struct.unpack_from(">I", its, 2)[0]
    m["msg"] = MSG_NAMES.get(mid, "Typ %d" % mid)
    pdu = _PDU.get(mid)
    if pdu is not None:
        try:
            with LOCK:
                pdu.from_uper(its)
                {1: _denm, 2: _cam, 4: _spatem, 5: _mapem, 9: _srem}[mid](pdu.get_val(), m)
        except Exception as e:                  # Kopfdaten sind trotzdem brauchbar
            m["undecoded"] = type(e).__name__
    return m


# ---------------------------------------------------------------- einzelne Nachrichten

def _pos(p, m, a="latitude", o="longitude"):
    if abs(p[a]) <= 900000000 and abs(p[o]) <= 1800000000 and (p[a] or p[o]):
        m["lat"], m["lon"] = p[a] / 1e7, p[o] / 1e7


def r0916(b):
    """VDV-R09.16-Telegramm: Linie, Kurs, Ziel. None, wenn es kein solches ist."""
    if len(b) < 9 or b[0] != 0x91 or b[1] & 0x0F != 6:
        return None
    n = [b[4] & 15, b[5] >> 4, b[5] & 15, b[6] >> 4, b[6] & 15, b[7] >> 4, b[7] & 15, b[8] >> 4]
    if max(n) > 9:
        return None
    return {"line": n[0] * 100 + n[1] * 10 + n[2], "course": n[3] * 10 + n[4],
            "dest": n[5] * 100 + n[6] * 10 + n[7]}


ROLES = {"publicTransport": "Öffentlicher Verkehr", "emergency": "Einsatzfahrzeug", "rescue": "Rettung",
         "roadWork": "Straßendienst", "specialTransport": "Sondertransport", "dangerousGoods": "Gefahrgut",
         "safetyCar": "Sicherungsfahrzeug", "taxi": "Taxi", "roadOperator": "Straßenbetreiber"}


def _cam(v, m):
    p = v["cam"]["camParameters"]
    m["type"] = p["basicContainer"]["stationType"]
    _pos(p["basicContainer"]["referencePosition"], m)
    kind, h = p["highFrequencyContainer"]
    extras = []
    if kind == "basicVehicleContainerHighFrequency":
        if h["heading"]["headingValue"] < 3601:
            m["heading"] = h["heading"]["headingValue"] / 10.0
        if h["speed"]["speedValue"] < 16383:
            m["speed"] = h["speed"]["speedValue"] / 100.0
        if h["vehicleLength"]["vehicleLengthValue"] < 1022:
            m["length"] = h["vehicleLength"]["vehicleLengthValue"] / 10.0
        if h["vehicleWidth"] < 61:
            m["width"] = h["vehicleWidth"] / 10.0
        extras = [k for k in ("accelerationControl", "lanePosition", "steeringWheelAngle", "lateralAcceleration",
                              "verticalAcceleration", "performanceClass") if k in h]
    m["extras"] = extras
    if "lowFrequencyContainer" in p:
        lf = p["lowFrequencyContainer"][1]
        m["role"] = lf.get("vehicleRole", "default")
        m["path_points"] = len(lf.get("pathHistory", ()))
    if "specialVehicleContainer" in p:
        kind, s = p["specialVehicleContainer"]
        m["special"] = kind
        if kind == "publicTransportContainer":
            m["boarding"] = bool(s.get("embarkationStatus"))
            t = r0916(s["ptActivation"]["ptActivationData"]) if "ptActivation" in s else None
            if t:
                m.update(t)
        elif "lightBarSirenInUse" in s:
            bits, n = s["lightBarSirenInUse"]
            m["light"], m["siren"] = bool(bits >> (n - 1) & 1), bool(bits >> (n - 2) & 1)


CAUSES = {1: "Verkehrsbehinderung", 2: "Unfall", 3: "Baustelle", 5: "Unpassierbar", 6: "Glätte",
          7: "Aquaplaning", 9: "Gefährliche Fahrbahn", 10: "Hindernis auf der Fahrbahn", 11: "Tier auf der Fahrbahn",
          12: "Mensch auf der Fahrbahn", 14: "Geisterfahrer", 15: "Rettungs- oder Bergearbeiten",
          17: "Extremes Wetter: Haftung", 18: "Schlechte Sicht", 19: "Starker Niederschlag", 20: "Gewalttat",
          26: "Langsames Fahrzeug", 27: "Stauende", 28: "Stauwarnung voraus", 91: "Fahrzeugpanne",
          92: "Unfall eines Fahrzeugs", 93: "Notfall im Fahrzeug", 94: "Stehendes Fahrzeug",
          95: "Einsatzfahrzeug nähert sich", 96: "Gefährliche Kurve", 97: "Kollisionsgefahr",
          98: "Rotlichtverstoß", 99: "Gefahrenstelle"}


def _denm(v, m):
    d = v["denm"]
    g = d["management"]
    m["action"] = (g["actionID"]["originatingStationID"], g["actionID"]["sequenceNumber"])
    _pos(g["eventPosition"], m)
    m["ended"] = "termination" in g
    m["valid"] = g.get("validityDuration", 600)
    m["type"] = g.get("stationType", 0)
    m.pop("speed", None)
    m.pop("heading", None)
    if "situation" in d:
        e = d["situation"]["eventType"]
        m["cause"], m["subcause"] = e["causeCode"], e["subCauseCode"]


STATES = {"stop-And-Remain": "rot", "stop-Then-Proceed": "rot", "pre-Movement": "rotgelb",
          "permissive-Movement-Allowed": "gruen", "protected-Movement-Allowed": "gruen",
          "permissive-clearance": "gelb", "protected-clearance": "gelb",
          "caution-Conflicting-Traffic": "blinkt", "dark": "aus", "unavailable": "aus"}


def _iid(i):
    return (i.get("region", 0), i["id"])


def _spatem(v, m):
    m["lights"] = []
    for i in v["spat"]["intersections"]:
        groups = {}
        for s in i["states"]:
            e = s["state-time-speed"][0]
            t = e.get("timing", {})
            groups[s["signalGroup"]] = {"s": STATES.get(e["eventState"], "aus"), "min": t.get("minEndTime"),
                                        "likely": t.get("likelyTime"), "max": t.get("maxEndTime")}
        m["lights"].append({"id": _iid(i["id"]), "name": i.get("name", "").strip(), "groups": groups})


def _mapem(v, m):
    """Kreuzungsplan: je Spur Verlauf (vom Kreuzungsinneren nach aussen), Breite, Verbindungen und Signalgruppen"""
    m["maps"] = []
    for i in v["map"].get("intersections", ()):
        ref, lanes, raw = i["refPoint"], [], {}
        lat, lon = ref["lat"] / 1e7, ref["long"] / 1e7
        k = 111320 * math.cos(math.radians(lat)) or 1.0
        for ln in i["laneSet"]:
            kind, nodes = ln["nodeList"]
            if kind == "nodes":
                x = y = 0
                pts = []
                for nd in nodes:
                    how, d = nd["delta"]
                    if how == "node-LatLon":        # absolute Angabe, in cm ab dem Bezugspunkt umrechnen
                        x, y = round((d["lon"] / 1e7 - lon) * k * 100), round((d["lat"] / 1e7 - lat) * 11132000)
                    elif how == "regional":
                        continue
                    else:
                        x += d["x"]
                        y += d["y"]
                    pts.append((x, y))
            else:                                   # Spur als verschobene Kopie einer anderen
                pts = [(x + nodes["offsetXaxis"][1], y + nodes["offsetYaxis"][1]) for x, y in raw.get(nodes["referenceLaneId"], ())]
            raw[ln["laneID"]] = pts
            use, n = ln["laneAttributes"]["directionalUse"]
            con = ln.get("connectsTo", ())
            lanes.append({"id": ln["laneID"], "type": ln["laneAttributes"]["laneType"][0],
                          "geo": [(round(lat + y / 11132000, 7), round(lon + x / 100 / k, 7)) for x, y in pts],
                          "in": bool(use >> (n - 1) & 1), "out": bool(use >> (n - 2) & 1),
                          "conn": [(c["connectingLane"]["lane"], c.get("signalGroup")) for c in con
                                   if "remoteIntersection" not in c],
                          "groups": sorted({c["signalGroup"] for c in con if "signalGroup" in c})})
        m["maps"].append({"id": _iid(i["id"]), "name": i.get("name", "").strip(), "lat": lat, "lon": lon,
                          "rev": i.get("revision", 0), "width": i.get("laneWidth", 0) / 100, "lanes": lanes})


def _srem(v, m):
    s = v["srm"]
    r = s["requestor"]
    m["role"] = r.get("type", {}).get("role", "")
    m["route"] = (r.get("routeName") or r.get("name") or "").strip()
    if "position" in r:
        _pos(r["position"]["position"], m, "lat", "long")
    m["requests"] = [_iid(q["request"]["id"]) for q in s.get("requests", ()) if "request" in q]

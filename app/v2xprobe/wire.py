# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Datenstrom des Empfaengers zerlegen (gleich fuer USB und Bluetooth).

'V' '2' | Art u8 | Laenge u16 | Inhalt | CRC16-CCITT u16, kleinstes Byte zuerst."""
import binascii
import json
import struct

FRAME, STATUS = 1, 2
MAX_LEN = 2500


def seal(kind, body):
    b = struct.pack("<BH", kind, len(body)) + body
    return b"V2" + b + struct.pack("<H", binascii.crc_hqx(b, 0xFFFF))


class Parser:
    def __init__(self):
        self.buf = bytearray()
        self.bad = 0

    def feed(self, data):
        """Liefert fertige Pakete als (Art, Inhalt)."""
        buf = self.buf
        buf += data
        out = []
        while True:
            i = buf.find(b"V2")
            if i < 0:
                del buf[:max(0, len(buf) - 1)]
                return out
            if i:
                del buf[:i]
            if len(buf) < 5:
                return out
            kind, n = struct.unpack_from("<BH", buf, 2)
            if kind not in (FRAME, STATUS) or n > MAX_LEN:
                del buf[:2]
                continue
            if len(buf) < n + 7:
                return out
            crc, = struct.unpack_from("<H", buf, 5 + n)
            if binascii.crc_hqx(bytes(buf[2:5 + n]), 0xFFFF) != crc:
                self.bad += 1
                del buf[:2]
                continue
            out.append((kind, bytes(buf[5:5 + n])))
            del buf[:n + 7]


def frame(body):
    """Inhalt der Art 1 -> (Nummer, Alter in s, Signal in dBm, 802.11-Rahmen)"""
    seq, age, rssi, _rate = struct.unpack_from("<HHbB", body)
    return seq, age / 1000.0, rssi, body[6:]


def status(body):
    try:
        d = json.loads(body.decode("utf-8", "replace"))
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}

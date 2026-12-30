# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Empfangene Rahmen unveraendert an OpenTrafficMap weitergeben (MQTT mit TLS).

Uebertragen werden die empfangenen Pakete und die Kennung des Empfaengers, auf ausdruecklichen Wunsch auch
die eigene Position. Kommentare, Signalstaerken und verknuepfte Identitaeten verlassen den Rechner nie."""
import json
import re
import socket
import ssl
import sys
import time

from . import __version__
from .osm import tls as _tls

HOST, PORT = "cits1.opentrafficmap.org", 8883


def reason(e, host, port):
    """Verbindungsfehler in verstaendlichen Worten"""
    if isinstance(e, ssl.SSLCertVerificationError):
        return "Zertifikat von %s nicht anerkannt (%s). Stimmen Datum und Uhrzeit?" % (host, e.verify_message)
    if isinstance(e, ssl.SSLError):
        return "Verschlüsselung mit %s gescheitert (%s)" % (host, e.reason or e)
    if isinstance(e, socket.gaierror):
        return "%s nicht gefunden. Internetverbindung und DNS prüfen." % host
    if isinstance(e, (TimeoutError, socket.timeout)):
        return "%s antwortet nicht auf Port %d. Vielleicht sperrt eine Firewall oder ein VPN den Port." % (host, port)
    if isinstance(e, ConnectionRefusedError):
        return "%s lehnt Verbindungen auf Port %d ab" % (host, port)
    return "%s: %s" % (host, e or type(e).__name__)


class Uplink:
    def __init__(self, log=lambda kind, text: None):
        self.log = log
        self.why = ""               # Grund, wenn es nicht klappt
        self.acked = 0              # wann der Server zuletzt etwas bestaetigt hat
        self.on = False
        self.text = "Aus, nur lokal"
        self.sent = 0
        self.ready = False
        self.client = None
        self.node = ""
        self.where = lambda: None   # eigene Position, falls sie mitgesendet werden soll
        self.placed, self.placed_t, self.info = None, 0.0, {}

    def start(self, node, host=HOST, port=PORT, tls=True, mac=""):
        self.stop()
        self.sent = 0
        node = re.sub(r"[^A-Za-z0-9_-]", "", node or "")
        if not node:
            self.on, self.text = True, "Wartet auf Empfänger"
            return
        import paho.mqtt.client as mqtt
        kw = {"client_id": "v2xprobe-" + node, "protocol": mqtt.MQTTv311}
        if hasattr(mqtt, "CallbackAPIVersion"):         # paho-mqtt 2.x
            kw["callback_api_version"] = mqtt.CallbackAPIVersion.VERSION2
        c = mqtt.Client(**kw)
        self.node, top = node, "its/%s/" % node
        if tls:
            c.tls_set_context(_tls())
        c.will_set(top + "status", b"offline", qos=1, retain=True)
        c.max_queued_messages_set(200)
        c.reconnect_delay_set(2, 60)

        wait = []

        def trouble(text, why):
            self.ready = False
            if self.on and self.client is c:
                self.text = text
                if why != self.why:             # denselben Fehler nicht dauernd wiederholen
                    self.why = why
                    self.log("fehler", "OpenTrafficMap: " + why)

        def failed(cl, u):
            trouble("Keine Verbindung", reason(sys.exc_info()[1], host, port))

        def done(cl, u, mid, *a):
            if mid in wait:                     # der Server hat die Statusmeldung angenommen
                wait.remove(mid)
                self.acked, self.text = time.time(), "Sendet in Echtzeit"
                self.log("info", "OpenTrafficMap: Server hat die Anmeldung bestätigt")

        def connected(cl, u, flags, rc, *a):
            if (rc.is_failure if hasattr(rc, "is_failure") else rc != 0):
                trouble("Vom Server abgelehnt", "%s lehnt die Anmeldung ab (%s)" % (host, rc))
                return
            self.ready, self.text, self.why = True, "Verbunden, wartet auf Bestätigung", ""
            self.log("info", "OpenTrafficMap: verbunden mit %s, sende auf %spacket" % (host, top))
            wait.append(cl.publish(top + "status", b"online", qos=1, retain=True).mid)
            self.info = {"emac": ":".join(re.findall("..", mac or node)), "ver": __version__, "hwv": "v2x-probe"}
            self.placed = None
            self._info(cl)

        def gone(cl, u, *a):
            if self.ready or not self.why:
                trouble("Keine Verbindung", "%s hat die Verbindung getrennt, neuer Versuch läuft" % host)
        c.on_connect, c.on_disconnect, c.on_connect_fail, c.on_publish = connected, gone, failed, done
        self.on, self.text, self.client = True, "Verbinde", c
        c.connect_async(host, port, keepalive=45)
        c.loop_start()

    def stop(self):
        c, self.client = self.client, None
        self.on, self.ready, self.text, self.why, self.acked = False, False, "Aus, nur lokal", "", 0
        if c:
            try:
                c.publish("its/%s/status" % self.node, b"offline", qos=1, retain=True).wait_for_publish(1)
            except (ValueError, RuntimeError):
                pass
            c.disconnect()
            c.loop_stop()

    def _info(self, cl):
        """Angaben zum Empfaenger. lat/lon sind eine eigene Ergaenzung; OpenTrafficMap beschreibt dafuer kein Feld."""
        p = self.where()
        self.placed, self.placed_t = p, time.time()
        cl.publish("its/%s/info" % self.node, json.dumps(
            dict(self.info, **({"lat": round(p[0], 6), "lon": round(p[1], 6)} if p else {}))).encode())

    def move(self):
        """regelmaessig aufgerufen: neue Position melden, wenn sie sich wirklich geaendert hat"""
        p, old = self.where(), self.placed
        if self.ready and self.client and time.time() - self.placed_t > 10 and p != old and (
                not p or not old or abs(p[0] - old[0]) + abs(p[1] - old[1]) > 0.0002):
            self._info(self.client)

    def push(self, raw, t):
        """nur Frisches weitergeben; bei fehlender Verbindung wird nichts nachgereicht"""
        if self.ready and self.client and time.time() - t < 10:
            self.client.publish("its/%s/packet" % self.node, raw, qos=0)
            self.sent += 1

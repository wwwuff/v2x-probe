# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Webseite im Netzwerk: dieselbe Karte, aber nur zum Ansehen. Bedienen laesst sich von dort nichts."""
import hashlib
import json
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, lang

CSP = ("default-src 'self'; img-src 'self' data: https://tile.openstreetmap.org; style-src 'self' 'unsafe-inline'; "
       "object-src 'none'; base-uri 'none'; frame-ancestors 'self'")
FILES = {"/index.html": "text/html", "/app.js": "text/javascript", "/texte.js": "text/javascript", "/leaflet.js": "text/javascript",
         "/style.css": "text/css", "/leaflet.css": "text/css", "/icon.svg": "image/svg+xml"}
HIDE = ("station", "all_ids", "issuer", "feat", "guess")


def addresses(port):
    """Adressen, unter denen andere Geraete die Seite finden"""
    ips = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:     # sendet nichts, fragt nur den Weg ab
            s.connect(("192.0.2.1", 9))
            ips.add(s.getsockname()[0])
    except OSError:
        pass
    return ["http://%s:%d/" % (ip, port) for ip in sorted(ips) if not ip.startswith("127.")] or ["http://127.0.0.1:%d/" % port]


class Public:
    def __init__(self, app):
        self.app, self.srv, self.text, self.port = app, None, "Ausgeschaltet", 0
        self.cache, self.cache_t, self.lock = b"", 0.0, threading.Lock()
        self.salt, self.real = secrets.token_bytes(16), {}     # Decknamen fuer Fahrzeuge, siehe alias

    def start(self, port):
        self.stop()
        try:
            self.srv = Server(("0.0.0.0", port), self._handler())
        except (OSError, OverflowError) as e:
            self.text = ("Port %d ist schon belegt." % port if getattr(e, "errno", 0) in (98, 48, 10048) else
                         "Port %d darf nicht geöffnet werden." % port if isinstance(e, PermissionError) else
                         "Die Webseite konnte nicht starten: %s" % e)
            return
        self.port, self.text = self.srv.server_port, "Läuft"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.app.log("info", "Webseite läuft auf Port %d" % self.port)

    def stop(self):
        s, self.srv, self.text, self.port = self.srv, None, "Ausgeschaltet", 0
        if s:
            s.shutdown()
            s.server_close()

    # -- nur, was andere sehen duerfen --------------------------------------------
    def alias(self, key):
        """Der Schluessel eines Fahrzeugs enthaelt dessen Kennung; nach aussen geht nur ein Deckname."""
        if not key.startswith("F:"):
            return key
        a = "F:" + hashlib.sha256(self.salt + key.encode()).hexdigest()[:16]
        self.real[a] = key
        return a

    def clean(self, d):
        d = {k: v for k, v in d.items() if k not in HIDE}
        d["key"] = self.alias(d["key"])
        if not self.app.settings["web_comments"]:
            d["comment"] = ""
        if "extra" in d:
            d["extra"] = {k: v for k, v in d["extra"].items() if k in ("kreuzung", "strasse", "rolle", "blaulicht")}
        if "all_ids" not in d and "days" in d:
            d["all_ids"] = []
        return d

    def state(self):
        with self.lock:
            now = time.time()
            if now - self.cache_t > 0.9:
                s = self.app.state()
                show = self.app.settings["web_home"]
                out = {k: s[k] for k in ("mode", "rate", "packets", "total")}
                out.update(live=[self.clean(c) for c in s["live"]], home=s["home"] if show else None,
                           gps=s["gps"] if show else None, dark=None, design="system", link="da", coverage=show)
                self.cache, self.cache_t = json.dumps(out, ensure_ascii=False).encode(), now
            return self.cache

    def act(self, name, d):
        a = self.app
        if name == "search":
            now = time.time()
            days, older = float(d.get("days") or 0), float(d.get("older") or 0)
            n, rows = a.store.search(str(d.get("text", ""))[:80], "", now - days * 86400 if days else 0,
                                     now - older * 86400 if older else 0, "last", 3000, public=not a.settings["web_comments"])
            return {"n": n, "rows": [self.clean(c) for c in rows], "groups": a.store.groups()}
        if name == "contact":
            return self.clean(a.act("contact", {"key": self.real.get(str(d["key"]), "" if str(d["key"]).startswith("F:") else str(d["key"]))}))
        if name == "plans":
            return a.act("plans", {})
        if name == "map":
            return a.act("map", {"key": str(d["key"])})
        if name == "coverage" and a.settings["web_home"]:
            return a.act("coverage", {"all": bool(d.get("all"))})
        raise KeyError(name)

    def _handler(self):
        pub = self
        from .server import WEB

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            server_version = "V2XProbe/" + __version__
            sys_version = ""
            timeout = 30

            def log_message(self, *a):
                pass

            def send(self, code, body=b"", kind="application/json", extra=()):
                self.send_response(code)
                for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"),
                             ("Content-Security-Policy", CSP), ("Referrer-Policy", "strict-origin-when-cross-origin"),
                             ("Cache-Control", "no-cache"), *extra):
                    self.send_header(k, v)
                try:
                    self.end_headers()
                    if self.command != "HEAD":
                        self.wfile.write(body)
                except OSError:
                    self.close_connection = True

            def do_GET(self):
                path = self.path.partition("?")[0]
                path = "/index.html" if path == "/" else path
                if path == "/api/state":
                    return self.send(200, pub.state())
                kind = FILES.get(path)
                if not kind:
                    return self.send(404)
                with open(os.path.join(WEB, path[1:]), "rb") as f:
                    b = f.read()
                if path == "/index.html":
                    want = [x.strip()[:2].lower() for x in self.headers.get("Accept-Language", "").split(",")]
                    now = next((x for x in want if x in lang.LANGS), "en")
                    b = b.replace(b'<html lang="de">', b'<html lang="%s" data-design="" data-web="1">' % now.encode())
                self.send(200, b, kind + "; charset=utf-8")

            do_HEAD = do_GET

            def do_POST(self):
                n = self.headers.get("Content-Length") or ""
                m = re.fullmatch(r"/api/([a-z]+)", self.path)
                if not m or not n.isdigit() or int(n) > 4000 or self.headers.get("X-V2X") != "1":
                    self.close_connection = True
                    return self.send(403)
                try:
                    d = json.loads(self.rfile.read(int(n)) or b"{}")
                    r = pub.act(m[1], d if isinstance(d, dict) else {})
                except KeyError:
                    return self.send(404, b'{"error": "Diesen Eintrag gibt es nicht mehr."}')
                except (ValueError, TypeError, OverflowError):
                    return self.send(400)
                self.send(200, json.dumps(r, ensure_ascii=False).encode())
        return H


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 32

    def __init__(self, *a):
        self.slots = threading.BoundedSemaphore(40)     # mehr Besucher gleichzeitig bremst nur alle
        self.allow_reuse_address = os.name != "nt"      # unter Windows hiesse das: Port doppelt belegen
        super().__init__(*a)

    def process_request(self, request, addr):
        if not self.slots.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, addr)

    def process_request_thread(self, request, addr):
        try:
            super().process_request_thread(request, addr)
        finally:
            self.slots.release()

    def handle_error(self, request, addr):
        pass

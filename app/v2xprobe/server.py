# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Oberflaeche fuer das eigene Fenster, nur auf diesem Rechner und nur mit Einmal-Schluessel."""
import json
import os
import secrets
import select
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import HERE, __version__
from .osm import valid_tile

WEB = os.path.join(HERE, "web")
KINDS = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".png": "image/png"}
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
       "base-uri 'none'; frame-ancestors 'none'")


def serve(app, port=0):
    token = secrets.token_urlsafe(24)
    files = {"/" + n: os.path.join(WEB, n) for n in os.listdir(WEB)}

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "V2XProbe/" + __version__
        sys_version = ""

        def log_message(self, *a):
            pass

        def send(self, code, body=b"", kind="application/json", extra=()):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in extra:
                self.send_header(k, v)
            try:
                self.end_headers()
                self.wfile.write(body)
            except ConnectionError:     # Fenster hat inzwischen weitergeblaettert
                self.close_connection = True

        def allowed(self):
            # Schutz vor fremden Seiten im Browser: richtiger Rechnername und richtiger Schluessel
            if self.headers.get("Host") != "127.0.0.1:%d" % srv.server_port:
                return False
            try:
                c = SimpleCookie(self.headers.get("Cookie", "")).get("v2x")
            except Exception:
                return False
            return bool(c) and secrets.compare_digest(c.value.encode(), token.encode())

        def do_GET(self):
            app.asked = time.time()
            path, _, query = self.path.partition("?")
            if path == "/" and query == "k=" + token and self.headers.get("Host") == "127.0.0.1:%d" % srv.server_port:
                return self.send(303, extra=[("Location", "/index.html"),
                                             ("Set-Cookie", "v2x=%s; HttpOnly; SameSite=Strict; Path=/" % token)])
            if not self.allowed():
                return self.send(403, b"Kein Zugriff", "text/plain")
            if path in files:
                with open(files[path], "rb") as f:
                    b = f.read()
                if path == "/index.html":       # gleich richtig zeichnen, ohne weisses Aufblitzen
                    t = {"hell": "hell", "dunkel": "dunkel"}.get(app.settings["design"]) or (
                        "" if app.dark is None else "dunkel" if app.dark else "hell")
                    b = b.replace(b'<html lang="de">', b'<html lang="%s" data-design="%s">' % (app.lang.encode(), t.encode()))
                kind = KINDS.get(os.path.splitext(path)[1]) or "application/octet-stream"
                return self.send(200, b, kind + ("; charset=utf-8" if kind.startswith("text") else ""),
                                 [("Cache-Control", "no-cache")])
            if path == "/api/state":
                return self.reply(app.state)
            if path == "/api/alive":
                return self.alive()
            if path == "/api/log":
                return self.reply(lambda: app.terminal(int(query or 0)))
            z = valid_tile(path)
            if z:
                b = app.osm.tile(*z)
                return self.send(200, b, "image/png", [("Cache-Control", "max-age=86400")]) if b else self.send(404)
            self.send(404)

        def alive(self):
            """Bleibt offen, solange es das Fenster gibt. Anfragen im Sekundentakt taugen dafuer nicht: verdeckte oder
            minimierte Fenster drosselt der Browser nach einigen Minuten auf eine Anfrage pro Minute."""
            self.close_connection = True
            with app.win_lock:
                app.windows += 1
                app.opened, app.bye = True, 0.0
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(b"retry: 1000\n\n")
                quiet = 0
                while not app.stop.is_set():
                    if select.select([self.connection], [], [], 1)[0]:
                        if not self.connection.recv(1024):          # Fenster zu
                            break
                    quiet += 1
                    if quiet % 30 == 0:
                        self.wfile.write(b":\n\n")
            except OSError:
                pass
            finally:
                with app.win_lock:
                    app.windows -= 1

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not self.allowed() or not self.path.startswith("/api/") or self.headers.get("X-V2X") != "1":
                self.close_connection = True
                return self.send(403)
            if n > 200_000_000:
                self.close_connection = True
                return self.send(413)
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(d, dict):
                    raise ValueError
            except ValueError:
                return self.send(400)
            self.reply(lambda: app.act(self.path[5:], d))

        def reply(self, fn):
            try:
                code, r = 200, fn()
            except KeyError:
                code, r = 404, {"error": "Diesen Eintrag gibt es nicht mehr."}
            except (ValueError, OSError) as e:
                code, r = 400, {"error": str(e)}
            except Exception as e:
                code, r = 500, {"error": "Unerwarteter Fehler: %s" % type(e).__name__}
            try:
                self.send(code, json.dumps(r, ensure_ascii=False).encode())
            except ConnectionError:
                pass

    class Server(ThreadingHTTPServer):
        request_queue_size = 64
        allow_reuse_address = os.name != "nt"       # unter Windows hiesse das: zwei Programme am selben Port

    srv = Server(("127.0.0.1", port), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d/?k=%s" % (srv.server_port, token)

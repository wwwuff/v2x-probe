# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
import argparse
import os
import signal
import subprocess
import sys
import time

from . import HERE, __version__, lang


APP_ID = "io.github.v2xprobe.V2XProbe"


def window(url, title, demo, core=None):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    gi.require_version("WebKit", "6.0")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk, WebKit

    style, views = None, []

    def look(*_):
        """Farbschema setzen; "system" folgt der Einstellung von Ubuntu, auch wenn sie sich aendert"""
        style.set_color_scheme({"hell": Adw.ColorScheme.FORCE_LIGHT, "dunkel": Adw.ColorScheme.FORCE_DARK}.get(
            core.settings["design"] if core else "system", Adw.ColorScheme.DEFAULT))
        dark = style.get_dark()
        if core:
            core.dark = dark
        c = Gdk.RGBA()
        c.parse("#141a1f" if dark else "#ffffff")
        for v in views:
            v.set_background_color(c)
        return False

    def activate(a):
        w = a.get_active_window()
        if w:
            return w.present()
        w = Adw.ApplicationWindow(application=a, title=title, default_width=1440, default_height=920)
        w.set_size_request(380, 480)
        ses = WebKit.NetworkSession.new_ephemeral()
        web = WebKit.WebView(network_session=ses, hexpand=True, vexpand=True)

        def decide(v, d, kind):                     # fremde Seiten im normalen Browser oeffnen
            if kind in (WebKit.PolicyDecisionType.NAVIGATION_ACTION, WebKit.PolicyDecisionType.NEW_WINDOW_ACTION):
                u = d.get_navigation_action().get_request().get_uri()
                if not u.startswith(url.split("?")[0]):
                    d.ignore()
                    if u.startswith("https://"):
                        Gio.AppInfo.launch_default_for_uri(u)
                    return True
            return False
        web.connect("decide-policy", decide)
        web.connect("context-menu", lambda *x: True)
        views.append(web)
        look()
        web.load_uri(url)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        box.append(Adw.HeaderBar())
        box.append(web)
        w.set_content(box)
        w.present()

    a = Adw.Application(application_id=APP_ID + (".Beispiel" if demo else ""), flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    style = Adw.StyleManager.get_default()
    style.connect("notify::dark", look)
    if core:
        core.on_design = lambda: GLib.idle_add(look)
    a.connect("activate", activate)
    for s in (signal.SIGINT, signal.SIGTERM):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, s, lambda: a.quit() or False)
    a.run([])


def browser_exe():
    """Edge ist auf jedem Windows 10 und 11 dabei"""
    dirs = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    exe = next((p for sub in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe")
                for p in (os.path.join(d, sub) for d in dirs if d) if os.path.isfile(p)), None) if os.name == "nt" else None
    return [exe] if exe else None


def browser_window(url, core):
    """Windows, oder Linux ohne WebKitGTK: eigenes Fenster von Edge/Chrome, sonst der normale Browser"""
    exe, p, prof = browser_exe(), None, None
    if exe:
        from .app import xdg
        prof = os.path.join(xdg("XDG_CACHE_HOME", ".cache"), "v2x-probe", "fenster")
        p = subprocess.Popen([*exe, "--app=" + url, "--user-data-dir=" + prof, "--window-size=1440,920", "--no-first-run",
                              "--no-default-browser-check", "--disable-background-mode", "--disable-sync"])
    else:
        import webbrowser
        webbrowser.open(url)

    def running():
        """Der gestartete Prozess reicht das Fenster oft an ein laufendes Edge weiter und endet; Klarheit gibt dessen Sperrdatei"""
        return not p or p.poll() is None or any(os.path.lexists(os.path.join(prof, n)) for n in ("lockfile", "SingletonLock"))

    return wait_closed(core, running)


def wait_closed(core, running, tick=0.5):
    """Wartet, bis das Fenster wirklich zu ist. Zaehlt eigene Takte statt Uhrzeit, damit Ruhezustand nicht stoert."""
    gone = 0.0
    while True:
        time.sleep(tick)
        gone = 0.0 if core.windows else gone + 0.5
        if core.opened:
            if gone > 6 and core.bye:
                return "Fenster geschlossen"
            if gone > 20 and not running():
                return "Browser beendet"
            if gone > 900:
                return "Fenster seit 15 Minuten weg"
        elif gone > 180 and (not core.asked or time.time() - core.asked > 900):
            return "Fenster ging nicht auf"


def running_note():
    """bereits laufende Fassung unter Windows: ihre Seite noch einmal oeffnen"""
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, lang.tr("wuff's v2x probe läuft bereits.", lang.detect()), "wuff's v2x probe", 0x40)


def raise_running():
    """Laeuft das Programm schon, kommt sein Fenster nach vorne."""
    if os.name == "nt":
        running_note()
        return True
    try:
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio
        a = Gio.Application(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        a.register(None)
        if a.get_is_remote():
            a.activate()
            return True
    except Exception:
        pass
    return False


def has_gtk():
    try:
        import gi
        for n, v in (("Gtk", "4.0"), ("Adw", "1"), ("WebKit", "6.0")):
            gi.require_version(n, v)
        return True
    except (ImportError, ValueError):
        return False


def single_instance():
    """Zwei gleichzeitige Programme wuerden sich die Kontaktdatei gegenseitig ueberschreiben."""
    from .app import xdg
    p = os.path.join(xdg("XDG_DATA_HOME", ".local/share"), "v2x-probe")
    os.makedirs(p, mode=0o700, exist_ok=True)
    f = open(os.path.join(p, ".sperre"), "w")
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return f


class Protocol:
    """protokoll.txt im Datenordner: Start, Ende und Fehler, damit sich ein Absturz klaeren laesst"""

    def __init__(self, folder):
        self.path = os.path.join(folder, "protokoll.txt")
        old = ""
        try:
            with open(self.path, encoding="utf-8", errors="replace") as f:
                old = f.read()
        except OSError:
            pass
        last = [x for x in old.splitlines() if " Start " in x or " Ende: " in x]
        self.crashed = bool(last) and " Start " in last[-1]
        self.f = open(self.path, "w", encoding="utf-8", errors="replace", buffering=1)
        self.f.write(old[-200_000:])
        self.room = 500_000
        self.line("Start %s, Python %s, %s" % (__version__, sys.version.split()[0], sys.platform))
        import faulthandler
        faulthandler.enable(self.f)
        if sys.stderr is None:                      # Windows ohne Eingabeaufforderung
            sys.stderr = self

    def line(self, text):
        self.f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")

    def write(self, s):                             # als Ersatz fuer stderr, mit Obergrenze
        if self.room > 0:
            self.room -= len(s)
            self.f.write(s)

    def flush(self):
        self.f.flush()


def main():
    def _(s):
        return lang.tr(s, now)
    now = lang.detect()
    p = argparse.ArgumentParser(prog="v2x-probe", description=_("V2X-Empfang auf 5,9 GHz anzeigen und sammeln."))
    p.add_argument("--version", action="version", version="wuff's v2x probe " + __version__)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--demo", action="store_true", help=_("erfundener Beispielverkehr, ohne Empfänger"))
    g.add_argument("--pcap", metavar="FILE", help=_("Mitschnitt abspielen"))
    g.add_argument("--flash", metavar="PORT", nargs="?", const="auto", help=_("Firmware auf den ESP32-C5 spielen"))
    p.add_argument("--no-window", "--ohne-fenster", dest="ohne_fenster", action="store_true",
                   help=_("nur die Adresse für den Browser ausgeben"))
    p.add_argument("--server", metavar="PORT", nargs="?", const=0, type=int,
                   help=_("ohne Fenster laufen und die Karte als Webseite zeigen"))
    p.add_argument("--connect", choices=("usb", "ble"), help=_("Empfänger über USB oder Bluetooth verbinden"))
    p.add_argument("--gps", metavar="SOURCE", help=_("GPS-Quelle: auto, gpsd, Anschluss, Rechner:Port oder off"))
    p.add_argument("--otm", choices=("on", "off"), help=_("Weitergabe an OpenTrafficMap"))
    p.add_argument("--show-position", choices=("on", "off"), help=_("Standort und Reichweite auf der Webseite zeigen"))
    o = p.parse_args()
    from . import app as A
    if o.flash:
        from .links import usb_ports
        port = o.flash if o.flash != "auto" else next((x["port"] for x in usb_ports()), None)
        fw = A.firmware()
        if not port or not fw:
            sys.exit(_("Kein ESP32 gefunden." if not port else "Die Firmware-Datei fehlt."))
        sys.exit(subprocess.call(A.flash_command(port, fw), env=dict(os.environ, PYTHONPATH=os.path.join(HERE, "vendor"))))
    lock = None
    if not o.demo and not o.pcap:
        lock = single_instance()
        if not lock:
            sys.exit(None if raise_running() else _("wuff's v2x probe läuft bereits."))
    if o.pcap and not os.path.isfile(o.pcap):
        sys.exit(_("Datei nicht gefunden: " + o.pcap))
    a = A.App("demo" if o.demo else "pcap" if o.pcap else "normal", o.pcap)
    headless = o.server is not None
    proto, why = None, "beendet"
    if a.mode == "normal":
        try:
            proto = Protocol(a.folder)
            if proto.crashed:
                a.log("fehler", "Beim letzten Mal wurde das Programm unerwartet beendet. Einzelheiten stehen in protokoll.txt im Datenordner.")
        except OSError:
            pass
    if a.mode == "normal":
        if o.connect:
            a.act("connect", {"how": o.connect})
        if o.otm:
            a.act("otm", {"on": o.otm == "on"})
        d = {}
        if o.gps:
            d["gps"] = "" if o.gps == "off" else o.gps
        if o.show_position:
            d["web_home"] = o.show_position == "on"
        if headless:
            d.update(web=True, **({"web_port": o.server} if o.server else {}))
        try:
            if d:
                a.act("settings", d)
        except ValueError as e:
            a.close()
            sys.exit(_(str(e)))
    elif headless:
        a.public.start(o.server or 8080)
    try:
        if headless:
            from .public import addresses
            print("\n".join(addresses(a.public.port)), flush=True)
            signal.signal(signal.SIGTERM, lambda *x: sys.exit(0))
            while True:
                time.sleep(3600)
        from .server import serve
        srv, url = serve(a)
        if o.ohne_fenster:
            print(url, flush=True)
            signal.signal(signal.SIGTERM, lambda *x: sys.exit(0))
            while True:
                time.sleep(3600)
        elif os.name == "nt" or not has_gtk():
            why = browser_window(url, a)
        else:
            window(url, "wuff's v2x probe" if a.mode == "normal" else lang.tr("wuff's v2x probe, Beispiel", a.lang), a.mode != "normal", a)
    except (KeyboardInterrupt, SystemExit):
        pass
    except Exception as e:
        why = "Fehler %s: %s" % (type(e).__name__, e)
        raise
    finally:
        a.close()
        if proto:
            proto.line("Ende: " + why)
        if a.mode != "normal":
            import shutil
            shutil.rmtree(a.folder, ignore_errors=True)
    del lock


if __name__ == "__main__":
    if os.name == "nt" and sys.stderr is None:          # ohne Eingabeaufforderung: Fehler als Fenster zeigen
        try:
            main()
        except (SystemExit, Exception) as e:
            if isinstance(e, SystemExit) and not isinstance(e.code, str):
                raise
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, str(e) or type(e).__name__, "wuff's v2x probe", 0x10)
            sys.exit(1)
    else:
        main()

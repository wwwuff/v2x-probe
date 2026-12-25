# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
import argparse
import os
import signal
import subprocess
import sys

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


def raise_running():
    """Laeuft das Programm schon, kommt sein Fenster nach vorne."""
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


def single_instance():
    """Zwei gleichzeitige Programme wuerden sich die Kontaktdatei gegenseitig ueberschreiben."""
    import fcntl
    from .app import xdg
    p = os.path.join(xdg("XDG_DATA_HOME", ".local/share"), "v2x-probe")
    os.makedirs(p, mode=0o700, exist_ok=True)
    f = open(os.path.join(p, ".sperre"), "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return None
    return f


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
    from .server import serve
    srv, url = serve(a)
    try:
        if o.ohne_fenster:
            print(url, flush=True)
            signal.signal(signal.SIGTERM, lambda *x: sys.exit(0))
            signal.pause()
        else:
            window(url, "wuff's v2x probe" if a.mode == "normal" else lang.tr("wuff's v2x probe, Beispiel", a.lang), a.mode != "normal", a)
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        a.close()
        if a.mode != "normal":
            import shutil
            shutil.rmtree(a.folder, ignore_errors=True)
    del lock


if __name__ == "__main__":
    main()

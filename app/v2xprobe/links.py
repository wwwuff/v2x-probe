# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Verbindung zum Empfaenger: Bluetooth LE, USB, Beispielverkehr oder pcap-Datei."""
import asyncio
import glob
import os
import queue
import sys
import threading
import time

from . import wire

NAME = "v2x probe"
U_DATA = "7e5a0002-4c2b-4f3a-9d61-76327870726f"
U_CTRL = "7e5a0003-4c2b-4f3a-9d61-76327870726f"


def usb_ports():
    """Anschluesse eines ESP32: Buchse "USB" zuerst (nur sie liefert Daten), dann "UART" (nur Aufspielen)"""
    out = []
    if sys.platform != "linux":
        from serial.tools import list_ports
        for p in sorted(list_ports.comports()):
            if (p.vid, p.pid) == (0x303A, 0x1001):
                out.insert(0, {"port": p.device, "data": True, "name": "Buchse USB"})
            elif p.vid in (0x1A86, 0x10C4, 0x0403):
                out.append({"port": p.device, "data": False, "name": "Buchse UART"})
        return out
    for d in sorted(glob.glob("/sys/class/tty/ttyACM*") + glob.glob("/sys/class/tty/ttyUSB*")):
        p = os.path.realpath(os.path.join(d, "device"))
        for _ in range(4):
            try:
                with open(os.path.join(p, "idVendor")) as a, open(os.path.join(p, "idProduct")) as b:
                    v, i = a.read().strip(), b.read().strip()
                break
            except OSError:
                p = os.path.dirname(p)
        else:
            continue
        dev = "/dev/" + os.path.basename(d)
        if (v, i) == ("303a", "1001"):
            out.insert(0, {"port": dev, "data": True, "name": "Buchse USB"})
        elif v in ("1a86", "10c4", "0403"):
            out.append({"port": dev, "data": False, "name": "Buchse UART"})
    return out


class Link:
    """Laeuft in eigenem Faden, verbindet sich nach Abbruechen selbst wieder."""

    def __init__(self, on_frame, log=None):
        self.log = log or (lambda kind, text: None)     # fuer das Terminal rechts unten
        self.on_frame = on_frame            # (Rahmen, Zeit, Signal)
        self.state, self.text, self.how = "aus", "Nicht verbunden", ""
        self.info, self.info_t = {}, 0.0
        self.port = None                    # belegter USB-Anschluss
        self.count = 0
        self.lost = 0
        self._last_seq = None
        self._stop = threading.Event()
        self._thread = None
        self._loop = None
        self._task = None
        self._gen = 0
        self._out = queue.Queue()

    # -- Steuerung ----------------------------------------------------------
    def start(self, how, target=None):
        self.stop()
        self._stop = threading.Event()
        self._gen += 1
        self.how, self.info, self._last_seq = how, {}, None
        self._set("sucht", "Suche läuft")
        fn = {"ble": self._ble, "usb": self._usb, "demo": self._demo, "pcap": self._pcap}[how]
        self._thread = threading.Thread(target=self._guard, args=(fn, target, self._gen, self._stop), daemon=True)
        self._thread.start()

    def send(self, cmd):
        """Befehl ans Modul, siehe docs/PROTOKOLL.md"""
        if self.state != "da" or self.how not in ("usb", "ble"):
            raise ValueError("Das Modul ist nicht verbunden.")
        self._out.put(cmd)

    def _next(self):
        try:
            return self._out.get_nowait()
        except queue.Empty:
            return None

    def stop(self):
        self._stop.set()
        loop, task = self._loop, self._task
        if loop and task:
            try:
                loop.call_soon_threadsafe(task.cancel)
            except RuntimeError:
                pass
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(8)
        self._thread = None
        self._set("aus", "Nicht verbunden")

    def _set(self, state, text):
        if text != self.text:
            self.log("fehler" if state == "fehler" else "info", text)
        self.state, self.text = state, text

    def _guard(self, fn, target, gen, stop):
        try:
            fn(target, stop)
        except Exception as e:                      # Faden darf nie still sterben
            if gen == self._gen:
                self._set("fehler", str(e) or type(e).__name__)

    # -- Pakete ---------------------------------------------------------------
    def _packets(self, parser, data):
        bad = parser.bad
        got = parser.feed(data)
        if parser.bad > bad:
            self.log("fehler", "Prüfsumme falsch, Paket verworfen")
        for kind, body in got:
            if kind == wire.STATUS:
                self.info, self.info_t = wire.status(body), time.time()
                self.log("rx", body.decode("utf-8", "replace")[:300])
            elif len(body) > 6:
                seq, age, rssi, raw = wire.frame(body)
                if self._last_seq is not None:
                    gap = (seq - self._last_seq - 1) & 0xFFFF
                    if gap < 1000:
                        self.lost += gap
                self._last_seq = seq
                self.count += 1
                self.on_frame(raw, time.time() - age, rssi)

    # -- USB --------------------------------------------------------------------
    def _usb(self, port, stop):
        import serial
        while not stop.is_set():
            ports = [p["port"] for p in usb_ports() if p["data"]]
            dev = port if port in ports else ports[0] if ports else None
            if not dev:
                self._set("sucht", "Kein Empfänger an USB gefunden")
                stop.wait(1.5)
                continue
            try:
                with serial.Serial(dev, 115200, timeout=0.2, write_timeout=1, exclusive=True) as s:
                    self.port = dev
                    ps, beat, heard = wire.Parser(), 0.0, time.time()
                    self._set("sucht", "Verbinde mit USB")
                    while not stop.is_set():
                        now = time.time()
                        if now - beat > 2:
                            beat = now
                            s.write(b"\nV2:S\n")
                            self.log("tx", "V2:S (Lebenszeichen)")
                        while cmd := self._next():
                            s.write(b"\nV2:%s\n" % cmd.encode())
                            self.log("tx", "V2:" + cmd)
                        data = s.read(4096)
                        if data:
                            n = self.info_t
                            self._packets(ps, data)
                            if self.info_t != n or self.state == "da":
                                heard = now
                                self._set("da", "v2x probe über USB")
                        elif now - heard > 8:
                            self._set("fehler", "Das Gerät an USB antwortet nicht. Ist die Firmware aufgespielt?")
                    s.write(b"\nV2:Q\n")
                    self.log("tx", "V2:Q (Abmeldung)")
            except (OSError, serial.SerialException) as e:
                if "Permission" in str(e) or getattr(e, "errno", 0) == 13:
                    self._set("fehler", "Kein Zugriff auf %s. Bitte Kabel kurz ab- und wieder anstecken." % dev)
                else:
                    self._set("sucht", "USB-Verbindung unterbrochen, neuer Versuch")
                stop.wait(2)
            finally:
                self.port = None

    # -- Bluetooth ----------------------------------------------------------------
    def _ble(self, address, stop):
        async def main():
            self._loop, self._task = asyncio.get_running_loop(), asyncio.current_task()
            await self._ble_loop(address, stop)
        try:
            asyncio.run(main())
        except asyncio.CancelledError:
            pass
        finally:
            self._loop = self._task = None

    async def _ble_loop(self, address, stop):
        from bleak import BleakClient, BleakScanner
        from bleak.exc import BleakError
        while not stop.is_set():
            try:
                dev = await BleakScanner.find_device_by_filter(
                    lambda d, a: d.address == address if address else NAME in (d.name, a.local_name), timeout=12)
                if not dev:
                    self._set("sucht", "Suche „%s“ über Bluetooth" % NAME)
                    continue
                self._set("sucht", "Verbinde mit „%s“" % NAME)
                gone = asyncio.Event()
                parser = wire.Parser()
                async with BleakClient(dev, disconnected_callback=lambda c: gone.set(), timeout=20) as c:
                    await c.start_notify(U_DATA, lambda _, d: self._packets(parser, bytes(d)))
                    self._set("da", "v2x probe über Bluetooth")
                    await c.write_gatt_char(U_CTRL, b"I", response=False)
                    self.log("tx", "I (Status erbeten)")
                    while not stop.is_set() and not gone.is_set():
                        while cmd := self._next():
                            await c.write_gatt_char(U_CTRL, cmd.encode(), response=False)
                            self.log("tx", cmd)
                        await asyncio.sleep(0.3)
                    if not gone.is_set():
                        await c.disconnect()
                if not stop.is_set():
                    self._set("sucht", "Bluetooth-Verbindung unterbrochen, neuer Versuch")
            except (BleakError, asyncio.TimeoutError, OSError, EOFError) as e:
                t = str(e)
                if "No powered Bluetooth" in t or "NotReady" in t or "device is not ready" in t.lower() or "0x800710DF" in t:
                    self._set("fehler", "Bluetooth ist an diesem Rechner ausgeschaltet.")
                elif "org.bluez" in t and ("ServiceUnknown" in t or "not provided" in t):
                    self._set("fehler", "Der Bluetooth-Dienst (BlueZ) läuft nicht.")
                elif "No such file" in t or "No Bluetooth adapter" in t or "FileNotFound" in type(e).__name__:
                    self._set("fehler", "Auf diesem Rechner gibt es kein Bluetooth.")
                else:
                    self._set("sucht", "Bluetooth: neuer Versuch (%s)" % (t[:80] or type(e).__name__))
                await asyncio.sleep(3)

    def scan(self, seconds=6):
        """Nur schauen, was da ist"""
        async def go():
            from bleak import BleakScanner
            found = await BleakScanner.discover(timeout=seconds, return_adv=True)
            return [{"address": d.address, "name": NAME, "rssi": a.rssi} for d, a in found.values()
                    if NAME in (d.name, a.local_name)]
        try:
            return {"ble": asyncio.run(go()), "usb": usb_ports()}
        except Exception as e:
            t = str(e)
            return {"ble": [], "usb": usb_ports(), "error": "Bluetooth ist nicht verfügbar oder ausgeschaltet."
                    if any(x in t for x in ("NotReady", "No powered", "org.bluez", "No such file", "BlueZ", "not ready", "No Bluetooth", "0x800710DF"))
                    else "Bluetooth-Suche fehlgeschlagen: %s" % (t[:100] or type(e).__name__)}

    # -- ohne Geraet ------------------------------------------------------------------
    def _demo(self, _, stop):
        from .demo import World
        while not stop.is_set():
            w, t0 = World(), time.time()
            self._set("da", "Beispielverkehr")
            for i in range(260):
                now = time.time()
                for raw, rssi in w.step(now - t0, now):
                    self.count += 1
                    self.on_frame(raw, now, rssi)
                if stop.wait(max(0.0, t0 + i + 1 - time.time())):
                    return

    def _pcap(self, path, stop):
        from .demo import read_pcap
        first = t0 = None
        self._set("da", "Mitschnitt läuft")
        for t, raw, rssi in read_pcap(path):
            if first is None:
                first, t0 = t, time.time()
            if stop.wait(max(0.0, min(5.0, t0 + t - first - time.time()))):
                return
            self.count += 1
            self.on_frame(raw, time.time(), rssi)
        self._set("aus", "Mitschnitt zu Ende")

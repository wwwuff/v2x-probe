# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Prozessorlast und Arbeitsspeicher des Rechners und des Programms, ohne fremde Bausteine (Linux und Windows)"""
import os
import time


def _linux():
    with open("/proc/stat") as f:
        v = [int(x) for x in f.readline().split()[1:9]]
    with open("/proc/meminfo") as f:
        m = {a: int(b.split()[0]) * 1024 for a, b in (ln.split(":") for ln in f)}
    with open("/proc/self/statm") as f:
        own = int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    return v[3] + v[4], sum(v), m["MemTotal"] - m["MemAvailable"], m["MemTotal"], own


def _windows():
    import ctypes
    from ctypes import wintypes as w

    class Mem(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("load", w.DWORD)] + [(n, ctypes.c_ulonglong) for n in "total free pt pf vt vf ve".split()]

    class Own(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, ctypes.c_size_t) for n in "peak now a b c d page pagepeak".split()]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    idle, kern, user, m, o = w.FILETIME(), w.FILETIME(), w.FILETIME(), Mem(), Own()
    m.size, o.cb = ctypes.sizeof(m), ctypes.sizeof(o)
    k.GetCurrentProcess.restype = w.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
    if not (k.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern), ctypes.byref(user))
            and k.GlobalMemoryStatusEx(ctypes.byref(m)) and k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(o), o.cb)):
        raise OSError("Systemwerte")
    i, a, b = (x.dwHighDateTime << 32 | x.dwLowDateTime for x in (idle, kern, user))
    return i, a + b, m.total - m.free, m.total, o.now        # Kernzeit enthaelt den Leerlauf


class Load:
    """measure() alle paar Sekunden aufrufen; info: Last in Prozent, Speicher in Byte"""

    def __init__(self):
        self.old, self.info = None, None
        self.measure()

    def measure(self):
        try:
            idle, total, used, ram, own = (_windows if os.name == "nt" else _linux)()
        except Exception:                           # unbekanntes System: Anzeige bleibt weg
            self.info = None
            return
        new = idle, total, time.process_time(), time.monotonic()
        if self.old:
            dt, wall = total - self.old[1], new[3] - self.old[3]
            if dt > 0 and wall > 0.2:
                self.info = {"cpu": round(max(0, min(100, 100 * (1 - (idle - self.old[0]) / dt)))), "ram": used, "ram_all": ram,
                             "own_cpu": round(100 * (new[2] - self.old[2]) / wall / (os.cpu_count() or 1), 1), "own_ram": own}
            else:
                return
        self.old = new

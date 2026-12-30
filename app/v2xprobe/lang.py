# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Christian Wolf
"""Sprache: vom System uebernehmen und Texte uebersetzen. Die Texte selbst stehen in web/texte.js."""
import json
import os
import re

from . import HERE

LANGS = ("de", "en", "fr")
_tab = {}


def detect(env=None):
    """Sprache des Systems nach den Regeln von gettext; alles andere wird Englisch"""
    if env is None and os.name == "nt" and not os.environ.get("LANG"):
        import ctypes
        return {7: "de", 12: "fr"}.get(ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF, "en")
    env = os.environ if env is None else env
    loc = env.get("LC_ALL") or env.get("LC_MESSAGES") or env.get("LANG") or ""
    wish = [loc]
    if loc.split(".")[0] not in ("", "C", "POSIX"):         # nur dann gilt LANGUAGE
        wish = (env.get("LANGUAGE") or "").split(":") + wish
    for w in wish:
        if w[:2].lower() in LANGS and not w[2:3].isalpha():
            return w[:2].lower()
    return "en"


def table():
    if not _tab:
        with open(os.path.join(HERE, "web", "texte.js"), encoding="utf-8") as f:
            s = f.read()
        _tab.update(json.loads(s[s.index("const TEXTE = ") + 14:].rstrip().rstrip(";")))
        _tab["muster"] = [(re.compile("(.+?)".join(map(re.escape, k.split("{}"))), re.S), k)
                          for k in sorted(_tab["dienst"], key=len, reverse=True) if "{}" in k]
    return _tab


def tr(s, lang):
    """deutschen Text uebersetzen, auch mit eingesetzten Werten ("Ampel {}")"""
    if lang not in ("en", "fr") or not s:
        return s
    t, i = table(), LANGS.index(lang) - 1
    if s in t["dienst"]:
        return t["dienst"][s][i]
    for rx, k in t["muster"]:
        m = rx.fullmatch(s)
        if m:
            vals = [tr(x, lang) for x in m.groups()]
            return re.sub(r"\{\}", lambda _: vals.pop(0), t["dienst"][k][i])
    return s

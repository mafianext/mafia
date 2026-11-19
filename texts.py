"""
All texts of the bot and the website.

The texts themselves live in translations/<lang>.json, one file per language (ru is the
reference). This module loads them into the dictionaries the code uses (T, ROLE_NAMES, ...)
and reloads them in place when a file changes, so approved translations go live without
restarting the bot or the website.

Edit translations through the website (Translation page) or /translate in the bot: every
approved change is written here and committed to GitHub automatically.
"""

import json
import logging
from pathlib import Path

DIR = Path(__file__).resolve().parent / "translations"
LANG_ORDER = ["ru", "en", "tt", "kk", "ky", "ba"]   # languages shown first, in this order

ROLE_EMOJI = {
    "mafia": "🔪", "framer": "🃏", "lawyer": "⚖️", "doctor": "💉", "detective": "🔍", "bodyguard": "🛡",
    "partyhost": "🎉", "driver": "🚕", "mayor": "🎩", "immortal": "♾️", "lucky": "🍀", "bestfriend": "🤝",
    "turncoat": "🐺", "civilian": "🙂",
}

# Filled by load(). They are updated in place, so `from texts import T` keeps working after a reload.
T, WEB, ROLE_NAMES, ROLE_DESC, TEAM_NAMES, PRESET_NAMES, STORIES, COMMANDS, LANG_NAMES = ({} for _ in range(9))
_mtimes = {}


def languages():
    found = sorted(p.stem for p in DIR.glob("*.json"))
    return [l for l in LANG_ORDER if l in found] + [l for l in found if l not in LANG_ORDER]


def _file_times():
    return {p.name: p.stat().st_mtime_ns for p in DIR.glob("*.json")}


def load():
    """Reads every translations/*.json and replaces the dictionaries' contents."""
    global _mtimes
    times = _file_times()
    new = {name: {} for name in ("T", "WEB", "ROLE_NAMES", "ROLE_DESC", "TEAM_NAMES", "PRESET_NAMES",
                                 "STORIES", "COMMANDS", "LANG_NAMES")}
    for lang in languages():
        with open(DIR / f"{lang}.json", encoding="utf-8") as f:
            d = json.load(f)
        new["LANG_NAMES"][lang] = d.get("LANG_NAME", lang)
        new["T"][lang] = {k: tuple(v) if isinstance(v, list) else v for k, v in d.get("T", {}).items()}
        new["WEB"][lang] = dict(d.get("WEB", {}))
        new["ROLE_NAMES"][lang] = {r: tuple(v) for r, v in d.get("ROLE_NAMES", {}).items()}
        new["ROLE_DESC"][lang] = dict(d.get("ROLE_DESC", {}))
        new["TEAM_NAMES"][lang] = dict(d.get("TEAM_NAMES", {}))
        new["PRESET_NAMES"][lang] = dict(d.get("PRESET_NAMES", {}))
        new["STORIES"][lang] = {k: list(v) for k, v in d.get("STORIES", {}).items()}
        new["COMMANDS"][lang] = list(d.get("COMMANDS", {}).items())
    for name, target in (("T", T), ("WEB", WEB), ("ROLE_NAMES", ROLE_NAMES), ("ROLE_DESC", ROLE_DESC),
                         ("TEAM_NAMES", TEAM_NAMES), ("PRESET_NAMES", PRESET_NAMES), ("STORIES", STORIES),
                         ("COMMANDS", COMMANDS), ("LANG_NAMES", LANG_NAMES)):
        target.clear()
        target.update(new[name])
    _mtimes = times


def reload_if_changed():
    """Reloads the texts if a file changed. A broken file is skipped and the old texts stay."""
    global _mtimes
    times = _file_times()
    if times == _mtimes:
        return False
    try:
        load()
        return True
    except (ValueError, OSError):
        logging.exception("Could not reload translations; keeping the previous texts")
        _mtimes = times
        return False


load()

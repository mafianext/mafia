"""
Translation suggestions, shared by the bot (mafia_bot.py) and the website (web_server.py).

Every text in translations/<lang>.json is split into units with a stable key:
  T.btn_play            a bot/site string          WEB.login          a website-only string
  T.days                word forms, edited as "день | дня | дней"
  ROLE_NAMES.mafia.0/1  role name, male / female    ROLE_DESC.mafia    role description
  TEAM_NAMES.town  PRESET_NAMES.classic  STORIES.kill.2  COMMANDS.start  LANG_NAME
Russian (ru) is the reference: its units are the full list, and every translation is checked
against the Russian original (same placeholders, same HTML tags, valid word forms).

Flow: someone with an account suggests → pending → the owner (HOST_ID) or a moderator of that
language approves or rejects (on the website or in Telegram). Reviewers' own edits are approved
at once. The website applies approved units to the files (both processes reload them on the fly)
and commits each one to GitHub.
"""

import html
import json
import os
import re
import sqlite3
import string
from datetime import datetime, timezone
from pathlib import Path

import texts

BASE = Path(__file__).resolve().parent
OWNER_ID = int(os.getenv("HOST_ID", "0") or 0)
REF = "ru"
MAX_PENDING = 20
MAX_LEN = 4000
SHORT = {"LANG_NAME": 40, "ROLE_NAMES": 40, "TEAM_NAMES": 40, "PRESET_NAMES": 40, "COMMANDS": 256}

DB = sqlite3.connect(BASE / "mafia.db", timeout=10)
DB.row_factory = sqlite3.Row
DB.executescript("""
CREATE TABLE IF NOT EXISTS tr_suggestions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    lang            TEXT NOT NULL,
    key             TEXT NOT NULL,
    text            TEXT NOT NULL,
    old_text        TEXT,
    author_uid      INTEGER NOT NULL,
    created_at      TEXT,
    status          TEXT NOT NULL DEFAULT 'pending',   -- pending / approved / rejected
    reviewer_uid    INTEGER,
    reviewed_at     TEXT,
    applied         INTEGER NOT NULL DEFAULT 0,        -- written to translations/<lang>.json
    committed       INTEGER NOT NULL DEFAULT 0,        -- committed to GitHub
    commit_sha      TEXT,
    notified        INTEGER NOT NULL DEFAULT 0,        -- reviewers got a Telegram message
    author_notified INTEGER NOT NULL DEFAULT 0         -- author got the decision in Telegram
);
CREATE INDEX IF NOT EXISTS tr_pending ON tr_suggestions (status, lang);
CREATE TABLE IF NOT EXISTS tr_moderators (
    uid  INTEGER NOT NULL,
    lang TEXT NOT NULL,
    PRIMARY KEY (uid, lang)
);
""")
DB.commit()


class TrError(Exception):
    """A refusal shown to the person; key is a text key from T."""
    def __init__(self, key, **kw):
        super().__init__(key)
        self.key, self.kw = key, kw


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ======================== files ↔ units ========================
_cache = {}   # lang -> (mtime, data)


def path(lang):
    return texts.DIR / f"{lang}.json"


def load_file(lang):
    p = path(lang)
    if not p.exists():
        return {}
    mtime = p.stat().st_mtime_ns
    if lang not in _cache or _cache[lang][0] != mtime:
        with open(p, encoding="utf-8") as f:
            _cache[lang] = (mtime, json.load(f))
    return _cache[lang][1]


def dump(data):
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def write_file(lang, data):
    tmp = path(lang).with_suffix(".json.tmp")
    tmp.write_text(dump(data), encoding="utf-8")
    os.replace(tmp, path(lang))      # atomic: the bot never reads a half-written file


def units(data):
    """All translatable strings of one language file, as {key: text}."""
    out = {}
    if "LANG_NAME" in data:
        out["LANG_NAME"] = data["LANG_NAME"]
    for section in ("T", "WEB"):
        for k, v in data.get(section, {}).items():
            out[f"{section}.{k}"] = " | ".join(v) if isinstance(v, list) else v
    for r, pair in data.get("ROLE_NAMES", {}).items():
        for i, v in enumerate(pair):
            out[f"ROLE_NAMES.{r}.{i}"] = v
    for section in ("ROLE_DESC", "TEAM_NAMES", "PRESET_NAMES", "COMMANDS"):
        for k, v in data.get(section, {}).items():
            out[f"{section}.{k}"] = v
    for k, variants in data.get("STORIES", {}).items():
        for i, v in enumerate(variants):
            out[f"STORIES.{k}.{i}"] = v
    return out


def is_forms(key, ref_data):
    section, _, name = key.partition(".")
    return section == "T" and isinstance(ref_data.get("T", {}).get(name), list)


def set_unit(data, key, text, ref_data):
    """Writes one unit into a language file (a dict), keeping the reference order."""
    section, _, rest = key.partition(".")
    if section == "LANG_NAME":
        data["LANG_NAME"] = text
        return
    if section in ("T", "WEB"):
        value = [f.strip() for f in text.split("|")] if is_forms(key, ref_data) else text
        part = data.setdefault(section, {})
        part[rest] = value
        data[section] = _ordered(part, ref_data.get(section, {}))
    elif section == "ROLE_NAMES":
        role, i = rest.rsplit(".", 1)
        pair = list(data.setdefault("ROLE_NAMES", {}).get(role) or ref_data["ROLE_NAMES"][role])
        pair[int(i)] = text
        data["ROLE_NAMES"][role] = pair
        data["ROLE_NAMES"] = _ordered(data["ROLE_NAMES"], ref_data["ROLE_NAMES"])
    elif section == "STORIES":
        name, i = rest.rsplit(".", 1)
        variants = list(data.setdefault("STORIES", {}).get(name) or [])
        ref_variants = ref_data["STORIES"][name]
        while len(variants) <= int(i):                     # fill gaps with the original
            variants.append(ref_variants[len(variants)])
        variants[int(i)] = text
        data["STORIES"][name] = variants
        data["STORIES"] = _ordered(data["STORIES"], ref_data["STORIES"])
    else:   # ROLE_DESC, TEAM_NAMES, PRESET_NAMES, COMMANDS
        part = data.setdefault(section, {})
        part[rest] = text
        data[section] = _ordered(part, ref_data.get(section, {}))


def _ordered(part, ref_part):
    keys = [k for k in ref_part if k in part] + [k for k in part if k not in ref_part]
    return {k: part[k] for k in keys}


def label(key):
    """A short human-readable location of a unit, e.g. 'STORIES.kill.2' → 'STORIES · kill · 3'."""
    parts = key.split(".")
    if parts[0] == "STORIES" and len(parts) == 3:
        parts[2] = str(int(parts[2]) + 1)
    if parts[0] == "ROLE_NAMES" and len(parts) == 3:
        parts[2] = "♂" if parts[2] == "0" else "♀"
    return " · ".join(parts)


# ======================== validation ========================
TAG_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z]+)[^<>]*>")
ENTITY_RE = re.compile(r"&(#\d+|#x[0-9a-fA-F]+|[a-zA-Z]+);")
FIELD_RE = re.compile(r"\{(\w*)\}")


def _fields(text):
    """Placeholders like {v}; raises ValueError on stray braces."""
    names = []
    for _, field, _, _ in string.Formatter().parse(text):
        if field is not None:
            names.append(field)
    return names


def _tags(text):
    """Tag names in order; raises ValueError if they aren't properly nested."""
    stack, names = [], []
    for closing, name in TAG_RE.findall(text):
        name = name.lower()
        names.append(name)
        if name == "br":
            continue
        if closing:
            if not stack or stack.pop() != name:
                raise ValueError(name)
        else:
            stack.append(name)
    if stack:
        raise ValueError(stack[-1])
    return sorted(names)


def validate(lang, key, text):
    """Cleans a suggested text and checks it against the Russian original. Returns the text."""
    ref_data = load_file(REF)
    ref_units = units(ref_data)
    if key not in ref_units:
        raise TrError("tr_bad_key")
    ref = ref_units[key]
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise TrError("tr_empty")
    if len(text) > MAX_LEN:
        raise TrError("tr_long")
    section = key.split(".")[0]
    if section in SHORT and ("\n" in text or len(text) > SHORT[section]):
        raise TrError("tr_line", n=SHORT[section])
    if is_forms(key, ref_data):
        forms = [f.strip() for f in text.split("|")]
        if not 1 <= len(forms) <= 4 or not all(forms):
            raise TrError("tr_forms")
        return " | ".join(forms)
    # placeholders: exactly the same as in the original
    try:
        got = _fields(text)
    except ValueError:
        raise TrError("tr_braces")
    want = _fields(ref)
    if sorted(set(got)) != sorted(set(want)) or "" in got:
        if not want:
            raise TrError("tr_no_placeholders")
        raise TrError("tr_placeholders", v=", ".join("{" + f + "}" for f in sorted(set(want))))
    # HTML: the same tags, properly nested; no stray < or &
    try:
        tags = _tags(text)
    except ValueError:
        raise TrError("tr_tags", v=", ".join(f"<{t}>" for t in sorted(set(_tags(ref)))) or "—")
    if tags != _tags(ref):
        raise TrError("tr_tags", v=", ".join(f"<{t}>" for t in sorted(set(_tags(ref)))) or "—")
    bare = TAG_RE.sub("", text)
    if "<" in bare or ">" in bare and ">" not in TAG_RE.sub("", ref):
        raise TrError("tr_html")
    if "&" in ENTITY_RE.sub("", bare):
        raise TrError("tr_html")
    # gender forms [he|she]
    if text.count("[") != text.count("]") or re.search(r"\[[^\]]*\[", text):
        raise TrError("tr_brackets")
    return text


# ======================== people and rights ========================
def name_of(uid):
    for table in ("users", "web_guests"):
        try:
            row = DB.execute(f"SELECT nick FROM {table} WHERE uid = ?", (uid,)).fetchone()
        except sqlite3.OperationalError:
            continue
        if row:
            return row["nick"]
    return "?"


def has_account(uid):
    if uid > 0:
        return True     # Telegram users always have a profile
    try:
        return bool(DB.execute("SELECT 1 FROM web_accounts WHERE uid = ?", (uid,)).fetchone())
    except sqlite3.OperationalError:
        return False


def review_langs(uid):
    if uid and uid == OWNER_ID:
        return list(texts.LANG_NAMES)
    return [r["lang"] for r in DB.execute("SELECT lang FROM tr_moderators WHERE uid = ?", (uid,))]


def can_review(uid, lang):
    return lang in review_langs(uid)


def reviewers(lang):
    """Telegram ids of everyone who reviews this language (for notifications)."""
    ids = {r["uid"] for r in DB.execute("SELECT uid FROM tr_moderators WHERE lang = ?", (lang,))}
    if OWNER_ID:
        ids.add(OWNER_ID)
    return sorted(u for u in ids if u > 0)


def moderators():
    out = {}
    for r in DB.execute("SELECT uid, lang FROM tr_moderators"):
        out.setdefault(r["uid"], []).append(r["lang"])
    return out


def set_moderator(uid, lang, on):
    if lang not in texts.LANG_NAMES:
        raise TrError("tr_bad_key")
    if on:
        DB.execute("INSERT OR IGNORE INTO tr_moderators (uid, lang) VALUES (?, ?)", (uid, lang))
    else:
        DB.execute("DELETE FROM tr_moderators WHERE uid = ? AND lang = ?", (uid, lang))
    DB.commit()


# ======================== suggestions ========================
def current(lang, key):
    return units(load_file(lang)).get(key)


def suggest(uid, lang, key, text):
    """Creates a suggestion. Reviewers' own edits are approved at once. Returns 'applied' or 'pending'."""
    if lang not in texts.LANG_NAMES:
        raise TrError("tr_bad_key")
    if not has_account(uid):
        raise TrError("tr_need_account")
    text = validate(lang, key, text)
    old = current(lang, key)
    if text == old:
        raise TrError("tr_same")
    if can_review(uid, lang):
        DB.execute("INSERT INTO tr_suggestions (lang, key, text, old_text, author_uid, created_at, status, "
                   "reviewer_uid, reviewed_at, notified, author_notified) "
                   "VALUES (?, ?, ?, ?, ?, ?, 'approved', ?, ?, 1, 1)",
                   (lang, key, text, old, uid, now(), uid, now()))
        DB.commit()
        return "applied"
    mine = DB.execute("SELECT id FROM tr_suggestions WHERE status = 'pending' AND author_uid = ? "
                      "AND lang = ? AND key = ?", (uid, lang, key)).fetchone()
    if mine:   # a new version replaces the person's previous pending one for the same line
        DB.execute("UPDATE tr_suggestions SET text = ?, old_text = ?, created_at = ?, notified = 0 WHERE id = ?",
                   (text, old, now(), mine["id"]))
    else:
        count = DB.execute("SELECT COUNT(*) FROM tr_suggestions WHERE status = 'pending' AND author_uid = ?",
                           (uid,)).fetchone()[0]
        if count >= MAX_PENDING:
            raise TrError("tr_too_many", n=MAX_PENDING)
        DB.execute("INSERT INTO tr_suggestions (lang, key, text, old_text, author_uid, created_at) "
                   "VALUES (?, ?, ?, ?, ?, ?)", (lang, key, text, old, uid, now()))
    DB.commit()
    return "pending"


def get(sid):
    row = DB.execute("SELECT * FROM tr_suggestions WHERE id = ?", (sid,)).fetchone()
    return dict(row) if row else None


def review(sid, uid, approve, text=None):
    """Approves (optionally with an edited text) or rejects a pending suggestion."""
    row = get(sid)
    if not row or row["status"] != "pending":
        raise TrError("tr_already")
    if not can_review(uid, row["lang"]):
        raise TrError("tr_no_rights")
    final = validate(row["lang"], row["key"], text) if (approve and text is not None) else row["text"]
    DB.execute("UPDATE tr_suggestions SET status = ?, text = ?, reviewer_uid = ?, reviewed_at = ? "
               "WHERE id = ? AND status = 'pending'",
               ("approved" if approve else "rejected", final, uid, now(), sid))
    DB.commit()
    return get(sid)


def pending_for(uid, limit=100):
    langs = review_langs(uid)
    if not langs:
        return []
    marks = ",".join("?" * len(langs))
    rows = DB.execute(f"SELECT * FROM tr_suggestions WHERE status = 'pending' AND lang IN ({marks}) "
                      f"ORDER BY id LIMIT ?", (*langs, limit)).fetchall()
    return [dict(r) for r in rows]


def pending_count(uid):
    langs = review_langs(uid)
    if not langs:
        return 0
    marks = ",".join("?" * len(langs))
    return DB.execute(f"SELECT COUNT(*) FROM tr_suggestions WHERE status = 'pending' AND lang IN ({marks})",
                      langs).fetchone()[0]


def mine(uid, limit=50):
    rows = DB.execute("SELECT * FROM tr_suggestions WHERE author_uid = ? ORDER BY id DESC LIMIT ?",
                      (uid, limit)).fetchall()
    return [dict(r) for r in rows]


def strings(lang, uid=None):
    """Every unit of a language for the editor: original, English helper, current text, own pending."""
    ref_units = units(load_file(REF))
    en_units = units(load_file("en")) if lang not in (REF, "en") else {}
    cur = units(load_file(lang))
    pend = {}
    if uid is not None:
        for r in DB.execute("SELECT key, text FROM tr_suggestions WHERE status = 'pending' AND author_uid = ? "
                            "AND lang = ?", (uid, lang)):
            pend[r["key"]] = r["text"]
    ref_data = load_file(REF)
    return [{"key": k, "label": label(k), "ref": v, "en": en_units.get(k), "cur": cur.get(k),
             "missing": k not in cur, "mine": pend.get(k), "forms": is_forms(k, ref_data)}
            for k, v in ref_units.items()]


def progress():
    ref_keys = set(units(load_file(REF)))
    out = {}
    for lang in texts.LANG_NAMES:
        have = set(units(load_file(lang)))
        out[lang] = [len(ref_keys & have), len(ref_keys)]
    return out


# ======================== applying (done by the website process) ========================
def apply_approved():
    """Writes approved, not yet applied suggestions into the files. Also re-applies approved changes that
    a deploy may have overwritten before they reached GitHub. Returns the rows applied now."""
    rows = [dict(r) for r in DB.execute(
        "SELECT * FROM tr_suggestions WHERE status = 'approved' AND (applied = 0 OR committed = 0) ORDER BY id")]
    if not rows:
        return []
    ref_data = load_file(REF)
    touched, done = {}, []
    for r in rows:
        data = touched.get(r["lang"])
        if data is None:
            data = json.loads(json.dumps(load_file(r["lang"]) or {"LANG_NAME": r["lang"]}))
        if units(data).get(r["key"]) != r["text"]:
            set_unit(data, r["key"], r["text"], ref_data)
            touched[r["lang"]] = data
        if not r["applied"]:
            done.append(r)
    for lang, data in touched.items():
        write_file(lang, data)
    for r in done:
        DB.execute("UPDATE tr_suggestions SET applied = 1 WHERE id = ?", (r["id"],))
    DB.commit()
    return done


def to_commit():
    return [dict(r) for r in DB.execute(
        "SELECT * FROM tr_suggestions WHERE status = 'approved' AND applied = 1 AND committed = 0 ORDER BY id")]


def mark_committed(sid, sha):
    DB.execute("UPDATE tr_suggestions SET committed = 1, commit_sha = ? WHERE id = ?", (sha, sid))
    DB.commit()


# ======================== Telegram notifications (done by the bot process) ========================
def to_notify():
    return [dict(r) for r in DB.execute("SELECT * FROM tr_suggestions WHERE status = 'pending' AND notified = 0 ORDER BY id")]


def decided_to_notify():
    return [dict(r) for r in DB.execute(
        "SELECT * FROM tr_suggestions WHERE status IN ('approved', 'rejected') AND author_notified = 0 ORDER BY id")]


def mark(sid, field):
    DB.execute(f"UPDATE tr_suggestions SET {field} = 1 WHERE id = ?", (sid,))
    DB.commit()


def next_missing(lang, skip=()):
    """The next untranslated unit of a language (for /translate in the bot), or None."""
    cur = units(load_file(lang))
    for k in units(load_file(REF)):
        if k not in cur and k not in skip:
            return k
    return None


def show(text):
    """A text as it should appear inside a Telegram HTML message: tags visible, not rendered."""
    return html.escape(text or "")

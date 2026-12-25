"""Everything the app remembers: one SQLite file on this Mac."""
import json
import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import config
from clean import excerpt

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL, address TEXT NOT NULL UNIQUE, name TEXT NOT NULL,
  topic TEXT DEFAULT 'Other', verdict TEXT DEFAULT 'unsorted', mails INTEGER DEFAULT 0,
  last_seen TEXT, subjects TEXT DEFAULT '[]', selected INTEGER DEFAULT 0, last_fetch TEXT);
CREATE TABLE IF NOT EXISTS articles (
  id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES sources(id) ON DELETE CASCADE,
  external_id TEXT NOT NULL, title TEXT NOT NULL, date TEXT NOT NULL, url TEXT DEFAULT '',
  html TEXT, text TEXT, words INTEGER, is_links INTEGER DEFAULT 0,
  saved INTEGER DEFAULT 0, opened INTEGER DEFAULT 0, key_points TEXT,
  UNIQUE (source_id, external_id));
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL, text TEXT NOT NULL,
  article_id INTEGER REFERENCES articles(id) ON DELETE SET NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chats (
  id TEXT PRIMARY KEY, article_id INTEGER REFERENCES articles(id) ON DELETE CASCADE,
  messages TEXT NOT NULL, view TEXT NOT NULL, updated TEXT NOT NULL);
"""
STOPWORDS = set("a an and are about at by did do does for from has have how i in is it its me my of on or "
                "said say that the their they this to was what when which who why will with you your".split())


@contextmanager
def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(config.DATA_DIR / "inbox-shelf.db", timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def setup():
    with connect() as db:
        db.executescript(SCHEMA)


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rows(sql, args=()):
    with connect() as db:
        return [dict(r) for r in db.execute(sql, args)]


# ---------- ids the LLM sees: A-0042 for articles, N-0007 for notes ----------

def article_code(number: int) -> str:
    return f"A-{number:04d}"


def note_code(number: int) -> str:
    return f"N-{number:04d}"


def parse_code(code: str, letter: str) -> int | None:
    match = re.fullmatch(rf"{letter}-(\d+)", str(code).strip().upper())
    return int(match.group(1)) if match else None


# ---------- sources ----------

def upsert_source(kind, address, name, **fields) -> int:
    """Add a source or refresh its details. Never changes the user's own tick."""
    fields = {"name": name, **fields}
    names = ", ".join(fields)
    marks = ", ".join("?" for _ in fields)
    updates = ", ".join(f"{f} = excluded.{f}" for f in fields if f != "selected")
    with connect() as db:
        return db.execute(
            f"INSERT INTO sources (kind, address, {names}) VALUES (?, ?, {marks}) "
            f"ON CONFLICT(address) DO UPDATE SET {updates} RETURNING id",
            (kind, address, *fields.values())).fetchone()[0]


def sources(selected_only=False) -> list[dict]:
    where = "WHERE s.selected = 1" if selected_only else ""
    rows = _rows(f"SELECT s.*, (SELECT COUNT(*) FROM articles a WHERE a.source_id = s.id) AS articles "
                 f"FROM sources s {where} ORDER BY s.topic, s.mails DESC, s.name")
    for row in rows:
        row["subjects"] = json.loads(row["subjects"])
    return rows


def select_source(source_id: int, selected: bool):
    with connect() as db:
        db.execute("UPDATE sources SET selected = ? WHERE id = ?", (int(selected), source_id))


def mark_fetched(source_id: int):
    with connect() as db:
        db.execute("UPDATE sources SET last_fetch = ? WHERE id = ?", (now(), source_id))


# ---------- articles ----------

def known_ids(source_id: int) -> set[str]:
    return {r["external_id"] for r in _rows("SELECT external_id FROM articles WHERE source_id = ?", (source_id,))}


def add_article(source_id, external_id, title, date, url, content) -> bool:
    """Save one article. False when it was already there."""
    with connect() as db:
        cursor = db.execute(
            "INSERT OR IGNORE INTO articles (source_id, external_id, title, date, url, html, text, words, is_links) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (source_id, external_id, title, date, url, content["html"], content["text"], content["words"],
             int(content["is_links"])))
        return cursor.rowcount == 1


def replace_content(article_id: int, content: dict):
    with connect() as db:
        db.execute("UPDATE articles SET html = ?, text = ?, words = ?, is_links = ? WHERE id = ?",
                   (content["html"], content["text"], content["words"], int(content["is_links"]), article_id))


def set_article(article_id: int, field: str, value):
    assert field in {"saved", "opened", "key_points"}
    with connect() as db:
        db.execute(f"UPDATE articles SET {field} = ? WHERE id = ?", (value, article_id))


def _card(row: dict) -> dict:
    text = row.pop("text") or ""
    return {**row, "code": article_code(row["id"]), "excerpt": excerpt(text),
            "minutes": max(1, round((row["words"] or 0) / 220))}


CARD_FIELDS = ("a.id, a.title, a.date, a.words, a.is_links, a.saved, a.opened, substr(a.text, 1, 3000) AS text, "
               "s.name AS source, s.topic, s.id AS source_id")


def article_cards(saved=False, source_id=None, limit=200) -> list[dict]:
    where, args = ["(a.saved = 1)" if saved else "(s.selected = 1)"], []
    if source_id:
        where.append("a.source_id = ?")
        args.append(source_id)
    return [_card(r) for r in _rows(
        f"SELECT {CARD_FIELDS} FROM articles a JOIN sources s ON s.id = a.source_id "
        f"WHERE {' AND '.join(where)} ORDER BY a.date DESC LIMIT ?", (*args, limit))]


def article(article_id: int) -> dict | None:
    rows = _rows("SELECT a.*, s.name AS source, s.kind AS source_kind, s.topic FROM articles a "
                 "JOIN sources s ON s.id = a.source_id WHERE a.id = ?", (article_id,))
    if not rows:
        return None
    row = rows[0]
    return {**row, "code": article_code(row["id"]), "minutes": max(1, round((row["words"] or 0) / 220))}


# ---------- search: count keyword matches, title matches weigh more ----------

def keywords(query: str) -> list[str]:
    words = re.findall(r"[\w%₹$]+", query.lower().replace("'s", "").replace("’s", ""))
    return [w for w in words if w not in STOPWORDS and len(w) > 1] or words


def _rank(rows, words, title="title", body="text"):
    scored = []
    for row in rows:
        head, text = (row[title] or "").lower(), (row[body] or "").lower()
        found = [w for w in words if w in head or w in text]
        if found:
            score = 10 * len(found) + sum(5 * (w in head) + min(5, text.count(w)) for w in found)
            scored.append((score, row))
    return [row for _, row in sorted(scored, key=lambda pair: -pair[0])]


def search_articles(query: str, source: str = "", days_back: int = 30, limit: int = 5) -> list[dict]:
    since = (datetime.now(timezone.utc) - timedelta(days=days_back)).isoformat()
    rows = _rows("SELECT a.id, a.title, a.date, a.text, a.is_links, s.name AS source FROM articles a "
                 "JOIN sources s ON s.id = a.source_id WHERE a.date >= ? AND lower(s.name) LIKE ? "
                 "ORDER BY a.date DESC", (since, f"%{source.lower().strip()}%"))
    return _rank(rows, keywords(query))[:limit]


# ---------- notes ----------

def add_note(title: str, text: str, article_id: int | None = None) -> int:
    with connect() as db:
        return db.execute("INSERT INTO notes (title, text, article_id, created) VALUES (?, ?, ?, ?)",
                          (title.strip() or "Untitled", text.strip(), article_id, now())).lastrowid


def delete_note(note_id: int):
    with connect() as db:
        db.execute("DELETE FROM notes WHERE id = ?", (note_id,))


def notes(article_id: int | None = None) -> list[dict]:
    where, args = ("WHERE n.article_id = ?", (article_id,)) if article_id else ("", ())
    rows = _rows(f"SELECT n.*, a.title AS article_title FROM notes n LEFT JOIN articles a ON a.id = n.article_id "
                 f"{where} ORDER BY n.id DESC", args)
    return [{**r, "code": note_code(r["id"])} for r in rows]


def search_notes(query: str, limit: int = 5) -> list[dict]:
    return _rank(notes(), keywords(query))[:limit]


# ---------- chats ----------

def save_chat(chat_id: str, article_id: int | None, messages: list, view: list):
    with connect() as db:
        db.execute("INSERT INTO chats VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
                   "messages = excluded.messages, view = excluded.view, updated = excluded.updated",
                   (chat_id, article_id, json.dumps(messages), json.dumps(view), now()))


def chat(chat_id: str) -> dict | None:
    rows = _rows("SELECT * FROM chats WHERE id = ?", (chat_id,))
    return {**rows[0], "messages": json.loads(rows[0]["messages"]), "view": json.loads(rows[0]["view"])} if rows else None


def latest_chat(article_id: int | None) -> dict | None:
    rows = _rows("SELECT id FROM chats WHERE article_id IS ? ORDER BY updated DESC LIMIT 1", (article_id,))
    return chat(rows[0]["id"]) if rows else None

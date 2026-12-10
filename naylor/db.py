"""SQLite storage. One file, fine for a single user; swap for Azure SQL/Postgres if it grows."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY,
    week TEXT NOT NULL,
    kind TEXT,
    title TEXT NOT NULL,
    trend TEXT,
    what_changed TEXT,
    effective_date TEXT,
    track_id TEXT,
    severity TEXT,
    relevance INTEGER,
    source_title TEXT,
    source_url TEXT UNIQUE,
    used INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS lesson_packs (
    week TEXT PRIMARY KEY,
    pack_json TEXT NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS conversations (
    week TEXT PRIMARY KEY,
    messages_json TEXT NOT NULL,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS checks (
    id INTEGER PRIMARY KEY,
    week TEXT,
    track_id TEXT,
    module_index INTEGER,
    score INTEGER,
    notes TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS mastery (
    track_id TEXT PRIMARY KEY,
    score REAL,
    last_practiced TEXT,
    skipped INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS module_progress (
    week TEXT,
    module_index INTEGER,
    status TEXT,          -- started | complete | skipped
    PRIMARY KEY (week, module_index)
);
CREATE TABLE IF NOT EXISTS activity (
    id INTEGER PRIMARY KEY,
    ts TEXT
);
CREATE TABLE IF NOT EXISTS teaching_notes (
    id INTEGER PRIMARY KEY,
    note TEXT NOT NULL,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS achievements (
    id TEXT PRIMARY KEY,
    earned_at TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def iso_week(d: date | None = None) -> str:
    y, w, _ = (d or date.today()).isocalendar()
    return f"{y}-W{w:02d}"


@contextmanager
def connect():
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init() -> None:
    with connect() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(signals)")}
        for col in ("kind", "trend"):  # added after the first release
            if col not in cols:
                c.execute(f"ALTER TABLE signals ADD COLUMN {col} TEXT")


# ---------- lesson packs ----------
def save_pack(week: str, pack: dict) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO lesson_packs VALUES (?,?,?)", (week, json.dumps(pack), now()))


def get_pack(week: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT pack_json FROM lesson_packs WHERE week=?", (week,)).fetchone()
    return json.loads(row[0]) if row else None


def latest_pack() -> tuple[str, dict] | None:
    with connect() as c:
        row = c.execute("SELECT week, pack_json FROM lesson_packs ORDER BY week DESC LIMIT 1").fetchone()
    return (row[0], json.loads(row[1])) if row else None


# ---------- conversation ----------
def get_messages(week: str) -> list:
    with connect() as c:
        row = c.execute("SELECT messages_json FROM conversations WHERE week=?", (week,)).fetchone()
    return json.loads(row[0]) if row else []


def save_messages(week: str, messages: list) -> None:
    with connect() as c:
        c.execute("INSERT OR REPLACE INTO conversations VALUES (?,?,?)", (week, json.dumps(messages), now()))


# ---------- teaching notes (how the learner wants to be taught) ----------
def add_note(note: str) -> int:
    with connect() as c:
        return c.execute("INSERT INTO teaching_notes (note, created_at) VALUES (?,?)", (note.strip(), now())).lastrowid


def get_notes() -> list[sqlite3.Row]:
    with connect() as c:
        return c.execute("SELECT id, note, created_at FROM teaching_notes ORDER BY id").fetchall()


def delete_note(note_id: int) -> bool:
    with connect() as c:
        return c.execute("DELETE FROM teaching_notes WHERE id=?", (note_id,)).rowcount > 0


def notes_text() -> str:
    notes = get_notes()
    return "\n".join(f"- {n['note']}" for n in notes) if notes else "(none yet)"

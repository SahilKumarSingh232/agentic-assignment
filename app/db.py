import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = os.getenv("DATABASE_PATH", "./data/study_assistant.db")


def _connect():
    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def init_db():
    with _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS chunks (
            id TEXT PRIMARY KEY, source TEXT NOT NULL, locator TEXT NOT NULL,
            text TEXT NOT NULL, embedding TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS studies (
            id TEXT PRIMARY KEY, status TEXT NOT NULL, payload TEXT NOT NULL,
            teacher TEXT, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            approved_at TEXT, workflow_record TEXT, delivery_record TEXT
        );
        """)


def save_chunks(rows):
    with _connect() as con:
        con.executemany(
            "INSERT OR REPLACE INTO chunks(id,source,locator,text,embedding) VALUES(?,?,?,?,?)",
            [(r["id"], r["source"], r["locator"], r["text"], json.dumps(r["embedding"])) for r in rows],
        )


def all_chunks():
    with _connect() as con:
        return [dict(r) | {"embedding": json.loads(r["embedding"])} for r in con.execute("SELECT * FROM chunks")]


def create_study(study_id, payload):
    with _connect() as con:
        con.execute("INSERT INTO studies(id,status,payload) VALUES(?,?,?)", (study_id, "draft", json.dumps(payload, ensure_ascii=False)))


def get_study(study_id):
    with _connect() as con:
        row = con.execute("SELECT * FROM studies WHERE id=?", (study_id,)).fetchone()
    if not row:
        return None
    value = dict(row)
    value["payload"] = json.loads(value["payload"])
    for key in ("workflow_record", "delivery_record"):
        if value[key]:
            value[key] = json.loads(value[key])
    return value


def update_study(study_id, payload, status=None):
    with _connect() as con:
        if status:
            con.execute("UPDATE studies SET payload=?,status=? WHERE id=?", (json.dumps(payload, ensure_ascii=False), status, study_id))
        else:
            con.execute("UPDATE studies SET payload=? WHERE id=?", (json.dumps(payload, ensure_ascii=False), study_id))


def approve_study(study_id, teacher, approved):
    status = "approved" if approved else "declined"
    with _connect() as con:
        con.execute("UPDATE studies SET status=?,teacher=?,approved_at=CURRENT_TIMESTAMP WHERE id=? AND status='draft'", (status, teacher, study_id))
        return con.total_changes > 0


def record_workflow(study_id, record):
    with _connect() as con:
        con.execute("UPDATE studies SET workflow_record=? WHERE id=?", (json.dumps(record), study_id))
        return con.total_changes > 0


def record_delivery(study_id, record):
    with _connect() as con:
        con.execute("UPDATE studies SET delivery_record=? WHERE id=?", (json.dumps(record), study_id))
        return con.total_changes > 0

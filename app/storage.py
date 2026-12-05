from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

from app.config import project_path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    path = project_path("DATABASE_PATH", "data/helpdesk.db")
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    with _connect() as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY,
                question TEXT NOT NULL,
                student_id TEXT NOT NULL,
                answer TEXT NOT NULL,
                citations TEXT NOT NULL,
                trace TEXT NOT NULL,
                needs_escalation INTEGER NOT NULL,
                escalation_reason TEXT NOT NULL,
                status TEXT NOT NULL,
                reviewer TEXT NOT NULL DEFAULT '',
                review_notes TEXT NOT NULL DEFAULT '',
                receipt_verified INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                event TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                FOREIGN KEY(request_id) REFERENCES requests(id)
            );
            """
        )


def _as_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    item = dict(row)
    item["citations"] = json.loads(item["citations"])
    item["trace"] = json.loads(item["trace"])
    item["needs_escalation"] = bool(item["needs_escalation"])
    item["receipt_verified"] = bool(item["receipt_verified"])
    return item


def create_request(question: str, student_id: str, result: dict) -> dict:
    request_id = str(uuid.uuid4())
    now = _now()
    with _connect() as connection:
        connection.execute(
            "INSERT INTO requests(id,question,student_id,answer,citations,trace,needs_escalation,escalation_reason,status,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (
                request_id,
                question,
                student_id or "anonymous",
                result["final_answer"],
                json.dumps(result.get("citations", []), ensure_ascii=False),
                json.dumps(result.get("trace", []), ensure_ascii=False),
                int(result.get("needs_escalation", False)),
                result.get("escalation_reason", ""),
                "pending_approval",
                now,
                now,
            ),
        )
        connection.execute(
            "INSERT INTO events(request_id,event,detail,created_at) VALUES(?,?,?,?)",
            (request_id, "answer_drafted", "RAG and three-agent workflow completed; staff approval required.", now),
        )
        row = connection.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    return _as_dict(row) or {}


def get_request(request_id: str) -> dict | None:
    with _connect() as connection:
        row = connection.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    return _as_dict(row)


def list_requests(status: str | None = None, limit: int = 100) -> list[dict]:
    with _connect() as connection:
        if status:
            rows = connection.execute(
                "SELECT * FROM requests WHERE status=? ORDER BY created_at DESC LIMIT ?", (status, limit)
            ).fetchall()
        else:
            rows = connection.execute("SELECT * FROM requests ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
    return [_as_dict(row) or {} for row in rows]


def decide(request_id: str, approved: bool, reviewer: str, notes: str = "") -> dict | None:
    status = "approved" if approved else "rejected"
    now = _now()
    with _connect() as connection:
        row = connection.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
        if row is None:
            return None
        if row["status"] != "pending_approval":
            raise ValueError(f"This request is already {row['status']}.")
        connection.execute(
            "UPDATE requests SET status=?,reviewer=?,review_notes=?,updated_at=? WHERE id=?",
            (status, reviewer, notes, now, request_id),
        )
        connection.execute(
            "INSERT INTO events(request_id,event,detail,created_at) VALUES(?,?,?,?)",
            (request_id, status, notes, now),
        )
        updated = connection.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    return _as_dict(updated)


def record_event(request_id: str, event: str, detail: str = "") -> dict:
    now = _now()
    with _connect() as connection:
        exists = connection.execute("SELECT id FROM requests WHERE id=?", (request_id,)).fetchone()
        if exists is None:
            raise KeyError(request_id)
        connection.execute(
            "INSERT INTO events(request_id,event,detail,created_at) VALUES(?,?,?,?)",
            (request_id, event, detail, now),
        )
        if event == "receipt_verified":
            connection.execute("UPDATE requests SET receipt_verified=1,updated_at=? WHERE id=?", (now, request_id))
        updated = connection.execute("SELECT * FROM requests WHERE id=?", (request_id,)).fetchone()
    return _as_dict(updated) or {}


def list_events(request_id: str) -> list[dict]:
    with _connect() as connection:
        rows = connection.execute("SELECT * FROM events WHERE request_id=? ORDER BY id", (request_id,)).fetchall()
    return [dict(row) for row in rows]

"""Sessions are stored as one JSON document per row in SQLite.

A session is small (a handful of turns) and always read and written whole, so
a document per session is simpler than normalizing turns into their own table.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

from .coach import Session


class SessionStore:
    def __init__(self, path: str | Path):
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._lock = threading.Lock()
        with self._lock:
            self._conn.execute(
                "CREATE TABLE IF NOT EXISTS sessions ("
                " id TEXT PRIMARY KEY,"
                " data TEXT NOT NULL,"
                " created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
            )
            self._conn.commit()

    def save(self, session: Session) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (id, data) VALUES (?, ?)"
                " ON CONFLICT(id) DO UPDATE SET data = excluded.data",
                (session.id, json.dumps(session.to_dict())),
            )
            self._conn.commit()

    def get(self, session_id: str) -> Session | None:
        with self._lock:
            row = self._conn.execute("SELECT data FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return Session.from_dict(json.loads(row[0])) if row else None

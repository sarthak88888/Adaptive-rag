"""Single-file storage for local development, tests and hosts with a persistent disk."""
import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from src.core import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, doc_id TEXT, name TEXT,
  description TEXT, chunks INTEGER, pages INTEGER, created_at TEXT,
  UNIQUE (session_id, doc_id));
CREATE TABLE IF NOT EXISTS chunks (
  session_id TEXT, doc_id TEXT, position INTEGER, name TEXT, page INTEGER, text TEXT,
  vector BLOB, created_at TEXT, PRIMARY KEY (session_id, doc_id, position));
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, content TEXT,
  citations TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS messages_session ON messages (session_id, id);
CREATE TABLE IF NOT EXISTS metrics (created_at TEXT, cost_usd REAL, session_id TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS metrics_created ON metrics (created_at);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class SqliteStore:
    def __init__(self, path: str):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        with self._lock, self._db:
            self._db.executescript(_SCHEMA)
        self._purge()

    def _rows(self, sql: str, *args) -> list[sqlite3.Row]:
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def _purge(self) -> None:
        now = datetime.now(timezone.utc)
        sessions = (now - timedelta(days=config.SESSION_TTL_DAYS)).isoformat()
        metrics = (now - timedelta(days=config.METRICS_TTL_DAYS)).isoformat()
        with self._lock, self._db:
            for table in ("documents", "chunks", "messages"):
                self._db.execute(f"DELETE FROM {table} WHERE created_at < ?", (sessions,))
            self._db.execute("DELETE FROM metrics WHERE created_at < ?", (metrics,))

    def ping(self) -> None:
        self._rows("SELECT 1")

    def add_document(self, session_id: str, doc: dict, chunks: list[dict], vectors: np.ndarray) -> None:
        self._purge()
        now = _now()
        with self._lock, self._db:  # one transaction
            self._db.execute("DELETE FROM chunks WHERE session_id=? AND doc_id=?", (session_id, doc["doc_id"]))
            self._db.executemany(
                "INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?)",
                [(session_id, doc["doc_id"], i, doc["name"], c["page"], c["text"],
                  vectors[i].tobytes(), now) for i, c in enumerate(chunks)],
            )
            self._db.execute(
                "INSERT OR REPLACE INTO documents "
                "(session_id, doc_id, name, description, chunks, pages, created_at) VALUES (?,?,?,?,?,?,?)",
                (session_id, doc["doc_id"], doc["name"], doc["description"], doc["chunks"], doc["pages"], now),
            )

    def list_documents(self, session_id: str) -> list[dict]:
        return [dict(r) for r in self._rows(
            "SELECT doc_id, name, description, chunks, pages FROM documents WHERE session_id=? ORDER BY id",
            session_id)]

    def load_chunks(self, session_id: str, doc_ids: list[str]) -> tuple[list[dict], np.ndarray]:
        marks = ",".join("?" * len(doc_ids))
        rows = self._rows(
            "SELECT doc_id, position, name, page, text, vector FROM chunks "
            f"WHERE session_id=? AND doc_id IN ({marks}) ORDER BY doc_id, position", session_id, *doc_ids)
        chunks = [{k: r[k] for k in ("doc_id", "position", "name", "page", "text")} for r in rows]
        vectors = np.stack([np.frombuffer(r["vector"], np.float32) for r in rows]) if rows else np.empty((0, 0))
        return chunks, vectors

    def add_messages(self, session_id: str, messages: list[dict]) -> None:
        with self._lock, self._db:
            self._db.executemany(
                "INSERT INTO messages (session_id, role, content, citations, created_at) VALUES (?,?,?,?,?)",
                [(session_id, m["role"], m["content"], json.dumps(m.get("citations", [])), _now())
                 for m in messages])

    def recent_messages(self, session_id: str, limit: int) -> list[dict]:
        rows = self._rows(
            "SELECT role, content, citations FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
            session_id, limit)
        return [{**dict(r), "citations": json.loads(r["citations"])} for r in reversed(rows)]

    def delete_session(self, session_id: str) -> None:
        with self._lock, self._db:
            for table in ("documents", "chunks", "messages"):
                self._db.execute(f"DELETE FROM {table} WHERE session_id=?", (session_id,))

    def add_metric(self, metric: dict) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO metrics VALUES (?,?,?,?)",
                             (_now(), metric["cost_usd"], metric.get("session_id"), json.dumps(metric)))

    def metrics_since(self, since: datetime, limit: int = 10_000) -> list[dict]:
        return [json.loads(r["data"]) for r in self._rows(
            "SELECT data FROM metrics WHERE created_at >= ? ORDER BY created_at DESC LIMIT ?",
            since.isoformat(), limit)]

    def cost_since(self, since: datetime) -> float:
        return self._rows("SELECT COALESCE(SUM(cost_usd), 0) AS total FROM metrics WHERE created_at >= ?",
                          since.isoformat())[0]["total"]

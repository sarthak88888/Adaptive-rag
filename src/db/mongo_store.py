"""MongoDB storage. Survives restarts on hosts whose disk is wiped (Render, Cloud Run)."""
from datetime import datetime, timezone

import numpy as np
from bson.binary import Binary
from pymongo import ASCENDING, DESCENDING, MongoClient

from src.core import config

_DAY = 86_400


class MongoStore:
    def __init__(self, url: str, db_name: str, client=None):
        self._client = client or MongoClient(url, serverSelectionTimeoutMS=8000, maxPoolSize=20)
        db = self._client[db_name]
        self.documents, self.chunks = db["documents"], db["chunks"]
        self.messages, self.metrics = db["messages"], db["request_metrics"]
        self.documents.create_index([("session_id", ASCENDING), ("doc_id", ASCENDING)], unique=True)
        self.chunks.create_index([("session_id", ASCENDING), ("doc_id", ASCENDING), ("position", ASCENDING)])
        self.messages.create_index([("session_id", ASCENDING), ("_id", DESCENDING)])
        # MongoDB deletes expired sessions by itself.
        for collection in (self.documents, self.chunks, self.messages):
            collection.create_index("created_at", expireAfterSeconds=config.SESSION_TTL_DAYS * _DAY)
        self.metrics.create_index("created_at", expireAfterSeconds=config.METRICS_TTL_DAYS * _DAY)

    def ping(self) -> None:
        self._client.admin.command("ping")

    def add_document(self, session_id: str, doc: dict, chunks: list[dict], vectors: np.ndarray) -> None:
        now = datetime.now(timezone.utc)
        key = {"session_id": session_id, "doc_id": doc["doc_id"]}
        self.chunks.delete_many(key)  # left over from an upload that failed halfway
        self.chunks.insert_many([
            {**key, "position": i, "name": doc["name"], "page": c["page"], "text": c["text"],
             "vector": Binary(vectors[i].tobytes()), "created_at": now}
            for i, c in enumerate(chunks)
        ])
        # Written last: a document is only visible once all its chunks are stored.
        self.documents.replace_one(key, {**doc, **key, "created_at": now}, upsert=True)

    def list_documents(self, session_id: str) -> list[dict]:
        fields = {"_id": 0, "doc_id": 1, "name": 1, "description": 1, "chunks": 1, "pages": 1}
        return list(self.documents.find({"session_id": session_id}, fields).sort("_id", ASCENDING))

    def load_chunks(self, session_id: str, doc_ids: list[str]) -> tuple[list[dict], np.ndarray]:
        rows = list(self.chunks.find(
            {"session_id": session_id, "doc_id": {"$in": doc_ids}},
            {"_id": 0, "session_id": 0, "created_at": 0},
        ).sort([("doc_id", ASCENDING), ("position", ASCENDING)]))
        vectors = [np.frombuffer(r.pop("vector"), np.float32) for r in rows]
        return rows, np.stack(vectors) if vectors else np.empty((0, 0))

    def add_messages(self, session_id: str, messages: list[dict]) -> None:
        now = datetime.now(timezone.utc)
        self.messages.insert_many([
            {"session_id": session_id, "role": m["role"], "content": m["content"],
             "citations": m.get("citations", []), "created_at": now} for m in messages
        ])

    def recent_messages(self, session_id: str, limit: int) -> list[dict]:
        fields = {"_id": 0, "role": 1, "content": 1, "citations": 1}
        rows = list(self.messages.find({"session_id": session_id}, fields).sort("_id", DESCENDING).limit(limit))
        return rows[::-1]

    def delete_session(self, session_id: str) -> None:
        for collection in (self.documents, self.chunks, self.messages):
            collection.delete_many({"session_id": session_id})

    def add_metric(self, metric: dict) -> None:
        self.metrics.insert_one({**metric, "created_at": datetime.now(timezone.utc)})

    def metrics_since(self, since: datetime, limit: int = 10_000) -> list[dict]:
        cursor = self.metrics.find({"created_at": {"$gte": since}}, {"_id": 0, "created_at": 0})
        return list(cursor.sort("created_at", DESCENDING).limit(limit))

    def cost_since(self, since: datetime) -> float:
        rows = list(self.metrics.aggregate([
            {"$match": {"created_at": {"$gte": since}}},
            {"$group": {"_id": None, "total": {"$sum": "$cost_usd"}}},
        ]))
        return rows[0]["total"] if rows else 0.0

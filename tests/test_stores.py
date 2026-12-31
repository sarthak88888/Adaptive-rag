"""Both storage backends have to behave the same."""
from datetime import datetime, timedelta, timezone

import mongomock
import numpy as np
import pytest

from src.db.mongo_store import MongoStore
from src.db.sqlite_store import SqliteStore

DOC = {"doc_id": "d1", "name": "a.pdf", "description": "", "chunks": 2, "pages": 3}
CHUNKS = [{"text": "one", "page": 1}, {"text": "two", "page": 3}]
VECTORS = np.array([[1, 0], [0, 1]], dtype=np.float32)


@pytest.fixture(params=["sqlite", "mongo"])
def store(request, tmp_path):
    if request.param == "sqlite":
        return SqliteStore(str(tmp_path / "s.db"))
    return MongoStore("", "test", client=mongomock.MongoClient())


def test_documents_round_trip(store):
    store.add_document("s", DOC, CHUNKS, VECTORS)
    store.add_document("s", DOC, CHUNKS, VECTORS)  # repeat must not duplicate
    assert store.list_documents("s") == [DOC]
    chunks, vectors = store.load_chunks("s", ["d1"])
    assert [(c["text"], c["page"], c["name"]) for c in chunks] == [("one", 1, "a.pdf"), ("two", 3, "a.pdf")]
    assert np.array_equal(vectors, VECTORS)
    store.delete_session("s")
    assert store.list_documents("s") == []


def test_recent_messages_are_the_newest_in_order(store):
    store.add_messages("s", [{"role": "user", "content": str(i)} for i in range(5)])
    assert [m["content"] for m in store.recent_messages("s", 2)] == ["3", "4"]


def test_cost_since(store):
    hour = timedelta(hours=1)
    store.add_metric({"kind": "query", "cost_usd": 0.25})
    store.add_metric({"kind": "query", "cost_usd": 0.5})
    now = datetime.now(timezone.utc)
    assert store.cost_since(now - hour) == 0.75
    assert store.cost_since(now + hour) == 0
    assert len(store.metrics_since(now - hour)) == 2

import os
import tempfile

# Set before anything imports src: tests never touch real keys, services or data.
os.environ.update(
    GOOGLE_API_KEY="test", TAVILY_API_KEY="", MONGODB_URL="", API_KEY="", ADMIN_KEY="admin",
    RERANK_ENABLED="false", SQLITE_PATH=os.path.join(tempfile.mkdtemp(), "test.db"),
)

import hashlib  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from src.api import guards  # noqa: E402
from src.db import get_store  # noqa: E402
from src.db.sqlite_store import SqliteStore  # noqa: E402
from src.llms import gemini  # noqa: E402
from src.models.llm_outputs import Grade, RouteDecision  # noqa: E402
from src.rag import hybrid  # noqa: E402
from src.rag.bm25 import tokenize  # noqa: E402

SESSION = "session-0123456789"


def fake_vector(text: str) -> list[float]:
    """Bag of hashed words: texts sharing words get similar vectors."""
    vector = [0.01] * 64
    for token in tokenize(text):
        vector[hashlib.md5(token.encode()).digest()[0] % 64] += 1.0
    return vector


class FakeLLM:
    """Stands in for Gemini. Tests set the replies and can read the prompts it was sent."""

    def __init__(self):
        self.route, self.grades, self.answer = "index", ["yes"], "It is 30 days [1]."
        self.standalone = None
        self.prompts: list[tuple[str, str]] = []

    def structured(self, name, prompt, schema):
        self.prompts.append((name, prompt))
        if schema is RouteDecision:
            question = prompt.rsplit("Question: ", 1)[1].strip()
            return RouteDecision(route=self.route, standalone_question=self.standalone or question)
        return Grade(relevant=self.grades.pop(0) if len(self.grades) > 1 else self.grades[0])

    def text(self, name, prompt):
        self.prompts.append((name, prompt))
        return "a better query" if name == "rewrite" else self.answer

    def stages(self):
        return [name for name, _ in self.prompts]


@pytest.fixture
def store(tmp_path, monkeypatch):
    store = SqliteStore(str(tmp_path / "test.db"))
    get_store.cache_clear()
    for module in ("src.db", "src.rag.hybrid", "src.rag.document_upload", "src.rag.graph_builder",
                   "src.api.routes", "src.api.guards", "src.main"):
        monkeypatch.setattr(f"{module}.get_store", lambda: store)
    hybrid._cache.clear()
    return store


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(gemini, "call_structured", fake.structured)
    monkeypatch.setattr(gemini, "call_text", fake.text)
    monkeypatch.setattr(gemini, "embed_documents", lambda texts: [fake_vector(t) for t in texts])
    monkeypatch.setattr(gemini, "embed_query", fake_vector)
    return fake


@pytest.fixture
def client(store, llm):
    from src.main import app

    guards.limiter = guards.SlidingWindow()
    with TestClient(app) as test_client:
        yield test_client


def upload(client, text="Refunds are accepted within 30 days.", name="policy.txt", session=SESSION):
    return client.post("/rag/documents/upload", files={"file": (name, text.encode())},
                       data={"session_id": session})


def ask(client, query="What is the refund window?", session=SESSION, **kwargs):
    return client.post("/rag/query", json={"query": query, "session_id": session}, **kwargs)

import pytest

from src.api import routes
from src.core import config
from src.core.errors import UpstreamError
from tests.conftest import SESSION, ask, upload


def test_document_question_returns_citation_and_metrics(client):
    assert upload(client).json()["document"]["chunks"] == 1
    body = ask(client).json()
    assert body["result"] == {"type": "ai", "content": "It is 30 days [1]."}
    assert body["citations"][0]["source"] == "policy.txt"
    assert body["route"] == "index"
    assert body["metrics"]["latency_ms"] > 0


def test_irrelevant_documents_stop_after_one_rewrite(client, llm):
    upload(client)
    llm.grades = ["no"]
    body = ask(client).json()
    assert "couldn't find" in body["result"]["content"]
    assert llm.stages() == ["route", "grade", "rewrite", "grade"]


def test_rewrite_can_recover(client, llm):
    upload(client)
    llm.grades = ["no", "yes"]
    assert ask(client).json()["citations"]


def test_index_route_without_documents_uses_general_knowledge(client, llm):
    llm.answer = "Hello"
    assert ask(client, "hi").json()["route"] == "general"


def test_web_route_without_a_key_says_it_found_nothing(client, llm):
    llm.route = "search"
    assert "web search" in ask(client).json()["result"]["content"]


def test_follow_up_question_sees_history_and_is_made_standalone(client, llm):
    upload(client)
    ask(client)
    llm.standalone = "What is the refund window for annual plans?"
    ask(client, "and for annual?")
    route_prompt = [p for n, p in llm.prompts if n == "route"][-1]
    assert "What is the refund window?" in route_prompt
    assert "refund window for annual plans" in llm.prompts[-1][1]


def test_sessions_cannot_see_each_other(client, llm):
    upload(client)
    other = "other-session-0123456789"
    assert ask(client, session=other).json()["citations"] == []
    assert client.get(f"/rag/documents/{other}").json() == {"documents": []}


def test_several_documents_and_duplicate_upload(client):
    upload(client)
    assert upload(client).json()["document"]["already_indexed"] is True
    upload(client, "Shipping takes 4 days.", "shipping.txt")
    names = [d["name"] for d in client.get(f"/rag/documents/{SESSION}").json()["documents"]]
    assert names == ["policy.txt", "shipping.txt"]
    ask(client, "How long does shipping take?")


def test_history_returns_latest_messages_in_order(client):
    for i in range(3):
        ask(client, f"question {i}")
    messages = client.get(f"/rag/history/{SESSION}?limit=2").json()["messages"]
    assert [m["content"] for m in messages][0] == "question 2"


def test_delete_session_removes_everything(client):
    upload(client)
    ask(client)
    client.delete(f"/rag/sessions/{SESSION}")
    assert client.get(f"/rag/documents/{SESSION}").json() == {"documents": []}
    assert client.get(f"/rag/history/{SESSION}").json() == {"messages": []}


@pytest.mark.parametrize("name,data,status", [
    ("x.exe", b"hi", 400), ("x.txt", b"   ", 400), ("x.pdf", b"not a pdf", 400)])
def test_bad_files_are_refused(client, name, data, status):
    response = client.post("/rag/documents/upload", files={"file": (name, data)}, data={"session_id": SESSION})
    assert response.status_code == status


def test_large_files_are_refused(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_UPLOAD_MB", 0.00001)
    assert upload(client).status_code == 413


def test_session_chunk_limit(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_CHUNKS_PER_SESSION", 0)
    assert upload(client).status_code == 400


@pytest.mark.parametrize("session", ["../../etc/passwd-xxxx", "short", ""])
def test_unsafe_session_ids_are_refused(client, session):
    assert ask(client, session=session).status_code == 422


def test_api_key_is_enforced_when_set(client, monkeypatch):
    monkeypatch.setattr(config, "API_KEY", "secret")
    assert ask(client).status_code == 401
    assert ask(client, headers={"X-API-Key": "secret"}).status_code == 200


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(config, "SESSION_REQUESTS_PER_MIN", 2)
    assert [ask(client).status_code for _ in range(3)] == [200, 200, 429]


def test_daily_budget_stops_requests(client, store):
    store.add_metric({"kind": "query", "cost_usd": 5.0})
    assert ask(client).status_code == 429


def test_provider_failure_is_clean_and_saves_no_orphan_message(client, monkeypatch, store):
    def fail(*_):
        raise UpstreamError("rate limited", 429)

    monkeypatch.setattr(routes, "answer_question", fail)
    response = ask(client)
    assert (response.status_code, response.json()["detail"]) == (429, "rate limited")
    assert store.recent_messages(SESSION, 10) == []


def test_metrics_need_admin_key(client):
    upload(client)
    ask(client)
    assert client.get("/metrics/summary").status_code == 401
    body = client.get("/metrics/summary", headers={"X-Admin-Key": "admin"}).json()
    assert (body["queries"], body["uploads"], body["routes"]) == (1, 1, {"index": 1})


def test_health_and_ready(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/ready").json() == {"database": "ok", "reranker": "disabled"}

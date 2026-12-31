from types import SimpleNamespace

import pytest

from src.core.tracking import aggregate, percentile, record_llm, stage, start_trace
from src.rag.citations import format_sources, resolve

SOURCES = [{"name": f"doc{i}.pdf", "page": i, "text": f"text {i}"} for i in range(1, 4)]


def test_citations_are_renumbered_by_first_use():
    text, cited = resolve("B [3]. A [1, 3].", SOURCES)
    assert text == "B [1]. A [2][1]."
    assert [(c["id"], c["source"], c["page"]) for c in cited] == [(1, "doc3.pdf", 3), (2, "doc1.pdf", 1)]


def test_invented_citations_are_dropped():
    assert resolve("Claim [9].", SOURCES) == ("Claim.", [])


def test_code_is_not_mistaken_for_a_citation():
    assert resolve("Use `items[0]` [2].", SOURCES)[0] == "Use `items[0]` [1]."


def test_sources_carry_page_numbers():
    assert "[2] doc2.pdf, page 2\ntext 2" in format_sources(SOURCES)


def _message(model, tokens_in, tokens_out):
    return SimpleNamespace(usage_metadata={"input_tokens": tokens_in, "output_tokens": tokens_out},
                           response_metadata={"model_name": model})


def test_cost_uses_the_model_that_answered():
    with start_trace() as trace:
        record_llm("generate", _message("gemini-3.5-flash-lite-001", 1_000_000, 100_000), "alias")
    summary = trace.summary()
    assert summary["cost_usd"] == pytest.approx(0.30 + 0.25)
    assert summary["cost_complete"]


def test_unknown_model_marks_cost_incomplete():
    with start_trace() as trace:
        record_llm("generate", _message("mystery", 10, 10), "mystery")
    assert trace.summary()["cost_complete"] is False


def test_repeated_stages_add_up():
    with start_trace() as trace:
        for _ in range(2):
            with stage("bm25"):
                pass
    assert list(trace.stages) == ["bm25"]


def test_percentiles():
    values = list(range(1, 101))
    assert (percentile(values, 50), percentile(values, 95), percentile([], 95)) == (50, 95, 0.0)


def test_aggregate_counts_failed_requests_in_cost_but_not_latency():
    base = {"kind": "query", "stages_ms": {}, "input_tokens": 1, "output_tokens": 1,
            "cost_usd": 0.5, "cost_complete": True}
    result = aggregate([{**base, "latency_ms": 10, "route": "index"},
                        {**base, "latency_ms": 9999, "error": "x"}])
    assert result["total_cost_usd"] == 1.0
    assert result["latency_ms"]["p95"] == 10
    assert result["failed_queries"] == 1

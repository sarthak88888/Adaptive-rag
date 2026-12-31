import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from src.core import config
from src.core.errors import UpstreamError
from src.llms import gemini
from src.rag import reranker
from src.rag.bm25 import BM25, tokenize
from src.rag.document_upload import chunk_pages
from src.rag.hybrid import SessionIndex, normalize, reciprocal_rank_fusion


def test_codes_are_searchable_whole_and_in_parts():
    assert {"err-4012", "err", "4012"} <= set(tokenize("See ERR-4012."))


def test_bm25_ranks_exact_code_first():
    index = BM25(["error KES-3102 port", "error KES-3107 health", "unrelated text"])
    assert index.search("KES-3107", 3)[0] == 1


def test_bm25_works_when_there_is_only_one_chunk():
    # The case where rank_bm25's IDF is not positive.
    assert BM25(["refunds take five days"]).search("refund", 5) == [0]


def test_bm25_leaves_out_chunks_with_no_shared_term():
    assert BM25(["alpha", "beta"]).search("gamma", 5) == []


def test_fusion_rewards_agreement():
    assert reciprocal_rank_fusion([[1, 2, 3], [4, 2, 5]])[0] == 2


def _index():
    chunks = [{"text": t} for t in ("apple pie", "KES-7001 connections", "car engine")]
    return SessionIndex(chunks, normalize(np.eye(3)))


def test_hybrid_returns_hits_from_both_searches(monkeypatch):
    monkeypatch.setattr(gemini, "embed_query", lambda _: [0, 0, 1])
    texts = [c["text"] for c in _index().search("KES-7001", k=1)]
    assert sorted(texts) == ["KES-7001 connections", "car engine"]


def test_hybrid_falls_back_to_bm25_when_embedding_fails(monkeypatch):
    def fail(_):
        raise UpstreamError("down")

    monkeypatch.setattr(gemini, "embed_query", fail)
    assert [c["text"] for c in _index().search("KES-7001")] == ["KES-7001 connections"]


def test_reranker_reorders_by_score(monkeypatch):
    class Model:
        def rerank(self, query, texts, batch_size):
            return [float(len(t)) for t in texts]

    monkeypatch.setattr(reranker, "load", lambda: Model())
    result = reranker.rerank("q", [{"text": "a"}, {"text": "aaa"}, {"text": "aa"}], top_k=2)
    assert [c["text"] for c in result] == ["aaa", "aa"]


def test_reranker_runs_one_batch_at_a_time(monkeypatch):
    running, most = [], []

    class Model:
        def rerank(self, query, texts, batch_size):
            running.append(1)
            most.append(len(running))
            time.sleep(0.01)
            running.pop()
            return [0.0] * len(texts)

    monkeypatch.setattr(reranker, "load", lambda: Model())
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda _: reranker.rerank("q", [{"text": "a"}]), range(8)))
    assert max(most) == 1


def test_reranker_is_skipped_when_the_queue_is_long(monkeypatch):
    monkeypatch.setattr(reranker, "load", lambda: object())
    monkeypatch.setattr(config, "RERANK_MAX_WAIT_S", 0.01)
    with reranker._run_lock:
        assert reranker.rerank("q", [{"text": "a"}, {"text": "b"}], top_k=1) == [{"text": "a"}]


def test_reranker_keeps_fused_order_when_unavailable(monkeypatch):
    monkeypatch.setattr(reranker, "load", lambda: None)
    assert reranker.rerank("q", [{"text": "a"}, {"text": "b"}], top_k=1) == [{"text": "a"}]


def test_chunks_know_their_page(monkeypatch):
    monkeypatch.setattr(config, "CHUNK_SIZE", 40)
    monkeypatch.setattr(config, "CHUNK_OVERLAP", 0)
    chunks = chunk_pages(["first page text here", "", "third page has other words in it"], paged=True)
    assert next(c["page"] for c in chunks if "first" in c["text"]) == 1
    assert next(c["page"] for c in chunks if "other words" in c["text"]) == 3

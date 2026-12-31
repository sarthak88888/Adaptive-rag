"""Hybrid retrieval: BM25 + FAISS, merged with reciprocal rank fusion."""
import logging
import threading
from collections import OrderedDict

import faiss
import numpy as np

from src.core import config
from src.core.errors import UpstreamError
from src.core.tracking import note, stage
from src.db import get_store
from src.llms import gemini
from src.rag.bm25 import BM25

log = logging.getLogger(__name__)
RRF_K = 60


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = RRF_K) -> list[int]:
    """Merge rankings by position, so BM25 and cosine scores never have to be compared."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda item: -scores[item])


def normalize(vectors) -> np.ndarray:
    """Unit length, so inner product is cosine. Gemini only does this at full dimension."""
    matrix = np.array(vectors, dtype=np.float32).reshape(len(vectors), -1)
    return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-12)


class SessionIndex:
    """In-memory BM25 and FAISS indexes over one session's chunks."""

    def __init__(self, chunks: list[dict], vectors: np.ndarray):
        self.chunks = chunks
        self.bm25 = BM25([c["text"] for c in chunks])
        self.faiss = faiss.IndexFlatIP(vectors.shape[1])
        self.faiss.add(vectors)

    def dense(self, query_vector: list[float], k: int) -> list[int]:
        _, ids = self.faiss.search(normalize([query_vector]), min(k, len(self.chunks)))
        return [int(i) for i in ids[0] if i >= 0]

    def search(self, query: str, mode: str = "hybrid", k: int | None = None) -> list[dict]:
        """mode: "hybrid", "bm25" or "dense". The single modes are for benchmarking."""
        k = k or config.RETRIEVE_K
        rankings = []
        if mode != "bm25":
            try:
                vector = gemini.embed_query(query)
                rankings.append(self.dense(vector, k))
            except UpstreamError:
                if mode == "dense":
                    raise
                # Keyword search still works without the embedding API.
                log.warning("Embedding failed, using BM25 only")
                note(dense_failed=True)
        if mode != "dense":
            with stage("bm25"):
                rankings.append(self.bm25.search(query, k))
        return [self.chunks[i] for i in reciprocal_rank_fusion(rankings)]


_cache: OrderedDict[str, tuple[tuple, SessionIndex]] = OrderedDict()
_lock = threading.Lock()


def get_index(session_id: str) -> SessionIndex | None:
    """Load a session's index, rebuilding it only when its documents changed."""
    store = get_store()
    version = tuple(d["doc_id"] for d in store.list_documents(session_id))
    if not version:
        return None
    with _lock:
        cached = _cache.get(session_id)
        if cached and cached[0] == version:
            _cache.move_to_end(session_id)
            return cached[1]
    with stage("load_index"):
        chunks, vectors = store.load_chunks(session_id, list(version))
        if not chunks:
            return None
        index = SessionIndex(chunks, vectors)
    with _lock:
        _cache[session_id] = (version, index)
        _cache.move_to_end(session_id)
        while len(_cache) > config.INDEX_CACHE_SESSIONS:
            _cache.popitem(last=False)
    return index


def forget_index(session_id: str) -> None:
    with _lock:
        _cache.pop(session_id, None)

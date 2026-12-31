"""Cross-encoder reranking on ONNX Runtime (no PyTorch, so it fits a small server).

Run `python -m src.rag.reranker` to download the model ahead of time.
"""
import logging
import threading

from src.core import config
from src.core.tracking import note, stage

log = logging.getLogger(__name__)
_lock = threading.Lock()
# One batch at a time. Each parallel run needs its own large buffers: 20 at once used 3.4 GB.
_run_lock = threading.Lock()
_model = None
_failed = False


def load():
    """Load once. If it fails, log it and carry on with the fused order."""
    global _model, _failed
    if not config.RERANK_ENABLED:
        return None
    with _lock:
        if _model is None and not _failed:
            try:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                kwargs = {}
                if config.RERANK_MODEL_PATH:
                    kwargs["specific_model_path"] = config.RERANK_MODEL_PATH
                _model = TextCrossEncoder(
                    config.RERANK_MODEL, cache_dir=config.RERANK_CACHE_DIR,
                    threads=config.RERANK_THREADS, **kwargs,
                )
            except Exception:
                _failed = True
                log.exception("Reranker unavailable, falling back to fused ranking")
    return _model


def status() -> str:
    if not config.RERANK_ENABLED:
        return "disabled"
    return "ready" if _model else "failed" if _failed else "loading"


def rerank(query: str, chunks: list[dict], top_k: int | None = None) -> list[dict]:
    top_k = top_k or config.TOP_K
    if not chunks:
        return []
    model = load()
    if model is None:
        note(reranked=False)
        return chunks[:top_k]
    chunks = chunks[: config.RERANK_CANDIDATES]
    with stage("rerank_wait"):
        acquired = _run_lock.acquire(timeout=config.RERANK_MAX_WAIT_S)
    if not acquired:  # busy: a good answer now beats a slightly better one much later
        note(reranked=False)
        return chunks[:top_k]
    try:
        with stage("rerank"):
            # Small batches keep peak memory down.
            scores = list(model.rerank(query, [c["text"] for c in chunks], batch_size=4))
    finally:
        _run_lock.release()
    note(reranked=True)
    ranked = sorted(zip(scores, chunks), key=lambda pair: -pair[0])
    return [{**chunk, "score": round(float(score), 4)} for score, chunk in ranked[:top_k]]


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if load() is None:
        raise SystemExit("Reranker model could not be loaded")
    print(f"{config.RERANK_MODEL} is ready")

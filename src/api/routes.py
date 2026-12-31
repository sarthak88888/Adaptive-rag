"""HTTP endpoints.

These are plain `def` functions on purpose: the model, database and reranker calls block,
and FastAPI runs `def` endpoints in a thread pool so one slow query doesn't stall the rest.
"""
import logging
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile

from src.api.guards import check_limits, require_admin, require_api_key
from src.core import config
from src.core.errors import UpstreamError
from src.core.tracking import aggregate, note, start_trace
from src.db import get_store
from src.models.query_request import SESSION_ID_PATTERN, QueryRequest
from src.rag.document_upload import process_upload
from src.rag.graph_builder import answer_question
from src.rag.hybrid import forget_index

log = logging.getLogger(__name__)
router = APIRouter(prefix="/rag", dependencies=[Depends(require_api_key)])
admin = APIRouter(dependencies=[Depends(require_admin)])
SessionId = Annotated[str, Path(pattern=SESSION_ID_PATTERN)]


@contextmanager
def tracked(kind: str, session_id: str):
    """Trace a request and always store the metric: failed requests cost money too."""
    with start_trace(kind) as trace:
        try:
            note(session_id=session_id)
            yield trace
        except UpstreamError as exc:
            note(error=str(exc))
            raise HTTPException(exc.status_code, str(exc)) from exc
        except Exception as exc:
            note(error=type(exc).__name__)
            raise
        finally:
            summary = trace.summary()
            log.info("%s %s latency_ms=%s cost_usd=%s error=%s", kind, trace.request_id,
                     summary["latency_ms"], summary["cost_usd"], summary.get("error"))
            try:
                get_store().add_metric(summary)
            except Exception:
                log.exception("Could not store metrics")


def _public(summary: dict) -> dict:
    keys = ("request_id", "latency_ms", "stages_ms", "input_tokens", "output_tokens",
            "llm_calls", "cost_usd", "cost_complete", "reranked", "rewrites")
    return {k: summary[k] for k in keys if k in summary}


@router.post("/query")
def query(request: QueryRequest):
    check_limits(request.session_id)
    store = get_store()
    with tracked("query", request.session_id) as trace:
        history = store.recent_messages(request.session_id, config.HISTORY_MESSAGES)
        result = answer_question(request.query, request.session_id, history)
        metrics = _public(trace.summary())
        # Saved only after a successful answer, so history never has an unanswered question.
        store.add_messages(request.session_id, [
            {"role": "user", "content": request.query},
            {"role": "assistant", "content": result["answer"], "citations": result["citations"]},
        ])
    return {
        "result": {"type": "ai", "content": result["answer"]},
        "citations": result["citations"],
        "route": result["route"],
        "metrics": metrics,
    }


@router.post("/documents/upload")
def upload_document(
    file: Annotated[UploadFile, File()],
    session_id: Annotated[str, Form(pattern=SESSION_ID_PATTERN)],
    description: Annotated[str, Form(max_length=500)] = "",
):
    check_limits(session_id)
    limit = int(config.MAX_UPLOAD_MB * 1024 * 1024)
    data = file.file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"Files can be up to {config.MAX_UPLOAD_MB:g} MB.")
    with tracked("upload", session_id) as trace:
        try:
            document = process_upload(data, file.filename or "document", session_id, description)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"status": True, "document": document, "metrics": _public(trace.summary())}


@router.get("/documents/{session_id}")
def documents(session_id: SessionId):
    return {"documents": get_store().list_documents(session_id)}


@router.get("/history/{session_id}")
def history(session_id: SessionId, limit: Annotated[int, Query(ge=1, le=200)] = 50):
    return {"messages": get_store().recent_messages(session_id, limit)}


@router.delete("/sessions/{session_id}")
def delete_session(session_id: SessionId):
    get_store().delete_session(session_id)
    forget_index(session_id)
    return {"status": True}


@admin.get("/metrics/summary")
def metrics_summary(hours: Annotated[int, Query(ge=1, le=720)] = 24):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    return {"hours": hours, **aggregate(get_store().metrics_since(since))}

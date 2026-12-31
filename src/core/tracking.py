"""Per-request latency, token and cost tracking.

A Trace is opened for each request and held in a context variable, so any code running
inside the request can record a stage or a model call without passing it around.
"""
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import yaml

_current: ContextVar["Trace | None"] = ContextVar("trace", default=None)


@lru_cache(maxsize=1)
def _pricing() -> dict:
    path = Path(__file__).parents[1] / "config" / "pricing.yaml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _lookup(table: dict, model: str):
    model = model.removeprefix("models/")
    matches = [k for k in table if model.startswith(k)]
    return table[max(matches, key=len)] if matches else None


@dataclass
class Trace:
    kind: str = "query"
    request_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    started: float = field(default_factory=time.perf_counter)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    stages: dict[str, float] = field(default_factory=dict)
    calls: list[dict] = field(default_factory=list)
    info: dict = field(default_factory=dict)

    def summary(self) -> dict:
        costs = [c["cost_usd"] for c in self.calls]
        return {
            "request_id": self.request_id,
            "kind": self.kind,
            "latency_ms": round((time.perf_counter() - self.started) * 1000, 1),
            "stages_ms": {k: round(v, 1) for k, v in self.stages.items()},
            "input_tokens": sum(c["input_tokens"] for c in self.calls if c["type"] == "llm"),
            "output_tokens": sum(c["output_tokens"] for c in self.calls if c["type"] == "llm"),
            "embedding_tokens_est": sum(
                c["input_tokens"] for c in self.calls if c["type"] == "embedding"
            ),
            "llm_calls": sum(c["type"] == "llm" for c in self.calls),
            "cost_usd": round(sum(c or 0 for c in costs), 8),
            # False when a model is missing from pricing.yaml, so the total is a lower bound.
            "cost_complete": all(c is not None for c in costs),
            "calls": self.calls,
            **self.info,
        }


@contextmanager
def start_trace(kind: str = "query"):
    trace = Trace(kind=kind)
    token = _current.set(trace)
    try:
        yield trace
    finally:
        _current.reset(token)


@contextmanager
def stage(name: str):
    """Time a block. Repeated stages (after a query rewrite) add up."""
    start = time.perf_counter()
    try:
        yield
    finally:
        if trace := _current.get():
            elapsed = (time.perf_counter() - start) * 1000
            trace.stages[name] = trace.stages.get(name, 0.0) + elapsed


def note(**info) -> None:
    if trace := _current.get():
        trace.info.update(info)


def _record(**call) -> None:
    if trace := _current.get():
        trace.calls.append(call)


def record_llm(stage_name: str, message, requested_model: str) -> None:
    """Record real token counts reported by the API. Output includes thinking tokens."""
    usage = getattr(message, "usage_metadata", None) or {}
    model = (getattr(message, "response_metadata", None) or {}).get("model_name") or requested_model
    tokens_in, tokens_out = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
    price = _lookup(_pricing()["llm"], model)
    cost = None
    if price and usage:
        cost = (tokens_in * price["input"] + tokens_out * price["output"]) / 1_000_000
    _record(type="llm", stage=stage_name, model=model, input_tokens=tokens_in,
            output_tokens=tokens_out, cost_usd=cost)


def record_embedding(texts: list[str], model: str) -> None:
    """The embedding client does not return token counts, so estimate 4 characters a token."""
    tokens = sum(max(1, len(t) // 4) for t in texts)
    price = _lookup(_pricing()["embedding"], model)
    cost = None if price is None else tokens * price / 1_000_000
    _record(type="embedding", stage="embed", model=model.removeprefix("models/"),
            input_tokens=tokens, output_tokens=0, cost_usd=cost)


def record_web_search() -> None:
    _record(type="web_search", stage="web_search", model="tavily", input_tokens=0,
            output_tokens=0, cost_usd=_pricing()["web_search"])


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = -(-len(ordered) * pct // 100)  # ceil without float error
    return ordered[max(0, int(rank) - 1)]


def aggregate(metrics: list[dict]) -> dict:
    """Summarise stored request metrics for the dashboard endpoint."""
    queries = [m for m in metrics if m["kind"] == "query"]
    ok = [m for m in queries if not m.get("error")]
    stages: dict[str, list[float]] = {}
    routes: dict[str, int] = {}
    for m in ok:
        routes[m.get("route") or "unknown"] = routes.get(m.get("route") or "unknown", 0) + 1
        for name, ms in m["stages_ms"].items():
            stages.setdefault(name, []).append(ms)

    def spread(values):
        return {"p50": percentile(values, 50), "p95": percentile(values, 95)}

    total = sum(m["cost_usd"] for m in metrics)
    query_cost = sum(m["cost_usd"] for m in queries)
    return {
        "queries": len(queries),
        "failed_queries": len(queries) - len(ok),
        "uploads": sum(m["kind"] == "upload" for m in metrics),
        "routes": routes,
        "latency_ms": spread([m["latency_ms"] for m in ok]),
        "stages_ms": {k: spread(v) for k, v in stages.items()},
        "input_tokens": sum(m["input_tokens"] for m in metrics),
        "output_tokens": sum(m["output_tokens"] for m in metrics),
        "total_cost_usd": round(total, 6),
        "avg_cost_per_query_usd": round(query_cost / len(queries), 8) if queries else 0.0,
        "cost_complete": all(m["cost_complete"] for m in metrics),
    }

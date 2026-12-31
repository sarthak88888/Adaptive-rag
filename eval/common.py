"""Shared loading and labelling for the benchmarks."""
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).parent
RESULTS = ROOT / "results"


def load_questions(path: Path = ROOT / "questions.jsonl") -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_corpus(path: Path = ROOT / "corpus") -> dict[str, str]:
    """File name -> text."""
    return {f.name: f.read_text(encoding="utf-8") for f in sorted(path.iterdir()) if f.suffix in {".md", ".txt"}}


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def contains(chunk: dict, evidence: dict) -> bool:
    """Labels are quotes, not chunk ids, so they stay valid when chunk settings change."""
    return chunk["name"] == evidence["file"] and _squash(evidence["quote"]) in _squash(chunk["text"])


def score_ranking(chunks: list[dict], evidence: list[dict], ks=(1, 3, 5)) -> dict[str, float]:
    """hit@k: any evidence in the top k. recall@k: share of evidence in the top k."""
    first_ranks = [
        next((rank for rank, c in enumerate(chunks, start=1) if contains(c, e)), math.inf) for e in evidence
    ]
    best = min(first_ranks)
    scores = {f"hit@{k}": float(best <= k) for k in ks}
    scores[f"recall@{max(ks)}"] = sum(r <= max(ks) for r in first_ranks) / len(first_ranks)
    scores["mrr"] = 0.0 if best is math.inf else 1 / best
    return scores


def mean(values) -> float:
    values = [v for v in values if v is not None and not math.isnan(v)]
    return sum(values) / len(values) if values else float("nan")


def table(rows: list[dict], first: str) -> str:
    """Markdown table. The first column is text, the rest are numbers."""
    columns = [first] + [c for c in rows[0] if c != first]
    lines = ["| " + " | ".join(columns) + " |", "|" + "---|" * len(columns)]
    for row in rows:
        cells = [f"{row[c]:.3f}" if isinstance(row[c], float) else str(row[c]) for c in columns]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)

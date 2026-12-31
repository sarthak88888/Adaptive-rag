"""Run every question through the real pipeline, then score the answers with RAGAS.

    pip install -r eval/requirements.txt
    python -m eval.ragas_eval --limit 5        # cheap trial first
    python -m eval.ragas_eval                  # full run
    python -m eval.ragas_eval --skip-ragas     # routing, refusals, latency and cost only

Progress is saved after each question. If a rate limit stops the run, repeat the same
command to continue. Use --fresh after changing code or prompts, or old answers are reused.
"""
import argparse
import asyncio
import json
import os
import re
import tempfile
import time

from eval.common import RESULTS, contains, load_corpus, load_questions, mean, table

# Keep benchmark data out of the live database. Must happen before src is imported.
os.environ["MONGODB_URL"] = ""
os.environ["SQLITE_PATH"] = os.path.join(tempfile.mkdtemp(), "eval.db")

from src.core import config  # noqa: E402
from src.core.errors import UpstreamError  # noqa: E402
from src.core.tracking import percentile, start_trace  # noqa: E402
from src.rag import citations  # noqa: E402
from src.rag.document_upload import process_upload  # noqa: E402
from src.rag.graph_builder import answer_question  # noqa: E402

SESSION = "evaluation-session"
JUDGE_MODEL = os.getenv("RAGAS_JUDGE_MODEL", "gemini-3.8-flash")
JUDGE_URL = os.getenv("RAGAS_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
RAGAS_METRICS = ["faithfulness", "answer_relevancy", "context_precision", "context_recall"]
_REFUSAL = re.compile(
    r"couldn't find|could not find|(?:do|does|did) not (?:\w+ ){0,3}(?:contain|say|mention|specify|provide|include|state|list|have)"
    r"|(?:don't|doesn't) (?:\w+ ){0,3}(?:contain|say|mention|specify|provide|include|state|list|have|know)"
    r"|no (?:information|mention|details?)|not (?:mentioned|specified|provided|stated|listed|available|included)",
    re.IGNORECASE,
)


def run_pipeline(question: dict) -> dict:
    with start_trace("eval") as trace:
        result = answer_question(question["question"], SESSION)
        metrics = trace.summary()
    sources = result.get("sources", [])
    cited = result["citations"]
    cited_chunks = [s for s in sources if any(s["text"][:400] == c["snippet"] for c in cited)]
    return {
        **question,
        "answer": result["answer"],
        "route": result["route"],
        "contexts": [f"{citations.label(s)}\n{s['text']}" for s in sources],
        "route_correct": result["route"] == question["expected_route"],
        "refused": not cited and bool(_REFUSAL.search(result["answer"])),
        "citations": len(cited),
        # Does at least one cited chunk hold a labeled quote?
        "cited_evidence": (
            any(contains(c, e) for c in cited_chunks for e in question["evidence"])
            if question["evidence"] else None
        ),
        **{k: metrics[k] for k in ("latency_ms", "stages_ms", "input_tokens", "output_tokens",
                                   "llm_calls", "cost_usd")},
        "reranked": metrics.get("reranked"),
    }


def build_judges() -> dict:
    from openai import AsyncOpenAI
    from ragas.embeddings import OpenAIEmbeddings
    from ragas.llms import llm_factory
    from ragas.metrics.collections import AnswerRelevancy, ContextPrecision, ContextRecall, Faithfulness

    client = AsyncOpenAI(api_key=config.GOOGLE_API_KEY, base_url=JUDGE_URL, max_retries=5)
    # The default limit is too small for long faithfulness verdicts.
    llm = llm_factory(JUDGE_MODEL, client=client, max_tokens=8192)
    embeddings = OpenAIEmbeddings(client=client, model=config.EMBEDDING_MODEL.removeprefix("models/"))
    return {
        "faithfulness": Faithfulness(llm=llm),
        "answer_relevancy": AnswerRelevancy(llm=llm, embeddings=embeddings),
        "context_precision": ContextPrecision(llm=llm),
        "context_recall": ContextRecall(llm=llm),
    }


async def judge(row: dict, judges: dict) -> dict:
    # RAGAS would read the [1] markers as part of the claims.
    answer = re.sub(r"\[\d+\]", "", row["answer"])
    question, contexts, truth = row["question"], row["contexts"], row["ground_truth"]
    calls = {
        "faithfulness": dict(user_input=question, response=answer, retrieved_contexts=contexts),
        "answer_relevancy": dict(user_input=question, response=answer),
        "context_precision": dict(user_input=question, reference=truth, retrieved_contexts=contexts),
        "context_recall": dict(user_input=question, reference=truth, retrieved_contexts=contexts),
    }
    scores = {}
    for name, kwargs in calls.items():
        try:
            scores[name] = float((await judges[name].ascore(**kwargs)).value)
        except Exception as exc:
            print(f"  {row['id']} {name} failed: {type(exc).__name__}: {str(exc)[:150]}")
            scores[name] = None
    return scores


def report(rows: list[dict]) -> str:
    answerable = [r for r in rows if r["evidence"]]
    unanswerable = [r for r in rows if r["category"] == "unanswerable"]
    latencies = [r["latency_ms"] for r in rows]
    facts = [
        ("Questions", len(rows)),
        ("Generator", config.LLM_MODEL),
        ("RAGAS judge", JUDGE_MODEL),
        ("Reranker used", any(r["reranked"] for r in rows)),
        ("Route accuracy", mean(r["route_correct"] for r in rows)),
        ("Answered when it could", mean(not r["refused"] for r in answerable)),
        ("Declined when unanswerable", mean(r["refused"] for r in unanswerable)),
        ("Cites a labeled passage", mean(r["cited_evidence"] for r in answerable)),
        ("Latency p50 (ms)", round(percentile(latencies, 50))),
        ("Latency p95 (ms)", round(percentile(latencies, 95))),
        ("LLM calls per question", mean(r["llm_calls"] for r in rows)),
        ("Cost per 1,000 questions (USD)", mean(r["cost_usd"] for r in rows) * 1000),
    ]
    text = "## End to end\n\n" + table([{"metric": k, "value": v} for k, v in facts], "metric")
    judged = [r for r in answerable if r.get("ragas")]
    if judged:
        categories = list(dict.fromkeys(r["category"] for r in judged))
        text += "\n\n## RAGAS (answerable questions)\n\n" + table(
            [{"metric": m, "all": mean(r["ragas"][m] for r in judged),
              **{c: mean(r["ragas"][m] for r in judged if r["category"] == c) for c in categories},
              "failed to score": sum(r["ragas"][m] is None for r in judged)}
             for m in RAGAS_METRICS], "metric")
    return text + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, help="only the first N questions")
    parser.add_argument("--skip-ragas", action="store_true")
    parser.add_argument("--fresh", action="store_true", help="discard saved progress")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds between questions, for rate limits")
    args = parser.parse_args()

    RESULTS.mkdir(exist_ok=True)
    progress = RESULTS / "answers.jsonl"
    if args.fresh:
        progress.unlink(missing_ok=True)
    done = {}
    if progress.exists():
        done = {r["id"]: r for r in map(json.loads, progress.read_text(encoding="utf-8").splitlines())}
        print(f"Continuing: {len(done)} questions already saved (use --fresh to start over)")

    questions = load_questions()[: args.limit]
    if any(q["id"] not in done for q in questions):
        for name, text in load_corpus().items():
            process_upload(text.encode(), name, SESSION)

    judges = None if args.skip_ragas else build_judges()

    async def run() -> list[dict]:
        rows = []
        for question in questions:
            row = done.get(question["id"])
            stale = row is None
            if stale:
                row = run_pipeline(question)
            if judges and row["evidence"] and row["contexts"] and not row.get("ragas"):
                row["ragas"] = await judge(row, judges)
                stale = True
            rows.append(row)
            if stale:
                done[row["id"]] = row
                progress.write_text("\n".join(json.dumps(r) for r in done.values()) + "\n", encoding="utf-8")
                print(f"{row['id']} {row['category']:<13} route={row['route']:<8} {row['latency_ms']:.0f} ms")
                time.sleep(args.pause)
        return rows

    try:
        rows = asyncio.run(run())
    except UpstreamError as exc:
        raise SystemExit(f"\nStopped: {exc}\nProgress is saved. Run the same command to continue.") from exc
    text = report(rows)
    print("\n" + text)
    (RESULTS / "end_to_end.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()

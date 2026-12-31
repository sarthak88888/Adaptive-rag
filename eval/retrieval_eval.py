"""Compare retrieval modes on the labeled questions.

    python -m eval.retrieval_eval                      # all four modes, needs GOOGLE_API_KEY
    python -m eval.retrieval_eval --modes bm25         # offline and free
    python -m eval.retrieval_eval --modes bm25 --min-mrr 0.8   # fail if quality drops (CI)
"""
import argparse
import json
import sys
import time

import numpy as np

from eval.common import RESULTS, load_corpus, load_questions, mean, score_ranking, table
from src.core import config
from src.llms import gemini
from src.rag import reranker
from src.rag.document_upload import chunk_pages
from src.rag.hybrid import SessionIndex, normalize

MODES = ["bm25", "dense", "hybrid", "hybrid+rerank"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=MODES)
    parser.add_argument("--min-mrr", type=float, help="exit 1 if any mode scores below this")
    parser.add_argument("--pause", type=float, default=0.0, help="seconds between questions, for rate limits")
    args = parser.parse_args()

    if "hybrid+rerank" in args.modes and reranker.load() is None:
        sys.exit("The reranker could not be loaded, so 'hybrid+rerank' would only repeat 'hybrid'.")
    chunks = [
        {**chunk, "name": name}
        for name, text in load_corpus().items() for chunk in chunk_pages([text], paged=False)
    ]
    if args.modes == ["bm25"]:
        vectors = np.zeros((len(chunks), 1), dtype=np.float32)
    else:
        vectors = normalize(gemini.embed_documents([c["text"] for c in chunks]))
    index = SessionIndex(chunks, vectors)
    questions = [q for q in load_questions() if q["evidence"]]
    print(f"{len(questions)} answerable questions, {len(chunks)} chunks\n")

    details = []
    for question in questions:
        for mode in args.modes:
            start = time.perf_counter()
            ranked = index.search(question["question"], mode=mode.removesuffix("+rerank"))
            if mode.endswith("+rerank"):
                ranked = reranker.rerank(question["question"], ranked, top_k=config.RERANK_CANDIDATES)
            details.append({
                "id": question["id"], "category": question["category"], "mode": mode,
                "latency_ms": (time.perf_counter() - start) * 1000,
                **score_ranking(ranked, question["evidence"]),
            })
        time.sleep(args.pause)

    metrics = ["hit@1", "hit@3", "hit@5", "recall@5", "mrr", "latency_ms"]
    summary = [
        {"mode": mode, **{m: mean(d[m] for d in details if d["mode"] == mode) for m in metrics}}
        for mode in args.modes
    ]
    categories = list(dict.fromkeys(q["category"] for q in questions))
    by_category = [
        {"mode": mode, **{c: mean(d["mrr"] for d in details if d["mode"] == mode and d["category"] == c)
                          for c in categories}}
        for mode in args.modes
    ]
    report = f"## Retrieval\n\n{table(summary, 'mode')}\n\n### MRR by question type\n\n{table(by_category, 'mode')}\n"
    print(report)
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / "retrieval.md").write_text(report, encoding="utf-8")
    (RESULTS / "retrieval.json").write_text(json.dumps(details, indent=2), encoding="utf-8")

    if args.min_mrr is not None and (low := [s["mode"] for s in summary if s["mrr"] < args.min_mrr]):
        sys.exit(f"MRR below {args.min_mrr}: {', '.join(low)}")


if __name__ == "__main__":
    main()

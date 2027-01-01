# Adaptive RAG 🧠

**A self-correcting RAG system that decides where to look, cites its sources and measures itself.**

For every question it chooses between your uploaded documents, general knowledge and a live web search. It checks whether what it found is relevant, retries once with a better query if not, and says so when it can't find an answer.

Built with FastAPI, LangGraph, Google Gemini, FAISS, MongoDB and Streamlit.

**[▶ Try the live demo](https://adaptive-rag-nmdxqlbejlmntcgqew2pjp.streamlit.app)** (if it is asleep, click the button to wake it)

---

## ✨ What it does

- **Smart routing.** One LLM call picks the route, using a preview of the session's documents and the recent conversation. The same call rewrites follow-ups like "and for annual plans?" into full questions.
- **Hybrid search.** BM25 finds exact terms, codes and numbers. FAISS finds passages with the same meaning in different words. Reciprocal rank fusion merges the two.
- **Cross-encoder reranking.** `ms-marco-MiniLM-L-6-v2` rescores the best 15 candidates and keeps 5. It runs on ONNX Runtime, so PyTorch isn't needed. It is switched off in the free live demo to save memory.
- **Source citations.** Claims carry `[1]` markers that link to the file, page or URL. Markers that point to no real source are removed.
- **Self-correction with a limit.** Irrelevant results trigger one rewritten search, then an honest "I couldn't find it".
- **Latency and cost tracking.** Each answer reports time per stage, tokens and cost. `/metrics/summary` gives p50, p95 and totals.
- **Evaluation.** 76 labeled questions, a retrieval benchmark and RAGAS scoring.

## 🏗️ Architecture

```mermaid
flowchart TD
    Q[Question] --> A[Analyze: hybrid preview + route + standalone question]
    A -->|general| G[General answer]
    A -->|index| R[BM25 + FAISS, fused, then reranked]
    A -->|search| W[Tavily web search]
    R --> C{Relevant?}
    W --> C
    C -->|yes| N[Generate with citations]
    C -->|no, first time| X[Rewrite query]
    X -->|same source| R
    X -->|same source| W
    C -->|no, again| Z[Say it was not found]
```

A typical document question takes 3 LLM calls: route, grade, generate.

## 📂 Project structure

```
src/
├── main.py                   # App, /health, /ready
├── api/routes.py             # Endpoints
├── api/guards.py             # API key, rate limits, daily budget
├── core/config.py            # Every setting, from environment variables
├── core/tracking.py          # Latency, tokens, cost
├── config/                   # prompts.yaml, pricing.yaml
├── llms/gemini.py            # All Gemini calls
├── db/                       # MongoDB and SQLite storage, same interface
├── rag/graph_builder.py      # The LangGraph state machine
├── rag/hybrid.py             # BM25 + FAISS + fusion
├── rag/bm25.py, reranker.py, citations.py, document_upload.py
└── tools/web_search.py
standalone/app.py             # API and chat UI as one app (used by the live demo)
streamlit_app/                # Chat UI on its own, for deploying separately
eval/                         # Corpus, questions, benchmarks
tests/
```

---

## 🚀 Run it locally

You need Python 3.11, a [Gemini API key](https://aistudio.google.com/apikey) and, for web search, a [Tavily key](https://app.tavily.com).

```bash
python3.11 -m venv venv
source venv/bin/activate                  # Windows: .\venv\Scripts\Activate.ps1
pip install -r standalone/requirements.txt
cp .env.example .env                      # then fill in the keys
streamlit run standalone/app.py
```

To run the API and the UI as separate processes, leave `API_KEY` empty in `.env` and use two terminals:

```bash
uvicorn src.main:app --reload --port 8000
streamlit run streamlit_app/app.py
```

Without `MONGODB_URL`, data goes to a local SQLite file, so no database setup is needed. To run everything including MongoDB: `docker compose up --build`.

Tests: `pip install -r requirements-dev.txt && python -m pytest`

---

## 📊 Evaluation

`eval/questions.jsonl` has 76 questions over 8 documents about a fictional cloud platform:

| Type | Count | Tests |
|---|---|---|
| exact | 16 | Error codes, commands, settings |
| paraphrase | 24 | Questions worded unlike the document |
| number | 14 | The right value among similar ones |
| multi | 8 | Answers that need two passages |
| unanswerable | 8 | Does it decline instead of inventing? |
| general, search | 6 | Routing |

Each answerable question is labeled with quotes from the source text, so labels stay valid when chunk settings change.

```bash
python -m eval.retrieval_eval               # BM25 vs dense vs hybrid vs hybrid+rerank
pip install -r eval/requirements.txt        # best in a separate virtual environment
python -m eval.ragas_eval --limit 5         # trial run
python -m eval.ragas_eval                   # full run, resumes if interrupted
```

On Gemini's free tier add `--pause 10` or more. Results are written to `eval/results/`.

### Results

62 answerable questions, 25 chunks, `gemini-embedding-001` embeddings, run on 1 January 2027:

| mode | hit@1 | hit@3 | hit@5 | recall@5 | MRR |
|---|---|---|---|---|---|
| BM25 | 0.645 | 0.774 | 0.823 | 0.806 | 0.720 |
| Dense (FAISS) | **0.855** | **0.968** | **0.968** | **0.960** | **0.912** |
| Hybrid | 0.774 | 0.871 | 0.935 | 0.927 | 0.844 |
| Hybrid + rerank | 0.790 | 0.887 | 0.935 | 0.935 | 0.852 |

MRR by question type:

| mode | exact | paraphrase | number | multi |
|---|---|---|---|---|
| BM25 | 1.000 | 0.329 | 0.946 | 0.938 |
| Dense (FAISS) | 1.000 | **0.873** | 0.830 | 1.000 |
| Hybrid | 1.000 | 0.649 | 0.911 | 1.000 |
| Hybrid + rerank | 0.969 | 0.660 | **0.964** | 1.000 |

**What this shows**

- **Dense search alone scored best overall.** Hybrid clearly beat BM25 but did not beat dense.
- **The gap comes from paraphrases.** BM25 does badly on them, and fusion gives both rankings equal weight, so its poor results pull the good dense results down.
- **Hybrid helps when one value has to be picked out among similar ones.** On number questions, hybrid with reranking scored 0.964 against 0.830 for dense.
- **Reranking added little overall** (0.844 to 0.852) for about 190 ms more per query on a laptop.

The next experiment is to give dense results more weight in the fusion, tuned on a separate set of questions. The app keeps hybrid search for now: at 5 results, which is what the LLM receives, the difference from dense is 2 questions out of 62.

**Limits of this benchmark.** The corpus is small and synthetic, so compare configurations with it rather than quoting scores as real-world accuracy. Add questions from your own documents: put files in `eval/corpus/` and lines in `questions.jsonl`. The tests check that every quote exists.

---

## 🌐 Deploy

### Option A: one free app (used by the live demo)

`standalone/app.py` runs the API and the chat screen in one process on Streamlit Community Cloud.

1. Create a free MongoDB Atlas cluster. Under Network Access allow `0.0.0.0/0`, and use a strong password.
2. On [Streamlit Community Cloud](https://share.streamlit.io), create an app with main file `standalone/app.py` and Python 3.11.
3. Add these secrets, and do not set `API_URL`:
   ```toml
   GOOGLE_API_KEY = "..."
   TAVILY_API_KEY = "..."
   MONGODB_URL = "mongodb+srv://..."
   ```

### Option B: separate API and UI

The API and the UI deploy separately. Both need the same `API_KEY`.

**1. Database.** Create a free MongoDB Atlas cluster and allow access from your host. Most hosts have a temporary disk, so without MongoDB every restart loses all uploads.

**2. API.** The `Dockerfile` runs on any container host.

| Host | Reranking | Notes |
|---|---|---|
| Google Cloud Run, 1 CPU, 2 GB | Yes | Scales to zero, has a monthly free allowance, needs a billing account |
| Render free, 0.1 CPU, 512 MB | No | `render.yaml` is ready. Sleeps after 15 idle minutes, and in our tests (January 2027) it did not wake again without a redeploy |
| Any host with 1 CPU and 2 GB | Yes | Railway, Fly.io, a VPS |

Cloud Run:
```bash
gcloud run deploy adaptive-rag-api --source . --region asia-south1 \
  --cpu 1 --memory 2Gi --max-instances 1 --concurrency 20 --allow-unauthenticated \
  --set-env-vars "GOOGLE_API_KEY=...,TAVILY_API_KEY=...,MONGODB_URL=...,API_KEY=...,ADMIN_KEY=..."
```
Keep `--max-instances 1`, because rate limits are counted in memory. For anything beyond a demo, use Secret Manager instead of `--set-env-vars`.

**3. UI.** On Streamlit Community Cloud, set the main file to `streamlit_app/app.py` and add these secrets:
```toml
API_URL = "https://your-api-url"
API_KEY = "the same value as the API"
```

**4. Check.** `/ready` should show `"database": "ok"` and the reranker as `ready` (or `disabled` on Render free).

### Built-in protection

| Setting | Default | Purpose |
|---|---|---|
| `API_KEY` | off | Only your UI can call the API. **Set it before going live** with Option B. Option A creates its own |
| `DAILY_BUDGET_USD` | 1.0 | Stops answering once the day's tracked cost reaches this |
| `SESSION_REQUESTS_PER_MIN` / `GLOBAL_REQUESTS_PER_MIN` | 10 / 60 | Rate limits |
| `MAX_UPLOAD_MB` / `MAX_CHUNKS_PER_SESSION` | 10 / 1000 | Upload limits |
| `SESSION_TTL_DAYS` | 7 | Uploads and chats are deleted after this |

The budget uses the prices in `src/config/pricing.yaml`. Keep them current, and set a hard limit in Google Cloud billing too. Embedding tokens are estimated, LLM tokens are exact.

---

## 📡 API

Send `X-API-Key` with every `/rag` request when `API_KEY` is set. A `session_id` is 16 to 64 letters, digits, `-` or `_`. Use a UUID, since knowing it grants access to the session.

| Endpoint | Purpose |
|---|---|
| `POST /rag/query` | Ask: `{"query": "...", "session_id": "..."}` |
| `POST /rag/documents/upload` | Form fields `file`, `session_id`, `description` |
| `GET /rag/documents/{session_id}` | List documents |
| `GET /rag/history/{session_id}` | Latest messages, oldest first |
| `DELETE /rag/sessions/{session_id}` | Delete everything in a session |
| `GET /metrics/summary?hours=24` | Usage totals, needs `X-Admin-Key` |
| `GET /health`, `GET /ready` | Liveness and readiness |

```json
{
  "result": {"type": "ai", "content": "Refunds are possible within 30 days [1]."},
  "citations": [{"id": 1, "source": "policy.pdf", "page": 3, "url": null, "snippet": "..."}],
  "route": "index",
  "metrics": {"latency_ms": 1840.2, "stages_ms": {"route": 610.4, "rerank": 540.1},
              "input_tokens": 2975, "output_tokens": 75, "llm_calls": 3, "cost_usd": 0.00108}
}
```

---

## 🔒 Design decisions

- **Per-session isolation.** Every query is filtered by session, and uploads add to a session instead of replacing it.
- **No pickle files.** Chunks and vectors are stored as plain data and the FAISS index is rebuilt in memory. The earlier version loaded pickled indexes from a path built with the user's session id, which was unsafe on a public server.
- **Direct retrieval instead of a ReAct agent.** The router has already decided to search, so an agent deciding again only added two LLM calls.
- **Own BM25.** `rank_bm25` gives zero or negative weight to words found in half the chunks or more, which breaks ranking on short documents.
- **One rerank at a time.** Parallel runs multiplied memory use. If the queue is longer than 3 seconds, reranking is skipped for that request.
- **Works when parts fail.** If query embedding fails, BM25 carries on. If the reranker fails, the fused order is used.
- **Messages are saved after success,** so a failed request never leaves an unanswered question in the history.

## 🗺️ Next steps

- Stream answers as they are generated
- OCR for scanned PDFs
- User accounts, in place of unguessable session ids

---
## 👤 Author

**Sarthak Pundir**
NIT Hamirpur, CSE
[GitHub](https://github.com/sarthak88888)

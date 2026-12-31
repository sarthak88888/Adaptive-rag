FROM python:3.11-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 RERANK_CACHE_DIR=/app/models

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src
# Bake the reranker into the image so a cold start doesn't download it.
RUN python -m src.rag.reranker

RUN useradd --create-home app && mkdir -p data && chown app data
USER app
ENV HF_HUB_OFFLINE=1

EXPOSE 8000
# One worker: rate limits and the index cache live in memory.
CMD ["sh", "-c", "exec uvicorn src.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]

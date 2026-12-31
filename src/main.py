import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware

from src.api.routes import admin, router
from src.core import config
from src.db import get_store
from src.rag import reranker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if not config.GOOGLE_API_KEY:
        log.error("GOOGLE_API_KEY is not set: uploads and questions will fail")
    # In the background, so the port opens quickly on hosts that wait for it.
    threading.Thread(target=reranker.load, daemon=True).start()
    yield


app = FastAPI(title="Adaptive RAG", lifespan=lifespan)
if config.ALLOWED_ORIGINS:  # only needed if a browser app calls the API directly
    app.add_middleware(CORSMiddleware, allow_origins=config.ALLOWED_ORIGINS,
                       allow_methods=["GET", "POST", "DELETE"], allow_headers=["*"])
app.include_router(router)
app.include_router(admin)


@app.get("/")
def root():
    return {"status": "Adaptive RAG API is running"}


@app.get("/health")
def health():
    """Is the process up? Hosts poll this, so it touches nothing else."""
    return {"status": "ok"}


@app.get("/ready")
def ready(response: Response):
    """Can it serve requests? Checks the database and reports the reranker state."""
    try:
        get_store().ping()
        database = "ok"
    except Exception:
        log.exception("Database check failed")
        database = "unreachable"
        response.status_code = 503
    return {"database": database, "reranker": reranker.status()}

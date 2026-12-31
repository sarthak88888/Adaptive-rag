"""All runtime settings, read once from the environment (or a local .env)."""
import os

from dotenv import load_dotenv

load_dotenv()


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# --- Providers ---
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
TAVILY_API_KEY = os.getenv("TAVILY_API_KEY", "")
# Pinned rather than "-latest" so cost tracking and benchmarks stay comparable.
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "models/gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))
LLM_TIMEOUT_S = float(os.getenv("LLM_TIMEOUT_S", "45"))

# --- Storage: MongoDB when MONGODB_URL is set, otherwise a local SQLite file ---
MONGODB_URL = os.getenv("MONGODB_URL", "")
MONGODB_DB_NAME = os.getenv("MONGODB_DB_NAME") or "adaptive_rag"
SQLITE_PATH = os.getenv("SQLITE_PATH", "data/adaptive_rag.db")
SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "7"))
METRICS_TTL_DAYS = int(os.getenv("METRICS_TTL_DAYS", "30"))

# --- Retrieval ---
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1000"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "150"))
RETRIEVE_K = int(os.getenv("RETRIEVE_K", "20"))  # taken from each of BM25 and FAISS
RERANK_CANDIDATES = int(os.getenv("RERANK_CANDIDATES", "15"))  # fused list -> reranker
TOP_K = int(os.getenv("TOP_K", "5"))  # sources handed to the LLM
RERANK_ENABLED = _bool("RERANK_ENABLED", True)
RERANK_MODEL = os.getenv("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
RERANK_CACHE_DIR = os.getenv("RERANK_CACHE_DIR") or None
RERANK_MODEL_PATH = os.getenv("RERANK_MODEL_PATH") or None  # use local files, no download
RERANK_THREADS = int(os.getenv("RERANK_THREADS", "0")) or None
RERANK_MAX_WAIT_S = float(os.getenv("RERANK_MAX_WAIT_S", "3"))  # then skip reranking
MAX_REWRITES = int(os.getenv("MAX_REWRITES", "1"))
HISTORY_MESSAGES = int(os.getenv("HISTORY_MESSAGES", "6"))
INDEX_CACHE_SESSIONS = int(os.getenv("INDEX_CACHE_SESSIONS", "16"))

# --- Limits for a public deployment ---
API_KEY = os.getenv("API_KEY", "")  # shared secret between the UI and the API
ADMIN_KEY = os.getenv("ADMIN_KEY", "")  # required to read /metrics/summary
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
MAX_UPLOAD_MB = float(os.getenv("MAX_UPLOAD_MB", "10"))
MAX_CHUNKS_PER_SESSION = int(os.getenv("MAX_CHUNKS_PER_SESSION", "1000"))
SESSION_REQUESTS_PER_MIN = int(os.getenv("SESSION_REQUESTS_PER_MIN", "10"))
GLOBAL_REQUESTS_PER_MIN = int(os.getenv("GLOBAL_REQUESTS_PER_MIN", "60"))
DAILY_BUDGET_USD = float(os.getenv("DAILY_BUDGET_USD", "1.0"))  # 0 disables the cap

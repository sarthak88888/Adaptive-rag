"""Checks that keep a public deployment from being abused or running up a bill."""
import secrets
import threading
import time
from collections import deque
from datetime import datetime, timezone

from fastapi import Header, HTTPException

from src.core import config
from src.db import get_store


def require_api_key(x_api_key: str = Header(default="")) -> None:
    if config.API_KEY and not secrets.compare_digest(x_api_key.encode(), config.API_KEY.encode()):
        raise HTTPException(401, "Missing or wrong API key.")


def require_admin(x_admin_key: str = Header(default="")) -> None:
    if not config.ADMIN_KEY:
        raise HTTPException(404, "Set ADMIN_KEY to enable this endpoint.")
    if not secrets.compare_digest(x_admin_key.encode(), config.ADMIN_KEY.encode()):
        raise HTTPException(401, "Missing or wrong admin key.")


class SlidingWindow:
    """Requests per minute, in memory. Counts are per process, so run a single worker."""

    def __init__(self, window_s: float = 60.0):
        self.window = window_s
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def allow(self, limits: dict[str, int]) -> bool:
        """Count one request against every key, or against none if any key is full."""
        now = time.monotonic()
        with self._lock:
            for key in list(self._hits):
                hits = self._hits[key]
                while hits and now - hits[0] > self.window:
                    hits.popleft()
                if not hits:
                    del self._hits[key]
            if any(len(self._hits.get(k, ())) >= limit for k, limit in limits.items()):
                return False
            for key in limits:
                self._hits.setdefault(key, deque()).append(now)
            return True


limiter = SlidingWindow()


def check_limits(session_id: str) -> None:
    if not limiter.allow({
        f"session:{session_id}": config.SESSION_REQUESTS_PER_MIN,
        "global": config.GLOBAL_REQUESTS_PER_MIN,
    }):
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    if config.DAILY_BUDGET_USD > 0:
        midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        if get_store().cost_since(midnight) >= config.DAILY_BUDGET_USD:
            raise HTTPException(429, "This demo has used its budget for today. It resets at midnight UTC.")

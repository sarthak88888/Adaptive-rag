import logging
from functools import lru_cache

from tavily import TavilyClient

from src.core import config
from src.core.tracking import record_web_search, stage

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _client() -> TavilyClient:
    return TavilyClient(api_key=config.TAVILY_API_KEY)


def web_search(query: str) -> list[dict]:
    """Recent news first, then the general web. Returns no sources if Tavily is unavailable."""
    if not config.TAVILY_API_KEY:
        log.warning("TAVILY_API_KEY is not set, web search is off")
        return []
    with stage("web_search"):
        for options in ({"topic": "news", "days": 30}, {}):
            try:
                response = _client().search(query[:400], max_results=3, timeout=15, **options)
            except Exception:
                log.exception("Web search failed")
                return []
            record_web_search()
            results = [r for r in response.get("results", []) if r.get("content")]
            if results:
                return [
                    {
                        "name": r.get("title") or r["url"], "url": r["url"], "page": None,
                        "published": r.get("published_date"), "text": r["content"],
                    }
                    for r in results
                ]
    return []

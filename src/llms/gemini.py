"""Gemini calls. Every call goes through here so usage and errors are handled once."""
import logging
from functools import lru_cache
from typing import TypeVar

from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings
from pydantic import BaseModel

from src.core import config
from src.core.errors import UpstreamError
from src.core.tracking import record_embedding, record_llm, stage

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


def _upstream_error(exc: Exception) -> UpstreamError:
    text = str(exc)
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return UpstreamError("The model provider is rate limiting requests. Try again in a minute.", 429)
    return UpstreamError("The model provider could not be reached. Try again shortly.", 503)


@lru_cache(maxsize=1)
def _llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model=config.LLM_MODEL,
        google_api_key=config.GOOGLE_API_KEY,
        temperature=0,
        timeout=config.LLM_TIMEOUT_S,
        max_retries=2,
    )


@lru_cache(maxsize=1)
def _embedder() -> GoogleGenerativeAIEmbeddings:
    return GoogleGenerativeAIEmbeddings(
        model=config.EMBEDDING_MODEL,
        google_api_key=config.GOOGLE_API_KEY,
        output_dimensionality=config.EMBEDDING_DIM,
    )


def call_text(name: str, prompt: str) -> str:
    with stage(name):
        try:
            message = _llm().invoke(prompt)
        except Exception as exc:
            log.exception("Gemini call failed in stage %s", name)
            raise _upstream_error(exc) from exc
    record_llm(name, message, config.LLM_MODEL)
    return message.text.strip()


def call_structured(name: str, prompt: str, schema: type[T]) -> T | None:
    """Return a parsed object, or None if the model's output did not fit the schema."""
    with stage(name):
        try:
            result = _llm().with_structured_output(schema, include_raw=True).invoke(prompt)
        except Exception as exc:
            log.exception("Gemini call failed in stage %s", name)
            raise _upstream_error(exc) from exc
    record_llm(name, result["raw"], config.LLM_MODEL)
    if result["parsed"] is None:
        log.warning("Unparseable output in stage %s: %s", name, result["parsing_error"])
    return result["parsed"]


def embed_documents(texts: list[str]) -> list[list[float]]:
    with stage("embed"):
        try:
            vectors = _embedder().embed_documents(texts)
        except Exception as exc:
            log.exception("Embedding documents failed")
            raise _upstream_error(exc) from exc
    record_embedding(texts, config.EMBEDDING_MODEL)
    return vectors


def embed_query(text: str) -> list[float]:
    with stage("embed"):
        try:
            vector = _embedder().embed_query(text)
        except Exception as exc:
            raise _upstream_error(exc) from exc
    record_embedding([text], config.EMBEDDING_MODEL)
    return vector

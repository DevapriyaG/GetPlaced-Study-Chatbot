"""Thin wrapper around the Google Gemini SDK (google-genai) with retries for free-tier rate limits."""
from functools import lru_cache
from typing import Any

from google import genai
from google.genai import types
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_exponential

from .config import get_settings


@lru_cache
def client() -> genai.Client:
    return genai.Client(api_key=get_settings().gemini_api_key)


def _retryable(exc: BaseException) -> bool:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code in (429, 500, 503) or "RESOURCE_EXHAUSTED" in str(exc) or "UNAVAILABLE" in str(exc)


_retry = retry(
    retry=retry_if_exception(_retryable),
    wait=wait_exponential(multiplier=2, min=2, max=40),
    stop=stop_after_attempt(6),
    reraise=True,
)


@_retry
def embed(texts: list[str], task_type: str) -> list[list[float]]:
    """task_type: RETRIEVAL_DOCUMENT for chunks, RETRIEVAL_QUERY for questions."""
    s = get_settings()
    res = client().models.embed_content(
        model=s.gemini_embed_model,
        contents=texts,
        config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=s.embed_dim),
    )
    return [e.values for e in res.embeddings]


def embed_query(text: str) -> list[float]:
    return embed([text], "RETRIEVAL_QUERY")[0]


@_retry
def generate(contents: Any, config: types.GenerateContentConfig, model: str | None = None):
    return client().models.generate_content(
        model=model or get_settings().gemini_model, contents=contents, config=config
    )


def generate_json(prompt: str, schema: dict, system: str | None = None, temperature: float = 0.2) -> Any:
    """Structured output: returns parsed JSON matching `schema`."""
    import json

    res = generate(
        prompt,
        types.GenerateContentConfig(
            system_instruction=system,
            temperature=temperature,
            response_mime_type="application/json",
            response_schema=schema,
        ),
    )
    if getattr(res, "parsed", None) is not None:
        return res.parsed
    return json.loads(res.text)

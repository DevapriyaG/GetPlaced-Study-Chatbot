"""Web search tool backed by Gemini's built-in Google Search grounding (no extra API key)."""
from google.genai import types

from .. import llm


def web_search(query: str, max_links: int = 5) -> dict | None:
    """Returns {"title", "url", "content", "links"} or None if nothing was found."""
    res = llm.generate(
        f"Search the web and summarise the most relevant, up-to-date facts for: {query}\n"
        "Be factual and concise. Prefer official docs, reputable tech blogs and recent sources.",
        types.GenerateContentConfig(tools=[types.Tool(google_search=types.GoogleSearch())], temperature=0.1),
    )
    summary = (res.text or "").strip()
    meta = res.candidates[0].grounding_metadata if res.candidates else None
    chunks = (meta.grounding_chunks if meta and meta.grounding_chunks else [])[:max_links]
    links = [{"title": c.web.title or c.web.uri, "url": c.web.uri} for c in chunks if c.web]
    if not summary or not links:
        return None
    return {
        "title": f"Web: {query}",
        "url": links[0]["url"],
        "content": summary,
        "links": links,
    }

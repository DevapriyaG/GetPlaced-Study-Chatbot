from dataclasses import dataclass

from .. import llm
from ..config import get_settings
from ..db import get_db


@dataclass
class Passage:
    chunk_id: int
    document_id: str
    title: str
    page_number: int
    content: str
    similarity: float


def search_notes(user_id: str, query: str, document_ids: list[str] | None = None, k: int | None = None) -> list[Passage]:
    """Hybrid (vector + keyword) search, then drop anything below the relevance floor."""
    s = get_settings()
    vec = llm.embed_query(query)
    rows = (
        get_db()
        .rpc(
            "match_chunks",
            {
                "query_embedding": vec,
                "query_text": query,
                "p_user_id": user_id,
                "match_count": k or s.top_k,
                "p_document_ids": document_ids or None,
            },
        )
        .execute()
        .data
        or []
    )
    passages = [
        Passage(r["id"], r["document_id"], r["title"], r["page_number"], r["content"], float(r["similarity"]))
        for r in rows
    ]
    return [p for p in passages if p.similarity >= s.min_relevance]

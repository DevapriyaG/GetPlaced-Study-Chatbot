"""Long-term memory: durable facts about the student, recalled by semantic similarity."""
import logging

from .. import llm
from ..db import get_db, log_event

log = logging.getLogger(__name__)

DUPLICATE_SIM = 0.90
RECALL_SIM = 0.45


def recall(user_id: str, query: str, k: int = 5) -> list[dict]:
    vec = llm.embed_query(query)
    rows = get_db().rpc("match_memories", {"query_embedding": vec, "p_user_id": user_id, "match_count": k}).execute().data or []
    return [r for r in rows if r["similarity"] >= RECALL_SIM]


def add_memory(user_id: str, content: str, kind: str = "fact") -> dict | None:
    vec = llm.embed([content], "RETRIEVAL_DOCUMENT")[0]
    near = get_db().rpc("match_memories", {"query_embedding": vec, "p_user_id": user_id, "match_count": 1}).execute().data
    if near and near[0]["similarity"] >= DUPLICATE_SIM:
        return None  # already known
    row = {"user_id": user_id, "content": content, "kind": kind, "embedding": vec}
    return get_db().table("memories").insert(row).execute().data[0]


_REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {"type": "string", "description": "Short CS topic label, e.g. 'Operating Systems - Deadlocks'"},
        "memories": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "content": {"type": "string"},
                    "kind": {"type": "string", "enum": ["goal", "weakness", "preference", "fact"]},
                },
                "required": ["content", "kind"],
            },
        },
    },
    "required": ["topic", "memories"],
}

_REFLECT_SYSTEM = """You maintain long-term memory for a placement-prep study assistant.
Given one exchange, return:
- topic: the CS subject + subtopic the student asked about (e.g. "DBMS - Normalization", "DSA - Graphs").
- memories: ONLY durable facts about the STUDENT worth remembering for future sessions
  (target companies/roles, placement timeline, preferred programming language, topics they
  explicitly struggle with, learning preferences). Write each in third person, e.g.
  "Student is targeting Amazon SDE-1 roles". Return [] if nothing durable was revealed.
  Never store the technical content of the answer itself."""


def reflect(user_id: str, session_id: str, question: str, answer: str) -> None:
    """Background task after every chat turn: tag the topic for progress tracking + extract memories."""
    try:
        out = llm.generate_json(
            f"STUDENT: {question}\n\nASSISTANT: {answer[:2000]}", _REFLECT_SCHEMA, system=_REFLECT_SYSTEM
        )
        log_event(user_id, "question", out.get("topic"), {"session_id": session_id})
        for m in out.get("memories", [])[:3]:
            add_memory(user_id, m["content"], m.get("kind", "fact"))
    except Exception:  # noqa: BLE001 - reflection must never break chat
        log.exception("reflection failed")
        log_event(user_id, "question", None, {"session_id": session_id})

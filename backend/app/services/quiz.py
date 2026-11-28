"""MCQ generation grounded in the student's notes (every question carries its source page)."""
import random

from .. import llm
from ..db import get_db
from .retrieval import Passage, search_notes

_SCHEMA = {
    "type": "object",
    "properties": {
        "questions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "answer_index": {"type": "integer"},
                    "explanation": {"type": "string"},
                    "source_id": {"type": "string", "description": "Passage id like P3 the question is based on"},
                },
                "required": ["question", "options", "answer_index", "explanation", "source_id"],
            },
        }
    },
    "required": ["questions"],
}

_SYSTEM = """You write placement-exam style multiple-choice questions for CSE students.
Rules: use ONLY facts in the given passages; exactly 4 options; one correct answer;
plausible distractors; explanation of 1-2 sentences; set source_id to the passage used.
Vary question types (concept, output prediction, complexity, scenario)."""


def _sample_document(user_id: str, document_id: str, n: int) -> list[Passage]:
    rows = (
        get_db().table("chunks").select("id,document_id,page_number,content,documents(title)")
        .eq("user_id", user_id).eq("document_id", document_id).limit(400).execute().data or []
    )
    rows = random.sample(rows, min(n, len(rows)))
    return [
        Passage(r["id"], r["document_id"], (r.get("documents") or {}).get("title", ""), r["page_number"], r["content"], 1.0)
        for r in rows
    ]


def generate_quiz(user_id: str, topic: str | None, document_id: str | None, num: int, difficulty: str) -> dict:
    if topic:
        passages = search_notes(user_id, topic, [document_id] if document_id else None, k=10)
    elif document_id:
        passages = _sample_document(user_id, document_id, 10)
    else:
        raise ValueError("Give a topic or pick a document.")
    if not passages:
        raise LookupError("Your notes don't cover this topic yet - upload material on it first.")

    ids = {f"P{i + 1}": p for i, p in enumerate(passages)}
    ctx = "\n\n".join(f"[{pid}] ({p.title}, page {p.page_number})\n{p.content}" for pid, p in ids.items())
    out = llm.generate_json(
        f"Difficulty: {difficulty}. Write {num} questions.\n\nPASSAGES:\n{ctx}", _SCHEMA, system=_SYSTEM, temperature=0.6
    )

    questions = []
    for q in out.get("questions", [])[:num]:
        src = ids.get(q.get("source_id"))
        opts = q.get("options", [])
        if not src or len(opts) != 4 or not 0 <= q.get("answer_index", -1) < 4:
            continue  # drop malformed / ungrounded questions
        questions.append({
            "question": q["question"], "options": opts, "answer_index": q["answer_index"],
            "explanation": q["explanation"], "source": {"title": src.title, "page_number": src.page_number, "document_id": src.document_id},
        })
    if not questions:
        raise RuntimeError("Couldn't generate valid questions, please try again.")

    label = topic or (passages[0].title if passages else "Quiz")
    row = get_db().table("quizzes").insert({
        "user_id": user_id, "document_id": document_id, "topic": label, "difficulty": difficulty,
        "questions": questions, "total": len(questions),
    }).execute().data[0]
    return public_quiz(row)


def public_quiz(row: dict) -> dict:
    """Strip answers unless the quiz is completed."""
    done = row.get("completed_at") is not None
    qs = row["questions"] if done else [{"question": q["question"], "options": q["options"]} for q in row["questions"]]
    return {k: row.get(k) for k in ("id", "topic", "difficulty", "total", "score", "user_answers", "created_at", "completed_at")} | {"questions": qs}

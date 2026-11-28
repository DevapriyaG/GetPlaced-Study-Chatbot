"""Quiz, progress and memory endpoints."""
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import current_user
from ..db import get_db, log_event
from ..services import memory
from ..services.progress import compute_progress
from ..services.quiz import generate_quiz, public_quiz

router = APIRouter(tags=["study"])


# ---------------- quizzes ----------------
class QuizRequest(BaseModel):
    topic: str | None = None
    document_id: str | None = None
    num_questions: int = Field(5, ge=1, le=15)
    difficulty: Literal["easy", "medium", "hard"] = "medium"


class QuizSubmit(BaseModel):
    answers: list[int]


@router.post("/quizzes")
def create_quiz(body: QuizRequest, user_id: str = Depends(current_user)):
    try:
        return generate_quiz(user_id, body.topic, body.document_id, body.num_questions, body.difficulty)
    except (ValueError, LookupError) as e:
        raise HTTPException(400, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))


@router.get("/quizzes")
def list_quizzes(user_id: str = Depends(current_user)):
    rows = get_db().table("quizzes").select("id,topic,difficulty,score,total,created_at,completed_at").eq("user_id", user_id).order("created_at", desc=True).limit(50).execute().data
    return rows


def _own_quiz(quiz_id: str, user_id: str) -> dict:
    rows = get_db().table("quizzes").select("*").eq("id", quiz_id).eq("user_id", user_id).execute().data
    if not rows:
        raise HTTPException(404, "Quiz not found")
    return rows[0]


@router.get("/quizzes/{quiz_id}")
def get_quiz(quiz_id: str, user_id: str = Depends(current_user)):
    return public_quiz(_own_quiz(quiz_id, user_id))


@router.post("/quizzes/{quiz_id}/submit")
def submit_quiz(quiz_id: str, body: QuizSubmit, user_id: str = Depends(current_user)):
    q = _own_quiz(quiz_id, user_id)
    if q["completed_at"]:
        raise HTTPException(409, "Quiz already submitted")
    if len(body.answers) != len(q["questions"]):
        raise HTTPException(400, "Answer every question")
    score = sum(1 for a, qq in zip(body.answers, q["questions"]) if a == qq["answer_index"])
    row = get_db().table("quizzes").update({
        "user_answers": body.answers, "score": score, "completed_at": datetime.now(timezone.utc).isoformat(),
    }).eq("id", quiz_id).execute().data[0]
    log_event(user_id, "quiz_completed", q["topic"], {"quiz_id": quiz_id, "score": score, "total": q["total"]})
    if q["total"] and score / q["total"] < 0.5:
        memory.add_memory(user_id, f"Student scored low ({score}/{q['total']}) on {q['topic']} and should revise it", "weakness")
    return public_quiz(row)


# ---------------- progress ----------------
@router.get("/progress")
def progress(user_id: str = Depends(current_user)):
    return compute_progress(user_id)


# ---------------- memory ----------------
class NewMemory(BaseModel):
    content: str = Field(min_length=3, max_length=500)
    kind: Literal["goal", "weakness", "preference", "fact"] = "fact"


@router.get("/memories")
def list_memories(user_id: str = Depends(current_user)):
    return get_db().table("memories").select("id,content,kind,created_at").eq("user_id", user_id).order("created_at", desc=True).execute().data


@router.post("/memories")
def create_memory(body: NewMemory, user_id: str = Depends(current_user)):
    row = memory.add_memory(user_id, body.content, body.kind)
    if not row:
        raise HTTPException(409, "A very similar memory already exists")
    return {k: row[k] for k in ("id", "content", "kind", "created_at")}


@router.delete("/memories/{memory_id}", status_code=204)
def delete_memory(memory_id: int, user_id: str = Depends(current_user)):
    get_db().table("memories").delete().eq("id", memory_id).eq("user_id", user_id).execute()

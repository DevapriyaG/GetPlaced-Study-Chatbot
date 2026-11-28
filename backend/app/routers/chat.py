from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import current_user
from ..db import get_db
from ..services import memory
from ..services.agent import Agent

router = APIRouter(prefix="/sessions", tags=["chat"])
HISTORY_TURNS = 10


class NewSession(BaseModel):
    title: str | None = None


class Ask(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    allow_web: bool = False
    document_ids: list[str] | None = None


def _own_session(session_id: str, user_id: str) -> dict:
    rows = get_db().table("chat_sessions").select("*").eq("id", session_id).eq("user_id", user_id).execute().data
    if not rows:
        raise HTTPException(404, "Session not found")
    return rows[0]


@router.get("")
def list_sessions(user_id: str = Depends(current_user)):
    return get_db().table("chat_sessions").select("*").eq("user_id", user_id).order("updated_at", desc=True).limit(100).execute().data


@router.post("")
def create_session(body: NewSession, user_id: str = Depends(current_user)):
    row = {"user_id": user_id, "title": body.title or "New study session"}
    return get_db().table("chat_sessions").insert(row).execute().data[0]


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: str, user_id: str = Depends(current_user)):
    _own_session(session_id, user_id)
    get_db().table("chat_sessions").delete().eq("id", session_id).execute()


@router.get("/{session_id}/messages")
def get_messages(session_id: str, user_id: str = Depends(current_user)):
    _own_session(session_id, user_id)
    return get_db().table("messages").select("*").eq("session_id", session_id).order("id").execute().data


@router.post("/{session_id}/messages")
def ask(session_id: str, body: Ask, bg: BackgroundTasks, user_id: str = Depends(current_user)):
    db = get_db()
    session = _own_session(session_id, user_id)

    history = (
        db.table("messages").select("role,content").eq("session_id", session_id)
        .order("id", desc=True).limit(HISTORY_TURNS).execute().data or []
    )[::-1]

    user_msg = db.table("messages").insert(
        {"session_id": session_id, "user_id": user_id, "role": "user", "content": body.content}
    ).execute().data[0]

    try:
        result = Agent(user_id, body.allow_web, body.document_ids).run(body.content, history)
    except Exception as e:  # noqa: BLE001
        db.table("messages").delete().eq("id", user_msg["id"]).execute()
        raise HTTPException(502, f"The AI service failed: {str(e)[:200]}")

    bot_msg = db.table("messages").insert({
        "session_id": session_id, "user_id": user_id, "role": "assistant", "content": result.text,
        "citations": result.citations, "grounded": result.grounded, "tool_trace": result.tool_trace,
    }).execute().data[0]

    update = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if session["title"] == "New study session":
        update["title"] = body.content[:60]
    db.table("chat_sessions").update(update).eq("id", session_id).execute()

    if result.grounded != "chat":
        bg.add_task(memory.reflect, user_id, session_id, body.content, result.text)
    return {"user": user_msg, "assistant": bot_msg}

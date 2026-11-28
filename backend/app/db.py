from functools import lru_cache

from supabase import Client, create_client

from .config import get_settings

BUCKET = "documents"


@lru_cache
def get_db() -> Client:
    s = get_settings()
    return create_client(s.supabase_url, s.supabase_service_role_key)


def log_event(user_id: str, event_type: str, topic: str | None = None, metadata: dict | None = None) -> None:
    get_db().table("study_events").insert(
        {"user_id": user_id, "event_type": event_type, "topic": topic, "metadata": metadata or {}}
    ).execute()

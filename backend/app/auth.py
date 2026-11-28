"""Verifies the Supabase access token the frontend sends as `Authorization: Bearer <jwt>`."""
import time

from fastapi import Header, HTTPException

from .db import get_db

_cache: dict[str, tuple[str, float]] = {}
_TTL = 60.0


def current_user(authorization: str = Header(default="")) -> str:
    if not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()

    hit = _cache.get(token)
    if hit and hit[1] > time.time():
        return hit[0]

    try:
        res = get_db().auth.get_user(token)
    except Exception:
        raise HTTPException(401, "Invalid or expired session")
    if not res or not res.user:
        raise HTTPException(401, "Invalid or expired session")

    _cache[token] = (res.user.id, time.time() + _TTL)
    if len(_cache) > 5000:
        _cache.clear()
    return res.user.id

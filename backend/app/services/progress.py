"""Aggregates study_events + quizzes into progress stats (used by the dashboard and the agent tool)."""
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

from ..db import get_db


def _day(ts: str) -> date:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc).date()


def compute_progress(user_id: str, days: int = 30) -> dict:
    db = get_db()
    since = (datetime.now(timezone.utc) - timedelta(days=365)).isoformat()
    events = (
        db.table("study_events").select("event_type,topic,created_at")
        .eq("user_id", user_id).gte("created_at", since).order("created_at").execute().data or []
    )
    quizzes = (
        db.table("quizzes").select("topic,score,total,completed_at")
        .eq("user_id", user_id).not_.is_("completed_at", "null").order("completed_at").execute().data or []
    )
    docs = db.table("documents").select("id", count="exact").eq("user_id", user_id).eq("status", "ready").execute()

    # --- daily activity for the last `days` days
    today = datetime.now(timezone.utc).date()
    per_day: Counter = Counter(_day(e["created_at"]) for e in events)
    activity = [
        {"date": (today - timedelta(days=i)).isoformat(), "count": per_day.get(today - timedelta(days=i), 0)}
        for i in range(days - 1, -1, -1)
    ]

    # --- streak: consecutive active days ending today (or yesterday)
    streak, d = 0, today
    if per_day.get(d, 0) == 0:
        d -= timedelta(days=1)
    while per_day.get(d, 0) > 0:
        streak += 1
        d -= timedelta(days=1)

    # --- topics
    questions_by_topic = Counter(e["topic"] for e in events if e["event_type"] == "question" and e["topic"])
    quiz_scores: dict[str, list[float]] = defaultdict(list)
    for q in quizzes:
        if q["total"]:
            quiz_scores[q["topic"]].append(100 * q["score"] / q["total"])

    topics = []
    for t in set(questions_by_topic) | set(quiz_scores):
        scores = quiz_scores.get(t, [])
        topics.append({
            "topic": t,
            "questions": questions_by_topic.get(t, 0),
            "quizzes": len(scores),
            "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
        })
    topics.sort(key=lambda x: (x["questions"] + 3 * x["quizzes"]), reverse=True)

    weak = sorted((t for t in topics if t["avg_score"] is not None and t["avg_score"] < 60), key=lambda t: t["avg_score"])
    strong = sorted((t for t in topics if t["avg_score"] is not None and t["avg_score"] >= 80), key=lambda t: -t["avg_score"])

    all_scores = [s for v in quiz_scores.values() for s in v]
    return {
        "documents": docs.count or 0,
        "questions_asked": sum(1 for e in events if e["event_type"] == "question"),
        "quizzes_completed": len(quizzes),
        "avg_quiz_score": round(sum(all_scores) / len(all_scores), 1) if all_scores else None,
        "streak_days": streak,
        "activity": activity,
        "quiz_history": [
            {"date": q["completed_at"], "topic": q["topic"], "percent": round(100 * q["score"] / q["total"], 1)}
            for q in quizzes[-20:] if q["total"]
        ],
        "topics": topics[:25],
        "weak_topics": weak[:5],
        "strong_topics": strong[:5],
    }

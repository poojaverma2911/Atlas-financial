"""
Turns everything we know about a user (profile, watchlist, recent chat, notes)
into a compact context block that gets injected into Claude's system prompt.

This is what makes the assistant feel like it "remembers" the user instead of
starting fresh every message.
"""
from sqlalchemy.orm import Session
from app.models import User, Message, WatchlistItem


RECENT_MESSAGE_LIMIT = 16


def build_user_context(session: Session, user: User) -> str:
    parts = []

    profile_bits = []
    if user.role:
        profile_bits.append(f"role: {user.role}")
    if user.sectors_followed:
        profile_bits.append(f"follows: {', '.join(user.sectors_followed)}")
    if user.briefing_time:
        profile_bits.append(f"wants daily briefing at {user.briefing_time} ({user.briefing_timezone})")
    if user.additional_verticals:
        profile_bits.append(f"also interested in: {', '.join(user.additional_verticals)}")
    if profile_bits:
        parts.append("User profile — " + "; ".join(profile_bits) + ".")

    watchlist = (
        session.query(WatchlistItem)
        .filter(WatchlistItem.user_id == user.id, WatchlistItem.active.is_(True))
        .all()
    )
    if watchlist:
        items = ", ".join(f"{w.symbol_or_topic} ({w.kind})" for w in watchlist)
        parts.append(f"Active watchlist: {items}.")

    if user.memory_notes:
        notes = "; ".join(f"{k}: {v}" for k, v in user.memory_notes.items())
        parts.append(f"Learned preferences: {notes}.")

    if not parts:
        parts.append("No prior profile yet — this may be a new or early-stage user.")

    return "\n".join(parts)


def build_recent_history(session: Session, user: User, limit: int = RECENT_MESSAGE_LIMIT):
    """Returns the last N messages as Anthropic-format message dicts (oldest first)."""
    rows = (
        session.query(Message)
        .filter(Message.user_id == user.id)
        .order_by(Message.created_at.desc())
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [{"role": m.role, "content": m.content} for m in rows]

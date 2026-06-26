"""
Conversation history storage for DukanAgent.
Saves and retrieves per-user, per-session turn history from SQLite.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from dukan_agent.memory.database import get_connection


def save_turn(
    user_id: str,
    session_id: str,
    role: str,
    content: str,
    dialect: str | None = None,
    intent: str | None = None,
) -> None:
    """
    Persist a single conversation turn.

    Args:
        user_id: Unique identifier for the customer.
        session_id: Identifier for the current conversation session.
        role: "user" or "assistant".
        content: Message text (should have PII already masked for user turns).
        dialect: Detected dialect at this turn.
        intent: Detected intent at this turn.
    """
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO conversations
                (user_id, session_id, role, content, dialect, intent)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, session_id, role, content, dialect, intent),
        )


def get_recent_history(
    user_id: str,
    limit: int = 10,
    session_id: str | None = None,
) -> list[dict[str, Any]]:
    """
    Retrieve the most recent conversation turns for a user.

    Args:
        user_id: The customer identifier.
        limit: Maximum number of turns to return (default 10).
        session_id: If provided, filter to that session only.

    Returns:
        List of turn dicts (role, content, dialect, intent, created_at),
        ordered oldest-first so it can be passed directly to a chat model.
    """
    with get_connection() as conn:
        if session_id:
            rows = conn.execute(
                """
                SELECT role, content, dialect, intent, created_at
                FROM conversations
                WHERE user_id = ? AND session_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (user_id, session_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT role, content, dialect, intent, created_at
                FROM conversations
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()

    # Reverse so the list is oldest-first
    return [dict(r) for r in reversed(rows)]


def get_cross_session_summary(user_id: str, days: int = 30) -> list[dict[str, Any]]:
    """
    Retrieve a condensed history of the user's recent activity across sessions.

    Used to build context for the "remember previous conversations" feature.

    Args:
        user_id: The customer identifier.
        days: How many days back to look (default 30).

    Returns:
        List of recent user turns only (assistant turns excluded for brevity).
    """
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT role, content, dialect, intent, created_at
            FROM conversations
            WHERE user_id = ?
              AND role = 'user'
              AND created_at >= datetime('now', ? || ' days')
            ORDER BY created_at DESC
            LIMIT 20
            """,
            (user_id, f"-{days}"),
        ).fetchall()

    return [dict(r) for r in reversed(rows)]


def count_sessions(user_id: str) -> int:
    """Return total number of distinct sessions for a user."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(DISTINCT session_id) AS n FROM conversations WHERE user_id = ?",
            (user_id,),
        ).fetchone()
    return row["n"] if row else 0

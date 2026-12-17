"""Daily message caps. Everyone shares one model account, so no single user may use it all up."""
import os

from fastapi import HTTPException

from .auth import now
from .db import get_db


def _limit(name: str, default: int) -> int:
    return int(os.environ.get(name) or default)


def spend(user_id: str) -> None:
    """Count one message against the user and the app, or raise 429 and count nothing."""
    day = now().date().isoformat()
    caps = [
        (user_id, _limit("DAILY_MESSAGES_PER_USER", 100),
         "that's your messages for today. come back tomorrow"),
        ("*", _limit("DAILY_MESSAGES_TOTAL", 600),
         "she's at capacity for today. come back tomorrow"),
    ]
    # One transaction: raising inside it rolls back any count already taken.
    with get_db() as db:
        for scope, cap, message in caps:
            row = db.execute(
                "INSERT INTO usage (scope, day, used) VALUES (?, ?, 1)"
                " ON CONFLICT (scope, day) DO UPDATE SET used = usage.used + 1 RETURNING used",
                (scope, day),
            ).fetchone()
            if row["used"] > cap:
                raise HTTPException(429, message)

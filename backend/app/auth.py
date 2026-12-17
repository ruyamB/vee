import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, HTTPException

from .db import get_db

COOKIE = "session"
SESSION_DAYS = 30
_ph = PasswordHasher()


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, pw)
    except (VerifyMismatchError, Exception):
        return False


def now() -> datetime:
    return datetime.now(timezone.utc)


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    expires = (now() + timedelta(days=SESSION_DAYS)).isoformat()
    with get_db() as db:
        db.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires),
        )
    return token


def current_user(session: str | None = Cookie(default=None)) -> str:
    """Dependency: returns the logged-in user id or raises 401."""
    if not session:
        raise HTTPException(401, "not logged in")
    with get_db() as db:
        row = db.execute(
            "SELECT user_id FROM sessions WHERE token = ? AND expires_at > ?",
            (session, now().isoformat()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "not logged in")
    return row["user_id"]

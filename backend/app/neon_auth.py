"""Credential checks against Neon Auth (Better Auth). Active when NEON_AUTH_URL is set.

The browser never talks to Neon Auth: this server verifies the credentials there and then
issues its own httpOnly session cookie, same as with local auth.
"""
import logging
import os

import httpx
from fastapi import HTTPException

transport = None  # replaced in tests


def enabled() -> bool:
    return bool(os.environ.get("NEON_AUTH_URL"))


def _post(path: str, body: dict) -> httpx.Response:
    url = os.environ["NEON_AUTH_URL"].rstrip("/") + path
    origin = os.environ.get("APP_ORIGIN", "http://localhost:5173")
    try:
        with httpx.Client(timeout=15, transport=transport) as c:
            return c.post(url, json=body, headers={"Origin": origin})
    except httpx.HTTPError:
        raise HTTPException(503, "can't reach the login service, try again in a moment") from None


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _check_origin(data: dict) -> None:
    """Neon Auth rejects origins it doesn't trust. Say so, instead of pretending the user did something wrong."""
    if data.get("code") == "INVALID_ORIGIN":
        logging.getLogger(__name__).error("Neon Auth rejected our origin %s: add it to the trusted domains", os.environ.get("APP_ORIGIN"))
        raise HTTPException(503, "login is misconfigured on our side, try again later")


def sign_up(email: str, password: str) -> str:
    """Returns the Neon Auth user id."""
    r = _post("/sign-up/email", {"email": email, "password": password, "name": email})
    data = _json(r)
    _check_origin(data)
    if r.status_code == 200:
        # No token means verification is pending (or the email is taken and Neon is hiding that).
        if not data.get("token") or not data.get("user", {}).get("id"):
            raise HTTPException(403, "check your email to verify your address, then log in")
        return data["user"]["id"]
    if "ALREADY_EXISTS" in str(data.get("code", "")):
        raise HTTPException(409, "email already registered")
    if r.status_code in (400, 422):
        raise HTTPException(400, data.get("message") or "that email or password was not accepted")
    raise HTTPException(503, "the login service had a problem, try again in a moment")


def sign_in(email: str, password: str) -> str | None:
    """Returns the Neon Auth user id, or None if the credentials are wrong."""
    r = _post("/sign-in/email", {"email": email, "password": password})
    data = _json(r)
    _check_origin(data)
    if r.status_code == 200 and data.get("token") and data.get("user", {}).get("id"):
        return data["user"]["id"]
    if r.status_code == 403:
        raise HTTPException(403, "check your email to verify your address, then log in")
    if r.status_code in (400, 401, 422):
        return None
    raise HTTPException(503, "the login service had a problem, try again in a moment")

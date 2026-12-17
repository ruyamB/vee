import json

import httpx
import pytest
from test_chat import client  # noqa: F401

from app import neon_auth

PW = "correct-horse"


@pytest.fixture()
def neon(client, monkeypatch):  # noqa: F811
    def handler(req):
        body = json.loads(req.content)
        ok = {"token": "t", "user": {"id": "neon-1"}}
        if req.url.path.endswith("/sign-up/email"):
            if body["email"] == "taken@example.com":
                return httpx.Response(422, json={"code": "USER_ALREADY_EXISTS"})
            if body["email"] == "unverified@example.com":
                return httpx.Response(200, json={"token": None, "user": {"id": "x"}})
            return httpx.Response(200, json=ok)
        if body["password"] == PW:
            return httpx.Response(200, json=ok)
        return httpx.Response(401, json={"code": "INVALID_EMAIL_OR_PASSWORD"})

    monkeypatch.setenv("NEON_AUTH_URL", "https://auth.test")
    monkeypatch.setattr(neon_auth, "transport", httpx.MockTransport(handler))
    client.cookies.clear()
    return client


def signup(c, email):
    return c.post("/api/signup", json={"email": email, "password": PW, "confirm_18_plus": True})


def test_signup_creates_session(neon):
    assert signup(neon, "n@example.com").status_code == 201
    assert neon.get("/api/me").json()["id"] == "neon-1"


def test_taken(neon):
    assert signup(neon, "taken@example.com").status_code == 409


def test_unverified_gets_no_session(neon):
    assert signup(neon, "unverified@example.com").status_code == 403
    assert neon.get("/api/me").status_code == 401


def test_login(neon):
    bad = neon.post("/api/login", json={"email": "n@example.com", "password": "nope"})
    assert bad.status_code == 401
    good = neon.post("/api/login", json={"email": "n@example.com", "password": PW})
    assert good.status_code == 200 and neon.get("/api/me").status_code == 200


def test_refresh_checks_password_with_neon(neon):
    signup(neon, "n@example.com")
    assert neon.post("/api/account/refresh", json={"password": "nope"}).status_code == 403
    assert neon.post("/api/account/refresh", json={"password": PW}).status_code == 204

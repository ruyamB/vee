import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    from app.main import app
    with TestClient(app) as c:
        yield c


CREDS = {"email": "a@example.com", "password": "hunter2hunter2", "confirm_18_plus": True}


def test_signup_requires_age_confirmation(client):
    r = client.post("/api/signup", json={**CREDS, "confirm_18_plus": False})
    assert r.status_code == 400


def test_signup_login_me_flow(client):
    assert client.post("/api/signup", json=CREDS).status_code == 201
    me = client.get("/api/me").json()
    assert me["email"] == "a@example.com" and me["adult_mode"] is False


def test_duplicate_email(client):
    client.post("/api/signup", json=CREDS)
    assert client.post("/api/signup", json=CREDS).status_code == 409


def test_bad_login(client):
    client.post("/api/signup", json=CREDS)
    client.cookies.clear()
    r = client.post("/api/login", json={"email": CREDS["email"], "password": "wrongwrong"})
    assert r.status_code == 401
    assert client.get("/api/me").status_code == 401


def test_adult_mode_toggle(client):
    client.post("/api/signup", json=CREDS)
    assert client.post("/api/settings/adult-mode", json={"enabled": True}).status_code == 204
    assert client.get("/api/me").json()["adult_mode"] is True

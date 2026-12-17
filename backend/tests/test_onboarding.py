import json

from test_chat import OK, BLOCK, Fake, client  # noqa: F401

from app import chat
from app.main import app


def q(text):
    return json.dumps({"question": text, "options": ["a", "b"]})


def use(*replies):
    fake = Fake(*replies)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    return fake


def complete_onboarding(client):
    use(*[q(f"q{i}") for i in range(6)], "call them captain.", OK)
    r = client.get("/api/onboarding")
    for i in range(6):
        assert r.json()["question"] == f"q{i}"
        r = client.post("/api/onboarding", json={"answer": f"answer {i}"})
    assert r.json() == {"done": True}


def test_next_question_is_written_from_previous_answers(client):
    fake = use(q("first"), q("second"))
    client.get("/api/onboarding")
    client.post("/api/onboarding", json={"answer": "call me captain"})
    assert "call me captain" in str(fake.calls[1])


def test_question_is_stable_across_reloads(client):
    fake = use(q("first"))
    assert client.get("/api/onboarding").json() == client.get("/api/onboarding").json()
    assert len(fake.calls) == 1


def test_finishing_creates_a_locked_vee_with_hidden_prompt(client):
    complete_onboarding(client)
    assert client.get("/api/me").json()["onboarded"] is True
    [vee] = client.get("/api/personas").json()
    assert set(vee) == {"id", "name", "locked"}
    fake = use(OK, "hi", OK)
    client.post("/api/chat", json={"message": "hey", "persona_id": vee["id"]})
    assert "call them captain" in fake.calls[1][0]["content"]


def test_cannot_answer_again_after_finishing(client):
    complete_onboarding(client)
    assert client.post("/api/onboarding", json={"answer": "different"}).status_code == 409


def test_cannot_edit_personas_by_default(client, monkeypatch):
    complete_onboarding(client)
    pid = client.get("/api/personas").json()[0]["id"]
    monkeypatch.setenv("ALLOW_CUSTOM_PERSONAS", "")
    assert client.post("/api/personas", json={"name": "x"}).status_code == 403
    assert client.put(f"/api/personas/{pid}", json={"name": "x"}).status_code == 403
    assert client.delete(f"/api/personas/{pid}").status_code == 403


def test_disallowed_preferences_create_nothing(client):
    use(*[q(f"q{i}") for i in range(6)], "bad", BLOCK)
    r = client.get("/api/onboarding")
    for i in range(6):
        r = client.post("/api/onboarding", json={"answer": "x"})
    assert r.status_code == 400 and client.get("/api/personas").json() == []


def test_refresh_needs_the_password_and_wipes_data(client):
    complete_onboarding(client)
    client.post("/api/facts", json={"content": "has a dog"})
    assert client.post("/api/account/refresh", json={"password": "wrong"}).status_code == 403
    assert client.post("/api/account/refresh", json={"password": "hunter2hunter2"}).status_code == 204
    assert client.get("/api/me").json()["onboarded"] is False
    assert client.get("/api/facts").json() == []


def test_users_only_see_their_own_data(client):
    complete_onboarding(client)
    pid = client.get("/api/personas").json()[0]["id"]
    client.post("/api/facts", json={"content": "secret"})
    client.cookies.clear()
    client.post("/api/signup", json={"email": "b@example.com", "password": "hunter2hunter2", "confirm_18_plus": True})
    assert client.get("/api/facts").json() == []
    assert client.get("/api/history", params={"persona_id": pid}).json() == []
    use()
    assert client.post("/api/chat", json={"message": "hi", "persona_id": pid}).status_code == 404

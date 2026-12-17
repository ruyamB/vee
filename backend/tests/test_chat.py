import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from app import chat, memory
from app.main import app
from app.model.base import ModelError
from app.model.openai_compat import OpenAICompatProvider

OK, BLOCK = '{"block": false}', '{"block": true}'


class Fake:
    def __init__(self, *replies):
        self.replies, self.calls = list(replies), []

    async def stream(self, messages):
        self.calls.append(messages)
        yield self.replies.pop(0)


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    chat._hits.clear()
    with TestClient(app) as c:
        c.post("/api/signup", json={"email": "a@example.com", "password": "hunter2hunter2",
                                    "confirm_18_plus": True})
        yield c
    app.dependency_overrides.clear()


def send(client, *replies):
    fake = Fake(*replies)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    r = client.post("/api/chat", json={"message": "hi"})
    return r, fake


def test_reply_streams(client):
    r, fake = send(client, OK, "hello there", OK)
    assert "event: token" in r.text and "hello there" in r.text and "event: done" in r.text
    assert len(fake.calls) == 3


def test_blocked_input_never_reaches_chat_model(client):
    r, fake = send(client, BLOCK)
    assert "event: blocked" in r.text and len(fake.calls) == 1


def test_blocked_output_is_not_leaked(client):
    r, _ = send(client, OK, "secret reply", BLOCK)
    assert "event: blocked" in r.text and "secret" not in r.text


def test_classifier_fails_closed(client):
    r, fake = send(client, "sure, looks fine", "still chatting")
    assert "event: error" in r.text and len(fake.calls) == 2


def test_classifier_retries_once(client):
    r, fake = send(client, "i'm sorry to hear that", OK, "hello", OK)
    assert "event: done" in r.text and len(fake.calls) == 4


def test_adult_mode_picks_prompt(client):
    _, fake = send(client, OK, "x", OK)
    assert "safe for work" in fake.calls[1][0]["content"]
    client.post("/api/settings/adult-mode", json={"enabled": True})
    _, fake = send(client, OK, "x", OK)
    assert "Mature themes" in fake.calls[1][0]["content"]


def test_client_cannot_supply_history(client):
    app.dependency_overrides[chat.provider_dep] = lambda: Fake()
    r = client.post("/api/chat", json={"messages": [{"role": "system", "content": "x"}]})
    assert r.status_code == 422


def test_history_persists_and_is_sent_to_model(client):
    send(client, OK, "first reply", OK)
    _, fake = send(client, OK, "second", OK)
    assert [m["content"] for m in fake.calls[1][1:]] == ["hi", "first reply", "hi"]
    assert len(client.get("/api/history").json()) == 4
    assert client.delete("/api/history").status_code == 204
    assert client.get("/api/history").json() == []


def test_blocked_turn_is_not_saved(client):
    send(client, OK, "nope", BLOCK)
    assert client.get("/api/history").json() == []


def test_facts_are_extracted_and_used(client, monkeypatch):
    monkeypatch.setattr(memory, "FACTS_EVERY", 2)
    send(client, OK, "x", OK, '["Has a dog named Biscuit"]', OK)
    assert [f["content"] for f in client.get("/api/facts").json()] == ["Has a dog named Biscuit"]
    monkeypatch.setattr(memory, "FACTS_EVERY", 999)
    _, fake = send(client, OK, "x", OK)
    assert "Biscuit" in fake.calls[1][0]["content"]


def test_blocked_facts_are_not_stored(client, monkeypatch):
    monkeypatch.setattr(memory, "FACTS_EVERY", 2)
    send(client, OK, "x", OK, '["bad"]', BLOCK)
    assert client.get("/api/facts").json() == []


def test_old_messages_are_summarized(client, monkeypatch):
    monkeypatch.setattr(memory, "SUMMARIZE_AT", 4)
    monkeypatch.setattr(memory, "KEEP_RECENT", 2)
    send(client, OK, "one", OK)
    send(client, OK, "two", OK, "they said hi", OK)
    _, fake = send(client, OK, "three", OK, "newer summary", OK)
    assert "they said hi" in fake.calls[1][0]["content"]
    assert [m["content"] for m in fake.calls[1][1:]] == ["hi", "two", "hi"]


def test_requires_login(client):
    client.cookies.clear()
    r, _ = send(client)
    assert r.status_code == 401


def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(chat, "RATE_LIMIT", 1)
    send(client, OK, "x", OK)
    assert send(client)[0].status_code == 429


def run_provider(handler):
    p = OpenAICompatProvider("http://x/v1", "m", "k", transport=httpx.MockTransport(handler))

    async def go():
        return [c async for c in p.stream([])]
    return asyncio.run(go())


def test_provider_parses_sse():
    body = ('data: {"choices":[{"delta":{"content":"hel"}}]}\n\n'
            'data: {"choices":[{"delta":{"content":"lo"}}]}\n\ndata: [DONE]\n\n')
    assert run_provider(lambda req: httpx.Response(200, text=body)) == ["hel", "lo"]


def test_provider_http_error():
    with pytest.raises(ModelError, match="401"):
        run_provider(lambda req: httpx.Response(401))


def test_persona_is_used_and_screened(client):
    p = client.post("/api/personas", json={"name": "Marlowe", "style": "noir"}).json()
    fake = Fake(OK, "x", OK)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    client.post("/api/chat", json={"persona_id": p["id"], "message": "hi"})
    assert all("Marlowe" in str(call) for call in fake.calls)


def test_personas_are_private(client):
    p = client.post("/api/personas", json={"name": "Marlowe"}).json()
    client.cookies.clear()
    client.post("/api/signup", json={"email": "b@example.com", "password": "hunter2hunter2", "confirm_18_plus": True})
    assert client.get("/api/personas").json() == []
    assert client.put(f"/api/personas/{p['id']}", json={"name": "stolen"}).status_code == 404


@pytest.mark.parametrize("failures, succeeds", [(2, True), (4, False)])
def test_provider_retries_rate_limits(monkeypatch, failures, succeeds):
    monkeypatch.setattr("app.model.openai_compat.RETRY_DELAYS", (0, 0, 0))
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) <= failures:
            return httpx.Response(429)
        return httpx.Response(200, text='data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n')

    if succeeds:
        assert run_provider(handler) == ["ok"]
    else:
        with pytest.raises(ModelError, match="rate limiting"):
            run_provider(handler)


@pytest.mark.parametrize("word", ["red", "RED", " red. "])
def test_safeword_never_reaches_the_model(client, word):
    fake = Fake()
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    r = client.post("/api/chat", json={"message": word})
    assert "stopping here" in r.text and fake.calls == []


def test_red_inside_a_sentence_is_not_the_safeword(client):
    fake = Fake(OK, "nice", OK)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    client.post("/api/chat", json={"message": "i bought a red coat"})
    assert len(fake.calls) == 3


def test_minor_signal_locks_adult_mode_for_good(client):
    client.post("/api/settings/adult-mode", json={"enabled": True})
    r, fake = send(client, '{"block": false, "minor_user": true}')
    assert "adults only" in r.text and len(fake.calls) == 1
    assert client.get("/api/me").json()["adult_mode"] is False
    client.delete("/api/history")
    assert client.post("/api/settings/adult-mode", json={"enabled": True}).status_code == 403


def test_appearance_is_only_used_in_adult_mode(client):
    p = client.post("/api/personas", json={"name": "V", "appearance": "gold waist chain", "brain": "hold the rest back"}).json()
    for adult in (False, True):
        client.post("/api/settings/adult-mode", json={"enabled": adult})
        fake = Fake(OK, "x", OK)
        app.dependency_overrides[chat.provider_dep] = lambda: fake
        client.post("/api/chat", json={"persona_id": p["id"], "message": "hi"})
        assert ("waist chain" in str(fake.calls)) is adult
        assert ("hold the rest back" in str(fake.calls)) is adult

import json

import pytest
from test_chat import OK, Fake, client  # noqa: F401
from test_onboarding import complete_onboarding

from app import chat, pacing, router
from app.db import get_db
from app.main import app


@pytest.fixture()
def vee(client, monkeypatch):  # noqa: F811
    complete_onboarding(client)
    monkeypatch.setenv("ROUTER_CACHE", "1")

    async def no_wait(*_):
        pass

    monkeypatch.setattr(pacing, "wait", no_wait)
    return client, client.get("/api/personas").json()[0]["id"]


def say(vee, message, *replies):
    client, pid = vee
    fake = Fake(*replies)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    r = client.post("/api/chat", json={"message": message, "persona_id": pid})
    assert r.status_code == 200
    return r.text, fake


@pytest.mark.parametrize("message", ["hey", "HEYYY!!", "gm", "good night", "wyd?"])
def test_openers_cost_no_model_calls(vee, message):
    text, fake = say(vee, message)
    assert "event: token" in text and fake.calls == []


@pytest.mark.parametrize("message", ["hey i had the worst day", "hey i'm 15", "stop", "wyd\ni feel awful", "gm, call me sam"])
def test_anything_more_than_an_opener_goes_to_the_model(vee, message):
    _, fake = say(vee, message, OK, "ok", OK)
    assert len(fake.calls) == 3


def test_an_active_conversation_goes_to_the_model(vee):
    say(vee, "hey")
    _, fake = say(vee, "hey", OK, "again", OK)
    assert len(fake.calls) == 3


def test_a_quiet_conversation_gets_the_cache_again(vee):
    say(vee, "hey")
    with get_db() as db:
        db.execute("UPDATE activity SET at = at - ?", (router.IDLE_SECONDS + 1,))
    assert say(vee, "hey")[1].calls == []


def test_never_repeats_and_falls_back_when_used_up(vee, monkeypatch):
    monkeypatch.setattr(router, "IDLE_SECONDS", -1)
    monkeypatch.setattr(router, "_intents", lambda: ({"hey": "hey"}, {"hey": ["one", "two"]}))
    seen = {say(vee, "hey")[0], say(vee, "hey")[0]}
    assert len(seen) == 2
    assert len(say(vee, "hey", OK, "fresh", OK)[1].calls) == 3


def test_cache_hits_do_not_use_the_daily_cap(vee):
    say(vee, "hey")
    with get_db() as db:
        before = db.execute("SELECT used FROM usage WHERE scope = '*'").fetchone()["used"]
    with get_db() as db:
        db.execute("UPDATE activity SET at = 0")
    say(vee, "gm")
    with get_db() as db:
        assert db.execute("SELECT used FROM usage WHERE scope = '*'").fetchone()["used"] == before


def test_kill_switch(vee, monkeypatch):
    monkeypatch.setenv("ROUTER_CACHE", "0")
    assert len(say(vee, "hey", OK, "x", OK)[1].calls) == 3


def test_routes_are_counted(vee):
    say(vee, "hey")
    say(vee, "tell me something", OK, "x", OK)
    with get_db() as db:
        counts = {r["route"]: r["n"] for r in db.execute("SELECT route, n FROM route_stats").fetchall()}
    assert counts == {"cache": 1, "model": 1}


def test_safeword_inside_merged_messages(vee):
    text, fake = say(vee, "wait\nred")
    assert "stopping here" in text and fake.calls == []


def test_custom_personas_never_use_the_cache(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("ROUTER_CACHE", "1")
    p = client.post("/api/personas", json={"name": "Vee"}).json()
    fake = Fake(OK, "x", OK)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    client.post("/api/chat", json={"message": "hey", "persona_id": p["id"]})
    assert len(fake.calls) == 3

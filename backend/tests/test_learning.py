import json

import pytest
from test_chat import BLOCK, OK, client, send  # noqa: F401

from app import chat, memory, vectors


class Store:
    def __init__(self):
        self.points = {}
        self.down = False
        self.score = 0.9

    def _check(self):
        if self.down:
            raise vectors.VectorError("down")

    def upsert(self, kind, i, vector, user_id, key):
        self._check()
        self.points[i] = (kind, user_id, key)

    def search(self, kind, vector, user_id, key, limit):
        self._check()
        return [(i, self.score, [1.0]) for i, p in self.points.items() if p == (kind, user_id, key)][:limit]

    def delete(self, kind, user_id, key=None, ids=None):
        self._check()
        for i, (k, u, pk) in list(self.points.items()):
            if k == kind and u == user_id and key in (None, pk) and (ids is None or i in ids):
                del self.points[i]


@pytest.fixture()
def store(client, monkeypatch):  # noqa: F811
    s = Store()
    monkeypatch.setenv("QDRANT_URL", "http://qdrant.test")
    monkeypatch.setattr(vectors, "embed", lambda texts: [[0.0] for _ in texts])
    for name in ("upsert", "search", "delete"):
        monkeypatch.setattr(vectors, name, getattr(s, name))
    monkeypatch.setattr(memory, "FACTS_EVERY", 2)
    return s


def learn(client, *memories, verdict=OK, feedback=()):  # noqa: F811
    out = json.dumps({"facts": [], "feedback": list(feedback),
                      "memories": [{"kind": k, "content": c, "replaces": r} for k, c, r in memories]})
    replies = [OK, "reply", OK, out] + ([verdict] if memories else [])
    return send(client, *replies)


def test_learns_and_recalls_into_prompt_and_safety_checks(client, store):  # noqa: F811
    learn(client, ("narrative", "bombed an interview in march", None))
    assert len(store.points) == 1
    _, fake = learn(client)
    assert all("bombed an interview" in str(call) for call in fake.calls[:3])


def test_contradiction_replaces(client, store):  # noqa: F811
    learn(client, ("relationship", "single", None))
    learn(client, ("relationship", "dating sam", 0))
    assert [m["content"] for m in client.get("/api/memories").json()] == ["dating sam"]
    assert len(store.points) == 1


def test_unsafe_memories_are_not_stored(client, store):  # noqa: F811
    learn(client, ("narrative", "bad", None), verdict=BLOCK)
    assert store.points == {} and client.get("/api/memories").json() == []


def test_negative_feedback_retires_a_style_memory(client, store):  # noqa: F811
    learn(client, ("style", "pet names land", None))
    learn(client, feedback=[{"n": 0, "delta": -1}])
    assert client.get("/api/memories").json() == []


def test_qdrant_down_she_still_replies(client, store):  # noqa: F811
    learn(client, ("narrative", "something", None))
    store.down = True
    r, _ = send(client, OK, "still here", OK, "{}")
    assert "still here" in r.text


def test_forget(client, store):  # noqa: F811
    learn(client, ("narrative", "something", None))
    [m] = client.get("/api/memories").json()
    assert client.delete(f"/api/memories/{m['id']}").status_code == 204
    assert store.points == {}


def test_reset_deletes_from_both(client, store):  # noqa: F811
    learn(client, ("narrative", "something", None))
    assert client.delete("/api/history").status_code == 204
    assert store.points == {} and client.get("/api/memories").json() == []


def test_reset_fails_cleanly_if_qdrant_is_down(client, store):  # noqa: F811
    learn(client, ("narrative", "something", None))
    store.down = True
    assert client.delete("/api/history").status_code == 503
    assert len(client.get("/api/history").json()) == 2


def test_refresh_deletes_from_both(client, store):  # noqa: F811
    learn(client, ("narrative", "something", None))
    assert client.post("/api/account/refresh", json={"password": "hunter2hunter2"}).status_code == 204
    assert store.points == {}


def test_other_users_see_nothing(client, store):  # noqa: F811
    learn(client, ("narrative", "secret thing", None))
    client.cookies.clear()
    client.post("/api/signup", json={"email": "b@example.com", "password": "hunter2hunter2", "confirm_18_plus": True})
    assert client.get("/api/memories").json() == []
    _, fake = learn(client)
    assert "secret thing" not in str(fake.calls)


def test_safeword_turns_are_not_learned_from():
    msgs = [{"role": "user", "content": "private"}, {"role": "assistant", "content": chat.SAFEWORD_REPLY},
            {"role": "user", "content": "hi"}, {"role": "assistant", "content": "hey"}]
    assert [m["content"] for m in memory._without_safeword_turns(msgs)] == ["hi", "hey"]


def test_weak_match_is_left_out(client, store):  # noqa: F811
    learn(client, ("narrative", "bombed an interview in march", None))
    store.score = 0.1
    _, fake = learn(client)
    assert "bombed an interview" not in str(fake.calls[1])


def test_keyword_match_beats_the_threshold(client, store):  # noqa: F811
    learn(client, ("narrative", "their dog is called biscuit", None))
    store.score = 0.05
    out = json.dumps({"facts": [], "memories": [], "feedback": []})
    fake = _say(client, "biscuit again", OK, "reply", OK, out)
    assert "called biscuit" in str(fake.calls[1])


def test_general_kinds_ignore_the_threshold(client, store):  # noqa: F811
    learn(client, ("style", "likes being teased", None))
    store.score = 0.05
    _, fake = learn(client)
    assert "likes being teased" in str(fake.calls[1])


def _say(client, message, *replies):  # noqa: F811
    from test_chat import Fake

    from app.main import app
    fake = Fake(*replies)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    assert client.post("/api/chat", json={"message": message}).status_code == 200
    return fake


def test_mmr_prefers_something_different():
    from app.learning import _mmr
    cands = [(0.60, "raj slides", [1.0, 0.0]), (0.58, "raj report", [0.99, 0.1]), (0.45, "raj is leaving", [0.0, 1.0])]
    assert _mmr(cands, 2) == ["raj slides", "raj is leaving"]


def test_keywords_weight_rare_words():
    from app.learning import _keyword_scores
    rows = [{"id": "a", "content": "dog called biscuit"}, {"id": "b", "content": "dog park on sunday"}, {"id": "c", "content": "likes tea"}]
    s = _keyword_scores("biscuit the dog", rows)
    assert s["a"] > s["b"] and "c" not in s
    assert _keyword_scores("what are you", rows) == {}


def test_clear_chat_keeps_memories(client, store):  # noqa: F811
    learn(client, ("narrative", "something", None))
    assert client.delete("/api/history?keep_memories=true").status_code == 204
    assert client.get("/api/history").json() == []
    assert len(store.points) == 1 and len(client.get("/api/memories").json()) == 1

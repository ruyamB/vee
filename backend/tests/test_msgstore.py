import pytest
from test_chat import OK, client, send  # noqa: F401

from app import msgstore, vectors
from app.db import get_db


@pytest.fixture()
def qdrant(client, monkeypatch, tmp_path):  # noqa: F811
    points = {}

    def call(method, path, body=None, ok=(200,)):
        def match(p):
            return all(p["payload"][c["key"]] == c["match"]["value"] for c in body["filter"]["must"])
        if path.endswith("/exists"):
            return {"result": {"exists": True}}
        if path.endswith("/points?wait=true"):
            points.update({p["id"]: p for p in body["points"]})
        elif path.endswith("/scroll"):
            return {"result": {"points": [p for p in points.values() if match(p)], "next_page_offset": None}}
        elif path.endswith("/delete?wait=true"):
            for i in [i for i, p in points.items() if match(p)]:
                del points[i]
        return {}

    monkeypatch.setenv("MESSAGE_STORE", "qdrant")
    monkeypatch.setattr(vectors, "_call", call)
    monkeypatch.setattr(vectors, "embed", lambda texts: [[0.0] for _ in texts])
    monkeypatch.setattr(msgstore, "KEY_FILE", tmp_path / "test.key")
    msgstore._cipher.cache_clear()
    yield points
    msgstore._cipher.cache_clear()


def test_messages_go_to_qdrant_encrypted_and_not_to_the_database(client, qdrant):  # noqa: F811
    send(client, OK, "top secret reply", OK)
    assert len(qdrant) == 2 and "top secret" not in str(qdrant)
    with get_db() as db:
        assert db.execute("SELECT COUNT(*) AS n FROM messages").fetchone()["n"] == 0
    assert client.get("/api/history").json()[1]["content"] == "top secret reply"


def test_history_is_sent_back_to_the_model_in_order(client, qdrant):  # noqa: F811
    send(client, OK, "first reply", OK)
    _, fake = send(client, OK, "second reply", OK)
    assert "first reply" in str(fake.calls[1])
    assert [m["content"] for m in client.get("/api/history").json()][1::2] == ["first reply", "second reply"]


def test_reset_deletes_from_qdrant(client, qdrant):  # noqa: F811
    send(client, OK, "reply", OK)
    assert client.delete("/api/history").status_code == 204
    assert qdrant == {}


def test_qdrant_down_is_a_clear_error(client, qdrant, monkeypatch):  # noqa: F811
    def down(*a, **k):
        raise vectors.VectorError("down")

    monkeypatch.setattr(vectors, "_call", down)
    assert client.get("/api/history").status_code == 503

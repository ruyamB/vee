import pytest
from test_chat import OK, client, send  # noqa: F401
from test_msgstore import qdrant  # noqa: F401

from app import memory, msgstore, vectors


def test_messages_need_no_embedding_model(client, qdrant, monkeypatch):  # noqa: F811
    def boom(texts):
        raise AssertionError("embedded a message")

    monkeypatch.setattr(vectors, "embed", boom)
    send(client, OK, "reply", OK)
    assert len(qdrant) == 2 and all(p["vector"][0] == 1.0 and sum(p["vector"]) == 1.0 for p in qdrant.values())


def test_key_can_come_from_the_environment(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("MESSAGES_KEY", key)
    monkeypatch.setattr(msgstore, "KEY_FILE", tmp_path / "never-written")
    msgstore._cipher.cache_clear()
    assert Fernet(key.encode()).decrypt(msgstore._cipher().encrypt(b"hi")) == b"hi"
    assert not (tmp_path / "never-written").exists()
    msgstore._cipher.cache_clear()


def test_memory_search_is_off_without_the_embedding_model(monkeypatch):
    monkeypatch.setenv("QDRANT_URL", "http://q")
    assert vectors.memory_enabled()
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None)
    assert vectors.enabled() and not vectors.memory_enabled()


def test_learning_runs_inline_on_serverless(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(memory, "FACTS_EVERY", 2)
    _, fake = send(client, OK, "reply", OK, '["likes tea"]', OK)
    assert [f["content"] for f in client.get("/api/facts").json()] == ["likes tea"]

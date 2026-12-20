"""Where chat messages live.

MESSAGE_STORE=qdrant keeps them in Qdrant, with the text encrypted using the key in messages.key.
Anything else keeps them in the database (the default, and what the tests use).
"""
import os
import time
import uuid
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException

from . import vectors
from .db import get_db

KEY_FILE = Path(__file__).resolve().parents[1] / "messages.key"


def in_qdrant() -> bool:
    return os.environ.get("MESSAGE_STORE") == "qdrant"


@lru_cache
def _cipher():
    from cryptography.fernet import Fernet
    if os.environ.get("MESSAGES_KEY"):  # serverless has no writable disk
        return Fernet(os.environ["MESSAGES_KEY"].encode())
    if not KEY_FILE.exists():
        KEY_FILE.write_bytes(Fernet.generate_key())
    return Fernet(KEY_FILE.read_bytes())


def _collection() -> str:
    name = os.environ.get("QDRANT_PREFIX", "filthbot_") + "messages"
    if name not in vectors._ready:
        if not vectors._call("GET", f"/collections/{name}/exists")["result"]["exists"]:
            vectors._call("PUT", f"/collections/{name}", {"vectors": {"size": vectors.DIM, "distance": "Cosine"}}, ok=(200, 409))
            vectors._call("PUT", f"/collections/{name}/index?wait=true", {"field_name": "user_id", "field_schema": "keyword"})
        vectors._ready.add(name)
    return name


def _filter(user_id: str, key: str | None) -> dict:
    return vectors._match(user_id=user_id) if key is None else vectors._match(user_id=user_id, persona_key=key)


def _rows(user_id: str, key: str) -> list[dict]:
    rows, offset = [], None
    while True:
        body = {"filter": _filter(user_id, key), "limit": 512, "with_payload": True}
        if offset is not None:
            body["offset"] = offset
        res = vectors._call("POST", f"/collections/{_collection()}/points/scroll", body)["result"]
        rows += [p["payload"] for p in res["points"]]
        offset = res.get("next_page_offset")
        if offset is None:
            return sorted(rows, key=lambda r: r["seq"])


def write(user_id: str, key: str, rows: list[tuple[int, str, str]]) -> None:
    """rows: (seq, role, text). Ids are derived from the position, so writing the same row twice is harmless."""
    # Nothing searches messages, so they all get the same dummy vector. No embedding model needed,
    # and no readable fingerprint of what you said sitting next to the encrypted text.
    embedded = [[1.0] + [0.0] * (vectors.DIM - 1)] * len(rows)
    points = [{
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{user_id}/{key}/{seq}")), "vector": vector,
        "payload": {"user_id": user_id, "persona_key": key, "seq": seq, "role": role, "ts": time.time(),
                    "content": _cipher().encrypt(text.encode()).decode()},
    } for (seq, role, text), vector in zip(rows, embedded)]
    vectors._call("PUT", f"/collections/{_collection()}/points?wait=true", {"points": points})


def after(user_id: str, key: str, cursor: int) -> list[dict]:
    if not in_qdrant():
        with get_db() as db:
            return db.execute(
                "SELECT id, role, content FROM messages WHERE user_id = ? AND persona_key = ? AND id > ? ORDER BY id",
                (user_id, key, cursor)).fetchall()
    try:
        return [{"id": r["seq"], "role": r["role"], "ts": r.get("ts"),
                 "content": _cipher().decrypt(r["content"].encode()).decode()}
                for r in _rows(user_id, key) if r["seq"] > cursor]
    except vectors.VectorError:
        raise HTTPException(503, "couldn't reach the message store, try again") from None


def append(user_id: str, key: str, messages: list[tuple[str, str]]) -> None:
    if not in_qdrant():
        with get_db() as db:
            db.executemany("INSERT INTO messages (user_id, persona_key, role, content) VALUES (?, ?, ?, ?)",
                           [(user_id, key, role, text) for role, text in messages])
        return
    try:
        last = max((r["seq"] for r in _rows(user_id, key)), default=0)
        write(user_id, key, [(last + n, role, text) for n, (role, text) in enumerate(messages, 1)])
    except vectors.VectorError:
        raise HTTPException(503, "couldn't reach the message store, try again") from None


def delete(user_id: str, key: str | None = None) -> None:
    if in_qdrant():
        try:
            vectors._call("POST", f"/collections/{_collection()}/points/delete?wait=true", {"filter": _filter(user_id, key)})
        except vectors.VectorError:
            raise HTTPException(503, "couldn't reach the message store to delete this, try again") from None
    with get_db() as db:
        if key is None:
            db.execute("DELETE FROM messages WHERE user_id = ?", (user_id,))
        else:
            db.execute("DELETE FROM messages WHERE user_id = ? AND persona_key = ?", (user_id, key))

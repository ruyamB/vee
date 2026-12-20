"""Embeddings (local CPU) and Qdrant. Qdrant only ever holds vectors and ids; memory text lives in the database."""
import os
from functools import lru_cache

import httpx

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
DIM = 384
KINDS = {
    "active": "active_context",
    "relationship": "relationship_memory",
    "narrative": "narrative_memory",
    "style": "style_memory",
    "persona": "persona_memory",
}


class VectorError(Exception):
    pass


def enabled() -> bool:
    return bool(os.environ.get("QDRANT_URL"))


def memory_enabled() -> bool:
    """Long-term memory needs Qdrant and the embedding model, which isn't installed on serverless."""
    import importlib.util
    return enabled() and importlib.util.find_spec("fastembed") is not None


def collection(kind: str) -> str:
    return os.environ.get("QDRANT_PREFIX", "filthbot_") + KINDS[kind]


@lru_cache
def _model():
    from fastembed import TextEmbedding
    return TextEmbedding(MODEL)


def embed(texts: list[str]) -> list[list[float]]:
    try:
        return [v.tolist() for v in _model().embed(texts)]
    except Exception as e:
        raise VectorError(f"embedding failed ({type(e).__name__})") from e


def _call(method: str, path: str, body=None, ok=(200,)) -> dict:
    key = os.environ.get("QDRANT_API_KEY")
    try:
        r = httpx.request(method, os.environ["QDRANT_URL"].rstrip("/") + path, json=body,
                          headers={"api-key": key} if key else {}, timeout=4)
    except httpx.HTTPError as e:
        raise VectorError(f"qdrant unreachable ({type(e).__name__})") from e
    if r.status_code not in ok:
        raise VectorError(f"qdrant returned HTTP {r.status_code}")
    return r.json()


_ready: set[str] = set()


def _ensure(kind: str) -> str:
    name = collection(kind)
    if name not in _ready:
        if not _call("GET", f"/collections/{name}/exists")["result"]["exists"]:
            _call("PUT", f"/collections/{name}", {"vectors": {"size": DIM, "distance": "Cosine"}}, ok=(200, 409))
            _call("PUT", f"/collections/{name}/index?wait=true", {"field_name": "user_id", "field_schema": "keyword"})
        _ready.add(name)
    return name


def _match(**fields) -> dict:
    return {"must": [{"key": k, "match": {"value": v}} for k, v in fields.items()]}


def upsert(kind: str, memory_id: str, vector: list[float], user_id: str, persona_key: str) -> None:
    _call("PUT", f"/collections/{_ensure(kind)}/points?wait=true", {"points": [
        {"id": memory_id, "vector": vector, "payload": {"user_id": user_id, "persona_key": persona_key}}]})


def search(kind: str, vector: list[float], user_id: str, persona_key: str,
           limit: int) -> list[tuple[str, float, list[float]]]:
    """(id, cosine similarity, stored vector), closest first."""
    res = _call("POST", f"/collections/{_ensure(kind)}/points/query", {
        "query": vector, "limit": limit, "with_vector": True, "filter": _match(user_id=user_id, persona_key=persona_key)})
    return [(str(p["id"]), p["score"], p["vector"]) for p in res["result"]["points"]]


def delete(kind: str, user_id: str, persona_key: str | None = None, ids: list[str] | None = None) -> None:
    flt = _match(user_id=user_id) if persona_key is None else _match(user_id=user_id, persona_key=persona_key)
    if ids is not None:
        flt["must"].append({"has_id": ids})
    _call("POST", f"/collections/{_ensure(kind)}/points/delete?wait=true", {"filter": flt})

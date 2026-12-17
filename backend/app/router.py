"""Decides, in code and without a model call, whether a message can be answered from the opener cache.

The cache is only taken when all of these hold: it is the onboarded Vee, the whole message is a known
opener, and the conversation is new or has been quiet for a while. Everything else goes to the model.
"""
import json
import os
import random
import re
import time
from functools import lru_cache
from pathlib import Path

from . import smallqwen
from .auth import now
from .db import get_db

IDLE_SECONDS = 30 * 60
OPENERS = Path(__file__).parent / "templates" / "openers.json"


def _normalize(text: str) -> str:
    text = re.sub(r"[.!?,~]+", " ", text.lower().strip())
    text = " ".join(text.split())
    return re.sub(r"([a-z])\1+", r"\1", text)  # heyyy -> hey, applied to both sides


@lru_cache
def _intents() -> tuple[dict[str, str], dict[str, list[str]]]:
    data = json.loads(OPENERS.read_text(encoding="utf8"))
    matches = {_normalize(m): name for name, i in data.items() for m in i["match"]}
    return matches, {name: i["replies"] for name, i in data.items()}


def from_cache(user_id: str, key: str, persona: dict | None, message: str) -> tuple[str, bool] | None:
    """(line, fresh) for this message, or None if it has to go to the model.

    A line that isn't fresh has been shown to this user before and may only be sent reworded.
    """
    if os.environ.get("ROUTER_CACHE", "1") == "0":
        return None
    if not persona or not persona.get("locked") or persona.get("name") != "Vee":
        return None
    if "\n" in message.strip() or len(message) > 40:
        return None
    matches, replies = _intents()
    intent = matches.get(_normalize(message))
    if not intent:
        return None
    with get_db() as db:
        row = db.execute("SELECT at FROM activity WHERE user_id = ? AND persona_key = ?", (user_id, key)).fetchone()
        if row and time.time() - row["at"] < IDLE_SECONDS:
            return None
        seen = {r["reply"] for r in db.execute("SELECT reply FROM cache_seen WHERE user_id = ?", (user_id,)).fetchall()}
        unused = [r for r in replies[intent] if r not in seen]
        if not unused:
            return (random.choice(replies[intent]), False) if smallqwen.enabled() else None
        reply = random.choice(unused)
        db.execute("INSERT OR IGNORE INTO cache_seen (user_id, reply) VALUES (?, ?)", (user_id, reply))
    return reply, True


def count(route: str) -> None:
    with get_db() as db:
        db.execute("INSERT INTO route_stats (day, route, n) VALUES (?, ?, 1)"
                   " ON CONFLICT (day, route) DO UPDATE SET n = route_stats.n + 1", (now().date().isoformat(), route))

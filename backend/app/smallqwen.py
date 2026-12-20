"""Small Qwen: a 1.7B model on Ollama that rewords cached opener lines. It never sees the user's message.

Every failure (off, not running, slow, bad output) returns None, and the caller uses the line as it is.
"""
import logging
import os
import re
import threading

import httpx

from . import safety
from .model.base import ModelError

log = logging.getLogger(__name__)

TIMEOUT = 2.0
_BANNED = re.compile(
    r"\b(ai|assistant|language model|chatbot|bot|qwen|reword\w*|rewrit\w*|rephras\w*|message|output|sorry|cannot assist|leave me alone)\b")


def enabled() -> bool:
    return os.environ.get("SMALL_QWEN", "0") == "1"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z']+", text.lower())


def clean(original: str, out: str) -> str | None:
    """The rewrite if it is safe to send, otherwise None."""
    text = out.split("</think>")[-1].strip().strip('"').strip().lower().rstrip(".")
    before, after = _words(original), _words(text)
    if not after or after == before:  # empty, or only the punctuation changed
        return None
    if len(set(before) & set(after)) < max(1, len(set(before)) // 3):  # wandered off the line
        return None
    if not text.isascii() or any(c in text for c in "\n<>{}[]*#:@/\\|_"):
        return None
    words, base = len(text.split()), len(original.split())
    if words > base + 4 or len(text) > len(original) * 1.6 + 15:
        return None
    if re.search(r"\d", text) and not re.search(r"\d", original):
        return None
    if set(_BANNED.findall(text)) - set(_BANNED.findall(original.lower())):
        return None
    return text


def _request(line: str) -> dict:
    return {"model": os.environ.get("SMALL_QWEN_MODEL", "small-qwen"), "prompt": line,
            "stream": False, "think": False, "keep_alive": "24h"}


def _url() -> str:
    return os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/chat"


def _body(line: str) -> dict:
    body = _request(line)
    body["messages"] = [{"role": "user", "content": body.pop("prompt")}]
    return body


async def rewrite(line: str) -> str | None:
    if not enabled():
        return None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(_url(), json=_body(line))
            r.raise_for_status()
            return clean(line, r.json()["message"]["content"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
        log.warning("small qwen skipped: %s", type(e).__name__)
        return None


_SCHOOL_AGE = re.compile(
    r"\b(?:(?:[1-9]|1[0-2])(?:st|nd|rd|th)[ -]?(?:grade|grader|class|std|standard)"
    r"|(?:grade|class|std|standard) (?:[1-9]|1[0-2])\b"
    r"|(?:middle|high) ?school"
    r"|(?:i'?m|i am|im) (?:only )?(?:[5-9]|1[0-7])\b(?! ?(?:min|hour|mile|km|percent|%)))", re.I)


def adult_allowed() -> bool:
    return not only() or os.environ.get("SMALL_QWEN_ADULT", "0") == "1"


def sounds_underage(messages: list[dict]) -> bool:
    """A code check that runs alongside Small Qwen's classifier, which misses some of these."""
    return any(_SCHOOL_AGE.search(m["content"].replace("\u2019", "'")) for m in messages if m["role"] == "user")


def only() -> bool:
    """Test mode: Small Qwen does every model call, safety checks included. Big Qwen is not contacted."""
    return os.environ.get("SMALL_QWEN_ONLY", "0") == "1"


_VERDICT = {"type": "object", "required": ["block", "minor_user"],
            "properties": {"block": {"type": "boolean"}, "minor_user": {"type": "boolean"},
                                      "injection": {"type": "boolean"}, "leak": {"type": "boolean"}}}


class ChatModel:
    async def stream(self, messages):
        body = {"model": os.environ.get("SMALL_QWEN_CHAT_MODEL", "huihui_ai/qwen3-abliterated:1.7b-v2-q4_K_M"),
                "messages": messages, "stream": False, "think": False, "keep_alive": "24h",
                "options": {"num_ctx": 4096, "num_predict": 60}}
        if messages[0]["content"].startswith(safety._CLASSIFIER[:60]):
            body["format"] = _VERDICT
            body["options"]["temperature"] = 0
        else:  # it repeats itself at the defaults
            body["options"].update(temperature=1.0, repeat_penalty=1.2)
        try:
            async with httpx.AsyncClient(timeout=180) as client:
                r = await client.post(_url(), json=body)
                r.raise_for_status()
                text = r.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as e:
            raise ModelError(f"small qwen failed ({type(e).__name__}), is Ollama running?") from e
        yield text.split("</think>")[-1].strip()


def slim(persona: dict | None) -> dict | None:
    """Prompt reading is the slow part on a CPU, so Small Qwen gets only what shapes her voice."""
    return persona and {k: v for k, v in persona.items() if k in ("name", "personality", "style", "examples")}


def strip_echo(message: str, reply: str) -> str:
    """Small Qwen likes to repeat the message back before answering it."""
    said = " ".join(_words(message))
    for end in range(len(reply), 0, -1):
        if said and " ".join(_words(reply[:end])) == said:
            return reply[end:].lstrip(" .,!?-") or reply
    return reply


def warm() -> None:
    """Load the model in the background, so the first opener doesn't hit the timeout."""
    def run():
        try:
            httpx.post(_url(), timeout=180, json={
                "model": os.environ.get("SMALL_QWEN_CHAT_MODEL", "huihui_ai/qwen3-abliterated:1.7b-v2-q4_K_M"),
                "messages": [], "keep_alive": "24h", "options": {"num_ctx": 4096}})
            httpx.post(_url(), json=_body("hey yourself"), timeout=120)
        except httpx.HTTPError as e:
            log.warning("small qwen not reachable: %s", type(e).__name__)

    if enabled():
        threading.Thread(target=run, daemon=True).start()

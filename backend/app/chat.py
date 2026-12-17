import json
import re
import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

from . import auth, learning, length, memory, pacing, personas, quota, router as routing, safety, smallqwen
from .db import get_db
from .model.base import ModelError, ModelProvider
from .model.openai_compat import get_provider

router = APIRouter()

SAFEWORD_REPLY = "Okay, stopping here. No more scene. Are you alright?"

RATE_LIMIT = 20  # requests per user per minute; in-memory, so per process
_hits: dict[str, deque] = defaultdict(deque)


class ChatReq(BaseModel):
    # History lives on the server; the client only sends the new user message.
    message: str = Field(min_length=1, max_length=8000)
    persona_id: str | None = None


def provider_dep() -> ModelProvider:
    if smallqwen.only():
        return smallqwen.ChatModel()
    try:
        return get_provider()
    except ModelError as e:
        raise HTTPException(503, str(e))


def _rate_limit(user_id: str) -> None:
    now, hits = time.monotonic(), _hits[user_id]
    while hits and hits[0] <= now - 60:
        hits.popleft()
    if len(hits) >= RATE_LIMIT:
        raise HTTPException(429, "too many messages, try again in a minute")
    hits.append(now)


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@router.post("/api/chat")
async def chat(
    req: ChatReq,
    user_id: str = Depends(auth.current_user),
    provider: ModelProvider = Depends(provider_dep),
):
    key = req.persona_id or ""
    persona = personas.get_persona(req.persona_id, user_id) if req.persona_id else None
    # Handled before the rate limit and before anything reaches the model.
    # Line by line, because the client joins rapid-fire messages with newlines.
    if any(re.sub(r"[\W_]+", "", line).lower() == "red" for line in req.message.splitlines()):
        try:
            memory.save_turn(user_id, key, req.message, SAFEWORD_REPLY)
        except HTTPException:
            pass  # stopping matters more than saving it
        body = _sse("token", {"text": SAFEWORD_REPLY}) + _sse("done", {})
        return StreamingResponse(iter([body]), media_type="text/event-stream")
    _rate_limit(user_id)
    started = time.monotonic()
    cached = None if smallqwen.only() else routing.from_cache(user_id, key, persona, req.message)
    reply = None
    if cached:
        line, fresh = cached
        reply = await smallqwen.rewrite(line) or (line if fresh else None)
    if reply:
        async def cached_events():
            await pacing.wait(persona, started)
            try:
                memory.save_turn(user_id, key, req.message, reply)
            except HTTPException as e:
                yield _sse("error", {"message": e.detail})
                return
            yield _sse("token", {"text": reply})
            yield _sse("done", {})

        routing.count("cache")
        return StreamingResponse(cached_events(), media_type="text/event-stream")
    quota.spend(user_id)
    routing.count("model")
    with get_db() as db:
        row = db.execute("SELECT adult_mode FROM users WHERE id = ?", (user_id,)).fetchone()
    # Small Qwen's safety checking is much weaker, so adult mode with it is opt-in.
    adult = bool(row["adult_mode"]) and smallqwen.adult_allowed()
    if persona:
        persona.pop("id")
        persona.pop("locked")
        if not adult:  # these can be explicit, so they are only used in adult mode
            persona.pop("appearance")
            persona.pop("brain")
    # The classifier sees the persona too: it is user-written text.
    context = [{"role": "persona", "content": json.dumps(persona)}] if persona else []
    recent, summary, facts = memory.load(user_id, key)
    if summary or facts:
        context.append({"role": "memory", "content": {"summary": summary, "facts": facts}})
    history = [*recent, {"role": "user", "content": req.message}]
    words = length.target_words(persona, req.message)

    async def events():
        nonlocal reply
        blocked = {"message": "I can't continue with that."}
        notes = await learning.recall(user_id, key, req.message, adult)
        if notes:  # the safety checks see what the model will see
            context.append({"role": "memory", "content": notes})
        prompt = safety.system_prompt(adult, persona, summary, facts, notes)
        if words:
            prompt += length.instruction(words)
        try:
            if adult and smallqwen.only() and smallqwen.sounds_underage(history):
                yield _sse("blocked", blocked)
                return
            if not await safety.is_allowed(provider, [*context, *history], adult):
                yield _sse("blocked", blocked)
                return
            # The reply is held back until the output check passes.
            reply = await safety.complete(
                provider, [{"role": "system", "content": prompt}, *history]
            )
            if words:
                reply = length.trim(reply, words)
            if not reply:
                raise ModelError("model returned an empty reply")
            if not await safety.is_allowed(
                provider, [*context, *history, {"role": "assistant", "content": reply}], adult
            ):
                yield _sse("blocked", blocked)
                return
            await pacing.wait(persona, started)
            memory.save_turn(user_id, key, req.message, reply)
        except safety.MinorUser:
            memory.lock_adult(user_id)
            yield _sse("blocked", {"message": "This app is for adults only, so adult mode is now off for this account."})
            return
        except ModelError as e:
            yield _sse("error", {"message": str(e)})
            return
        except HTTPException as e:
            yield _sse("error", {"message": e.detail})
            return
        for i in range(0, len(reply), 40):
            yield _sse("token", {"text": reply[i:i + 40]})
        yield _sse("done", {})

    return StreamingResponse(events(), media_type="text/event-stream",
                             background=None if smallqwen.only() else
                             BackgroundTask(memory.update, provider, user_id, key, adult))

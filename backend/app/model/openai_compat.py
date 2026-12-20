import asyncio
import json
import os
from collections.abc import AsyncIterator

import httpx

from .base import ContentFiltered, ModelError

RETRY_DELAYS = (2, 5, 10)  # seconds to wait after each 429 before trying again


class _RateLimited(ModelError):
    pass


class OpenAICompatProvider:
    def __init__(self, base_url: str, model: str, api_key: str, transport=None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.transport = transport

    async def stream(self, messages: list[dict]) -> AsyncIterator[str]:
        for delay in (*RETRY_DELAYS, None):
            try:
                async for text in self._stream_once(messages):
                    yield text
                return
            except _RateLimited:
                # Raised on the response status, so nothing has been yielded yet.
                if delay is None:
                    raise
                await asyncio.sleep(delay)

    async def _stream_once(self, messages: list[dict]) -> AsyncIterator[str]:
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        body = {"model": self.model, "messages": messages, "stream": True, **json.loads(os.environ.get("MODEL_EXTRA_BODY") or "{}")}
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(120, connect=10), transport=self.transport
            ) as client:
                async with client.stream("POST", self.url, json=body, headers=headers) as r:
                    if r.status_code == 429:
                        raise _RateLimited("the model provider is rate limiting you, wait a bit and try again")
                    if r.status_code == 400 and b"data_inspection_failed" in await r.aread():
                        raise ContentFiltered("the model provider filtered this request")
                    if r.status_code != 200:
                        raise ModelError("the model provider is rate limiting you, wait a bit and try again"
                                         if r.status_code == 429 else f"model provider returned HTTP {r.status_code}")
                    async for line in r.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            return
                        event = json.loads(data)
                        if event.get("error"):
                            if "data_inspection_failed" in json.dumps(event["error"]):
                                raise ContentFiltered("the model provider filtered this request")
                            raise ModelError("model provider returned an error")
                        for choice in event.get("choices") or []:
                            text = (choice.get("delta") or {}).get("content")
                            if text:
                                yield text
        except (httpx.HTTPError, json.JSONDecodeError) as e:
            raise ModelError(f"model request failed ({type(e).__name__})") from e


def get_provider() -> OpenAICompatProvider:
    base, model = os.environ.get("MODEL_BASE_URL"), os.environ.get("MODEL_NAME")
    if not base or not model:
        raise ModelError("MODEL_BASE_URL and MODEL_NAME must be set")
    return OpenAICompatProvider(base, model, os.environ.get("MODEL_API_KEY", ""))

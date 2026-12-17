import asyncio
import time

import pytest

from app import pacing


@pytest.mark.parametrize("style, spent, low, high", [
    ("reply delay: 3-6s", 0, 3, 6),
    ("reply delay: 3-6s", 8, None, None),
    ("lowercase", 0, None, None),
])
def test_wait(monkeypatch, style, spent, low, high):
    slept = []

    async def fake_sleep(s):
        slept.append(s)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)
    coro = pacing.wait({"style": style}, 100.0 - spent)
    try:
        coro.send(None)
    except StopIteration:
        pass
    if low is None:
        assert slept == []
    else:
        assert low <= slept[0] <= high

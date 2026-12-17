"""Human-feeling reply timing.

A persona opts in with a line in its Style box, e.g. "reply delay: 3-6s".
"""
import asyncio
import os
import random
import re
import time


async def wait(persona: dict | None, started: float) -> None:
    """Sleep until a random point in the persona's range, counting time already spent."""
    m = re.search(r"reply delay:\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*s", (persona or {}).get("style", ""), re.I)
    if not m:
        return
    # REPLY_DELAY (e.g. "2-4") overrides the range for every persona that has a delay.
    override = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*", os.environ.get("REPLY_DELAY", ""))
    lo, hi = sorted(min(float(x), 9.5) for x in (override or m).groups())
    remaining = random.uniform(lo, hi) - (time.monotonic() - started)
    if remaining > 0:
        await asyncio.sleep(remaining)

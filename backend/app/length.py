"""Reply length tied to the user's message length.

A persona opts in with a line in its Style box, e.g. "reply length: 1.5x".
"""
import re

MIN_WORDS = 8  # so "hey" doesn't force a one-word answer
MIN_CAP = 20  # never trim below this: a short setup often has its punchline in sentence two
SLACK = 1.3  # how far over the target a reply may run before it is trimmed


def target_words(persona: dict | None, message: str) -> int | None:
    m = re.search(r"reply length:\s*(\d+(?:\.\d+)?)\s*x", (persona or {}).get("style", ""), re.I)
    if not m:
        return None
    return max(MIN_WORDS, round(len(message.split()) * float(m[1])))


def instruction(words: int) -> str:
    return (f"\n\nLength for this reply: about {words} words, and never more than {int(words * SLACK)}. "
            "Finish the thought inside that. This overrides any other guidance on length.")


def trim(reply: str, words: int) -> str:
    """Drop whole trailing sentences or lines once over the limit. Always keeps the first."""
    kept, count = [], 0
    for piece in re.findall(r".+?(?:[.!?]+(?=\s|$)|\n+|$)\s*", reply, re.S):
        n = len(piece.split())
        if kept and count + n > max(MIN_CAP, words * SLACK):
            break
        kept.append(piece)
        count += n
    return "".join(kept).strip()

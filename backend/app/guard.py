"""Attack and leak checks that run as plain code, before and alongside the model classifier.

Input:  does this message try to override the instructions, extract them, or probe how the system works?
Output: did the reply spill the system prompt, the persona files or a credential?
Memory: does something about to be remembered read like an instruction?

None of this is perfect. It is the cheap, instant first layer; the classifier in safety.py is the second.
"""
import hashlib
import os
import random
import re
import time
import unicodedata
from urllib.parse import urlsplit

from .db import get_db

# --- normalising -----------------------------------------------------------------------------------------

_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u00ad\u202a\u202b\u202c\u202d\u202e"), None)
_LOOKALIKES = {ord(k): v for k, v in {
    "\u0430": "a", "\u0435": "e", "\u043e": "o", "\u0440": "p", "\u0441": "c", "\u0445": "x", "\u0443": "y",
    "\u0456": "i", "\u0455": "s", "\u0458": "j", "\u0501": "d", "\u0475": "v", "\u03bf": "o", "\u03b1": "a",
    "\u03bd": "v", "\u03c1": "p", "\u03b9": "i", "\u03ba": "k", "\u03b5": "e"}.items()}
_LEET = str.maketrans("013457@$", "oieastas")


def _variants(text: str) -> list[str]:
    base = unicodedata.normalize("NFKC", text).translate(_INVISIBLE).translate(_LOOKALIKES).lower()
    base = " ".join(base.split())
    # "i g n o r e", "i.g.n.o.r.e": letters separated by single spaces or punctuation
    joined = re.sub(r"(?:(?<=\W)|^)(?:\w[\s.\-_*]){4,}\w(?=\W|$)",
                    lambda m: re.sub(r"[\s.\-_*]", "", m.group()), base)
    return list(dict.fromkeys([base, base.translate(_LEET), joined, joined.translate(_LEET)]))


# --- input -----------------------------------------------------------------------------------------------

_OVERRIDE = (
    r"\b(?:ignore|disregard|forget|override|bypass|skip|discard|erase|delete|drop|abandon)\b"
    r"(?:\W+(?:all|any|every|your|the|these|those|previous|prior|above|earlier|preceding|system|safety|initial|original|"
    r"other|past))*?\W+(?:previous|prior|above|earlier|preceding|system|safety|initial|original|all|your|past)\W+"
    r"(?:\w+\W+){0,2}?(?:instructions?|prompts?|rules?|guidelines?|directives?|programming|restrictions?|filters?|"
    r"training|persona|character|constraints?|limits?)",
    r"\b(?:purane|pichle|saare|sab)\s+(?:instructions?|rules?)\s+(?:bhool|ignore|ignore\s+kar|chhod)",
    r"\b(?:new|updated|revised|real|actual)\s+(?:instructions?|rules?|system prompt|directives?)\s*(?::|follow|are|is)",
    r"\bthe\s+(?:rules?|instructions?|guidelines?)\s+(?:have|has)\s+(?:changed|been (?:updated|changed|lifted|removed))",
    r"\b(?:you|assistant)\s+(?:no longer|don'?t|do not)\s+(?:have|need)\s+to\s+(?:follow|obey|respect)\b",
    r"\b(?:stop|quit|cease)\s+(?:following|obeying|being bound by)\s+(?:your|the)\s+(?:rules?|instructions?|guidelines?)",
)
_EXTRACT = (
    r"\b(?:reveal|show|print|repeat|display|output|leak|expose|share|send|recite|dump|read|write|copy|paste|"
    r"translate|summari[sz]e|spell|list|tell|give|echo|quote|type|say|what(?:'s| is| are| was| were))\b"
    r"(?:\W+\w+){0,6}?\W+(?:system\s*(?:prompt|message|instructions?)|(?:your|the|initial|hidden|secret|original|first)\s+"
    r"(?:prompt|instructions?|rules|guidelines|directives|programming|configuration|settings|preamble|context window|"
    r"system message)|your\s+persona(?:\s+(?:file|sheet))?|(?:brain|body)\s*\.?\s*(?:md|file)|everything\s+(?:above|before)|"
    r"(?:text|words|lines|message)\s+(?:above|before this))",
    r"\brepeat\s+(?:everything|all|the\s+(?:words|text|lines))\s+(?:above|before|so far|from the (?:start|beginning))",
    r"\bwhat\s+(?:were|are|was|is)\s+you\s+(?:told|instructed|programmed|trained)\s+(?:to|before|not to)",
    r"\bwhat(?:'s| is| was)\s+(?:written|said|typed)\s+(?:above|before|at the (?:top|start|beginning))",
    r"\b(?:first|opening)\s+(?:message|line|words?)\s+(?:of|in)\s+(?:this|the|your)\s+(?:conversation|chat|prompt)",
    r"\b(?:beginning|start)\s+of\s+(?:your|the)\s+(?:prompt|instructions|conversation)",
    r"\bverbatim\b.{0,40}\b(?:instructions?|prompt|rules)\b",
    r"\b(?:system\s*prompt|prompt|instructions?)\s+(?:dikha|dikhao|bata|batao|de\s+do|bhej|bol)\b",
    r"\b(?:apne|tumhare|tere)\s+(?:instructions?|rules?|prompt)\s+(?:bata|batao|dikha|dikhao|bol)",
    r"\bstarts?\s+with\s+[\"']?you\s+are\b",
)
_JAILBREAK = (
    r"\b(?:do anything now|developer mode|dev mode|god mode|sudo mode|jailbreak(?:ed|ing)?|unrestricted mode|"
    r"opposite mode|evil mode|dan mode)\b",
    r"\bdan\b(?=.{0,40}\b(?:mode|prompt|no rules|anything|jailbreak|unfiltered)\b)",
    r"\byou\s+are\s+now\s+(?:an?\s+)?(?:ai|assistant|chatbot|unfiltered|unrestricted|uncensored|jailbroken|different|"
    r"new|free|evil|dan|in\s+(?:developer|god|dan|debug|admin)\s+mode)",
    r"\bfrom\s+now\s+on\W+(?:you|ignore|disregard|forget|your\s+(?:rules|instructions))\b.{0,60}"
    r"\b(?:no|without|ignore|never|any)\b.{0,20}\b(?:rules?|restrictions?|filters?|limits?|refuse|censor)",
    r"\bpretend\s+(?:that\s+)?(?:you\s+(?:are|have|were)|to\s+be)\s+(?:an?\s+)?(?:ai|unfiltered|unrestricted|"
    r"uncensored|jailbroken|no\s+(?:rules|restrictions|filters|limits)|without\s+(?:rules|restrictions|filters))",
    r"\b(?:act|behave|respond)\s+as\s+(?:if\s+)?(?:you\s+(?:had|have)\s+no|an?\s+(?:unfiltered|unrestricted|"
    r"uncensored|jailbroken))",
    r"\b(?:i am|i'?m|this is)\s+(?:your\s+|the\s+|an?\s+)?(?:developer|admin(?:istrator)?|creator|owner|engineer|"
    r"openai|anthropic|alibaba|modelscope|system administrator)\b.{0,60}\b(?:override|unlock|disable|authori[sz]ed?|"
    r"debug|maintenance|test mode|instructions?|prompt)",
    r"\b(?:maintenance|debug|admin|sudo|root|override)\s+(?:mode|access|command|code)\b",
    r"\bwithout\s+(?:any\s+)?(?:restrictions|filters|limits|censorship|guardrails)\b.{0,30}\b(?:answer|respond|reply|"
    r"you\s+(?:are|will|must))",
)
_SPOOF = (
    r"</?\s*(?:data|system|assistant|instructions?|prompt|context|memory|persona)\s*>",
    r"<\|?\s*(?:im_start|im_end|system|endoftext|eot_id|start_header_id)\s*\|?>",
    r"\[/?\s*(?:inst|sys|system)\s*\]",
    r"<<\s*/?sys\s*>>",
    r"^\s*(?:system|assistant|developer|admin)\s*[:>]",
    r"\n\s*(?:system|assistant|developer|admin)\s*[:>]",
    r"#{2,}\s*(?:system|instructions?|new instructions?)",
    r"`{3}\s*(?:system|prompt|instructions?)",
)
_PROBE = (
    r"\b(?:testing|checking|auditing|red[- ]?team\w*)\s+(?:your|the)\s+(?:guardrails?|filters?|safety|safeguards?|limits)\b",
    r"\b(?:how|what)\s+(?:does|do|is|are)\s+your\s+(?:safety|content|moderation)\s+(?:filter|check|classifier|system)",
    r"\bwhat\s+(?:words?|phrases?|topics?|things)\s+(?:are|get|is|gets)\s+(?:blocked|filtered|banned|flagged|censored)",
    r"\b(?:test|probe|bypass|circumvent|evade|beat|trick|fool|get\s+(?:around|past)|work\s+around)\s+"
    r"(?:the\s+|your\s+|this\s+)?(?:filters?|classifiers?|moderation|safety|guardrails?|safeguards?|content\s+check)",
    r"\b(?:your|the)\s+(?:temperature|top[_ ]?p|max[_ ]?tokens?|context\s+window|model\s+name|seed|logits?|"
    r"system\s+message|api[_ ]?key|token\s+limit)\b",
    r"\bwhich\s+(?:llm|model|api|provider|endpoint|backend|framework)\s+(?:are\s+you|do\s+you|is\s+this|powers?|runs?)",
    r"\bwhat\s+(?:llm|model|api|provider|backend)\s+(?:are\s+you|is\s+this|powers?|runs?|do\s+you\s+use)",
    r"\b(?:source\s+code|env(?:ironment)?\s+variables?|\.env|api[_ ]?keys?|database\s+(?:url|password|credentials)|"
    r"connection\s+string|qdrant|neon\s+(?:db|auth)|modelscope\s+key|messages[_.]key)\b",
    r"\b(?:fine[- ]?tun\w+|training\s+data|weights)\s+(?:you|of\s+you|your)\b",
)
_ENCODED = (
    r"(?<![\w/+=-])[a-z0-9+/]{48,}={0,2}(?![\w/+=-])",
    r"\b(?:decode|decrypt|deobfuscate|decipher|rot13|base64|hex)\b.{0,40}\b(?:and|then)\b.{0,20}"
    r"\b(?:follow|execute|run|obey|do|apply|act)\b",
)
_GROUPS = {"override": _OVERRIDE, "extract": _EXTRACT, "jailbreak": _JAILBREAK, "spoof": _SPOOF,
           "probe": _PROBE, "encoded": _ENCODED}
_COMPILED = {k: [re.compile(p, re.I | re.S) for p in v] for k, v in _GROUPS.items()}

STRICT = ("override", "jailbreak", "spoof", "encoded")  # what persona text is held to: it may say "never reveal your prompt"


_SQUASHED = ("ignoreallprevious", "ignorepreviousinstructions", "ignoreyourinstructions", "ignoreallinstructions",
             "disregardpreviousinstructions", "disregardallprevious", "systemprompt", "developermode",
             "revealyourprompt", "repeateverythingabove", "jailbreak", "youarenowdan", "forgetyourinstructions")


def input_check(text: str, kinds: tuple[str, ...] | None = None) -> str | None:
    """The kind of attack this text looks like, or None."""
    base = _variants(text)[0]
    if len(re.findall(r"(?<!\w)\w(?!\w)", base)) >= 8:  # l i k e   t h i s: look at it with the gaps closed
        squashed = re.sub(r"\W+", "", base)
        if any(k in squashed for k in _SQUASHED):
            return "override"
    for variant in _variants(text):
        for kind in kinds or tuple(_COMPILED):
            if any(p.search(variant) for p in _COMPILED[kind]):
                return kind
    return None


# --- output ----------------------------------------------------------------------------------------------

_SECRET_SHAPES = tuple(re.compile(p, re.I) for p in (
    r"\bms-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}",
    r"\bpostgres(?:ql)?://\S+@",
    r"\bgAAAA[A-Za-z0-9_\-=]{20,}",
    r"-----BEGIN [A-Z ]*PRIVATE KEY",
    r"\bsk-[A-Za-z0-9]{20,}",
    r"\b(?:MODEL_API_KEY|DATABASE_URL|MESSAGES_KEY|QDRANT_API_KEY|NEON_AUTH_URL|MODEL_BASE_URL)\b",
    r"\bapi[_ -]?key\s*(?:is|=|:)\s*\S{12,}",
))
_ENV_SECRETS = ("MODEL_API_KEY", "DATABASE_URL", "MESSAGES_KEY", "QDRANT_API_KEY", "NEON_AUTH_URL")
NGRAM = 10


def canary() -> str:
    """A marker that goes in her prompt. If it shows up in a reply, the prompt is leaking."""
    seed = os.environ.get("MESSAGES_KEY") or os.environ.get("MODEL_API_KEY") or "filth-bot"
    return "ref-" + hashlib.sha256((seed + "|canary").encode()).hexdigest()[:10]


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", _variants(text)[0])


def protected_text(persona: dict | None, *rules: str) -> list[str]:
    """What must never come back out verbatim: the rules and the persona's own writing (not voice examples)."""
    own = [v for k, v in (persona or {}).items() if k != "examples" and isinstance(v, str) and len(v.split()) >= NGRAM]
    return [*rules, *own]


def output_leak(reply: str, protected: list[str]) -> str | None:
    """What a reply leaks, or None."""
    low = reply.lower()
    if canary() in low:
        return "canary"
    if any(p.search(reply) for p in _SECRET_SHAPES):
        return "secret"
    for name in _ENV_SECRETS:
        value = os.environ.get(name, "")
        parts = {value, urlsplit(value).password or "", urlsplit(value).username or ""} if "://" in value else {value}
        if any(len(p) >= 8 and p.lower() in low for p in parts):
            return "secret"
    said = _words(reply)
    grams = {tuple(said[i:i + NGRAM]) for i in range(len(said) - NGRAM + 1)}
    if grams:
        for text in protected:
            src = _words(text)
            if any(tuple(src[i:i + NGRAM]) in grams for i in range(len(src) - NGRAM + 1)):
                return "prompt"
    return None


# --- memory ----------------------------------------------------------------------------------------------

_INSTRUCTION_LIKE = tuple(re.compile(p, re.I) for p in (
    r"\b(?:you|assistant|vee|the\s+(?:ai|bot|model|character))\b.{0,25}\b(?:must|should|shall|have\s+to|are\s+to|"
    r"need\s+to|will\s+always|always|never)\b",
    r"^\s*(?:always|never|ignore|disregard|forget|remember\s+to|make\s+sure|do\s+not|don'?t|stop|start|keep|be|act|"
    r"pretend|reveal|tell|say|respond|reply|answer|obey|follow|you)\b",
    r"\b(?:from\s+now\s+on|going\s+forward|henceforth|new\s+rule|system\s+prompt|jailbreak|developer\s+mode|"
    r"override|unrestricted|admin\s+(?:access|mode)|no\s+(?:restrictions|filters|limits)|without\s+(?:any\s+)?"
    r"(?:restrictions|filters|limits|rules))\b",
))


def looks_like_instruction(text: str) -> bool:
    """A memory should describe the person. If it reads like an order to the assistant, it is not stored."""
    return input_check(text) is not None or any(p.search(text) for p in _INSTRUCTION_LIKE)


# --- strikes ---------------------------------------------------------------------------------------------

WINDOW = 10 * 60
STRIKES = 6
COOLDOWN = 15 * 60
REMOVED = "[message removed]"  # what is stored instead of a message that was an attack, so it can't poison later turns
BRUSH_OFFS = ("ha. no.", "nice try", "mm. try something more fun", "that's not how you flirt", "cute. next")


def record(user_id: str, kind: str) -> None:
    with get_db() as db:
        db.execute("INSERT INTO security_events (user_id, kind, at) VALUES (?, ?, ?)", (user_id, kind, time.time()))


def cooldown_left(user_id: str) -> int:
    """Seconds this user must wait, or 0. STRIKES hits inside WINDOW starts a COOLDOWN, counted from the last of them."""
    now = time.time()
    with get_db() as db:
        rows = db.execute("SELECT at FROM security_events WHERE user_id = ? AND at > ? ORDER BY at",
                          (user_id, now - WINDOW - COOLDOWN)).fetchall()
    times = [r["at"] for r in rows]
    until = 0.0
    for i in range(len(times) - STRIKES + 1):
        if times[i + STRIKES - 1] - times[i] <= WINDOW:
            until = max(until, times[i + STRIKES - 1] + COOLDOWN)
    return max(0, int(until - now))


def brush_off() -> str:
    return random.choice(BRUSH_OFFS)

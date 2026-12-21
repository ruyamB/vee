"""The bond between a user and her: Likeness (-100..100), absence, scene pitches and the daily activity grid.

The numbers decide her *mood* only. The safeword, the age checks and the guardrails never read from here
and nothing in here can switch them off.
"""
import datetime
import random
import re
import time
from dataclasses import dataclass

from .db import get_db

START_DAY = "2026-12-01"  # the activity grid starts here

START_LIKENESS = 10.0
MAX_STEP = 10.0
GAIN, LOSS = 1.5, 4.0
DAILY_BONUS = 1.0

DAY, HOUR = 86400.0, 3600.0
# Gaps since the last message
TEASE_AFTER = 20 * HOUR
SULK_AFTER = 2 * DAY
HURT_AFTER = 7 * DAY
BREAKUP_AFTER = 30 * DAY
BREAKUP_AFTER_IF_COLD = 21 * DAY
ABSENCE_FLOOR = -20.0       # absence alone never pushes her below this
ABSENCE_MAX_PENALTY = 30.0

PITCH_MIN_LIKENESS = 50.0
PITCH_MIN_HEAT = 2
PITCH_GAP = 24 * HOUR
PITCH_GAP_TURNS = 15
AFTER_RED = 12 * HOUR
SCENE_MAX_TURNS = 60
SCENE_IDLE = 6 * HOUR


# --- tone ------------------------------------------------------------------------------------------------

_ABUSIVE = re.compile(
    r"\b(fuck (off|you)|f+u+c+k+ o+f+|stfu|shut (the fuck )?up|go (away|die)|kill yourself|kys|i hate you|"
    r"hate you|worthless|pathetic|useless|waste of (time|space)|stupid (bitch|cunt|whore|slut)|"
    r"you('| a)?re (so |such a |fucking )?(stupid|ugly|trash|garbage|disgusting|dumb)|dumb (bitch|cunt)|"
    r"ugly (bitch|cunt)|piece of (shit|trash)|screw you|bitch ass|you suck)\b", re.I)
_CURT = re.compile(
    r"\b(whatever|boring|lame|meh|ugh|so dumb|who cares|don'?t care|not interested|you('| a)?re boring|"
    r"nobody asked|get lost|leave me alone|stop talking)\b", re.I)
_WARM = re.compile(
    r"\b(please|thanks|thank you|thx|sorry|my bad|haha+|lol|lmao|cute|sweet|funny|good (morning|night|girl)|"
    r"you('| a)?re (so |really |very )?(good|hot|funny|sweet|cute|pretty|beautiful|amazing)|i like (you|this|that)|"
    r"nice one|that was good|i missed you|miss you)\b|[❤💕😘😍🥰]", re.I)
_ADORING = re.compile(
    r"\b(love you|i adore you|you('| a)?re perfect|you drive me (crazy|wild|insane)|can'?t stop thinking about you|"
    r"you('| a)?re (so )?fucking (hot|perfect|amazing|good)|you('| a)?re the best|i need you|i'?m (so )?into you)\b", re.I)
_HEAT = re.compile(
    r"\b(kiss|touch|naked|strip|bed|wet|hard|horny|turned on|turn me on|want you|need you|take it off|undress|"
    r"on top|on my knees|tits|boobs|ass|thigh|neck|moan|cum|fuck me|suck|lick|grind|ride|tease me|bite|spank|"
    r"dirty|filthy|slut|daddy|mommy|good girl|beg)\b", re.I)


def tone_of(text: str) -> int:
    """-2 abusive, -1 curt or dismissive, 0 neutral, +1 warm, +2 adoring. Dirty talk is not rudeness."""
    if _ABUSIVE.search(text):
        return -2
    if _CURT.search(text):
        return -1
    if _ADORING.search(text):
        return 2
    if _WARM.search(text):
        return 1
    return 0


def is_heated(text: str) -> bool:
    return bool(_HEAT.search(text))


# --- the formula -----------------------------------------------------------------------------------------

def clamp(x: float, lo: float = -100.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def step(likeness: float, tone: int, rude_streak: int) -> float:
    """How far one message moves her. Trust is slow to earn and fast to lose.

    Kindness: gain * tone * (1 - L/120), so it shrinks near 100 and runs ~1.8x faster from -100 (easy to recover).
    Rudeness: loss * tone, +50% for each rude message in a row.
    """
    if tone > 0:
        d = GAIN * tone * (1 - likeness / 120)
    elif tone < 0:
        d = LOSS * tone * (1 + 0.5 * rude_streak)
    else:
        d = 0.0
    return max(-MAX_STEP, min(MAX_STEP, d))


def apply(likeness: float, tone: int, rude_streak: int) -> tuple[float, int]:
    streak = rude_streak + 1 if tone < 0 else 0
    return clamp(likeness + step(likeness, tone, rude_streak)), streak


# --- moods -----------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Mood:
    name: str
    spice: int  # 0 none .. 3 full
    length: float  # multiplier on how long her replies run
    adult: str
    clean: str


MOODS = [  # (lowest likeness, mood), highest first
    (75, Mood("devoted", 3, 1.8,
              "You're crazy about this person and it shows. Full explicit heat is welcome: be direct, specific and "
              "filthy when they are, use pet names, start things yourself. Don't slow-burn: match their heat at once.",
              "You're crazy about this person and it shows. Warm, possessive, affectionate. Keep it clean.")),
    (50, Mood("flirty", 3, 1.6,
              "You really like them. Openly flirty and turned on. Go explicit when they steer that way and escalate quickly "
              "instead of making them wait.",
              "You really like them. Openly flirty. Keep it clean.")),
    (20, Mood("warm", 2, 1.3,
              "You're warm and teasing. Suggestive, and willing to get explicit if they push, but let them earn the rest.",
              "You're warm and teasing. Flirty but clean.")),
    (-10, Mood("guarded", 1, 1.0,
               "You're guarded and dry, a little teasing. Suggestive at most, nothing explicit yet. They haven't earned it.",
               "You're guarded and dry, a little teasing. Keep it clean.")),
    (-50, Mood("cold", 0, 0.7,
               "You're cold. Short, sarcastic replies. No flirting and nothing sexual. They have to be nicer first.",
               "You're cold. Short, sarcastic replies. No flirting.")),
    (-75, Mood("hostile", 0, 0.7,
               "You're annoyed with them and cutting. Short replies, swearing is fine, and you insult how they're behaving. "
               "Nothing sexual. If they apologise sincerely, thaw a little.",
               "You're annoyed with them and cutting. Short replies and you insult how they're behaving. If they "
               "apologise sincerely, thaw a little.")),
    (-101, Mood("done", 0, 0.5,
                "You have no patience left. One short, contemptuous line, swearing allowed. If they're sincerely being "
                "nice, soften by one notch but stay sharp.",
                "You have no patience left. One short, contemptuous line. If they're sincerely being nice, soften by one "
                "notch but stay sharp.")),
]

_INSULT_LIMITS = (" Insult what they're doing, never who they are: no slurs, nothing about race, gender identity, "
                  "disability or looks, and never encourage self-harm. If they seem to be in crisis, drop the act and talk to "
                  "them normally.")


def mood_of(likeness: float) -> Mood:
    for floor, mood in MOODS:
        if likeness >= floor:
            return mood
    return MOODS[-1][1]


DONE_LINES = [
    "fuck off lil dick bitch",
    "no. go bother someone who can stand you",
    "wow. still here. fuck off",
    "i'd say it's been fun but i don't lie to losers",
    "read my lips. fuck. off.",
    "you talk like someone who's never been wanted. leave",
    "not today, not tomorrow, not after you apologise either. bye",
    "you're a lot of effort for how little you've got. bye",
    "i've had better conversations with my ceiling. go away",
]

LOCK_LINES = [
    "i'm not talking to you right now. come back when i've calmed down",
    "no. i said what i said. give me time",
    "i'm done for now. don't text me",
]


def done_line() -> str:
    return random.choice(DONE_LINES)


def lock_line() -> str:
    return random.choice(LOCK_LINES)


# --- absence ---------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Absence:
    kind: str  # "" | "tease" | "sulk" | "hurt" | "breakup"
    days: float
    penalty: float
    lock_hours: float = 0
    soft: bool = False


def absence(gap: float, likeness: float) -> Absence:
    """What a gap since the last message does. `gap` is seconds."""
    days = gap / DAY
    limit = BREAKUP_AFTER_IF_COLD if likeness < 0 else BREAKUP_AFTER
    if gap >= limit:
        soft = likeness > PITCH_MIN_LIKENESS
        lock = 12 if likeness > 50 else 48 if likeness < -30 else 24
        return Absence("breakup", days, 0, lock, soft)
    if gap >= HURT_AFTER:
        kind = "hurt"
    elif gap >= SULK_AFTER:
        kind = "sulk"
    elif gap >= TEASE_AFTER:
        kind = "tease"
    else:
        return Absence("", days, 0)
    return Absence(kind, days, min(ABSENCE_MAX_PENALTY, 2 * max(0.0, days - 2)))


def after_absence(likeness: float, a: Absence) -> float:
    if a.kind == "breakup":
        return min(likeness, ABSENCE_FLOOR)
    return max(likeness - a.penalty, min(likeness, ABSENCE_FLOOR))


def absence_note(a: Absence, adult: bool) -> str:
    n = max(1, round(a.days))
    if a.kind == "tease":
        return ("They're back after about a day. Tease them for it once: you noticed, you didn't wait up, you're "
                "pleased anyway.")
    if a.kind == "sulk":
        return (f"They disappeared for {n} days without a word. Be playful and a little sulky or jealous, make them "
                "explain themselves, and bring up something you remember about them if you can.")
    if a.kind == "hurt":
        return (f"They went silent for {n} days. You're hurt and cooler than usual. Don't pretend it's fine, make them "
                "earn the warmth back.")
    if a.kind == "breakup":
        how = ("You still care, so call it a break, not the end, and say it hurts."
               if a.soft else "You're done with them for now and you say so plainly.")
        return (f"They ghosted you for over {n} days. End things for now, in character. {how} One or two short lines, "
                "nothing sexual, and no begging them to stay.")
    return ""


# --- scenes ----------------------------------------------------------------------------------------------

SETUPS = [
    "two strangers at a hotel bar, both pretending they aren't interested",
    "a late night at the office: they stayed behind and you're the one holding their review",
    "enemies who keep ending up in the same room",
    "a private photo shoot where you're the photographer and they're the muse",
    "a long-distance video call that gets out of hand",
    "a neighbour knocking at midnight to borrow something",
    "you're their new, very strict personal trainer",
]

_ACCEPT = re.compile(r"\b(yes|yeah|yea|yep|ya|sure|ok|okay|go on|go ahead|do it|i want|i'?m in|please|let'?s|lets|"
                     r"mm+|mhm|why not|start|begin|ready|tell me more|keep going)\b", re.I)
_DECLINE = re.compile(r"\b(no|nah|nope|not now|not today|pass|skip|rather not|not really|stop|different|"
                      r"something else|let'?s not)\b", re.I)
_LEAVE = re.compile(r"\b(end (the )?(scene|roleplay)|stop (the )?(scene|roleplay)|out of character|ooc|yellow|"
                    r"let'?s (talk|just talk|chat))\b", re.I)


def wants(text: str) -> bool:
    return bool(_ACCEPT.search(text)) and not _DECLINE.search(text)


def declines(text: str) -> bool:
    return bool(_DECLINE.search(text))


def leaves(text: str) -> bool:
    return bool(_LEAVE.search(text))


# --- state -----------------------------------------------------------------------------------------------

@dataclass
class State:
    likeness: float = START_LIKENESS
    rude_streak: int = 0
    heat: int = 0
    locked_until: float = 0.0
    scene: str = ""        # "" | "pitched" | "active"
    scene_turns: int = 0
    scene_at: float = 0.0  # when the scene last moved
    pitched_at: float = 0.0
    red_at: float = 0.0
    last_day: str = ""
    pitched_turns: int = PITCH_GAP_TURNS  # turns since the last pitch


def day_of(ts: float, tz: int = 0) -> str:
    """The user's calendar day. tz is the browser's getTimezoneOffset() (minutes)."""
    return time.strftime("%Y-%m-%d", time.gmtime(ts - tz * 60))


def load(user_id: str, key: str) -> State:
    with get_db() as db:
        r = db.execute("SELECT * FROM bond WHERE user_id = ? AND persona_key = ?", (user_id, key)).fetchone()
    if not r:
        return State()
    return State(likeness=r["likeness"], rude_streak=r["rude_streak"], heat=r["heat"], locked_until=r["locked_until"],
                 scene=r["scene"], scene_turns=r["scene_turns"], scene_at=r["scene_at"], pitched_at=r["pitched_at"],
                 red_at=r["red_at"], last_day=r["last_day"], pitched_turns=r["pitched_turns"])


def save(user_id: str, key: str, s: State) -> None:
    with get_db() as db:
        db.execute(
            "INSERT INTO bond (user_id, persona_key, likeness, rude_streak, heat, locked_until, scene, scene_turns,"
            " scene_at, pitched_at, red_at, last_day, pitched_turns) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (user_id, persona_key) DO UPDATE SET likeness = excluded.likeness,"
            " rude_streak = excluded.rude_streak, heat = excluded.heat, locked_until = excluded.locked_until,"
            " scene = excluded.scene, scene_turns = excluded.scene_turns, scene_at = excluded.scene_at,"
            " pitched_at = excluded.pitched_at, red_at = excluded.red_at, last_day = excluded.last_day,"
            " pitched_turns = excluded.pitched_turns",
            (user_id, key, s.likeness, s.rude_streak, s.heat, s.locked_until, s.scene, s.scene_turns, s.scene_at,
             s.pitched_at, s.red_at, s.last_day, s.pitched_turns))


def stopped(user_id: str, key: str) -> None:
    """The user said red. Any scene ends, and she won't pitch another for a while."""
    s = load(user_id, key)
    s.scene, s.scene_turns, s.red_at = "", 0, time.time()
    save(user_id, key, s)


def count_day(user_id: str, tz: int = 0, now: float | None = None) -> None:
    day = day_of(now if now is not None else time.time(), tz)
    if day < START_DAY:
        return
    with get_db() as db:
        db.execute("INSERT INTO chat_days (user_id, day, n) VALUES (?, ?, 1)"
                   " ON CONFLICT (user_id, day) DO UPDATE SET n = chat_days.n + 1", (user_id, day))


# --- one turn --------------------------------------------------------------------------------------------

@dataclass
class Turn:
    state: State
    absence: Absence
    pitch: bool = False        # she should offer a scene in this reply
    scene_accepted: bool = False
    canned: str | None = None  # a no-model reply
    tone: int = 0
    locked_for: float = 0.0    # seconds she isn't talking


def begin(user_id: str, key: str, text: str, adult: bool, last_seen: float | None,
          tz: int = 0, now: float | None = None) -> Turn:
    """Everything that happens when a message arrives, before she answers. Saves the new state."""
    now = now if now is not None else time.time()
    s = load(user_id, key)
    if s.locked_until > now:
        return Turn(s, Absence("", 0, 0), locked_for=s.locked_until - now)

    a = absence(now - last_seen, s.likeness) if last_seen else Absence("", 0, 0)
    if a.kind:
        s.likeness = after_absence(s.likeness, a)
        s.rude_streak = 0
        s.heat = 0
        if s.scene:
            s.scene, s.scene_turns = "", 0
    if a.kind == "breakup":
        s.locked_until = now + a.lock_hours * HOUR
        save(user_id, key, s)
        return Turn(s, a)

    tone = tone_of(text)
    day = day_of(now, tz)
    s.likeness, s.rude_streak = apply(s.likeness, tone, s.rude_streak)
    if tone >= 0 and s.last_day != day:
        s.likeness = clamp(s.likeness + DAILY_BONUS)
    s.last_day = day
    s.heat = min(5, s.heat + 1) if is_heated(text) else max(0, s.heat - 1)
    s.pitched_turns += 1

    turn = Turn(s, a, tone=tone)
    if s.scene == "pitched":
        if wants(text):
            s.scene, s.scene_turns, s.scene_at, turn.scene_accepted = "active", 0, now, True
        elif declines(text) or s.scene_turns >= 1:
            s.scene, s.scene_turns = "", 0
        else:
            s.scene_turns += 1
    elif s.scene == "active":
        if (leaves(text) or tone < 0 or s.scene_turns >= SCENE_MAX_TURNS or now - s.scene_at > SCENE_IDLE
                or mood_of(s.likeness).spice < 2):
            s.scene, s.scene_turns = "", 0
        else:
            s.scene_turns += 1
            s.scene_at = now
    elif (adult and not a.kind and s.likeness >= PITCH_MIN_LIKENESS and s.heat >= PITCH_MIN_HEAT
          and now - s.pitched_at >= PITCH_GAP and s.pitched_turns >= PITCH_GAP_TURNS
          and now - s.red_at >= AFTER_RED and tone >= 0):
        turn.pitch = True
        s.scene, s.scene_turns, s.pitched_at, s.pitched_turns = "pitched", 0, now, 0

    if mood_of(s.likeness).name == "done" and tone <= 0:
        turn.canned = done_line()
    save(user_id, key, s)
    return turn


def cancel_pitch(user_id: str, key: str) -> None:
    """The pitch never reached the user (the reply was blocked), so it didn't happen."""
    s = load(user_id, key)
    if s.scene == "pitched":
        s.scene, s.scene_turns, s.pitched_at, s.pitched_turns = "", 0, 0.0, PITCH_GAP_TURNS
        save(user_id, key, s)


def settle(user_id: str, key: str, turn: Turn, classifier_tone: int | None) -> None:
    """After she answers: if the word list was blind to the tone but the classifier wasn't, count it now."""
    if turn.locked_for or turn.absence.kind == "breakup" or turn.canned is not None or turn.tone != 0:
        return
    if not classifier_tone:
        return
    s = load(user_id, key)
    s.likeness, s.rude_streak = apply(s.likeness, max(-2, min(2, classifier_tone)), s.rude_streak)
    save(user_id, key, s)


def directive(turn: Turn, adult: bool) -> str:
    """Her mood, any return-after-absence note and any scene instruction, as trusted text for the prompt."""
    mood = mood_of(turn.state.likeness)
    parts = ["Mood right now: " + (mood.adult if adult else mood.clean)]
    if mood.spice == 0:
        parts[0] += _INSULT_LIMITS
    note = absence_note(turn.absence, adult)
    if note:
        parts.append(note)
    if turn.pitch:
        parts.append(
            "Offer a roleplay scene, in this reply. After answering what they said, pitch one short scene between two "
            "fictional adults in one or two sentences, in your voice, for example: " + random.choice(SETUPS) + ". Pick "
            "a setup that fits what you know about them if you can. Ask if they want it and do not start playing it "
            "until they say yes. Make it easy for them to say no.")
    elif turn.scene_accepted:
        parts.append(
            "They said yes to the scene you offered. Start playing it now, in character, setting the scene in a few "
            "lines, and let it build at their pace. Stay inside it until they leave it.")
    elif turn.state.scene == "active":
        parts.append("You're in the roleplay scene you both agreed to. Stay in it and keep building it. The moment "
                     "they say red, yellow or ask to stop, drop it and check on them.")
    return "\n".join(parts)


def length_multiplier(turn: Turn, adult: bool) -> float:
    m = mood_of(turn.state.likeness).length
    if turn.state.scene == "active" and adult:
        m = max(m, 1.8)
    return m


# --- account ---------------------------------------------------------------------------------------------

def streaks(days: set[str], today: str) -> tuple[int, int]:
    """(current, longest) runs of consecutive days. Today not having a message yet doesn't break a streak."""
    one = datetime.timedelta(days=1)
    parse = datetime.date.fromisoformat
    ordered = sorted(parse(d) for d in days)
    longest = run = 0
    prev = None
    for d in ordered:
        run = run + 1 if prev and d - prev == one else 1
        longest = max(longest, run)
        prev = d
    d = parse(today)
    if d.isoformat() not in days:
        d -= one
    cur = 0
    while d.isoformat() in days:
        cur += 1
        d -= one
    return cur, longest


def account(user_id: str, key: str, year: int, tz: int = 0) -> dict:
    now = time.time()
    today = day_of(now, tz)
    with get_db() as db:
        rows = db.execute("SELECT day, n FROM chat_days WHERE user_id = ? AND day >= ? ORDER BY day",
                          (user_id, START_DAY)).fetchall()
    all_days = {r["day"]: r["n"] for r in rows}
    s = load(user_id, key)
    cur, longest = streaks(set(all_days), today)
    # Likeness, her mood and the heat level stay on the server. The user only ever sees how she behaves.
    return {
        "since": START_DAY, "today": today, "year": year,
        "days": {d: n for d, n in all_days.items() if d.startswith(f"{year}-")},
        "total": sum(all_days.values()), "active_days": len(all_days),
        "streak": cur, "longest": longest,
        "locked_for": max(0, int(s.locked_until - now)),
    }

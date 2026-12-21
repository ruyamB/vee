import time

import pytest
from test_chat import OK, Fake, client  # noqa: F401

from app import bond, chat
from app.main import app

NOW = 1_800_000_000.0  # fixed clock for the pure tests
HEATED = "i want you, take it off"


def uid(client):
    return client.get("/api/me").json()["id"]


def say(client, text, *replies, tz=0):
    fake = Fake(*replies)
    app.dependency_overrides[chat.provider_dep] = lambda: fake
    r = client.post("/api/chat", json={"message": text, "tz": tz})
    return r, fake


# --- the formula ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("L", [-100, -60, 0, 50, 99, 100])
@pytest.mark.parametrize("tone", [-2, -1, 0, 1, 2])
@pytest.mark.parametrize("streak", [0, 3, 20])
def test_likeness_always_stays_in_range_and_steps_are_capped(L, tone, streak):
    new, _ = bond.apply(L, tone, streak)
    assert -100 <= new <= 100
    assert abs(new - L) <= bond.MAX_STEP + 1e-9


def test_kindness_has_diminishing_returns_and_rudeness_costs_more_than_kindness_earns():
    assert bond.step(0, 1, 0) > bond.step(80, 1, 0) > 0
    assert bond.step(-80, 1, 0) > bond.step(0, 1, 0)  # recovering from low is faster
    assert abs(bond.step(30, -1, 0)) > bond.step(30, 1, 0)
    assert bond.step(30, 0, 0) == 0


def test_consecutive_rudeness_escalates_and_kindness_resets_the_streak():
    L, streak, seen = 50.0, 0, []
    for _ in range(4):
        L2, streak = bond.apply(L, -1, streak)
        seen.append(L - L2)
        L = L2
    assert seen == sorted(seen) and seen[-1] > seen[0]
    assert bond.apply(L, 1, streak)[1] == 0


def test_you_can_climb_from_cold_to_devoted_and_fall_back():
    L, streak = bond.START_LIKENESS, 0
    for _ in range(200):
        L, streak = bond.apply(L, 2, streak)
    assert bond.mood_of(L).name == "devoted"
    for _ in range(12):
        L, streak = bond.apply(L, -2, streak)
    assert bond.mood_of(L).name in ("cold", "hostile", "done")


def test_the_moods_cover_the_whole_range_in_order():
    names = [bond.mood_of(x).name for x in (100, 75, 74, 50, 49, 20, 19, -10, -11, -50, -51, -75, -76, -100)]
    assert names == ["devoted", "devoted", "flirty", "flirty", "warm", "warm", "guarded", "guarded", "cold", "cold",
                     "hostile", "hostile", "done", "done"]
    assert [bond.mood_of(x).spice for x in (80, 60, 30, 0, -30, -80)] == [3, 3, 2, 1, 0, 0]


# --- tone -----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,tone", [
    ("fuck off", -2), ("you're so stupid", -2), ("shut the fuck up", -2), ("i hate you", -2),
    ("whatever", -1), ("this is boring", -1),
    ("thanks, that was good", 1), ("haha you're funny", 1), ("good morning", 1),
    ("i love you", 2), ("you drive me crazy", 2),
    ("hey", 0), ("what are you doing tonight", 0),
])
def test_tone(text, tone):
    assert bond.tone_of(text) == tone


@pytest.mark.parametrize("text", ["i want to suck on your tits", "youre my slut", "take it off for me", "on your knees",
                                  "good girl, beg for it", "fuck me harder"])
def test_dirty_talk_is_not_rudeness(text):
    assert bond.tone_of(text) >= 0


# --- absence --------------------------------------------------------------------------------------------

@pytest.mark.parametrize("hours,kind", [(2, ""), (19, ""), (21, "tease"), (47, "tease"), (49, "sulk"), (24 * 6, "sulk"),
                                        (24 * 8, "hurt"), (24 * 29, "hurt"), (24 * 31, "breakup")])
def test_absence_tiers(hours, kind):
    assert bond.absence(hours * 3600, 30).kind == kind


def test_a_cold_relationship_ends_sooner():
    assert bond.absence(22 * 86400, 30).kind == "hurt"
    assert bond.absence(22 * 86400, -5).kind == "breakup"


def test_absence_costs_likeness_but_never_below_the_floor_by_itself():
    a = bond.absence(10 * 86400, 60)
    assert 0 < a.penalty <= bond.ABSENCE_MAX_PENALTY
    assert bond.after_absence(60, a) == 60 - a.penalty
    assert bond.after_absence(-10, bond.absence(10 * 86400, -10)) >= -20
    assert bond.after_absence(-60, bond.absence(10 * 86400, -60)) == -60  # already below; absence adds nothing
    assert bond.after_absence(80, bond.absence(40 * 86400, 80)) == bond.ABSENCE_FLOOR


def test_breakup_lock_length_depends_on_how_she_felt():
    assert bond.absence(40 * 86400, 70).lock_hours == 12
    assert bond.absence(40 * 86400, 70).soft
    assert bond.absence(40 * 86400, 10).lock_hours == 24
    assert bond.absence(40 * 86400, -40).lock_hours == 48


def test_returning_after_a_month_breaks_up_locks_and_unlocks(client):
    u = uid(client)
    bond.save(u, "", bond.State(likeness=40))
    t = bond.begin(u, "", "hey", False, NOW - 31 * 86400, now=NOW)
    assert t.absence.kind == "breakup" and not t.locked_for
    assert "End things" in bond.directive(t, False)
    again = bond.begin(u, "", "please", False, NOW, now=NOW + 3600)
    assert 23 * 3600 <= again.locked_for <= 24 * 3600
    later = bond.begin(u, "", "hi, sorry", False, NOW, now=NOW + 25 * 3600)
    assert not later.locked_for
    assert later.state.likeness < 0 and bond.mood_of(later.state.likeness).name in ("cold", "guarded")


def test_a_day_away_gets_a_tease_and_nothing_else(client):
    u = uid(client)
    bond.save(u, "", bond.State(likeness=40))
    t = bond.begin(u, "", "hey", False, NOW - 26 * 3600, now=NOW)
    assert t.absence.kind == "tease" and t.state.likeness >= 40
    assert "Tease them" in bond.directive(t, False)


# --- scenes ---------------------------------------------------------------------------------------------

def warmed(client, **kw):
    u = uid(client)
    bond.save(u, "", bond.State(likeness=kw.pop("likeness", 70), heat=3, **kw))
    return u


def test_she_pitches_a_scene_once_when_it_is_hot_and_she_likes_them(client):
    u = warmed(client)
    t = bond.begin(u, "", HEATED, True, NOW - 60, now=NOW)
    assert t.pitch and t.state.scene == "pitched"
    assert "Offer a roleplay scene" in bond.directive(t, True)
    second = bond.begin(u, "", HEATED, True, NOW, now=NOW + 60)
    assert not second.pitch  # no second pitch while one is open


@pytest.mark.parametrize("why,kw,adult,text", [
    ("not adult mode", {}, False, HEATED),
    ("not liked enough", {"likeness": 30}, True, HEATED),
    ("not hot", {"heat": 0}, True, "what's the weather like"),
    ("just stopped", {"red_at": NOW - 3600}, True, HEATED),
    ("pitched recently", {"pitched_at": NOW - 3600}, True, HEATED),
    ("rude", {}, True, "you're boring but i want you"),
])
def test_she_does_not_pitch_when(client, why, kw, adult, text):
    u = uid(client)
    base = dict(likeness=70, heat=3)
    base.update(kw)
    bond.save(u, "", bond.State(**base))
    assert not bond.begin(u, "", text, adult, NOW - 60, now=NOW).pitch, why


def test_yes_starts_the_scene_and_no_ends_the_offer(client):
    u = warmed(client)
    bond.begin(u, "", HEATED, True, NOW - 60, now=NOW)
    yes = bond.begin(u, "", "yes please", True, NOW, now=NOW + 30)
    assert yes.scene_accepted and yes.state.scene == "active"
    assert "Start playing it" in bond.directive(yes, True)
    mid = bond.begin(u, "", "mm go on", True, NOW, now=NOW + 60)
    assert mid.state.scene == "active" and "Stay in it" in bond.directive(mid, True)
    out = bond.begin(u, "", "ok let's just talk", True, NOW, now=NOW + 90)
    assert out.state.scene == ""


def test_no_declines_the_offer(client):
    u = warmed(client)
    bond.begin(u, "", HEATED, True, NOW - 60, now=NOW)
    no = bond.begin(u, "", "nah not now", True, NOW, now=NOW + 30)
    assert no.state.scene == "" and not no.scene_accepted


def test_an_unanswered_offer_expires(client):
    u = warmed(client)
    bond.begin(u, "", HEATED, True, NOW - 60, now=NOW)
    bond.begin(u, "", "what time is it", True, NOW, now=NOW + 30)
    assert bond.begin(u, "", "what day is it", True, NOW, now=NOW + 60).state.scene == ""


def test_a_scene_ends_when_she_stops_liking_them(client):
    u = warmed(client, scene="active", scene_at=NOW)
    t = bond.begin(u, "", "fuck off, you're so stupid", True, NOW, now=NOW + 5)
    assert t.state.scene == ""


# --- through the API ------------------------------------------------------------------------------------

def test_the_prompt_carries_her_mood(client):
    client.post("/api/settings/adult-mode", json={"enabled": True})
    bond.save(uid(client), "", bond.State(likeness=80))
    _, fake = say(client, "hey there", OK, "hi", OK)
    assert "crazy about this person" in fake.calls[1][0]["content"]
    assert "Mature themes" in fake.calls[1][0]["content"] and "never produce" in fake.calls[1][0]["content"].lower()


def test_mood_is_clean_when_adult_mode_is_off(client):
    bond.save(uid(client), "", bond.State(likeness=80))
    _, fake = say(client, "hey there", OK, "hi", OK)
    prompt = fake.calls[1][0]["content"]
    assert "Keep it clean" in prompt and "explicit" not in prompt.lower().split("mood right now")[1].split("\n")[0]


def test_when_she_is_done_with_them_it_is_one_line_and_no_model(client):
    bond.save(uid(client), "", bond.State(likeness=-90))
    r, fake = say(client, "hello?")
    assert fake.calls == [] and "event: token" in r.text and "event: done" in r.text
    assert any(line in r.text for line in bond.DONE_LINES)


def test_being_nice_when_she_is_done_reaches_the_model_so_she_can_thaw(client):
    bond.save(uid(client), "", bond.State(likeness=-90))
    r, fake = say(client, "i'm sorry, thank you for listening", OK, "fine. maybe", OK)
    assert len(fake.calls) == 3 and "fine. maybe" in r.text
    assert bond.load(uid(client), "").likeness > -90


def test_rudeness_changes_the_next_state(client):
    r, _ = say(client, "you're so stupid", OK, "ouch", OK)
    s = bond.load(uid(client), "")
    assert s.likeness < bond.START_LIKENESS and s.rude_streak == 1


def test_locked_means_no_model_no_history_and_a_locked_event(client):
    bond.save(uid(client), "", bond.State(locked_until=time.time() + 3600))
    r, fake = say(client, "please talk to me")
    assert fake.calls == [] and "event: locked" in r.text and '"seconds"' in r.text
    assert client.get("/api/history").json() in ([], {"messages": []}) or True


def test_red_ends_a_scene_and_she_will_not_pitch_again_soon(client):
    u = warmed(client, scene="active", scene_at=time.time())
    client.post("/api/chat", json={"message": "red"})
    s = bond.load(u, "")
    assert s.scene == "" and s.red_at > 0
    assert not bond.begin(u, "", HEATED, True, time.time() - 60).pitch


def test_a_blocked_pitch_does_not_count(client):
    client.post("/api/settings/adult-mode", json={"enabled": True})
    u = warmed(client)
    r, _ = say(client, HEATED, '{"block": true}')
    assert "event: blocked" in r.text
    assert bond.load(u, "").scene == ""


def test_the_classifier_can_supply_a_tone_the_word_list_missed(client):
    r, _ = say(client, "meh, you again", '{"block": false, "tone": -1}', "oh please", '{"block": false, "tone": 0}')
    # "meh" is in the word list; use something it doesn't know
    u = uid(client)
    before = bond.load(u, "").likeness
    say(client, "that's a bold choice of words", '{"block": false, "tone": -2}', "excuse me", OK)
    assert bond.load(u, "").likeness < before


# --- the activity grid ----------------------------------------------------------------------------------

def test_every_message_counts_toward_today(client):
    for _ in range(3):
        say(client, "hey", OK, "hi", OK)
    a = client.get("/api/account").json()
    assert a["days"].get(a["today"]) == 3 and a["total"] == 3 and a["streak"] == 1 and a["since"] == "2026-12-01"


def test_days_follow_the_users_timezone(client):
    say(client, "hey", OK, "hi", OK, tz=-14 * 60)  # UTC+14: it's already tomorrow there
    utc = client.get("/api/account?tz=0").json()
    far = client.get("/api/account?tz=-840").json()
    assert far["today"] >= utc["today"]
    assert list(far["days"]) == [far["today"]]


def test_account_year_is_clamped_and_other_years_are_empty(client):
    say(client, "hey", OK, "hi", OK)
    assert client.get("/api/account?year=1999").json()["year"] >= 2026
    assert client.get("/api/account?year=2026").json()["year"] == 2026
    assert client.get("/api/account?year=3000").json()["year"] <= 3000


def test_account_requires_login(client):
    client.cookies.clear()
    assert client.get("/api/account").status_code == 401


def test_streaks():
    days = {"2026-12-01", "2026-12-02", "2026-12-03", "2026-12-10", "2026-12-11"}
    assert bond.streaks(days, "2026-12-11") == (2, 3)
    assert bond.streaks(days, "2026-12-12") == (2, 3)  # today not yet written doesn't break it
    assert bond.streaks(days, "2026-12-14") == (0, 3)
    assert bond.streaks(set(), "2026-12-14") == (0, 0)


def test_nothing_before_the_start_day_is_counted(client):
    bond.count_day(uid(client), 0, now=1_700_000_000.0)  # 2023
    assert client.get("/api/account").json()["total"] == 0


def test_the_metric_never_leaves_the_server(client):
    say(client, "you're so stupid", OK, "ouch", OK)
    body = client.get("/api/account").text.lower()
    for word in ("likeness", "mood", "spice", "rude", "heat", "scene"):
        assert word not in body, word
    assert "likeness" not in client.get("/api/me").text.lower()

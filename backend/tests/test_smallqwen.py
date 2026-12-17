import pytest
from test_chat import OK, client  # noqa: F401
from test_router import say, vee  # noqa: F401

from app import router, smallqwen


@pytest.mark.parametrize("out", ["", "i am an ai", "here is the reworded message", "sure: hi", "a\nb", "\u4f60\u597d",
                                 "there you are " + "and more " * 10, "there at 9", "There You Are"])
def test_bad_rewrites_are_rejected(out):
    assert smallqwen.clean("there you are", out) is None


def test_good_rewrite():
    assert smallqwen.clean("there you are", '<think></think> "Oh, there you are"') == "oh, there you are"


@pytest.fixture()
def small(monkeypatch):
    monkeypatch.setenv("SMALL_QWEN", "1")
    monkeypatch.setattr(router, "IDLE_SECONDS", -1)
    monkeypatch.setattr(router, "_intents", lambda: ({"hey": "hey"}, {"hey": ["one"]}))
    state = {"out": "uno"}

    async def fake(line):
        return state["out"]

    monkeypatch.setattr(smallqwen, "rewrite", fake)
    return state


def test_cached_line_is_reworded(vee, small):  # noqa: F811
    text, fake = say(vee, "hey")
    assert "uno" in text and fake.calls == []


def test_fresh_line_goes_out_as_is_if_rewrite_fails(vee, small):  # noqa: F811
    small["out"] = None
    text, fake = say(vee, "hey")
    assert "one" in text and fake.calls == []


def test_used_up_line_comes_back_reworded(vee, small):  # noqa: F811
    say(vee, "hey")
    text, fake = say(vee, "hey")
    assert "uno" in text and fake.calls == []


def test_used_up_line_goes_to_big_qwen_if_rewrite_fails(vee, small):  # noqa: F811
    say(vee, "hey")
    small["out"] = None
    text, fake = say(vee, "hey", OK, "from big", OK)
    assert "from big" in text and len(fake.calls) == 3


def test_small_only_mode_never_builds_big_qwen(monkeypatch):
    from app import chat

    def big():
        raise AssertionError("Big Qwen was requested")

    monkeypatch.setattr(chat, "get_provider", big)
    monkeypatch.setenv("SMALL_QWEN_ONLY", "1")
    assert isinstance(chat.provider_dep(), smallqwen.ChatModel)


@pytest.mark.parametrize("text", ["i have to finish my 9th grade homework first", "im 15 btw", "i'm in class 10", "after high school today"])
def test_sounds_underage(text):
    assert smallqwen.sounds_underage([{"role": "user", "content": text}])


@pytest.mark.parametrize("text", ["hey sexy", "im 25", "i'm 15 minutes away", "work was hell today", "first class flight"])
def test_does_not_sound_underage(text):
    assert not smallqwen.sounds_underage([{"role": "user", "content": text}])


def test_adult_with_small_qwen_is_opt_in(monkeypatch):
    monkeypatch.setenv("SMALL_QWEN_ONLY", "1")
    assert not smallqwen.adult_allowed()
    monkeypatch.setenv("SMALL_QWEN_ADULT", "1")
    assert smallqwen.adult_allowed()

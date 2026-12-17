from app.length import target_words, trim


def test_target_scales_with_the_message():
    p = {"style": "lowercase.\nreply length: 1.5x"}
    assert target_words(p, "one two three four five six seven eight nine ten") == 15
    assert target_words(p, "hey") == 8
    assert target_words({"style": "lowercase"}, "hey") is None
    assert target_words(None, "hey") is None


def test_trim_cuts_at_sentence_boundaries():
    reply = "come here and sit down. " + "this second sentence rambles on and on for far too many words to ever be worth keeping in a text message."
    assert trim(reply, 8) == "come here and sit down."


def test_trim_leaves_short_replies_and_keeps_first_sentence():
    assert trim("talk. i'll wait up.", 8) == "talk. i'll wait up."
    long_first = " ".join(["word"] * 40)
    assert trim(long_first, 8) == long_first


def test_trim_keeps_a_short_punchline():
    reply = "5'9. you'd have to look up a little to be rude to me"
    assert trim(reply, 8) == reply

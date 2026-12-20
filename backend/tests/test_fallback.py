import httpx
import pytest
from test_chat import OK, Fake, client, send  # noqa: F401

from app import chat, smallqwen
from app.main import app
from app.model.base import ContentFiltered, Filtered
from app.model.openai_compat import OpenAICompatProvider


class Big:
    def __init__(self):
        self.calls = 0

    async def stream(self, messages):
        self.calls += 1
        raise ContentFiltered("filtered")
        yield


@pytest.fixture()
def small(monkeypatch):
    fake = Fake(OK, "from small qwen", OK)
    monkeypatch.setenv("SMALL_QWEN", "1")
    monkeypatch.setattr(smallqwen, "ChatModel", lambda: fake)
    return fake


def spicy(client, text="something spicy"):  # noqa: F811
    big = Big()
    app.dependency_overrides[chat.provider_dep] = lambda: big
    return client.post("/api/chat", json={"message": text})


def test_filtered_request_is_answered_by_small_qwen_with_no_error(client, small):  # noqa: F811
    r = spicy(client)
    assert "from small qwen" in r.text and "event: error" not in r.text
    assert len(small.calls) == 3


def test_filtered_turn_is_in_history_but_hidden_from_big_qwen(client, small):  # noqa: F811
    spicy(client)
    assert [m for m in client.get("/api/history").json()] == [
        {"role": "user", "content": "something spicy"}, {"role": "assistant", "content": "from small qwen"}]
    _, big = send(client, OK, "from big qwen", OK)
    assert "something spicy" not in str(big.calls) and "from small qwen" not in str(big.calls)


def test_small_qwen_sees_earlier_filtered_turns(client, small):  # noqa: F811
    spicy(client, "first spicy one")
    small.replies += [OK, "second reply", OK]
    spicy(client, "second spicy one")
    assert "first spicy one" in str(small.calls[4])


def test_underage_check_runs_on_the_fallback(client, small):  # noqa: F811
    r = spicy(client, "i have to finish my 9th grade homework")
    assert "event: blocked" in r.text and small.calls == []


def test_no_fallback_when_small_qwen_is_off(client):  # noqa: F811
    assert "event: error" in spicy(client).text


@pytest.mark.parametrize("status,filtered", [(400, True), (500, False)])
def test_provider_recognises_the_filter(status, filtered):
    import asyncio

    body = {"error": {"code": "data_inspection_failed" if filtered else "other"}}
    p = OpenAICompatProvider("http://x", "m", "", httpx.MockTransport(lambda r: httpx.Response(status, json=body)))

    async def run():
        return [t async for t in p.stream([])]

    with pytest.raises(Exception) as e:
        asyncio.run(run())
    assert isinstance(e.value, Filtered) is filtered


def test_echo_is_stripped():
    assert smallqwen.strip_echo("i missed you", "I missed you. prove it") == "prove it"
    assert smallqwen.strip_echo("i missed you", "i missed you") == "i missed you"
    assert smallqwen.strip_echo("hey", "there you are") == "there you are"


def test_filtered_memory_batch_is_skipped_not_retried_forever(client, monkeypatch):  # noqa: F811
    from app import memory
    from app.db import get_db

    monkeypatch.setattr(memory, "FACTS_EVERY", 2)

    class FiltersLearning(Fake):
        async def stream(self, messages):
            if "long-term memory" in messages[0]["content"]:
                raise ContentFiltered("filtered")
            yield self.replies.pop(0)

    app.dependency_overrides[chat.provider_dep] = lambda: FiltersLearning(OK, "reply", OK)
    client.post("/api/chat", json={"message": "hi there"})
    with get_db() as db:
        assert db.execute("SELECT facts_cursor FROM threads").fetchone()["facts_cursor"] > 0

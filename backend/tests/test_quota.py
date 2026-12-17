from test_chat import OK, client, send  # noqa: F401


def other_user(client):  # noqa: F811
    client.cookies.clear()
    client.post("/api/signup", json={"email": "b@example.com", "password": "hunter2hunter2", "confirm_18_plus": True})


def test_per_user_cap(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_MESSAGES_PER_USER", "2")
    for _ in range(2):
        assert send(client, OK, "x", OK)[0].status_code == 200
    r, fake = send(client)
    assert r.status_code == 429 and "your messages for today" in r.text and fake.calls == []
    other_user(client)
    assert send(client, OK, "x", OK)[0].status_code == 200


def test_total_cap_and_rejected_messages_are_not_counted(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_MESSAGES_TOTAL", "1")
    assert send(client, OK, "x", OK)[0].status_code == 200
    other_user(client)
    assert "at capacity" in send(client)[0].text
    from app.db import get_db
    with get_db() as db:
        assert [r["used"] for r in db.execute("SELECT used FROM usage").fetchall()] == [1, 1]


def test_refreshing_account_data_does_not_reset_the_cap(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_MESSAGES_PER_USER", "1")
    send(client, OK, "x", OK)
    assert client.post("/api/account/refresh", json={"password": "hunter2hunter2"}).status_code == 204
    assert send(client)[0].status_code == 429


def test_safeword_works_when_the_cap_is_used_up(client, monkeypatch):  # noqa: F811
    monkeypatch.setenv("DAILY_MESSAGES_PER_USER", "1")
    send(client, OK, "x", OK)
    r = client.post("/api/chat", json={"message": "red"})
    assert "stopping here" in r.text

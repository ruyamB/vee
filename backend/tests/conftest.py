import os

import pytest

# Never touch whatever DATABASE_URL is in .env. Set TEST_DATABASE_URL to run the suite on Postgres.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "")
os.environ["ALLOW_CUSTOM_PERSONAS"] = "1"
os.environ["NEON_AUTH_URL"] = ""
os.environ["ROUTER_CACHE"] = "0"
os.environ["REPLY_DELAY"] = ""
os.environ["QDRANT_URL"] = ""
os.environ["SMALL_QWEN"] = "0"
os.environ["SMALL_QWEN_ONLY"] = "0"
os.environ["SMALL_QWEN_ADULT"] = "0"
os.environ["MESSAGE_STORE"] = "db"


@pytest.fixture(autouse=True)
def clean_postgres():
    if os.environ["DATABASE_URL"]:
        from app.db import get_db
        with get_db() as db:
            db.execute("DROP TABLE IF EXISTS users, sessions, personas, memories, security_events, activity, cache_seen, route_stats, usage, onboarding, messages, threads, facts, chat_days, bond")
    yield

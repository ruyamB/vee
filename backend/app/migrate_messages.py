"""Copy messages from the database into Qdrant and check they read back identically. Deletes nothing.

    python -m app.migrate_messages
"""
from dotenv import load_dotenv

load_dotenv()

import os  # noqa: E402

from . import msgstore  # noqa: E402
from .db import get_db  # noqa: E402

os.environ["MESSAGE_STORE"] = "qdrant"
with get_db() as db:
    rows = db.execute("SELECT id, user_id, persona_key, role, content FROM messages ORDER BY id").fetchall()
threads: dict = {}
for r in rows:
    threads.setdefault((r["user_id"], r["persona_key"]), []).append((r["id"], r["role"], r["content"]))
ok = 0
for (user_id, key), msgs in threads.items():
    msgstore.write(user_id, key, msgs)
    stored = {m["id"]: (m["role"], m["content"]) for m in msgstore.after(user_id, key, 0)}
    ok += sum(stored.get(i) == (role, text) for i, role, text in msgs)
print(f"{ok} of {len(rows)} messages copied to Qdrant and verified")

"""How messages were routed: python -m app.stats"""
from dotenv import load_dotenv

from .db import get_db, init_db

load_dotenv()
init_db()
with get_db() as db:
    rows = db.execute("SELECT day, route, n FROM route_stats ORDER BY day").fetchall()
days: dict[str, dict] = {}
for r in rows:
    days.setdefault(r["day"], {})[r["route"]] = r["n"]
if not days:
    print("no messages counted yet")
else:
    print(f"{'day (UTC)':<12}{'cache':>7}{'model':>7}{'from cache':>12}")
    for day, d in days.items():
        c, m = d.get("cache", 0), d.get("model", 0)
        print(f"{day:<12}{c:>7}{m:>7}{c / (c + m):>11.0%}")

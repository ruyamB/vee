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

with get_db() as db:
    events = db.execute("SELECT kind, at FROM security_events ORDER BY at").fetchall()
if events:
    import time as _t
    by_day: dict[str, dict] = {}
    for e in events:
        by_day.setdefault(_t.strftime("%Y-%m-%d", _t.gmtime(e["at"])), {}).setdefault(e["kind"], 0)
        by_day[_t.strftime("%Y-%m-%d", _t.gmtime(e["at"]))][e["kind"]] += 1
    print("\nattacks caught (kind only, no message text):")
    for day, kinds in by_day.items():
        print(f"{day:<12}" + "  ".join(f"{k} {n}" for k, n in sorted(kinds.items())))

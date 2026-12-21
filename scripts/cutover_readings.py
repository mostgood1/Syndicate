"""Cutover reading: how many chips does the served board carry today (same endpoint, either machine). READ-ONLY.

    python scripts/cutover_readings.py [http://127.0.0.1:10000]

Use the printed `chips_count` as the preflight field `board_chips` (`--baseline board_chips=N --expect board_chips=N`):
a machine move should leave it unchanged. Measured 2026-12-21: 405 on the old fleet and 405 on the laptop. See docs/ai_context/laptop_cutover_runbook.md.
"""
import json, sys, urllib.request, datetime as dt
base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:10000"
today = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=6)).strftime("%Y-%m-%d")
def get(p):
    try:
        with urllib.request.urlopen(base + p, timeout=60) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace"))
    except Exception as e:
        return None, {"err": type(e).__name__}
st, d = get(f"/api/board/game-chips?date={today}")
def count(o):
    if isinstance(o, dict):
        for k in ("chips", "games", "rows", "items"):
            if isinstance(o.get(k), (list, dict)): return len(o[k])
        return len(o)
    return len(o) if isinstance(o, list) else -1
print(json.dumps({"date": today, "chips_status": st, "chips_count": count(d), "top_keys": sorted(d)[:8] if isinstance(d, dict) else None}))

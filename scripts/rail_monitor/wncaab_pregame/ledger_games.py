"""Read-only: which WNCAAB games got a LIVE model line on 11-28 (the live gameline ledger records only games with a
live lane), to set beside the commence-based classes. Prints field names once, then distinct games."""
import json
import os
from collections import Counter

p = os.path.expanduser("~/syndicate-prod/data/wncaab_source/data/live_gameline_ledger/live_gameline_ledger_2026-11-28.jsonl")
games = Counter()
keys = None
for line in open(p, encoding="utf-8", errors="replace"):
    try:
        r = json.loads(line)
    except ValueError:
        continue
    if keys is None:
        keys = sorted(r)
        print("fields:", keys[:40])
    away = r.get("away_team") or (r.get("game") or {}).get("away_team") or r.get("away")
    home = r.get("home_team") or (r.get("game") or {}).get("home_team") or r.get("home")
    games[f"{away} @ {home}"] += 1
print("games with a live model line:", len(games))
for g, n in sorted(games.items()):
    print(f"  {g}: {n}")

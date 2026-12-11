"""Read-only: grade Polymarket NHL player_* prop first sightings with the scorecard settler (C:\\tmp\\nhl_sog paths; extract via that folder). Betting change: no."""
"""Grade NHL pregame prop first-sightings (opportunity population, 11-05..12-03) with the scorecard's own NHL settler."""
import json, sys, collections
sys.path.insert(0, r"C:\tmp\syndicate-sessions\nhl-period-lines")
from syndicate.features.shared.population_outcomes_nhl import NhlPopulationSettler

settler = NhlPopulationSettler(cache_dir=r"C:\tmp\nhl_props_acc\nhl_cache")
out = open(r"C:\tmp\nhl_sog\graded_pm.jsonl", "w")
reasons = collections.Counter()
for i, line in enumerate(open(r"C:\tmp\nhl_sog\props_first.jsonl")):
    r = json.loads(line)
    ev, mkt, pl, seg, side, ln = r["k"].split("|")
    if not mkt.startswith("player_"): continue
    shaped = {"sport": "nhl", "kind": "prop", "event_id": ev, "market": mkt, "segment": seg, "side": side,
              "player_name": pl, "line": float(ln), "home_team": r["ht"], "away_team": r["at"],
              "commence_time": r["ct"], "price": r["px"]}
    try:
        res, why = settler.settle(shaped)
    except Exception as exc:
        res, why = None, f"error:{type(exc).__name__}"
    reasons[res or why] += 1
    if res in ("win", "loss"):
        out.write(json.dumps({**r, "y": 1 if res == "win" else 0}) + "\n")
    if i % 2000 == 0:
        print(i, dict(reasons.most_common(6)), flush=True)
print("DONE", dict(reasons.most_common(20)), dict(settler.counters), flush=True)

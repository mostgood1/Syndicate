"""READ-ONLY: NBA live projection accuracy on sampled game states (one row per game x market x line-family x 1/48 of regulation).
Writes states.jsonl (compact) for analysis. Finals from ESPN via lea.EspnFinals (cached)."""
import json, sys, math
from pathlib import Path
O = Path("/mnt/c/tmp/oversight_nba_live"); sys.path.insert(0, str(O))
import lea
from datetime import date, timedelta
root = Path("/home/amyn/syndicate-prod/data/nba_source/data/live_gameline_ledger")
start, end = date.fromisoformat(sys.argv[1]), date.fromisoformat(sys.argv[2])
keep = {}
d = start
while d <= end:
    p = root / f"live_gameline_ledger_{d}.jsonl"
    if p.exists():
        with p.open() as fh:
            for line in fh:
                if '"priceable":true' not in line.replace(" ", ""):
                    continue
                r = json.loads(line)
                m = r.get("market")
                if m not in ("spreads", "totals", "spreads_alt", "totals_alt", "h2h") or (r.get("segment") or "full") != "full":
                    continue
                pm, pf = lea._f(r.get("model_home_win_prob")), lea._f(r.get("market_fair_prob"))
                if pm is None or pf is None:
                    continue
                prog, phase = lea.progress_and_phase("nba", r)
                if prog is None or phase == "ot":
                    continue
                b = int(prog * 48)
                k = (r.get("event_id"), m, r.get("line"), b)
                if k in keep:
                    continue
                keep[k] = {"date": r.get("date"), "ev": r.get("event_id"), "home": r.get("home_team"), "away": r.get("away_team"),
                           "m": m, "line": lea._f(r.get("line")), "pm": pm, "pf": pf, "prog": round(prog, 4),
                           "age": lea._f(r.get("quote_age_seconds")), "tm": lea._f(r.get("model_total_mean")),
                           "mm": lea._f(r.get("model_margin_mean")), "k": lea._f(r.get("prob_scale")),
                           "hs": lea._f(r.get("state_home_score")), "as": lea._f(r.get("state_away_score")),
                           "rec": r.get("recorded_at"), "asof": r.get("live_state_as_of"), "carried": r.get("carried_forward"),
                           "raw": lea._f(r.get("model_home_win_prob_unscaled")), "sims": lea._f(r.get("sims_run")), "sbh": lea._f(r.get("home_score")), "sba": lea._f(r.get("away_score")), "per": lea._f(r.get("state_period")), "clk": lea._f(r.get("state_clock_seconds")), "anch": r.get("margin_anchored"), "pe": r.get("point_estimator")}
    print(d, len(keep), flush=True)
    d += timedelta(days=1)
fin = lea.EspnFinals(cache_dir=str(O / "espn"))
games, out = {}, open(O / "states.jsonl", "w")
n = 0
for k, s in keep.items():
    g = (s["ev"])
    if g not in games:
        pair, why = fin.score({"sport": "nba", "home_team": s["home"], "away_team": s["away"], "date": s["date"], "segment": "full"})
        games[g] = pair
    pair = games[g]
    if pair is None:
        continue
    s["fh"], s["fa"] = pair
    out.write(json.dumps(s) + "\n"); n += 1
print("states", n, "games", sum(1 for v in games.values() if v), "of", len(games))

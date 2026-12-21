"""Read-only: fit hockeysim tie_weight on graded 2026-27 NHL games (lane nhl-period-lines, 2026-12-08).

Run on the fleet, at nice 19:
  nice -n 19 ~/.venvs/syndicate/bin/python scripts/nhl_tie_weight_fit.py
Recomputes each game's regulation three-way from the predictions CSV period projections (validated within
~0.008 of production's 12-08 reg tie) and scores it against lastPeriodType from the ingestion cache.
Caveat: predictions_<date>.csv is rewritten post-game; only the period lambdas are read, never a probability.
"""
import json, glob, os, csv, math, sys, collections
sys.path.insert(0, os.path.expanduser("~/Syndicate"))
import numpy as np
from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import simulate_from_period_lambdas, SimConfig
from syndicate.features.nhl.sim_engine.hockeysim.adapters import NHL_GAME_MARKET_CALIBRATION as CAL
D = os.path.expanduser("~/syndicate-prod/data/nhl_source/data")
fin = {}
for p in glob.glob(D + "/ingestion_cache/*_202602*.json"):
    try: d = json.load(open(p))
    except Exception: continue
    if d.get("gameState") not in ("OFF", "FINAL"): continue
    lpt = (d.get("gameOutcome") or {}).get("lastPeriodType") or (d.get("periodDescriptor") or {}).get("periodType")
    h, a = d.get("homeTeam") or {}, d.get("awayTeam") or {}
    if not lpt or "score" not in h: continue
    names = lambda t: {t.get("abbrev"), (t.get("placeName") or {}).get("default","") + " " + (t.get("commonName") or {}).get("default",""), (t.get("commonName") or {}).get("default")}
    out = "tie" if lpt in ("OT","SO") else ("home" if h["score"] > a["score"] else "away")
    fin[(d.get("gameDate"), d.get("id"))] = (names(h), names(a), out)
byd = collections.defaultdict(list)
for (dt, gid), v in fin.items(): byd[dt].append(v)
games = []; unmatched = 0; sample = None
for p in sorted(glob.glob(D + "/processed/predictions_2026-1*.csv")):
    dt = os.path.basename(p)[12:22]
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        m = [v for v in byd.get(dt, []) if r["home"] in v[0] and r["away"] in v[1]]
        if not m: unmatched += 1; sample = sample or (dt, r["home"], r["away"]); continue
        try:
            hp = [float(r[f"period{i}_home_proj"]) for i in (1,2,3)]; ap = [float(r[f"period{i}_away_proj"]) for i in (1,2,3)]
        except Exception: continue
        # the CSV period columns are pre-anchor; rescale so the settled total ~ production model_total (12-08 check)
        mt = float(r["model_total"]); k = (mt - 0.25) / (sum(hp) + sum(ap)) / CAL["regulation_scale"]; hp = [x*k for x in hp]; ap = [x*k for x in ap]
        games.append((dt, hp, ap, m[0][2], float(r.get("p_home_ml_raw") or r["p_home_ml"])))
# Optional window (the registered 12-21 read: `... nhl_tie_weight_fit.py 2026-12-08 2026-12-20`): only games in it are scored.
if len(sys.argv) == 3:
    games = [g for g in games if sys.argv[1] <= g[0] <= sys.argv[2]]
print("matched", len(games), "unmatched", unmatched, "e.g.", sample)
def run(tw, check=False):
    ll = 0; ties = []; err = []
    for dt, hp, ap, out, praw in games:
        s = CAL["regulation_scale"]
        cfg = SimConfig(n_sims=20000, random_state=hash((dt, tuple(hp))) & 0xffffffff, empty_net_p=CAL["empty_net_p"], tie_weight=tw, full_game_settlement=True, ot_home_win_prob=0.5, emit_pmfs=False)
        pr = simulate_from_period_lambdas(home_periods=[x*s for x in hp], away_periods=[x*s for x in ap], total_line=6.5, puck_line=-1.5, cfg=cfg)
        t = pr["p_reg_tie"]; ph = pr["p_reg_home"]; pa = pr["p_reg_away"]
        ties.append(t); ll -= math.log(max({"tie": t, "home": ph, "away": pa}[out], 1e-9))
        if check: err.append(pr["home_ml"] - praw)
    return ll/len(games), float(np.mean(ties)), (float(np.median(np.abs(err))) if check else None)
act = sum(1 for g in games if g[3] == "tie") / len(games)
print(f"actual reg-tie {act:.4f}")
for tw in (CAL["tie_weight"], 0.0, 0.3, 0.45, 0.55, 0.65):
    ll, mt, e = run(tw, check=(tw == CAL["tie_weight"]))
    print(f"tie_weight {tw:.4f}: mean model tie {mt:.4f}  3-way logloss {ll:.5f}" + (f"  median |p_home_ml - csv raw| {e:.4f}" if e is not None else ""))

# walk-forward half split: fit on games before the median date, score after
dates = sorted(g[0] for g in games); cut = dates[len(dates)//2]
allg = games
grid = (0.2, 0.3, 0.4, 0.5, CAL["tie_weight"])
first = [g for g in allg if g[0] < cut]; second = [g for g in allg if g[0] >= cut]
for name, part in (("first", first), ("second", second)):
    games = part
    print(name, len(part), "actual tie", round(sum(1 for g in part if g[3]=="tie")/len(part), 4),
          {tw: round(run(tw)[0], 5) for tw in grid})

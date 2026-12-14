"""Read-only, fleet-run: python scripts/nhl_period_draw_fit.py [tie_weight]. Betting change: no.
# Read-only: fit a per-period draw factor on the first half (by date), score on the second half."""
import json, glob, os, csv, math, sys, collections
sys.path.insert(0, os.path.expanduser("~/Syndicate"))
import numpy as np
from syndicate.features.nhl.sim_engine.hockeysim.game_market_sim import simulate_from_period_lambdas, SimConfig
from syndicate.features.nhl.sim_engine.hockeysim.adapters import NHL_GAME_MARKET_CALIBRATION as CAL
D = os.path.expanduser("~/syndicate-prod/data/nhl_source/data")
TW = float(sys.argv[1]) if len(sys.argv) > 1 else CAL["tie_weight"]
act = {}
for p in glob.glob(D + "/ingestion_cache/landing_202602*.json"):
    try: d = json.load(open(p))
    except Exception: continue
    if d.get("gameState") not in ("OFF", "FINAL"): continue
    sc = (d.get("summary") or {}).get("scoring") or []
    if len(sc) < 3: continue
    h, a = d.get("homeTeam") or {}, d.get("awayTeam") or {}
    hid = h.get("abbrev")
    res = []
    for per in sc[:3]:
        x = sum(1 if (g.get("teamAbbrev") or {}).get("default") == hid else -1 for g in per.get("goals") or [])
        res.append("draw" if x == 0 else ("home" if x > 0 else "away"))
    names = lambda t: {t.get("abbrev"), (t.get("placeName") or {}).get("default","") + " " + (t.get("commonName") or {}).get("default",""), (t.get("commonName") or {}).get("default")}
    act.setdefault(d.get("gameDate"), []).append((names(h), names(a), res))
rows = []
for p in sorted(glob.glob(D + "/processed/predictions_2026-1*.csv")):
    dt = os.path.basename(p)[12:22]
    for r in csv.DictReader(open(p, encoding="utf-8-sig")):
        m = [v for v in act.get(dt, []) if r["home"] in v[0] and r["away"] in v[1]]
        if not m: continue
        try:
            hp = [float(r[f"period{i}_home_proj"]) for i in (1,2,3)]; ap = [float(r[f"period{i}_away_proj"]) for i in (1,2,3)]
            mt = float(r["model_total"])
        except Exception: continue
        k = (mt - 0.25) / (sum(hp) + sum(ap)) / CAL["regulation_scale"]
        s = CAL["regulation_scale"]
        cfg = SimConfig(n_sims=20000, random_state=hash((dt, r["home"])) & 0xffffffff, empty_net_p=CAL["empty_net_p"], tie_weight=TW, full_game_settlement=True, ot_home_win_prob=0.5, emit_period_pmfs=True)
        pr = simulate_from_period_lambdas(home_periods=[x*k*s for x in hp], away_periods=[x*k*s for x in ap], total_line=6.5, puck_line=-1.5, cfg=cfg)
        probs = []
        for seg in ("p1","p2","p3"):
            mg = pr["period_pmfs"][seg]["margin"]
            probs.append((sum(v for kk, v in mg.items() if kk > 0), float(mg.get(0, 0.0)), sum(v for kk, v in mg.items() if kk < 0)))
        rows.append((dt, probs, m[0][2]))
rows.sort(key=lambda x: x[0])
half = len(rows) // 2
tr, te = rows[:half], rows[half:]
print(f"tie_weight {TW}; games {len(rows)}; train {tr[0][0]}..{tr[-1][0]} ({len(tr)}), test {te[0][0]}..{te[-1][0]} ({len(te)})")
def adj(p, f):
    h, d, a = p; nd = min(max(d * f, 1e-6), 0.999); r = (1 - nd) / max(h + a, 1e-9)
    return h * r, nd, a * r
def score(rs, i, f):
    ll = br = 0.0
    for _, probs, res in rs:
        h, d, a = adj(probs[i], f); o = res[i]
        ll -= math.log({"home": h, "draw": d, "away": a}[o]); br += (d - (o == "draw")) ** 2
    return ll / len(rs), br / len(rs)
for i, seg in enumerate(("P1","P2","P3")):
    mtr = np.mean([x[1][i][1] for x in tr]); atr = np.mean([x[2][i] == "draw" for x in tr])
    f = atr / mtr
    mte = np.mean([x[1][i][1] for x in te]); ate = np.mean([x[2][i] == "draw" for x in te])
    l0, b0 = score(te, i, 1.0); l1, b1 = score(te, i, f)
    # paired bootstrap on test games for logloss diff
    d = []
    for _, probs, res in te:
        o = res[i]; p0 = dict(zip(("home","draw","away"), probs[i])); p1 = dict(zip(("home","draw","away"), adj(probs[i], f)))
        d.append(math.log(p0[o]) - math.log(p1[o]))
    d = np.array(d); rng = np.random.default_rng(7); bs = [d[rng.integers(0, len(d), len(d))].mean() for _ in range(2000)]
    print(f"{seg}: train model draw {mtr:.3f} actual {atr:.3f} -> factor {f:.3f} | test model {mte:.3f} adj {mte*f:.3f} actual {ate:.3f} | test 3-way logloss {l0:.5f} -> {l1:.5f} (gain {d.mean():+.5f} CI95 [{np.percentile(bs,2.5):+.5f},{np.percentile(bs,97.5):+.5f}]) draw Brier {b0:.5f} -> {b1:.5f}")

"""READ-ONLY: would a bench-only NBA minutes re-share (the WNBA estimator's shape) fix the sim's low overs?
(basketball owner 2026-12-08)

Train (tips 10-21..11-20): actual minutes given sim minutes, in 2-min bands of min_mean, among players who played.
Map f(s) = band mean (monotone-smoothed). Bench-only: k = clip(f(s)/s, 1, 2) when f(s) > s, else 1 (nobody is cut).
Test (11-21..12-07): every pregame book line (consensus = median of implied, de-vigged) on a player in the sim;
P(over) from the sim ladder with draws scaled by k (P(k X > line)), vs the unscaled ladder, vs the book. Log loss,
mean P(over) vs hit, game-cluster bootstrap CI on scaled - unscaled."""
import json, math, os, sys, collections, random, statistics as st
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared.nba_projections import load_nba_prop_projections, nba_processed_file
from syndicate.features.shared.prop_projections import _norm_name

CACHE = "/home/amyn/tmp_kot/espn_box"
M2S = {m: s for m, (s, _a, _b) in npr.RUNG_GRID.items()}
STATC = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "3PM", "stl": "STL", "pra": "PRA"}


def box_minutes(ds):
    out = {}
    for dd in (ds, (date.fromisoformat(ds) + timedelta(days=1)).isoformat()):
        sb = U.fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={dd.replace('-', '')}", f"{CACHE}/sb_{dd}.json") or {}
        for ev in sb.get("events", []):
            sm = U.fetch(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev['id']}", f"{CACHE}/sum_{ev['id']}.json") or {}
            for team in (sm.get("boxscore") or {}).get("players", []):
                for block in team.get("statistics", []):
                    labels = block.get("labels") or []
                    for a in block.get("athletes", []):
                        vals = a.get("stats") or []
                        try:
                            m = float(str(dict(zip(labels, vals)).get("MIN", "0")).split(":")[0] or 0)
                        except ValueError:
                            m = 0.0
                        out[_norm_name(a["athlete"]["displayName"])] = 0.0 if (a.get("didNotPlay") or not vals) else m
    return out


days = []
d = date(2026, 10, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    f = nba_processed_file(f"cards_sim_detail_{ds}.json")
    if f and os.path.exists(f):
        days.append((ds, f))

band = collections.defaultdict(list)
for ds, f in days:
    if ds > "2026-11-20":
        continue
    bm = box_minutes(ds)
    for g in json.load(open(f)).get("games", []):
        for side in ("home", "away"):
            for p in ((g.get("sim") or {}).get("players") or {}).get(side, []) or []:
                n = _norm_name(p.get("player_name") or "")
                if p.get("min_mean") is not None and bm.get(n, 0) > 0:
                    band[int(float(p["min_mean"]) // 2)].append(bm[n])
fmap = {b: st.mean(v) for b, v in band.items() if len(v) >= 30}
keys = sorted(fmap)
for i in range(1, len(keys)):  # monotone non-decreasing
    fmap[keys[i]] = max(fmap[keys[i]], fmap[keys[i - 1]])
print("train map (sim band -> actual):", {f"{2*b}-{2*b+2}": round(fmap[b], 1) for b in keys}, flush=True)


def kfor(s):
    b = int(s // 2)
    if b not in fmap or s <= 0.5:
        return 1.0
    return min(2.0, max(1.0, fmap[b] / s))


def p_over(h, line, k):
    tot = sum(h.values())
    return sum(c for v, c in h.items() if v * k > line) / tot


rows = []
for ds, f in days:
    if ds <= "2026-11-20":
        continue
    smin = {}
    for g in json.load(open(f)).get("games", []):
        for side in ("home", "away"):
            for p in ((g.get("sim") or {}).get("players") or {}).get(side, []) or []:
                if p.get("min_mean") is not None:
                    smin[_norm_name(p.get("player_name") or "")] = float(p["min_mean"])
    idx = load_nba_prop_projections(ds); box = U.boxes(ds)
    hist = {}
    for lst in idx.by_player.values():
        for e in lst:
            for stat in STATC:
                h = npr.ladder_hist(e.ladders.get(stat))
                if h:
                    hist[(_norm_name(e.player_name), stat)] = h
    for r in U.book_rows(ds):
        stat = M2S.get(r["market"]); n = _norm_name(r["player_name"])
        h = hist.get((n, stat)); c = r["consensus"]
        if stat not in STATC or h is None or n not in smin or n not in box or "over" not in c or "under" not in c:
            continue
        line = float(r["line"]); v = box[n][STATC[stat]]
        if v == line:
            continue
        po, pu = U.amer(c["over"]), U.amer(c["under"]); k = kfor(smin[n])
        rows.append({"g": ds + r["home_team"], "stat": stat, "k": k, "s": smin[n], "pb": po / (po + pu),
                     "p0": p_over(h, line, 1.0), "pk": p_over(h, line, k), "y": 1.0 if v > line else 0.0})
    print(ds, "rows", len(rows), flush=True)

json.dump(rows, open("/home/amyn/tmp_kot/bench_k_rows.json", "w"))
cl = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(cl(p)) + (1 - y) * math.log(1 - cl(p)))
random.seed(7)
for name, sub in [("ALL", rows)] + [(s, [r for r in rows if r["stat"] == s]) for s in STATC] + [("k>1", [r for r in rows if r["k"] > 1.0])]:
    if len(sub) < 200:
        continue
    gs = collections.defaultdict(list)
    for r in sub:
        gs[r["g"]].append(ll(r["pk"], r["y"]) - ll(r["p0"], r["y"]))
    ks = list(gs)
    bs = sorted(sum(x for kk in smp for x in gs[kk]) / sum(len(gs[kk]) for kk in smp) for smp in (random.choices(ks, k=len(ks)) for _ in range(500)))
    print(f"{name:6s} n {len(sub):6d} hit {st.mean(r['y'] for r in sub):.3f} | mean p: unscaled {st.mean(r['p0'] for r in sub):.3f} "
          f"scaled {st.mean(r['pk'] for r in sub):.3f} book {st.mean(r['pb'] for r in sub):.3f} | LL unscaled {st.mean(ll(r['p0'], r['y']) for r in sub):.4f} "
          f"scaled {st.mean(ll(r['pk'], r['y']) for r in sub):.4f} book {st.mean(ll(r['pb'], r['y']) for r in sub):.4f} | "
          f"scaled-unscaled CI95 [{bs[12]:+.4f},{bs[487]:+.4f}] games {len(ks)}")

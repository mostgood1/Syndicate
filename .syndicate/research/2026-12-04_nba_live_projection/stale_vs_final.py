"""READ-ONLY: the board's NBA prop sim is the FIRST pregame sim of the day, not the last (basketball owner 2026-12-08).
`cards_sim_detail_<D>.json` is write-once (an existing entry is never replaced, #778 only ADDS games), while the
game-day SmartSim re-runs (injury report, anchor drift) rewrite smart_sim_<D>_<H>_<A>.json up to tip freeze.
Compare, on the SAME games 11-21..12-07: (1) minutes given to players who did not play, cards vs final smart_sim;
(2) every pregame book line: P(over) from the cards ladder (served) vs the final smart_sim ladder vs the book --
log loss, game-cluster bootstrap CI on final - served."""
import json, math, os, sys, collections, random, statistics as st, glob
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared.nba_projections import nba_processed_file
from syndicate.features.shared.prop_projections import _norm_name
from bench_k_box import box_minutes

P = "/home/amyn/syndicate-prod/data/nba_source/data/processed"
M2S = {m: s for m, (s, _a, _b) in npr.RUNG_GRID.items()}
STATC = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "3PM", "stl": "STL", "pra": "PRA"}


def players_of(sim):
    out = {}
    for side in ("home", "away"):
        for p in (sim.get("players") or {}).get(side, []) or []:
            if p.get("player_name"):
                out[_norm_name(p["player_name"])] = p
    return out


def p_over(h, line):
    tot = sum(h.values())
    return sum(c for v, c in h.items() if v > line) / tot


rows = []; dnp = {"cards": [], "final": []}; tg = 0; changed_games = 0; games_n = 0
d = date(2026, 11, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    cf = nba_processed_file(f"cards_sim_detail_{ds}.json")
    if not cf or not os.path.exists(cf):
        continue
    bm = box_minutes(ds); box = U.boxes(ds)
    cards_p = {}; final_p = {}
    for g in json.load(open(cf)).get("games", []):
        h, a = g.get("home_tri"), g.get("away_tri")
        sf = f"{P}/smart_sim_{ds}_{h}_{a}.json"
        if not os.path.exists(sf):
            continue
        cp = players_of(g.get("sim") or {}); fp = players_of(json.load(open(sf)))
        games_n += 1
        if set(cp) != set(fp):
            changed_games += 1
        for src, pl in (("cards", cp), ("final", fp)):
            for n, p in pl.items():
                if n in bm and bm[n] == 0 and p.get("min_mean") is not None:
                    dnp[src].append(float(p["min_mean"]))
                if n in bm and p.get("min_mean") is not None and src == "cards":
                    pass
        tg += 2
        for n, p in cp.items():
            cards_p[n] = (ds + h, p)
        for n, p in fp.items():
            final_p[n] = (ds + h, p)
    for r in U.book_rows(ds):
        stat = M2S.get(r["market"]); n = _norm_name(r["player_name"]); c = r["consensus"]
        if stat not in STATC or n not in box or "over" not in c or "under" not in c:
            continue
        line = float(r["line"]); v = box[n][STATC[stat]]
        if v == line:
            continue
        hs = {}
        for src, idx in (("cards", cards_p), ("final", final_p)):
            if n in idx:
                blk = (idx[n][1].get("prop_ladders") or {}).get(stat) or {}
                hh = npr.ladder_hist(blk.get("ladder")) if blk.get("ladder") else None
                if hh:
                    hs[src] = hh
        po, pu = U.amer(c["over"]), U.amer(c["under"])
        rows.append({"g": (cards_p.get(n) or final_p.get(n) or (ds,))[0], "stat": stat, "pb": po / (po + pu), "y": 1.0 if v > line else 0.0,
                     "pc": p_over(hs["cards"], line) if "cards" in hs else None,
                     "pf": p_over(hs["final"], line) if "final" in hs else None})
    print(ds, "rows", len(rows), flush=True)

print(f"games {games_n}, games whose simmed player set changed after the cards entry: {changed_games}")
for src in ("cards", "final"):
    print(f"minutes to players who did not play [{src}]: n {len(dnp[src])} total/team-game {sum(dnp[src]) / max(1, tg):.1f} "
          f">=20 min: {sum(1 for x in dnp[src] if x >= 20)}")
json.dump(rows, open("/home/amyn/tmp_kot/stale_vs_final_rows.json", "w"))
cl = lambda p: min(max(p, 1e-4), 1 - 1e-4)
ll = lambda p, y: -(y * math.log(cl(p)) + (1 - y) * math.log(1 - cl(p)))
random.seed(7)
both = [r for r in rows if r["pc"] is not None and r["pf"] is not None]
only_f = [r for r in rows if r["pc"] is None and r["pf"] is not None]
only_c = [r for r in rows if r["pc"] is not None and r["pf"] is None]
print(f"lines: both {len(both)} | final only {len(only_f)} (served had no projection) | served only {len(only_c)} (final dropped the player)")
diff = [r for r in both if abs(r["pc"] - r["pf"]) >= 0.02]
for name, sub in [("BOTH", both), ("DIFF>=2pp", diff)] + [(s, [r for r in both if r["stat"] == s]) for s in STATC]:
    if len(sub) < 100:
        continue
    gs = collections.defaultdict(list)
    for r in sub:
        gs[r["g"]].append(ll(r["pf"], r["y"]) - ll(r["pc"], r["y"]))
    ks = list(gs)
    bs = sorted(sum(x for kk in smp for x in gs[kk]) / sum(len(gs[kk]) for kk in smp) for smp in (random.choices(ks, k=len(ks)) for _ in range(500)))
    print(f"{name:9s} n {len(sub):6d} | LL served {st.mean(ll(r['pc'], r['y']) for r in sub):.4f} final {st.mean(ll(r['pf'], r['y']) for r in sub):.4f} "
          f"book {st.mean(ll(r['pb'], r['y']) for r in sub):.4f} | final-served CI95 [{bs[12]:+.4f},{bs[487]:+.4f}] games {len(ks)}")
if only_c:
    print(f"served-only lines (player the final sim dropped): n {len(only_c)} LL served {st.mean(ll(r['pc'], r['y']) for r in only_c):.4f} book {st.mean(ll(r['pb'], r['y']) for r in only_c):.4f}")

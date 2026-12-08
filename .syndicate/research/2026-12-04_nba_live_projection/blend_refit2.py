"""READ-ONLY: refit the NBA prop book-blend weight w per stat on 2026-27 (basketball owner, 2026-12-08).

The served props_edges files keep only a filtered subset, so this rebuilds every pregame book prop line from the
book-quote log (last pregame quote per book/line/side; consensus = median price per side, de-vigged) and takes the
model's P(over) from the day's sim player ladder (nba_prop_rung_rows.ladder_hist, exact P(X > line) on half-point
lines; the same distribution the rungs use). Graded on ESPN box scores. Served p = sigmoid(logit(book) + w (logit(model)
- logit(book))). Fit w on tips <= 11-20, score 11-21..12-07, game-cluster bootstrap CI on test LL(w*) - LL(book)."""
import json, math, os, sys, collections, random, statistics as st
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta, datetime
import unanch_grade_lib as U  # book_rows, boxes from unanch_grade.py
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared.nba_projections import load_nba_prop_projections, nba_processed_file
from syndicate.features.shared.prop_projections import _norm_name

M2S = {m: s for m, (s, _a, _b) in npr.RUNG_GRID.items()}
M2S["player_blocks"] = "blk"
STATC = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "3PM", "stl": "STL", "blk": "BLK", "pra": "PRA"}
cur = json.load(open("/home/amyn/syndicate-prod/data/nba_source/data/processed/nba_prop_book_blend.json"))["w"]

rows = []
d = date(2026, 10, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    _f = nba_processed_file(f"cards_sim_detail_{ds}.json")
    if not _f or not os.path.exists(_f):
        print(ds, "no sim file"); continue
    idx = load_nba_prop_projections(ds)
    hist = {}
    for lst in idx.by_player.values():
        for e in lst:
            for stat in set(M2S.values()):
                h = npr.ladder_hist(e.ladders.get(stat))
                if h:
                    hist[(_norm_name(e.player_name), stat)] = h
    box = U.boxes(ds)
    n0 = len(rows)
    for r in U.book_rows(ds):
        stat = M2S.get(r["market"]); h = hist.get((_norm_name(r["player_name"]), stat))
        c = r["consensus"]
        if h is None or "over" not in c or "under" not in c:
            continue
        rec = box.get(_norm_name(r["player_name"]))
        if rec is None:
            continue
        line = float(r["line"]); v = rec[STATC[stat]]
        if v == line or line != math.floor(line) + 0.5:
            continue
        po, pu = U.amer(c["over"]), U.amer(c["under"])
        tot = sum(h.values()); pm = sum(k for x, k in h.items() if x > line) / tot
        rows.append({"d": ds, "g": ds + r["home_team"], "stat": stat, "pb": po / (po + pu), "pm": pm, "y": 1.0 if v > line else 0.0})
    print(ds, "lines", len(rows) - n0, flush=True)
json.dump(rows, open("/home/amyn/tmp_kot/blend_rows2.json", "w"))
print("graded lines", len(rows), "dates", len({r["d"] for r in rows}))

lg = lambda p: math.log(min(1 - 1e-4, max(1e-4, p)) / (1 - min(1 - 1e-4, max(1e-4, p))))
def served(r, w):
    return 1 / (1 + math.exp(-(lg(r["pb"]) + w * (lg(r["pm"]) - lg(r["pb"])))))
ll = lambda p, y: -(y * math.log(max(p, 1e-6)) + (1 - y) * math.log(max(1 - p, 1e-6)))
W = [i / 20 for i in range(0, 21)]
random.seed(7)
for stat in sorted({r["stat"] for r in rows}):
    tr = [r for r in rows if r["stat"] == stat and r["d"] <= "2026-11-20"]
    te = [r for r in rows if r["stat"] == stat and r["d"] > "2026-11-20"]
    if len(tr) < 300 or len(te) < 300:
        print(f"{stat:7s} too few {len(tr)}/{len(te)}"); continue
    sc = {w: sum(ll(served(r, w), r["y"]) for r in tr) / len(tr) for w in W}
    wb = min(sc, key=sc.get)
    t = lambda w: sum(ll(served(r, w), r["y"]) for r in te) / len(te)
    gs = collections.defaultdict(list)
    for r in te:
        gs[r["g"]].append(ll(served(r, wb), r["y"]) - ll(served(r, 0.0), r["y"]))
    keys = list(gs); bs = []
    for _ in range(500):
        s = [x for k in random.choices(keys, k=len(keys)) for x in gs[k]]
        bs.append(sum(s) / len(s))
    bs.sort()
    print(f"{stat:7s} n {len(tr):6d}/{len(te):6d} train w*={wb:.2f} | test LL book {t(0.0):.4f} w* {t(wb):.4f} "
          f"current(w={cur.get(stat)}) {t(float(cur.get(stat, 0.0))):.4f} model {t(1.0):.4f} | w*-book {t(wb) - t(0.0):+.5f} "
          f"CI95 [{bs[12]:+.5f},{bs[487]:+.5f}] games {len(keys)}", flush=True)

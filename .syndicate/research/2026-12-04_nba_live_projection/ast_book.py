"""READ-ONLY: ast book-line rows: sim mean (re-share k) vs actual vs line; P(over) by line band."""
import json, sys, os, collections, statistics as st
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared.prop_projections import _norm_name
M2S = {m: s for m, (s, _a, _b) in npr.RUNG_GRID.items()}
R = json.load(open("/home/amyn/tmp_kot/ast_disp_rows.json"))
idx = {(r["g"][:10], r["n"], r["stat"]): r for r in R}
out = collections.defaultdict(list)
d = date(2026, 11, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    for b in U.book_rows(ds):
        stat = M2S.get(b["market"]); n = _norm_name(b["player_name"]); c = b["consensus"]
        r = idx.get((ds, n, stat))
        if not r or "over" not in c or "under" not in c: continue
        L = float(b["line"])
        if r["y"] == L: continue
        po, pu = U.amer(c["over"]), U.amer(c["under"])
        k = r["k"]; ps = sum(q for v, q in r["pm"].items() if float(v) * k > L)
        out[stat].append((L, r["mu"], r["y"], ps, po / (po + pu), r["smin"] * k, r["amin"]))
for stat, xs in out.items():
    print(f"== {stat} n {len(xs)} line {st.mean(x[0] for x in xs):.2f} sim mu {st.mean(x[1] for x in xs):.2f} act {st.mean(x[2] for x in xs):.2f} "
          f"P(over) sim {st.mean(x[3] for x in xs):.3f} hit {st.mean(1.0 if x[2] > x[0] else 0.0 for x in xs):.3f} book {st.mean(x[4] for x in xs):.3f} min sim {st.mean(x[5] for x in xs):.1f} act {st.mean(x[6] for x in xs):.1f}")
    for lo, hi in ((0, 2), (2, 4), (4, 6), (6, 9), (9, 99)) if stat == "ast" else ():
        b = [x for x in xs if lo <= x[0] < hi]
        if len(b) < 30: continue
        print(f"   line [{lo},{hi}) n {len(b)} line {st.mean(x[0] for x in b):.2f} sim mu {st.mean(x[1] for x in b):.2f} act {st.mean(x[2] for x in b):.2f} "
              f"P(over) sim {st.mean(x[3] for x in b):.3f} hit {st.mean(1.0 if x[2] > x[0] else 0.0 for x in b):.3f} book {st.mean(x[4] for x in b):.3f} "
              f"sim median-ish P(y<=line) {1-st.mean(x[3] for x in b):.3f}")

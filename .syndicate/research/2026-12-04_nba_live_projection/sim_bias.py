"""READ-ONLY: why does the NBA sim ladder run ~6 pp low on overs? (basketball owner 2026-12-08)
For players with a pregame book line and a box score (played), 11-21..12-07: sim mean vs actual per stat, the
ladder's mass at 0 (a DNP/injury draw would sit there), and the bias of the mean conditional on X > 0."""
import os, sys, collections, statistics as st, math
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
os.environ["SYNDICATE_DATA_ROOT"] = "/home/amyn/syndicate-prod/data"
from datetime import date, timedelta
import unanch_grade_lib as U
from syndicate.features.shared import nba_prop_rung_rows as npr
from syndicate.features.shared.nba_projections import load_nba_prop_projections, nba_processed_file
from syndicate.features.shared.prop_projections import _norm_name

STATC = {"pts": "PTS", "reb": "REB", "ast": "AST", "threes": "3PM", "pra": "PRA"}
agg = collections.defaultdict(list)
mins = []
d = date(2026, 11, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    f = nba_processed_file(f"cards_sim_detail_{ds}.json")
    if not f or not os.path.exists(f):
        continue
    idx = load_nba_prop_projections(ds); box = U.boxes(ds)
    lined = {_norm_name(r["player_name"]) for r in U.book_rows(ds)}
    for lst in idx.by_player.values():
        for e in lst:
            n = _norm_name(e.player_name)
            if n not in lined or n not in box:
                continue
            for stat, col in STATC.items():
                h = npr.ladder_hist(e.ladders.get(stat))
                if not h:
                    continue
                tot = sum(h.values()); mean = sum(v * c for v, c in h.items()) / tot
                p0 = h.get(0, 0) / tot
                pos = {v: c for v, c in h.items() if v > 0}; mpos = sum(v * c for v, c in pos.items()) / max(1, sum(pos.values()))
                agg[stat].append((mean, box[n][col], p0, mpos))
            if not mins and hasattr(e, "__dict__"):
                mins.append(sorted(k for k in vars(e).keys()))
print("entry fields:", mins[:1])
for stat, v in agg.items():
    act = [a for _, a, _, _ in v]
    print(f"{stat:6s} n {len(v):5d} sim mean {st.mean(m for m, _, _, _ in v):6.2f} actual {st.mean(act):6.2f} "
          f"bias {st.mean(a - m for m, a, _, _ in v):+.2f} ({st.mean(a - m for m, a, _, _ in v) / st.mean(act) * 100:+.1f}%) | "
          f"ladder P(0) {st.mean(p for _, _, p, _ in v):.3f} real P(0) {st.mean(1.0 if a == 0 else 0.0 for a in act):.3f} | "
          f"mean given >0 sim {st.mean(q for _, _, _, q in v):.2f}")
    for lo, hi in ((0, 10), (10, 20), (20, 30), (30, 99)):
        b = [(m, a) for m, a, _, _ in v if lo <= m < hi]
        if len(b) > 50:
            print(f"    sim mean {lo}-{hi}: n {len(b):5d} sim {st.mean(m for m, _ in b):6.2f} actual {st.mean(a for _, a in b):6.2f}")

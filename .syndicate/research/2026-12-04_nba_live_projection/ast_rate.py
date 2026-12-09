import json, sys, os, statistics as st, collections
sys.path.insert(0, "/home/amyn/tmp_kot"); import fleet_env_load; fleet_env_load.load()
from datetime import date, timedelta
from pathlib import Path
import unanch_grade_lib as U
from bench_k_box import box_minutes
from syndicate.features.shared import smart_sim_tip_freeze as F
from syndicate.features.shared.prop_projections import _norm_name
P = Path("/home/amyn/syndicate-prod/data/nba_source/data/processed")
acc = collections.defaultdict(lambda: [0.0, 0.0, 0])  # stat -> sim per-min scaled, actual, n
band = collections.defaultdict(lambda: [0.0, 0.0, 0])
d = date(2026, 11, 21)
while d <= date(2026, 12, 7):
    ds = d.isoformat(); d += timedelta(days=1)
    tips = F.schedule_tips(P, ds); bm = box_minutes(ds); box = U.boxes(ds)
    for f in P.glob(f"smart_sim_{ds}_*.json"):
        g = json.loads(f.read_text()); h, a = g.get("home"), g.get("away"); tip = tips.get((h, a))
        if tip is not None and f.stat().st_mtime >= tip.timestamp(): continue
        for side in ("home", "away"):
            for p in (g.get("players") or {}).get(side, []) or []:
                n = _norm_name(p.get("player_name") or ""); sm = p.get("min_mean")
                if not sm or sm < 1 or bm.get(n, 0) <= 0 or n not in box: continue
                r = bm[n] / sm
                for stat, col in (("ast", "AST"), ("pts", "PTS"), ("reb", "REB"), ("threes", "3PM"), ("tov", "TO")):
                    m = p.get(f"{stat}_mean")
                    if m is None or col not in box[n]: continue
                    acc[stat][0] += m * r; acc[stat][1] += box[n][col]; acc[stat][2] += 1
                    if stat == "ast":
                        b = "guard-ish ast>=4" if m >= 4 else ("mid 1.5-4" if m >= 1.5 else "low <1.5")
                        band[b][0] += m * r; band[b][1] += box[n][col]; band[b][2] += 1
for s, (x, y, k) in acc.items():
    print(f"{s:6s} n {k} minutes-adjusted sim {x/k:.2f} actual {y/k:.2f} ratio {y/x:.3f}")
for b, (x, y, k) in band.items():
    print(f"  ast {b:16s} n {k} sim {x/k:.2f} actual {y/k:.2f} ratio {y/x:.3f}")

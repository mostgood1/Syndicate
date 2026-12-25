"""Matched-player chances for low lines, two methods, tested on weeks neither was fitted on (read-only, light).
THEIRS (scenario thread): same position, pre-game average of the last 6 games, quantile bins (12), P(stat >= line) = share of the bin's next games at or above the line.
MINE: same position, season-to-date average within +-12% (min 6 games) AND recent role (mean of the last 3 games' volume: targets / attempts / carries) within +-20%.
Fit on 2023-2024; test on 2025 and 2026 weeks 1-15 (all unseen). Lines: WR receptions 3+/4+, QB attempts 28+, RB carries 10+, RB rushing yards 30+.
Usage: python matched_player_compare.py <dir with stats_player_week_YYYY.csv> <out.json>"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

D = Path(sys.argv[1]); OUT = sys.argv[2]
COLS = ["player_id", "season", "week", "season_type", "position", "receptions", "targets", "attempts", "carries", "rushing_yards"]
df = pd.concat([pd.read_csv(D / f"stats_player_week_{y}.csv", usecols=COLS, low_memory=False) for y in (2023, 2024, 2025, 2026)])
df = df[df.season_type == "REG"].sort_values(["player_id", "season", "week"]).copy()
SPEC = {"WR": [("receptions", "targets", [3, 4])], "QB": [("attempts", "attempts", [28])], "RB": [("carries", "carries", [10]), ("rushing_yards", "carries", [30])]}


def feats(d: pd.DataFrame, stat: str, vol: str) -> pd.DataFrame:
    g = d.groupby(["player_id", "season"])
    d = d.copy()
    d["n"] = g.cumcount()
    d["avg6"] = g[stat].transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
    d["avgs"] = g[stat].transform(lambda s: s.shift().expanding().mean())
    d["role3"] = g[vol].transform(lambda s: s.shift().rolling(3).mean())
    return d


def brier(p, y):
    return float(np.mean((p - y) ** 2))


rows_out = {}
for pos, specs in SPEC.items():
    for stat, vol, lines in specs:
        d = feats(df[df.position == pos], stat, vol)
        tr = d[(d.season <= 2024) & (d.n >= 3)]
        te = d[((d.season == 2025) | ((d.season == 2026) & (d.week <= 15))) & (d.n >= 6)].dropna(subset=["avg6", "avgs", "role3"])
        edges = np.unique(np.quantile(tr.avg6.dropna(), np.linspace(0, 1, 13)))
        tr = tr.assign(b=np.clip(np.searchsorted(edges, tr.avg6, side="right") - 1, 0, len(edges) - 2))
        te = te.assign(b=np.clip(np.searchsorted(edges, te.avg6, side="right") - 1, 0, len(edges) - 2))
        trm = tr[(tr.n >= 6)].dropna(subset=["avgs", "role3"])
        am, rm, sv = trm.avgs.values, trm.role3.values, trm[stat].values
        for L in lines:
            y = (te[stat].values >= L).astype(float)
            p_their = np.array([(tr[tr.b == b][stat] >= L).mean() for b in te.b.values])
            p_mine = np.empty(len(te)); cnt = np.empty(len(te), dtype=int)
            for i, (a0, r0) in enumerate(zip(te.avgs.values, te.role3.values)):
                m = (np.abs(am - a0) <= 0.12 * max(a0, 0.5)) & (np.abs(rm - r0) <= 0.2 * max(r0, 0.5))
                cnt[i] = m.sum()
                p_mine[i] = (sv[m] >= L).mean() if m.sum() >= 15 else np.nan
            ok = ~np.isnan(p_mine)
            res = {"pos": pos, "stat": stat, "line": L, "test_rows": int(len(te)), "mine_has_match_rows": int(ok.sum()), "actual_rate": round(float(y[ok].mean()), 4),
                   "theirs_mean_pred": round(float(p_their[ok].mean()), 4), "mine_mean_pred": round(float(p_mine[ok].mean()), 4),
                   "brier_theirs": round(brier(p_their[ok], y[ok]), 5), "brier_mine": round(brier(p_mine[ok], y[ok]), 5),
                   "brier_blend": round(brier((p_their[ok] + p_mine[ok]) / 2, y[ok]), 5), "brier_flat": round(brier(np.full(ok.sum(), y[ok].mean()), y[ok]), 5)}
            # calibration by predicted band, high-chance side where the tickets live
            hi = ok & (np.maximum(p_their, p_mine) >= 0.7) if False else ok
            for nm, p in (("theirs", p_their), ("mine", p_mine)):
                sel = ok & (p >= 0.70)
                res[f"{nm}_pred>=70_n"] = int(sel.sum()); res[f"{nm}_pred>=70_called"] = round(float(p[sel].mean()), 4) if sel.sum() else None
                res[f"{nm}_pred>=70_hit"] = round(float(y[sel].mean()), 4) if sel.sum() else None
            rows_out[f"{pos}:{stat}>={L}"] = res
            print(res, flush=True)
json.dump({"fit": "2023-2024", "test": "2025 and 2026 weeks 1-15", "results": rows_out}, open(OUT, "w"), indent=1)

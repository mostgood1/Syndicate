"""Build the NBA similar-games index: score at every 30 s of regulation (0..2880) per game.

Inputs: the score-timeline CSVs (one row per made shot/free throw) and, optionally, a closing-lines file. Output has the same shape as the
NFL index ({"games": [{"id","season","spread","total","h","a",...}]}) with 97 checkpoints. Games with a score timeline that does not end
on the known final, overtime games' extra periods, and games without a total (when --require-total) are dropped.

LICENCE NOTE: the 2019-20..2024-25 closing-lines file is unlicensed and offline-only. An index built with --lines from it must NOT be
committed or shipped; only fitted settings may be. Shipped index: build with --lines <ESPN closing lines> only.

    ~/venv/bin/python scripts/build_scenario_nba_index.py --timelines 'DIR/nba_score_timeline_*.csv.gz' --game-index 'DIR/nba_game_index_*.csv' \
        --lines lines.csv --out nba_idx.json
"""
from __future__ import annotations

import argparse
import glob
import json

import numpy as np
import pandas as pd

STEP = 30
LEN = 2880
GRID = np.arange(0, LEN + 1, STEP)


def one_game(g: pd.DataFrame):
    g = g.sort_values(["sec_elapsed", "away_score", "home_score"], kind="stable")
    reg = g[g.sec_elapsed <= LEN]
    t = reg.sec_elapsed.to_numpy(float)
    h = reg.home_score.to_numpy(float)
    a = reg.away_score.to_numpy(float)
    pos = np.searchsorted(t, GRID, side="right")
    hh = np.where(pos > 0, h[np.maximum(pos - 1, 0)], 0.0)
    aa = np.where(pos > 0, a[np.maximum(pos - 1, 0)], 0.0)
    return hh.astype(int).tolist(), aa.astype(int).tolist()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--timelines", required=True); ap.add_argument("--game-index"); ap.add_argument("--lines"); ap.add_argument("--out", required=True)
    ap.add_argument("--require-total", action="store_true"); ap.add_argument("--lines-kind", choices=["kyle", "espn"], default="espn")
    a = ap.parse_args()
    gi = pd.concat([pd.read_csv(f) for f in sorted(glob.glob(a.game_index))]) if a.game_index else None
    bad = set()
    if gi is not None and "final_matches_known" in gi:
        bad = set(gi[gi.final_matches_known == False].game_id.astype(str))  # noqa: E712
    lines = {}
    if a.lines:
        L = pd.read_csv(a.lines)
        if a.lines_kind == "kyle":
            for r in L[(L.junk == False) & L.game_id.notna() & L.close_total.notna()].itertuples(index=False):  # noqa: E712
                lines[str(int(r.game_id)).lstrip("0")] = (float(r.close_total), float(r.home_expected_margin))
        else:
            for r in L.itertuples(index=False):
                lines[str(int(r.event_id))] = (float(r.close_total), -float(r.home_spread_close))   # ESPN: negative spread = home favoured
    games = []
    for path in sorted(glob.glob(a.timelines)):
        df = pd.read_csv(path, dtype={"game_id": str} if "game_id" in pd.read_csv(path, nrows=1).columns else None)
        key = "game_id" if "game_id" in df.columns else "event_id"
        season = path.split("timeline_")[-1].replace(".csv.gz", "")
        for gid, g in df.groupby(key, sort=False):
            gid = str(gid)
            if gid in bad or gid.lstrip("0") in bad:
                continue
            fin_h, fin_a = g.home_score.max(), g.away_score.max()
            if fin_h + fin_a < 150:
                continue                                   # cut short
            tot = lines.get(gid.lstrip("0")) if lines else None
            if tot is None and (a.require_total or a.lines):
                continue
            h, aw = one_game(g)
            games.append({"id": gid, "season": int(season[:4]), "spread": 0.0 if tot is None else tot[1], "total": None if tot is None else tot[0], "h": h, "a": aw})
    json.dump({"version": 1, "step": STEP, "length": LEN, "games": games}, open(a.out, "w"), separators=(",", ":"))
    print(f"wrote {a.out}: {len(games)} games")


if __name__ == "__main__":
    main()

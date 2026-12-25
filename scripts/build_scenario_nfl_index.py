"""Build the NFL similar-games index for the scenario engine (offline; web never parses pbp).

One row per regulation-complete game: the home/away score at every 30-second checkpoint of
regulation (0..3600), the pregame spread and total from the play-by-play, and the final
regulation score. OT games contribute their end-of-Q4 score (OT points are not in the window the
engine prices). Output is a few MB of JSON read once per process.

    ~/venv/bin/python scripts/build_scenario_nfl_index.py --pbp-dir DIR --out nfl_scenario_index.json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

STEP = 30
GRID = list(range(0, 3601, STEP))
COLS = ["game_id", "season", "week", "season_type", "home_team", "away_team", "game_seconds_remaining",
        "qtr", "total_home_score", "total_away_score", "home_score", "away_score", "spread_line", "total_line"]


def build_game(g: pd.DataFrame) -> dict | None:
    g = g.dropna(subset=["game_seconds_remaining", "total_home_score", "total_away_score"])
    if len(g) < 80:
        return None
    reg = g[g["qtr"] <= 4].sort_values("game_seconds_remaining", ascending=False, kind="stable")
    if reg.empty or reg["game_seconds_remaining"].min() > 120:
        return None  # truncated game
    rem = reg["game_seconds_remaining"].to_numpy(dtype=float)
    hs = reg["total_home_score"].to_numpy(dtype=float)
    as_ = reg["total_away_score"].to_numpy(dtype=float)
    ot = g[g["qtr"] > 4]
    if len(ot):
        first = ot.sort_values("game_seconds_remaining", ascending=False, kind="stable").iloc[0]
        fh, fa = float(first["total_home_score"]), float(first["total_away_score"])
    else:
        fh, fa = float(g["home_score"].iloc[-1]), float(g["away_score"].iloc[-1])
    h_pts, a_pts = [], []
    for t in GRID:
        if t >= 3600:
            h_pts.append(int(fh)); a_pts.append(int(fa)); continue
        cut = 3600 - t  # first play that STARTS at/after the checkpoint carries the score at it
        idx = np.where(rem <= cut)[0]
        i = idx[0] if len(idx) else len(rem) - 1
        h_pts.append(int(hs[i])); a_pts.append(int(as_[i]))
    sp = g["spread_line"].dropna(); tl = g["total_line"].dropna()
    if sp.empty or tl.empty:
        return None
    r0 = g.iloc[0]
    return {"id": str(r0["game_id"]), "season": int(r0["season"]), "week": int(r0["week"]),
            "home": str(r0["home_team"]), "away": str(r0["away_team"]),
            "spread": float(sp.iloc[0]), "total": float(tl.iloc[0]), "h": h_pts, "a": a_pts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp-dir", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    games = []
    for path in sorted(glob.glob(os.path.join(args.pbp_dir, "pbp_*.csv"))):
        df = pd.read_csv(path, usecols=COLS, low_memory=False)
        df = df[df["season_type"] == "REG"] if "season_type" in df else df
        n0 = len(games)
        for _, g in df.groupby("game_id", sort=False):
            row = build_game(g)
            if row:
                games.append(row)
        print(f"{Path(path).name}: {len(games) - n0} games", flush=True)
        del df
    out = {"version": 1, "step": STEP, "games": games}
    Path(args.out).write_text(json.dumps(out, separators=(",", ":")))
    print(f"wrote {args.out}: {len(games)} games, {Path(args.out).stat().st_size/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())

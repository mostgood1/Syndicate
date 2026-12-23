"""NCAAB player-prop PROJECTION backtest vs actual box scores (lane ncaab-props-owner). Read-only, not scheduled.

No market prices exist for NCAAB props, so this grades the projection against ACTUAL stats only. It says how good a
per-minute-rate x projected-minutes projection is and nothing about edge. The fleet's data lives on the laptop; pass the
copy of `ncaab_source/data/processed/player_game_box_<season>.csv` with --box.

Walk-forward: a player's projection for a game uses only that player's EARLIER games (last-N rolling per-minute rate x
rolling mean minutes). Baseline = the plain rolling mean of the stat. Reports n, MAE, bias, and baseline MAE per stat, plus
per-minutes-band slices and the date coverage the result rests on.
"""
from __future__ import annotations

import argparse
import sys

import pandas as pd

STATS = {"pts": "pts", "reb": "reb", "ast": "ast", "threes": "threes"}


def build(box: pd.DataFrame, window: int = 8, min_prior: int = 5) -> pd.DataFrame:
    b = box[(box["dnp"] == 0) & (box["min"] > 0)].copy()
    b["date"] = pd.to_datetime(b["date"])
    b = b.sort_values(["athlete_id", "date", "game_id"])
    b["pra"] = b["pts"] + b["reb"] + b["ast"]
    stats = ["pts", "reb", "ast", "threes", "pra"]
    g = b.groupby("athlete_id", sort=False)
    prior_n = g.cumcount()
    b["min_roll"] = g["min"].transform(lambda s: s.shift(1).rolling(window, min_periods=1).mean())
    for s in stats:
        rate = g.apply(lambda d, s=s: (d[s].shift(1).rolling(window, min_periods=1).sum()
                                       / d["min"].shift(1).rolling(window, min_periods=1).sum()),
                       include_groups=False).reset_index(level=0, drop=True)
        b[f"proj_{s}"] = rate.reindex(b.index) * b["min_roll"]
        b[f"base_{s}"] = g[s].transform(lambda x: x.shift(1).rolling(window, min_periods=1).mean())
    return b[prior_n >= min_prior]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--box", required=True)
    ap.add_argument("--window", type=int, default=8)
    a = ap.parse_args()
    box = pd.read_csv(a.box)
    d = build(box, a.window)
    print(f"graded player-games={len(d)} dates={d['date'].nunique()} span={d['date'].min().date()}..{d['date'].max().date()}")
    # band on PROJECTED minutes: banding on actual minutes leaks the outcome (selection bias)
    d["band"] = pd.cut(d["min_roll"], [0, 15, 25, 32, 60])
    rows = []
    for s in ["pts", "reb", "ast", "threes", "pra"]:
        e = d[f"proj_{s}"] - d[s]; eb = d[f"base_{s}"] - d[s]
        rows.append((s, len(d), e.abs().mean(), e.mean(), eb.abs().mean()))
        for band, grp in d.groupby("band", observed=True):
            ge = grp[f"proj_{s}"] - grp[s]; gb = grp[f"base_{s}"] - grp[s]
            rows.append((f"{s} min{band}", len(grp), ge.abs().mean(), ge.mean(), gb.abs().mean()))
    print(pd.DataFrame(rows, columns=["cell", "n", "MAE_proj", "bias", "MAE_baseline"]).round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

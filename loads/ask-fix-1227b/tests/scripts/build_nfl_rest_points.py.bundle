#!/usr/bin/env python3
"""Build the small tables behind live NFL total answers (first-half and full-game under/over) from nflverse play-by-play. Offline, no network.

  ~/venv/bin/python scripts/build_nfl_rest_points.py [--pbp DIR] [--out PATH]

Writes syndicate/features/scenario/data/nfl_rest_points.json:
  games   per regular-season game 2018-2026: pregame total, points scored after each time-left mark (h1: rest of the FIRST half at 60-second
          marks, g: rest of the GAME at 60-second marks)
  drives  what a drive ends in, smoothed over the field position it starts at (yards to the goal, kernel width 8): P(touchdown), P(field goal),
          P(nothing) and the seconds it uses; one row per yard
  check   leave-one-season-out test of the "how often does the rest stay at or under L" answer, by band of the answer, so the chat can say how it did
Field position and possession are NOT in the games table; the next-drive step adds them through `drives`, smoothed, never split into small groups.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[1] / "syndicate/features/scenario/data/nfl_rest_points.json"
YEARS = range(2018, 2027)
COLS = ["game_id", "season", "season_type", "game_seconds_remaining", "total_home_score", "total_away_score", "total_line", "game_half", "yardline_100", "drive", "fixed_drive_result", "drive_time_of_possession", "posteam", "play_type"]
GRID_H1 = list(range(0, 1801, 60))
GRID_G = list(range(0, 3601, 60))


def mmss(x) -> float | None:
    try:
        m, s = str(x).split(":")
        return int(m) * 60 + int(s)
    except (TypeError, ValueError):
        return None


def load(pbp: Path) -> pd.DataFrame:
    fr = []
    for y in YEARS:
        f = pbp / f"play_by_play_{y}.csv.gz"
        if f.exists():
            fr.append(pd.read_csv(f, usecols=lambda c: c in COLS, low_memory=False))
    P = pd.concat(fr)
    return P[P.season_type == "REG"].dropna(subset=["game_seconds_remaining"])


def games_table(P: pd.DataFrame) -> list[dict]:
    out = []
    for gid, g in P.groupby("game_id"):
        tl = g.total_line.dropna()
        if tl.empty:
            continue
        g = g.sort_values("game_seconds_remaining", ascending=False)
        gsr = g.game_seconds_remaining.values
        tot = (g.total_home_score + g.total_away_score).ffill().fillna(0).values
        h1 = g[g.game_half == "Half1"]
        if h1.empty or tot[-1] < 0:
            continue
        h1_end = float((h1.total_home_score + h1.total_away_score).max())
        final = float(tot.max())

        def at(T):                                   # points scored when T seconds of GAME time are left
            i = min(int(np.searchsorted(-gsr, -T)), len(gsr) - 1)
            return tot[max(i - 1, 0)] if T < 3600 else 0.0
        h1_rest = [int(h1_end - at(1800 + T)) for T in GRID_H1]
        g_rest = [int(final - at(T)) for T in GRID_G]
        out.append({"season": int(g.season.iloc[0]), "total": float(tl.iloc[0]), "h1": h1_rest, "g": g_rest})
    return out


def drives_table(P: pd.DataFrame, width: float = 8.0) -> list[list[float]]:
    d = P.dropna(subset=["drive", "fixed_drive_result", "yardline_100", "posteam"]).sort_values(["game_id", "drive", "game_seconds_remaining"], ascending=[True, True, False])
    first = d.groupby(["game_id", "drive"], sort=False).agg(y=("yardline_100", "first"), res=("fixed_drive_result", "first"), top=("drive_time_of_possession", "first"))
    first["secs"] = first.top.map(mmss)
    first = first.dropna(subset=["secs"])
    first = first[first.res != "End of half"]
    y, secs = first.y.values.astype(float), first.secs.values.astype(float)
    td = (first.res == "Touchdown").values.astype(float)
    fg = (first.res == "Field goal").values.astype(float)
    rows = []
    for yd in range(1, 100):
        w = np.exp(-0.5 * ((y - yd) / width) ** 2)
        s = w.sum()
        rows.append([yd, round(float((w * td).sum() / s), 4), round(float((w * fg).sum() / s), 4), round(1 - float((w * (td + fg)).sum() / s), 4), round(float((w * secs).sum() / s))])
    return rows


def pull(games: list[dict], key: str, idx: int, total: float, band: float, exclude_season: int | None = None) -> np.ndarray:
    return np.array([g[key][idx] for g in games if abs(g["total"] - total) <= band and g["season"] != exclude_season])


def check(games: list[dict]) -> dict:
    """Leave one season out. For each held-out game and mark, ask how often the rest stays at or under L (L spread around the typical rest) and compare with what happened."""
    rng = np.random.default_rng(7)
    rows = []
    for g in games:
        if g["season"] < 2021:
            continue
        for key, grid in (("h1", GRID_H1), ("g", GRID_G)):
            for idx in rng.choice(range(2, len(grid) - 1), 4, replace=False):
                pool = pull(games, key, int(idx), g["total"], 6.0, g["season"])
                if len(pool) < 60:
                    continue
                L = float(rng.choice(np.arange(max(0.5, pool.mean() - 7), pool.mean() + 8, 1.0))) if pool.mean() > 0 else 0.5
                L = np.floor(L) + 0.5
                rows.append((float((pool <= L).mean()), float(g[key][idx] <= L), key))
    a = np.array([(r[0], r[1]) for r in rows])
    bands = []
    for lo, hi in ((0, .2), (.2, .4), (.4, .6), (.6, .8), (.8, 1.01)):
        m = (a[:, 0] >= lo) & (a[:, 0] < hi)
        if m.sum():
            bands.append({"said_lo": lo, "said_hi": min(hi, 1.0), "n": int(m.sum()), "said": round(float(a[m, 0].mean()), 3), "hit": round(float(a[m, 1].mean()), 3)})
    return {"method": "leave one season out, seasons 2021-26, 4 random time marks per game and half, line spread around the typical rest", "n": len(rows), "bands": bands,
            "brier": round(float(((a[:, 0] - a[:, 1]) ** 2).mean()), 4)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pbp", default=str(Path.home() / "nfl_history_pack/pbp"))
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    P = load(Path(a.pbp))
    games = games_table(P)
    doc = {"grid_h1": GRID_H1, "grid_g": GRID_G, "games": games, "drives": drives_table(P), "check": check(games),
           "source": "nflverse play-by-play, regular season 2018-2026", "drive_cols": ["yards_to_goal", "p_td", "p_fg", "p_empty", "seconds"]}
    Path(a.out).write_text(json.dumps(doc, separators=(",", ":")))
    print(len(games), "games;", Path(a.out).stat().st_size // 1024, "KB;", json.dumps(doc["check"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

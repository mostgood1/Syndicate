#!/usr/bin/env python3
"""Daily file of NBA minutes known BEFORE a day's games: one row per player, same definitions as the fact table.

  player_id, name, team, minutes_l5 (mean of his last 5 games, any season), minutes_season (mean this season), games (this season), last_game_date, as_of

Only games dated before ``--as-of`` count, so the file can be read before tip-off. Players with no game in the last 45 days are left out.
Off by default; writes one CSV (plus a ``nba_minutes_known_latest.csv`` copy) and touches nothing else.

    ~/venv/bin/python scripts/export_nba_minutes_known.py --nba-log player_logs.csv --as-of 2026-12-31 --out-dir OUT
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def build(log: pd.DataFrame, as_of: str, idle_days: int = 45) -> pd.DataFrame:
    d = log.copy()
    d["GAME_DATE"] = d["GAME_DATE"].astype(str).str[:10]
    d["MIN"] = pd.to_numeric(d["MIN"], errors="coerce")
    d = d[(d["GAME_DATE"] < as_of) & (d["MIN"] > 0)].sort_values(["PLAYER_ID", "GAME_DATE", "GAME_ID"])
    cutoff = (dt.date.fromisoformat(as_of) - dt.timedelta(days=idle_days)).isoformat()
    season = d["SEASON"].astype(str).max() if len(d) else ""
    rows = []
    for pid, g in d.groupby("PLAYER_ID", sort=False):
        last = g.iloc[-1]
        if last["GAME_DATE"] < cutoff:
            continue
        cur = g[g["SEASON"].astype(str) == season]
        rows.append({"player_id": str(pid), "name": last["PLAYER_NAME"], "team": last["TEAM_ABBREVIATION"],
                     "minutes_l5": round(float(g["MIN"].tail(5).mean()), 3),
                     "minutes_season": round(float(cur["MIN"].mean()), 3) if len(cur) else np.nan,
                     "games": int(len(cur)), "last_game_date": last["GAME_DATE"], "as_of": as_of})
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--nba-log", required=True, type=Path)
    ap.add_argument("--as-of", required=True)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    t = build(pd.read_csv(a.nba_log, low_memory=False), a.as_of)
    a.out_dir.mkdir(parents=True, exist_ok=True)
    p = a.out_dir / f"nba_minutes_known_{a.as_of}.csv"
    tmp = p.with_suffix(".tmp")
    t.to_csv(tmp, index=False)
    tmp.replace(p)
    shutil.copyfile(p, a.out_dir / "nba_minutes_known_latest.csv")
    print(f"[ok] {len(t)} players as of {a.as_of} -> {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

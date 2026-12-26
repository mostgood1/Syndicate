"""One row per NBA game with the officiating crew, attendance and game totals, from ESPN box-score csv files already on disk.

Input: a folder of box_<date>.csv files (columns include game_id, team, home, officials "A|B|C", attendance, pts, pf, fta, dnp).
Output: nba_referee_games.csv.gz with date, game_id, home, away, ref_1..ref_3, attendance, total_points, total_pf, total_fta and
(if --lines-csv given) the ESPN closing total where the game id is in that file (ESPN ids, 2025-26 on).
`knowable_when` = crew_postgame_record: the crew listed after the game equals the pregame assignment except for rare late
changes; the pregame list itself is only on file from 2026-10-13 (news log, official.nba.com).
"""

from __future__ import annotations

import argparse
import glob

import pandas as pd


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--box-dir", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lines-csv", default=None)
    a = ap.parse_args()
    parts = [pd.read_csv(f, usecols=["date", "game_id", "team", "opp", "home", "officials", "attendance", "pts", "pf", "fta"], dtype={"game_id": str})
             for f in sorted(glob.glob(f"{a.box_dir}/box_*.csv"))]
    d = pd.concat(parts, ignore_index=True)
    team = d.groupby(["date", "game_id", "team", "opp", "home"], as_index=False).agg(pts=("pts", "sum"), pf=("pf", "sum"), fta=("fta", "sum"),
                                                                                       officials=("officials", "first"), attendance=("attendance", "first"))
    h = team[team.home == 1].rename(columns={"team": "home_team", "opp": "away_team", "pts": "home_pts", "pf": "home_pf", "fta": "home_fta"})
    w = team[team.home == 0][["game_id", "pts", "pf", "fta"]].rename(columns={"pts": "away_pts", "pf": "away_pf", "fta": "away_fta"})
    g = h.merge(w, on="game_id")
    g["total_points"] = g.home_pts + g.away_pts
    g["total_pf"] = g.home_pf + g.away_pf
    g["total_fta"] = g.home_fta + g.away_fta
    refs = g.officials.fillna("").str.split("|", expand=True).reindex(columns=[0, 1, 2]).rename(columns={0: "ref_1", 1: "ref_2", 2: "ref_3"})
    out = pd.concat([g[["date", "game_id", "home_team", "away_team", "attendance", "total_points", "total_pf", "total_fta"]], refs], axis=1)
    if a.lines_csv:
        L = pd.read_csv(a.lines_csv, dtype={"event_id": str})[["event_id", "close_total"]].drop_duplicates("event_id")
        out = out.merge(L, left_on="game_id", right_on="event_id", how="left").drop(columns="event_id")
    out["knowable_when"] = "crew_postgame_record (pregame list on file only from 2026-10-13); totals post_game"
    out.to_csv(a.out, index=False)
    print(f"games={len(out)} dates={out.date.min()}..{out.date.max()} with_3_refs={out.ref_3.notna().sum()} with_close_total={out.get('close_total', pd.Series(dtype=float)).notna().sum()} -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Team-level football facts for the Ask ticket conversation lead (NFL), from the public nflverse history pack. Offline; the page reads the JSON.

Per team, last 6 games of the latest season: what its offense does (pass attempts and yards per attempt, rush attempts and yards per carry, points)
and what its defense allows, each with a rank among the 32; the league's pass rate by game state (trailing/tied/leading by a score or more, from
play-by-play 2022 on); the team's current injury-report players who matter by usage (Out/Doubtful/Questionable) and the game's roof.
Usage: python scripts/build_team_form.py [--pack ~/nfl_history_pack] [--out syndicate/features/scenario/data/nfl_team_form.json]
"""
from __future__ import annotations

import argparse
import glob
import json
import os

import pandas as pd

LAST = 6


def team_games(pack: str) -> pd.DataFrame:
    st = pd.concat([pd.read_csv(f, usecols=["season", "week", "season_type", "team", "opponent_team", "attempts", "passing_yards", "carries", "rushing_yards"])
                    for f in sorted(glob.glob(f"{pack}/stats_player/stats_player_week_202[56].csv.gz"))])
    st = st[st.season_type == "REG"]
    g = st.groupby(["season", "week", "team", "opponent_team"], as_index=False)[["attempts", "passing_yards", "carries", "rushing_yards"]].sum()
    sch = pd.read_csv(f"{pack}/schedules/schedules_games.csv.gz", usecols=["season", "week", "home_team", "away_team", "home_score", "away_score", "game_type"])
    sch = sch[sch.game_type == "REG"].dropna(subset=["home_score"])
    pts = pd.concat([sch.rename(columns={"home_team": "team", "home_score": "pf", "away_score": "pa"})[["season", "week", "team", "pf", "pa"]],
                     sch.rename(columns={"away_team": "team", "away_score": "pf", "home_score": "pa"})[["season", "week", "team", "pf", "pa"]]])
    return g.merge(pts, on=["season", "week", "team"], how="left")


def script_rates(pack: str) -> dict:
    parts = [pd.read_csv(f, usecols=["season_type", "qtr", "posteam", "score_differential", "pass", "rush"]) for f in sorted(glob.glob(f"{pack}/pbp/play_by_play_202[2-6].csv.gz"))]
    p = pd.concat(parts)
    p = p[(p.season_type == "REG") & p.posteam.notna() & (p["pass"].eq(1) | p["rush"].eq(1)) & p.qtr.isin([1, 2, 3])]
    out = {}
    for name, m in (("trailing_8_plus", p.score_differential <= -8), ("trailing_1_7", (p.score_differential < 0) & (p.score_differential > -8)), ("tied", p.score_differential == 0),
                    ("leading_1_7", (p.score_differential > 0) & (p.score_differential < 8)), ("leading_8_plus", p.score_differential >= 8)):
        x = p[m]; out[name] = {"pass_rate": round(float(x["pass"].mean()), 3), "plays": int(len(x))}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--pack", default=os.path.expanduser("~/nfl_history_pack"))
    ap.add_argument("--out", default="syndicate/features/scenario/data/nfl_team_form.json"); a = ap.parse_args()
    g = team_games(a.pack)
    season = int(g.season.max()); g = g[g.season == season].sort_values("week")
    teams = {}
    for t, x in g.groupby("team"):
        x = x.tail(LAST)
        opp = g.merge(x[["week", "opponent_team"]].assign(team=t), left_on=["week", "team"], right_on=["week", "opponent_team"])      # what the opponents did against t
        n = len(x)
        off = {"pass_att": x.attempts.sum() / n, "pass_ypa": x.passing_yards.sum() / max(x.attempts.sum(), 1), "rush_att": x.carries.sum() / n, "rush_ypc": x.rushing_yards.sum() / max(x.carries.sum(), 1), "pts": x.pf.mean()}
        d = g[(g.opponent_team == t)].tail(LAST)
        de = {"pass_att": d.attempts.sum() / max(len(d), 1), "pass_ypa": d.passing_yards.sum() / max(d.attempts.sum(), 1), "rush_att": d.carries.sum() / max(len(d), 1), "rush_ypc": d.rushing_yards.sum() / max(d.carries.sum(), 1), "pts": d.pf.mean()}
        teams[t] = {"off": {k: round(float(v), 2) for k, v in off.items()}, "def_allowed": {k: round(float(v), 2) for k, v in de.items()}, "games": int(n)}
    for side, better in (("off", "high"), ("def_allowed", "low")):
        for k in ("pass_ypa", "rush_ypc", "pass_att", "rush_att", "pts"):
            vals = pd.Series({t: v[side][k] for t, v in teams.items()})
            rank = vals.rank(ascending=(better == "low"), method="min").astype(int)
            for t in teams:
                teams[t].setdefault("rank_" + side, {})[k] = int(rank[t])
    # injuries (latest report week), flagged key by usage from the player form file
    form = json.load(open(os.path.join(os.path.dirname(a.out), "nfl_player_form.json")))["players"]
    inj = pd.read_csv(f"{a.pack}/injuries/injuries_{season}.csv.gz", usecols=["team", "week", "full_name", "position", "report_status", "report_primary_injury"])
    inj = inj[inj.week == inj.week.max()]
    import re
    nk = lambda s: re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", str(s).lower().replace(".", ""))).strip()
    for t in teams:
        lst = []
        for r in inj[(inj.team == t) & inj.report_status.isin(["Out", "Doubtful", "Questionable"])].itertuples():
            p = form.get(nk(r.full_name))
            use = p["pre"] if p else {}
            if p and (use.get("rec", 0) >= 2.5 or use.get("car", 0) >= 8 or use.get("att", 0) >= 15):
                lst.append({"name": r.full_name, "pos": r.position, "status": r.report_status, "injury": r.report_primary_injury,
                            "usage": f"{use.get('att'):.0f} pass att" if use.get("att", 0) >= 15 else f"{use.get('car'):.0f} carries" if use.get("car", 0) >= 8 else f"{use.get('rec'):.1f} catches"})
        teams[t]["injuries"] = lst
    sch = pd.read_csv(f"{a.pack}/schedules/schedules_games.csv.gz", usecols=["season", "week", "home_team", "away_team", "roof", "temp", "wind", "gameday"])
    sch = sch[(sch.season == season) & (sch.week == int(inj.week.max()))]
    games = {f"{r.away_team}@{r.home_team}": {"roof": r.roof, "temp": None if pd.isna(r.temp) else float(r.temp), "wind": None if pd.isna(r.wind) else float(r.wind), "gameday": r.gameday} for r in sch.itertuples()}
    doc = {"built": pd.Timestamp.now(tz="UTC").isoformat(), "season": season, "thru_week": int(g.week.max()), "report_week": int(inj.week.max()), "teams": teams, "games": games, "script": script_rates(a.pack)}
    json.dump(doc, open(a.out, "w"), separators=(",", ":")); print(os.path.getsize(a.out), "bytes")
    for t in ("CHI", "GB"):
        print(t, teams[t]["off"], teams[t]["def_allowed"], teams[t]["rank_def_allowed"], teams[t]["injuries"])
    print(games.get("GB@CHI"), doc["script"])


if __name__ == "__main__":
    main()

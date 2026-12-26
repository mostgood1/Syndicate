"""Join NFL game context, weather, referee and injury-status changes into one dated table per game (2026 season to date),
plus a coverage audit of the older nflverse injury-report history.

Offline analysis tool. Inputs are files other collectors already wrote:
  --context        nfl_game_context.csv.gz (PR 436: one row per game and team since 1999)
  --news-dir       local copy of the live app's news logs (nfl/injuries/*.jsonl; ESPN change log since 2026-10-13)
  --team-map       any ESPN injury snapshot csv with team and team_abbr (maps the log's team names to abbreviations)
  --weather-dir    the daily NWS forecast csv folder (collect_nfl_weather_forecast.py; exists only from 2026-12-25)
  --pack           nflverse history pack (for the injury-report coverage audit)
Per game (home row of the context file): kickoff_utc, roof/surface/stadium, referee (pregame_if_announced), spread/total/moneyline,
temp_actual and wind_actual (ACTUAL game-time weather, NOT a forecast, so for a test they are a proxy, labelled), the forecast row if
we collected one before kickoff (forecast_collected_at), injury status counts per team replayed from the change log up to kickoff
(Out / Doubtful / Questionable / Injured Reserve) with the time of the last change before kickoff, and the final score.
"""

from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import pandas as pd


def read_jsonl(pattern: str) -> pd.DataFrame:
    return pd.DataFrame([json.loads(l) for f in sorted(glob.glob(pattern)) for l in open(f, encoding="utf-8") if l.strip()])


def replay(inj: pd.DataFrame, team: str, kick: pd.Timestamp) -> dict:
    """Status counts for `team` at `kick`. State is kept per injury RECORD id (ESPN's `athlete_id` here is a record id: an update is a
    `new` event for a new record and a `cleared` event for the old one at the same instant); players are then counted by distinct name."""
    d = inj[(inj.team_abbr == team) & (inj.captured_at < kick)].sort_values("captured_at", kind="stable")
    records, last = {}, None
    for r in d.itertuples():
        if r.event == "cleared":
            records.pop(r.athlete_id, None)
        else:
            records[r.athlete_id] = (r.athlete, r.status)
        last = r.captured_at
    by_name = {}
    for name, status in records.values():
        by_name[name] = status
    v = list(by_name.values())
    return {"out": v.count("Out"), "doubtful": v.count("Doubtful"), "questionable": v.count("Questionable"), "ir": v.count("Injured Reserve"),
            "last_change_before_kick": last.strftime("%Y-%m-%dT%H:%M:%SZ") if last is not None else None}


def audit(pack: Path) -> pd.DataFrame:
    rows = []
    for f in sorted(glob.glob(str(pack / "injuries" / "injuries_*.csv.gz"))):
        d = pd.read_csv(f, usecols=lambda c: c in ["season", "game_type", "week", "report_status", "date_modified"])
        d = d[d.game_type == "REG"]
        out = d[d.report_status == "Out"]
        rows.append({"season": int(d.season.iloc[0]), "report_rows": len(d), "weeks": d.week.nunique(), "out_rows": len(out),
                     "out_with_timestamp": float(out.date_modified.notna().mean()) if "date_modified" in out and len(out) else 0.0})
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--context", required=True)
    ap.add_argument("--news-dir", required=True)
    ap.add_argument("--team-map", required=True)
    ap.add_argument("--weather-dir", required=True)
    ap.add_argument("--pack", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--season", type=int, default=2026)
    a = ap.parse_args()
    ctx = pd.read_csv(a.context)
    g = ctx[(ctx.season == a.season) & (ctx.is_home == 1) & (ctx.game_type == "REG")].copy()
    kick = pd.to_datetime(g.gameday + " " + g.kickoff_et.fillna("13:00").astype(str).str[:5]).dt.tz_localize("America/New_York", ambiguous="NaT").dt.tz_convert("UTC")
    g["kickoff_utc"] = kick.dt.strftime("%Y-%m-%dT%H:%MZ")
    tm = pd.read_csv(a.team_map)[["team", "team_abbr"]].drop_duplicates().set_index("team").team_abbr
    inj = read_jsonl(f"{a.news_dir}/nfl/injuries/*.jsonl")
    inj["captured_at"] = pd.to_datetime(inj.captured_at, utc=True)
    inj["team_abbr"] = inj.team.map(tm)
    unmapped = inj[inj.team_abbr.isna()].team.unique()
    wx = pd.concat([pd.read_csv(f) for f in glob.glob(f"{a.weather_dir}/nfl_weather_forecast_*.csv")], ignore_index=True) if glob.glob(f"{a.weather_dir}/nfl_weather_forecast_*.csv") else pd.DataFrame()
    rows = []
    for r, k in zip(g.itertuples(), kick):
        row = {c: getattr(r, c) for c in ["game_id", "season", "week", "gameday", "kickoff_utc", "team", "opponent", "roof", "surface", "stadium", "referee",
                                          "spread", "total_line", "moneyline", "temp_actual", "wind_actual", "pts_for", "pts_against"]}
        row["home"], row["away"] = row.pop("team"), row.pop("opponent")
        for side, t in (("home", row["home"]), ("away", row["away"])):
            for kk, v in replay(inj, t, k).items():
                row[f"inj_{side}_{kk}"] = v
        row["forecast_collected_at"] = None
        if len(wx) and "game_id" in wx:
            w = wx[(wx.game_id == r.game_id)]
            if len(w) and "collected_at" in w:
                w = w[pd.to_datetime(w.collected_at, utc=True) < k]
                if len(w):
                    row["forecast_collected_at"] = w.collected_at.max()
        rows.append(row)
    df = pd.DataFrame(rows)
    df["knowable_when"] = "inj_*: captured before kickoff_utc; temp_actual/wind_actual: ACTUAL weather (post-game record, proxy only); forecast_collected_at: NWS forecast row if we collected one before kickoff; referee: pregame_if_announced; scores: post_game"
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(a.out, index=False)
    au = audit(Path(a.pack))
    au.to_csv(str(Path(a.out).with_name("nfl_injury_report_coverage_by_season.csv")), index=False)
    print(f"games={len(df)} weeks={df.week.min()}-{df.week.max()} with_referee={df.referee.notna().sum()} with_actual_temp={df.temp_actual.notna().sum()} "
          f"with_forecast_row={df.forecast_collected_at.notna().sum()} unmapped_log_teams={list(unmapped)[:5]} -> {a.out}", flush=True)
    print(au.to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Tonight's reasons tables: one row per player or team-game for the games on the slate. Offline, default off, files only.

Reads the history tables the other builders write (``--tables-dir``: share_of_work_*, with_without_*, blowout_*) plus today's
closing lines, injuries and (NBA) minutes projection, and writes to ``--out-dir``:

  tonight_games.csv                 sport, date, home, away (+abbr), spread_home, total, p_home, source
  tonight_share_of_work_<sport>.csv one row per player on a team playing: last-5, last-10 and season means of each share, with
                                    n games, last game date, injury status and (NBA) the minutes projection
  tonight_with_without_<sport>.csv  pairs (player, teammate) where the teammate is on the injury list tonight, with the player's
                                    minutes/usage/shots with and without him; ``ready`` = 3+ games both ways
  tonight_rest_travel.csv           rest days, back-to-back, games in 4/6, travel km, time-zone shift, opponent rest; NFL: short
                                    week, roof, temperature and wind with the source of the reading
  tonight_blowout_games.csv         per team: spread, win probability, the historical blowout rate and favourite win rate for that
                                    spread bucket
  tonight_blowout_players.csv       per player on a team playing: mean change in minutes (snaps) in blowout wins, blowout losses
                                    and close games; ``ready`` = 3+ blowouts

Every row carries ``knowable_when``: the values come from games finished before the slate and from the market and injury lists as of
the file's ``asof`` column. Not a betting change; nothing in the app reads these files.

    ~/venv/bin/python scripts/export_tonight.py --date 2026-12-31 --tables-dir T --closing-dir C --injuries-dir I --out-dir OUT
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import importlib.util
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("build_blowout_risk", HERE / "build_blowout_risk.py")
bl = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bl)

OWN = {
    "nba": ["minutes", "min_share", "usage", "fga_share", "pts_share"],
    "nhl": ["minutes", "toi_share", "shot_share", "pp_toi_min", "pp_share", "sh_toi_min"],
    "nfl": ["snap_pct", "carry_share", "target_share_calc", "air_yard_share_calc"],
}
ALIAS = {"WSH": "WAS", "JAC": "JAX", "LAR": "LA", "OAK": "LV", "SD": "LAC"}  # ESPN -> nflverse
NBA = {"Atlanta Hawks": "ATL", "Boston Celtics": "BOS", "Brooklyn Nets": "BKN", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
       "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET", "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
       "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL", "Minnesota Timberwolves": "MIN",
       "New Orleans Pelicans": "NOP", "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL", "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX",
       "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS", "Toronto Raptors": "TOR", "Utah Jazz": "UTA", "Washington Wizards": "WAS"}
NHL = {"Anaheim Ducks": "ANA", "Boston Bruins": "BOS", "Buffalo Sabres": "BUF", "Calgary Flames": "CGY", "Carolina Hurricanes": "CAR", "Chicago Blackhawks": "CHI",
       "Colorado Avalanche": "COL", "Columbus Blue Jackets": "CBJ", "Dallas Stars": "DAL", "Detroit Red Wings": "DET", "Edmonton Oilers": "EDM", "Florida Panthers": "FLA",
       "Los Angeles Kings": "LAK", "Minnesota Wild": "MIN", "Montreal Canadiens": "MTL", "Nashville Predators": "NSH", "New Jersey Devils": "NJD", "New York Islanders": "NYI",
       "New York Rangers": "NYR", "Ottawa Senators": "OTT", "Philadelphia Flyers": "PHI", "Pittsburgh Penguins": "PIT", "Seattle Kraken": "SEA", "San Jose Sharks": "SJS",
       "St Louis Blues": "STL", "Tampa Bay Lightning": "TBL", "Toronto Maple Leafs": "TOR", "Utah Mammoth": "UTA", "Vancouver Canucks": "VAN", "Vegas Golden Knights": "VGK",
       "Washington Capitals": "WSH", "Winnipeg Jets": "WPG"}
TEAMS = {"nba": {bl.nk(k): v for k, v in NBA.items()}, "nhl": {bl.nk(k): v for k, v in NHL.items()}}
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}


def abbr(a: str) -> str:
    a = str(a or "").upper()
    return ALIAS.get(a, a)


def pkey(name: str) -> str:
    """First initial + last name, so 'Brent Burns' and 'B. Burns' meet."""
    toks = [t for t in re.split(r"\s+", str(name or "").replace(".", ". ").strip()) if t]
    toks = [t for t in toks if bl.nk(t) not in SUFFIX]
    if not toks:
        return ""
    return bl.nk(toks[0])[:1] + "|" + bl.nk(toks[-1])


def read_injuries(inj_dir: Path, sport: str, date: str) -> pd.DataFrame:
    files = sorted(glob.glob(str(inj_dir / sport / "espn_injuries_*.csv")))
    if not files:
        return pd.DataFrame(columns=["team_abbr", "team", "pk", "status", "injury_type", "detail", "return_date", "file"])
    d = pd.read_csv(files[-1])
    if sport in TEAMS:
        d["team_abbr"] = [TEAMS[sport].get(bl.nk(t), abbr(x)) for t, x in zip(d["team"], d["team_abbr"])]
    else:
        d["team_abbr"] = d["team_abbr"].map(abbr)
    d["pk"] = d["player"].map(pkey)
    d["file"] = Path(files[-1]).name
    return d


def team_maps(inj: dict) -> dict:
    """full-name key -> abbreviation as the history tables spell it (NBA stats, NHL box scores)."""
    return {**TEAMS["nba"], **TEAMS["nhl"]}


def tonight_games(sport: str, date: str, closing_dir: Path, tmap: dict, nfl_sched: Path | None, days: int) -> pd.DataFrame:
    end = (pd.Timestamp(date) + pd.Timedelta(days=days)).strftime("%Y-%m-%d")
    if sport == "nfl":
        s = pd.read_csv(nfl_sched, low_memory=False)
        s = s[(s["gameday"] >= date) & (s["gameday"] < end) & s["home_score"].isna()]
        return pd.DataFrame({"sport": "nfl", "date": s["gameday"], "home": s["home_team"].map(abbr), "away": s["away_team"].map(abbr),
                             "home_abbr": s["home_team"].map(abbr), "away_abbr": s["away_team"].map(abbr),
                             "spread_home": -s["spread_line"], "total": s["total_line"], "p_home": np.nan, "source": "nflverse schedule lines"})
    L = bl.main_lines(closing_dir, sport)
    if L.empty:
        return pd.DataFrame()
    L = L[(L["date"] >= date) & (L["date"] < end)].copy()
    out = pd.DataFrame({"sport": sport, "date": L["date"], "home": L["home_team"], "away": L["away_team"],
                        "home_abbr": L["home_team"].map(lambda n: tmap.get(bl.nk(n), "")), "away_abbr": L["away_team"].map(lambda n: tmap.get(bl.nk(n), "")),
                        "spread_home": L.get("spread_home"), "total": L.get("total"), "p_home": L.get("p_home"),
                        "source": "closing_lines (latest quote)"})
    return out


def recent_means(sw: pd.DataFrame, cols: list, teams_key: str, team_vals: set, date: str) -> pd.DataFrame:
    nfl = sw["game_date"].astype(str).str.contains("-W").any()  # nflverse weeks are labelled 2026-W01: all rows in the table are played
    if not nfl:
        sw = sw[sw["game_date"] < date]
    sw = sw.sort_values(["player_key", "game_date", "game_id"])
    cur = sw["season"].astype(str).max()
    sw = sw[sw["season"].astype(str) == cur]
    last = sw.groupby("player_key").tail(1)
    last = last[last[teams_key].isin(team_vals)]
    if not nfl:  # drop players who have not played in 45 days (traded, long injured, sent down)
        last = last[last["game_date"] >= (pd.Timestamp(date) - pd.Timedelta(days=45)).strftime("%Y-%m-%d")]
    keep = set(last["player_key"])
    sw = sw[sw["player_key"].isin(keep)]
    rows = []
    for k, g in sw.groupby("player_key", sort=False):
        r = {"player_key": k, "player": g["player"].iloc[-1], "team": g[teams_key].iloc[-1], "games_season": len(g),
             "last_game_date": g["game_date"].iloc[-1]}
        for c in [c for c in cols if c in g.columns]:
            v = pd.to_numeric(g[c], errors="coerce")
            r[f"{c}_l5"], r[f"{c}_l10"], r[f"{c}_season"] = v.tail(5).mean(), v.tail(10).mean(), v.mean()
        rows.append(r)
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", required=True)
    ap.add_argument("--sports", default="nba,nhl,nfl")
    ap.add_argument("--tables-dir", required=True, type=Path)
    ap.add_argument("--closing-dir", required=True, type=Path)
    ap.add_argument("--injuries-dir", required=True, type=Path)
    ap.add_argument("--minutes-dir", type=Path)
    ap.add_argument("--nfl-schedule", type=Path)
    ap.add_argument("--rest-dir", type=Path, help="where rest_travel_<sport>.csv.gz were built with --extra-games for the slate (default: tables-dir)")
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    sports = [s for s in a.sports.split(",") if s]
    inj = {s: read_injuries(a.injuries_dir, s, a.date) for s in sports}
    tmap = team_maps(inj)
    asof = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    a.out_dir.mkdir(parents=True, exist_ok=True)
    rest_dir = a.rest_dir or a.tables_dir
    games_all, rest_all, bgames, bplayers = [], [], [], []
    for sport in sports:
        g = tonight_games(sport, a.date, a.closing_dir, tmap, a.nfl_schedule, 4 if sport == "nfl" else 1)
        if g.empty:
            print(f"[skip] {sport}: no games on the slate")
            continue
        games_all.append(g)
        abbrs = set(g["home_abbr"]) | set(g["away_abbr"])
        full = {bl.nk(n) for n in set(g["home"]) | set(g["away"])}
        opp = {**dict(zip(g["home_abbr"], g["away_abbr"])), **dict(zip(g["away_abbr"], g["home_abbr"]))}

        # share of work
        sw = pd.read_csv(a.tables_dir / f"share_of_work_{sport}.csv.gz", low_memory=False)
        sw["player_key"] = sw["player_key"].astype(str)
        if sport == "nhl":
            nhl_name = TEAMS["nhl"]
            sw["team_ab"] = sw["team"].map(lambda n: nhl_name.get(bl.nk(n), ""))
        else:
            sw["team_ab"] = sw["team"].map(abbr)
        m = recent_means(sw, OWN[sport], "team_ab", abbrs, a.date)
        m["opponent_tonight"] = m["team"].map(opp)
        i = inj[sport][["team_abbr", "pk", "status", "injury_type", "return_date"]].drop_duplicates(["team_abbr", "pk"])
        m["pk"] = m["player"].map(pkey)
        m = m.merge(i, left_on=["team", "pk"], right_on=["team_abbr", "pk"], how="left").drop(columns=["team_abbr"]).rename(
            columns={"status": "injury_status", "injury_type": "injury_type", "return_date": "injury_return_date"})
        if sport == "nba" and a.minutes_dir:
            mp = sorted(glob.glob(str(a.minutes_dir / f"nba_minutes_projection_{a.date}.csv")))
            if mp:
                p = pd.read_csv(mp[-1])
                p["player_id"] = p["player_id"].astype(str)
                m = m.merge(p.sort_values("first_seen_at").drop_duplicates("player_id", keep="last")[["player_id", "min_mean"]].rename(
                    columns={"player_id": "player_key", "min_mean": "minutes_projection_sim"}), on="player_key", how="left")
        m = m.drop(columns=["pk"])
        m["knowable_when"] = "games before slate; injuries as of file asof"
        m["asof"] = asof
        m.to_csv(a.out_dir / f"tonight_share_of_work_{sport}.csv", index=False)

        # with / without: the teammate is on tonight's injury list
        if (a.tables_dir / f"with_without_{sport}.csv.gz").exists():
            ww = pd.read_csv(a.tables_dir / f"with_without_{sport}.csv.gz", low_memory=False)
            ww["pk_mate"] = ww["teammate"].map(pkey)
            if sport == "nhl":
                ww["team_ab"] = ww["team"].map(lambda n: nhl_name.get(bl.nk(n), ""))
            else:
                ww["team_ab"] = ww["team"].map(abbr)
            ww = ww[ww["team_ab"].isin(abbrs)]
            cur = ww["season"].astype(str).max()
            ww = ww[ww["season"].astype(str) == cur]
            ww = ww.merge(i.rename(columns={"status": "teammate_status", "injury_type": "teammate_injury", "return_date": "teammate_return_date"}),
                          left_on=["team_ab", "pk_mate"], right_on=["team_abbr", "pk"], how="inner")
            ww = ww.drop(columns=["pk_mate", "pk", "team_abbr", "team_ab"])
            ww["asof"] = asof
            ww["knowable_when"] = "games before slate; injuries as of file asof"
            ww.to_csv(a.out_dir / f"tonight_with_without_{sport}.csv", index=False)

        # rest and travel
        rp = rest_dir / f"rest_travel_{sport}.csv.gz"
        if rp.exists():
            r = pd.read_csv(rp, low_memory=False)
            r = r[(r["game_date"] >= a.date) & (r["game_date"] < (pd.Timestamp(a.date) + pd.Timedelta(days=4 if sport == "nfl" else 1)).strftime("%Y-%m-%d"))]
            rest_all.append(r)

        # blowout
        bg = pd.read_csv(a.tables_dir / f"blowout_games_{sport}.csv.gz", low_memory=False)
        bb = pd.read_csv(a.tables_dir / f"blowout_buckets_{sport}.csv")
        thr = bl.CFG[sport]["thr"]
        rows = []
        for r in g.itertuples():
            if sport == "nhl":
                v, key = abs((r.p_home if pd.notna(r.p_home) else 0.5) - 0.5), None
            else:
                v = abs(r.spread_home) if pd.notna(r.spread_home) else np.nan
            bins = [0, 3, 6, 9, 12, 100] if sport != "nhl" else [0, 0.05, 0.1, 0.15, 0.5]
            bucket = str(pd.cut([v], bins, include_lowest=True)[0]) if pd.notna(v) else ""
            hit = bb[bb["bucket"] == bucket]
            rows.append({"sport": sport, "date": r.date, "home": r.home_abbr or r.home, "away": r.away_abbr or r.away, "spread_home": r.spread_home,
                         "total": r.total, "p_home": r.p_home, "bucket": bucket, "blowout_threshold": thr,
                         "favourite_games_in_bucket": hit["favourite_team_games"].iloc[0] if len(hit) else np.nan,
                         "favourite_win_rate": hit["favourite_win_rate"].iloc[0] if len(hit) else np.nan,
                         "blowout_rate": hit["blowout_rate"].iloc[0] if len(hit) else np.nan,
                         "regulars_change_mean_fav": hit["regulars_change_mean"].iloc[0] if len(hit) else np.nan,
                         "knowable_when": "pregame market; history before slate", "asof": asof})
        bgames.append(pd.DataFrame(rows))
        bp = pd.read_csv(a.tables_dir / f"blowout_players_{sport}.csv.gz", low_memory=False)
        bp["player_key"] = bp["player_key"].astype(str)
        bp = m[["player_key", "player", "team", "opponent_tonight"]].merge(bp.drop(columns=["player"]), on="player_key", how="inner")
        bp.insert(0, "sport", sport)
        bp["asof"] = asof
        bplayers.append(bp)
        print(f"[ok] {sport}: games={len(g)} players={len(m)} with_without={'yes' if (a.out_dir / f'tonight_with_without_{sport}.csv').exists() else 'no'}")

    if games_all:
        pd.concat(games_all).assign(asof=asof).to_csv(a.out_dir / "tonight_games.csv", index=False)
    if rest_all:
        pd.concat(rest_all).assign(asof=asof).to_csv(a.out_dir / "tonight_rest_travel.csv", index=False)
    if bgames:
        pd.concat(bgames).to_csv(a.out_dir / "tonight_blowout_games.csv", index=False)
        pd.concat(bplayers).to_csv(a.out_dir / "tonight_blowout_players.csv", index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())

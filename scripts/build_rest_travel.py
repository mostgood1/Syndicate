#!/usr/bin/env python3
"""Rest, travel and schedule load per team-game (NBA, NHL, NFL, men's and women's college basketball), plus NFL weather. Offline.

One row per team per game, from the schedule alone, so every column is knowable BEFORE the game (``knowable_when = pregame``):
rest_days (full days off between games, so a back-to-back is 0; nflverse's own away_rest/home_rest are one higher; first game of a season blank), back_to_back, games_in_4 / games_in_6 (counting this game),
travel_km from the previous game's venue (great circle between city centres; blank for the first game and neutral sites),
tz_shift_h (venue time zone minus the previous venue's, standard offsets, so west-to-east is positive), away_streak /
home_stand, and the opponent's rest with ``rest_adv`` (own minus opponent's). NFL also carries short_week (rest <= 5 days),
after_bye (rest >= 13), roof and weather.

Weather (NFL): the observed temp and wind in the nflverse schedule when it has them (it is blank from week 5 this season), else the
latest forecast row for that game from ``--forecast`` (collect_nfl_weather_forecast output). ``weather_source`` says which; a dome
or closed roof has no weather. College has no travel (no campus table), only rest and load.

Limits: standard time offsets (Phoenix is flagged by its own offset, but daylight saving moves the others by an hour for part of a
season); city-centre distances, not airport routes. Off by default; writes only to ``--out-dir``; nothing in the app reads it.

    ~/venv/bin/python scripts/build_rest_travel.py --sport nba --nba-log player_logs.csv --out-dir OUT [--extra-games upcoming.csv]
    ~/venv/bin/python scripts/build_rest_travel.py --sport nhl --nhl-box-dir DIR_OF_boxscore_JSONs --out-dir OUT
    ~/venv/bin/python scripts/build_rest_travel.py --sport nfl --nfl-schedule schedules_games.csv --forecast nfl_weather_forecast_*.csv --out-dir OUT
    ~/venv/bin/python scripts/build_rest_travel.py --sport ncaab --college-box team_game_box_2027.csv --out-dir OUT

``--extra-games`` is a CSV of games still to play (columns date,home,away[,game_id]) so tomorrow's rest can be read today.
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import sys
from pathlib import Path

import pandas as pd

# city centre latitude, longitude, standard UTC offset
NBA = {
    "ATL": (33.757, -84.396, -5), "BOS": (42.366, -71.062, -5), "BKN": (40.683, -73.975, -5), "CHA": (35.225, -80.839, -5),
    "CHI": (41.881, -87.674, -6), "CLE": (41.496, -81.688, -5), "DAL": (32.790, -96.810, -6), "DEN": (39.749, -105.008, -7),
    "DET": (42.341, -83.055, -5), "GSW": (37.768, -122.388, -8), "HOU": (29.751, -95.362, -6), "IND": (39.764, -86.156, -5),
    "LAC": (34.043, -118.267, -8), "LAL": (34.043, -118.267, -8), "MEM": (35.138, -90.051, -6), "MIA": (25.781, -80.187, -5),
    "MIL": (43.045, -87.917, -6), "MIN": (44.980, -93.276, -6), "NOP": (29.949, -90.082, -6), "NYK": (40.751, -73.994, -5),
    "OKC": (35.463, -97.515, -6), "ORL": (28.539, -81.384, -5), "PHI": (39.901, -75.172, -5), "PHX": (33.446, -112.071, -7),
    "POR": (45.532, -122.667, -8), "SAC": (38.580, -121.500, -8), "SAS": (29.427, -98.437, -6), "TOR": (43.643, -79.379, -5),
    "UTA": (40.768, -111.901, -7), "WAS": (38.898, -77.021, -5),
}
NHL = {
    "ANA": (33.808, -117.877, -8), "BOS": (42.366, -71.062, -5), "BUF": (42.875, -78.876, -5), "CGY": (51.037, -114.052, -7),
    "CAR": (35.803, -78.722, -5), "CHI": (41.881, -87.674, -6), "COL": (39.749, -105.008, -7), "CBJ": (39.969, -83.006, -5),
    "DAL": (32.790, -96.810, -6), "DET": (42.341, -83.055, -5), "EDM": (53.547, -113.498, -7), "FLA": (26.158, -80.326, -5),
    "LAK": (34.043, -118.267, -8), "MIN": (44.980, -93.276, -6), "MTL": (45.496, -73.569, -5), "NSH": (36.159, -86.779, -6),
    "NJD": (40.734, -74.171, -5), "NYI": (40.723, -73.591, -5), "NYR": (40.751, -73.994, -5), "OTT": (45.297, -75.927, -5),
    "PHI": (39.901, -75.172, -5), "PIT": (40.439, -79.989, -5), "SJS": (37.333, -121.901, -8), "SEA": (47.622, -122.354, -8),
    "STL": (38.627, -90.203, -6), "TBL": (27.943, -82.452, -5), "TOR": (43.643, -79.379, -5), "UTA": (40.768, -111.901, -7),
    "VAN": (49.278, -123.109, -8), "VGK": (36.103, -115.178, -8), "WSH": (38.898, -77.021, -5), "WPG": (49.893, -97.144, -6),
}
NFL = {
    "ARI": (33.528, -112.263, -7), "ATL": (33.755, -84.401, -5), "BAL": (39.278, -76.623, -5), "BUF": (42.774, -78.787, -5),
    "CAR": (35.226, -80.853, -5), "CHI": (41.862, -87.617, -6), "CIN": (39.095, -84.516, -5), "CLE": (41.506, -81.700, -5),
    "DAL": (32.748, -97.093, -6), "DEN": (39.744, -105.020, -7), "DET": (42.340, -83.046, -5), "GB": (44.501, -88.062, -6),
    "HOU": (29.685, -95.411, -6), "IND": (39.760, -86.164, -5), "JAX": (30.324, -81.637, -5), "KC": (39.049, -94.484, -6),
    "LA": (33.953, -118.339, -8), "LAC": (33.953, -118.339, -8), "LV": (36.091, -115.184, -8), "MIA": (25.958, -80.239, -5),
    "MIN": (44.974, -93.258, -6), "NE": (42.091, -71.264, -5), "NO": (29.951, -90.081, -6), "NYG": (40.813, -74.074, -5),
    "NYJ": (40.813, -74.074, -5), "PHI": (39.901, -75.168, -5), "PIT": (40.447, -80.016, -5), "SEA": (47.595, -122.332, -8),
    "SF": (37.403, -121.970, -8), "TB": (27.976, -82.503, -5), "TEN": (36.166, -86.771, -6), "WAS": (38.908, -76.864, -5),
}
NFL_ALIASES = {"LAR": "LA", "WSH": "WAS", "OAK": "LV", "SD": "LAC", "STL": "LA", "ARZ": "ARI", "JAC": "JAX"}
TABLE = {"nba": NBA, "nhl": NHL, "nfl": NFL}


def haversine_km(a, b) -> float:
    (la1, lo1), (la2, lo2) = a, b
    p1, p2 = math.radians(la1), math.radians(la2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def team_rows(games: pd.DataFrame, coords: dict | None) -> pd.DataFrame:
    """games: game_id, game_date, home, away, neutral(bool, optional). Returns one row per team-game with schedule features."""
    g = games.copy()
    g["game_date"] = pd.to_datetime(g["game_date"])
    if "neutral" not in g:
        g["neutral"] = False
    rows = []
    for r in g.itertuples(index=False):
        for team, opp, is_home in ((r.home, r.away, True), (r.away, r.home, False)):
            rows.append({"game_id": r.game_id, "game_date": r.game_date, "team": team, "opponent": opp, "is_home": is_home,
                         "venue_team": r.home, "neutral": bool(r.neutral), "season": getattr(r, "season", "all")})
    t = pd.DataFrame(rows).sort_values(["team", "season", "game_date", "game_id"]).reset_index(drop=True)
    key = ["team", "season"]  # nothing carries over a summer: the first game of a season has no rest figure
    t["rest_days"] = t.groupby(key)["game_date"].diff().dt.days - 1
    t["rest_days"] = t["rest_days"].where(t["rest_days"] >= 0)
    t["back_to_back"] = t["rest_days"] == 0
    for n in (4, 6):
        t[f"games_in_{n}"] = [0] * len(t)
    for _k, idx in t.groupby(key).groups.items():
        d = t.loc[idx, "game_date"].reset_index(drop=True)
        i0 = list(idx)
        for n in (4, 6):
            counts = [int(((d <= d[i]) & (d > d[i] - pd.Timedelta(days=n))).sum()) for i in range(len(d))]
            t.loc[i0, f"games_in_{n}"] = counts
    if coords:
        def loc(venue_team):
            c = coords.get(venue_team)
            return (c[0], c[1], c[2]) if c else (None, None, None)
        t[["lat", "lon", "tz"]] = [loc(v) if not n else (None, None, None) for v, n in zip(t["venue_team"], t["neutral"])]
        prev = t.groupby(key)[["lat", "lon", "tz"]].shift(1)
        t["travel_km"] = [haversine_km((a, b), (c, d)) if None not in (a, b, c, d) and not pd.isna([a, b, c, d]).any() else None
                          for a, b, c, d in zip(prev["lat"], prev["lon"], t["lat"], t["lon"])]
        t["tz_shift_h"] = t["tz"] - prev["tz"]
    run = (t["is_home"] != t.groupby(key)["is_home"].shift()).cumsum()
    n = t.groupby([*key, run]).cumcount() + 1
    t["away_streak"] = n.where(~t["is_home"], 0)
    t["home_stand"] = n.where(t["is_home"], 0)
    opp = t[["game_id", "team", "rest_days", "games_in_4"]].rename(columns={"team": "opponent", "rest_days": "opp_rest_days", "games_in_4": "opp_games_in_4"})
    t = t.merge(opp, on=["game_id", "opponent"], how="left")
    t["rest_adv"] = t["rest_days"] - t["opp_rest_days"]
    t["game_date"] = t["game_date"].dt.strftime("%Y-%m-%d")
    return t.drop(columns=[c for c in ("lat", "lon", "tz", "venue_team") if c in t])


def nba_games(log: Path) -> pd.DataFrame:
    d = pd.read_csv(log, usecols=["GAME_ID", "GAME_DATE", "TEAM_ABBREVIATION", "MATCHUP", "SEASON"]).drop_duplicates(["GAME_ID", "TEAM_ABBREVIATION"])
    d["is_home"] = ~d["MATCHUP"].str.contains("@")
    d["opp"] = d["MATCHUP"].str.extract(r"(?:@|vs\.?)\s*(\w+)$")
    home = d[d["is_home"]].rename(columns={"TEAM_ABBREVIATION": "home", "opp": "away"})
    out = home[["GAME_ID", "GAME_DATE", "home", "away", "SEASON"]].rename(columns={"GAME_ID": "game_id", "GAME_DATE": "game_date", "SEASON": "season"})
    out["game_id"] = out["game_id"].astype(str)
    return out


def nhl_games(box_dir: Path) -> pd.DataFrame:
    rows = []
    for p in glob.glob(str(box_dir / "boxscore_*.json")):
        try:
            b = json.loads(Path(p).read_text())
            rows.append({"game_id": str(b["id"]), "game_date": b["gameDate"], "home": b["homeTeam"]["abbrev"], "away": b["awayTeam"]["abbrev"]})
        except (ValueError, KeyError):
            continue
    out = pd.DataFrame(rows)
    out["season"] = out["game_id"].str[:4]
    return out


def nfl_games(sched: Path) -> pd.DataFrame:
    d = pd.read_csv(sched, low_memory=False)
    d = d[d["game_type"] == "REG"]
    out = pd.DataFrame({"game_id": d["game_id"], "game_date": d["gameday"], "home": d["home_team"].replace(NFL_ALIASES),
                        "away": d["away_team"].replace(NFL_ALIASES), "neutral": d["location"].eq("Neutral"), "season": d["season"].astype(str),
                        "week": d["week"], "roof": d["roof"], "temp_obs": pd.to_numeric(d["temp"], errors="coerce"),
                        "wind_obs": pd.to_numeric(d["wind"], errors="coerce"), "stadium": d["stadium"]})
    return out


def add_nfl_weather(t: pd.DataFrame, games: pd.DataFrame, forecast_glob: str | None) -> pd.DataFrame:
    w = games[["game_id", "roof", "temp_obs", "wind_obs", "stadium", "season", "week"]].copy()
    w["temp_f"], w["wind_mph"], w["weather_source"] = w["temp_obs"], w["wind_obs"], "observed"
    w.loc[w["temp_f"].isna(), "weather_source"] = None
    if forecast_glob:
        fs = [pd.read_csv(p) for p in sorted(glob.glob(forecast_glob))]
        if fs:
            f = pd.concat(fs).sort_values("forecast_issued_at").drop_duplicates("game_id", keep="last")
            f = f.set_index("game_id")
            miss = w["temp_f"].isna() & w["game_id"].isin(f.index)
            w.loc[miss, "temp_f"] = w.loc[miss, "game_id"].map(f["temp_f"])
            w.loc[miss, "wind_mph"] = w.loc[miss, "game_id"].map(f["wind_mph"])
            w.loc[miss, "weather_source"] = "forecast"
    indoor = w["roof"].isin(["dome", "closed"])
    w.loc[indoor, ["temp_f", "wind_mph"]] = None
    w.loc[indoor, "weather_source"] = "indoor"
    w["short_week_flag"] = None
    t = t.merge(w.drop(columns=["temp_obs", "wind_obs", "short_week_flag"]), on="game_id", how="left")
    t["short_week"] = t["rest_days"].notna() & (t["rest_days"] <= 4)
    t["after_bye"] = t["rest_days"].notna() & (t["rest_days"] >= 12)
    return t


def college_games(box: Path) -> pd.DataFrame:
    d = pd.read_csv(box, usecols=["game_id", "date", "team", "opp", "site"]).drop_duplicates(["game_id", "team"])
    hm = d[d["site"].isin(["home", "neutral"])]
    rows = []
    for gid, grp in d.groupby("game_id"):
        if len(grp) != 2:
            continue
        a, b = grp.iloc[0], grp.iloc[1]
        home, away = (a, b) if a["site"] in ("home",) or b["site"] == "away" else (b, a)
        rows.append({"game_id": str(gid), "game_date": a["date"], "home": home["team"], "away": away["team"], "neutral": a["site"] == "neutral"})
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sport", required=True, choices=["nba", "nhl", "nfl", "ncaab", "wncaab"])
    ap.add_argument("--nba-log", type=Path)
    ap.add_argument("--nhl-box-dir", type=Path)
    ap.add_argument("--nfl-schedule", type=Path)
    ap.add_argument("--forecast", default=None, help="glob of nfl_weather_forecast_*.csv")
    ap.add_argument("--college-box", type=Path)
    ap.add_argument("--extra-games", type=Path)
    ap.add_argument("--out-dir", required=True, type=Path)
    a = ap.parse_args()
    if a.sport == "nba" and a.nba_log:
        games = nba_games(a.nba_log)
    elif a.sport == "nhl" and a.nhl_box_dir:
        games = nhl_games(a.nhl_box_dir)
    elif a.sport == "nfl" and a.nfl_schedule:
        games = nfl_games(a.nfl_schedule)
    elif a.sport in ("ncaab", "wncaab") and a.college_box:
        games = college_games(a.college_box)
    else:
        ap.error("the input for that sport is required")
    if a.extra_games and a.extra_games.is_file():
        x = pd.read_csv(a.extra_games)
        x["game_id"] = x.get("game_id", pd.Series(["x" + str(i) for i in range(len(x))])).astype(str)
        x = x.rename(columns={"date": "game_date"})
        x["season"] = games.sort_values("game_date")["season"].iloc[-1]  # still-to-play games belong to the current season
        x["neutral"] = False
        games = pd.concat([games, x[["game_id", "game_date", "home", "away", "season", "neutral"]]], ignore_index=True).drop_duplicates(["game_date", "home", "away"])
    games["neutral"] = games["neutral"].fillna(False).astype(bool) if "neutral" in games else False
    t = team_rows(games, TABLE.get(a.sport))
    if a.sport == "nfl":
        t = add_nfl_weather(t, games, a.forecast)
    t["sport"] = a.sport
    t["knowable_when"] = "pregame (schedule)"
    a.out_dir.mkdir(parents=True, exist_ok=True)
    target = a.out_dir / f"rest_travel_{a.sport}.csv.gz"
    tmp = target.with_suffix(".tmp.gz")
    t.to_csv(tmp, index=False, compression="gzip")
    tmp.replace(target)
    print(f"[ok] {a.sport} team-games={len(t)} -> {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

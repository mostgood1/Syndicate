"""Build NBA rest, back-to-back and travel features per team-game from the stored game list.

No network, no AI, no new source: it reads ``games_nba_api.csv`` (the file the app already keeps) plus a
30-row arena table below, and writes one CSV. Nothing schedules it; run it by hand.

    python scripts/build_nba_rest_travel.py --games PATH/games_nba_api.csv --out PATH/nba_rest_travel.csv.gz

One row per team per game. Columns:

    game_id, date, season, team, opponent, is_home,
    days_rest        days since the team's previous game in this file (None for the first game seen)
    is_b2b           1 if days_rest == 1 (played yesterday)
    is_3_in_4        1 if this is the team's 3rd game in 4 days (counting this one)
    is_4_in_6        1 if this is the team's 4th game in 6 days
    games_last_7     games played in the 7 days before this date
    prev_city        city of the previous game's arena
    travel_km        great-circle km between the previous game's arena and this one
    tz_shift_hours   this arena's UTC offset minus the previous arena's (negative = traveled west)
    altitude_ft      arena elevation (feet)
    road_trip_game   consecutive away games including this one (0 for a home game)
    knowable_when    schedule_derived: a pure function of the published schedule, knowable before tip
    collected_at     UTC time the file was built

LIMITS, stated so a backtest does not over-read them: rest counts days between games in the stored list, which
is regular-season plus whatever else the file holds; it cannot see postponed games that are not in it. Travel is
arena-to-arena distance, not the team's actual route (a team that flew home between road games is measured from
the last arena). The first game of each season has days_rest None. The same-day NBA Cup / neutral-site games
use the listed home arena. Arena coordinates are approximate (city-level, 2 decimals).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import math
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

# team name -> (city, lat, lon, utc_offset_standard_hours, altitude_ft)
ARENAS: dict[str, tuple[str, float, float, int, int]] = {
    "Atlanta Hawks": ("Atlanta", 33.76, -84.40, -5, 1050),
    "Boston Celtics": ("Boston", 42.37, -71.06, -5, 20),
    "Brooklyn Nets": ("Brooklyn", 40.68, -73.97, -5, 30),
    "Charlotte Hornets": ("Charlotte", 35.23, -80.84, -5, 750),
    "Chicago Bulls": ("Chicago", 41.88, -87.67, -6, 590),
    "Cleveland Cavaliers": ("Cleveland", 41.50, -81.69, -5, 650),
    "Dallas Mavericks": ("Dallas", 32.79, -96.81, -6, 430),
    "Denver Nuggets": ("Denver", 39.75, -105.01, -7, 5280),
    "Detroit Pistons": ("Detroit", 42.34, -83.06, -5, 600),
    "Golden State Warriors": ("San Francisco", 37.77, -122.39, -8, 10),
    "Houston Rockets": ("Houston", 29.75, -95.36, -6, 50),
    "Indiana Pacers": ("Indianapolis", 39.76, -86.16, -5, 720),
    "Los Angeles Clippers": ("Inglewood", 33.94, -118.34, -8, 100),
    "Los Angeles Lakers": ("Los Angeles", 34.04, -118.27, -8, 270),
    "Memphis Grizzlies": ("Memphis", 35.14, -90.05, -6, 260),
    "Miami Heat": ("Miami", 25.78, -80.19, -5, 10),
    "Milwaukee Bucks": ("Milwaukee", 43.04, -87.92, -6, 600),
    "Minnesota Timberwolves": ("Minneapolis", 44.98, -93.28, -6, 830),
    "New Orleans Pelicans": ("New Orleans", 29.95, -90.08, -6, 5),
    "New York Knicks": ("New York", 40.75, -73.99, -5, 30),
    "Oklahoma City Thunder": ("Oklahoma City", 35.46, -97.52, -6, 1200),
    "Orlando Magic": ("Orlando", 28.54, -81.38, -5, 100),
    "Philadelphia 76ers": ("Philadelphia", 39.90, -75.17, -5, 20),
    "Phoenix Suns": ("Phoenix", 33.45, -112.07, -7, 1100),
    "Portland Trail Blazers": ("Portland", 45.53, -122.67, -8, 50),
    "Sacramento Kings": ("Sacramento", 38.58, -121.50, -8, 30),
    "San Antonio Spurs": ("San Antonio", 29.43, -98.44, -6, 650),
    "Toronto Raptors": ("Toronto", 43.64, -79.38, -5, 250),
    "Utah Jazz": ("Salt Lake City", 40.77, -111.90, -7, 4230),
    "Washington Wizards": ("Washington", 38.90, -77.02, -5, 20),
}
# Old franchise names in the 2016-17..2018-19 rows of the stored list.
ALIASES = {"LA Clippers": "Los Angeles Clippers", "Charlotte Bobcats": "Charlotte Hornets",
           "New Orleans Hornets": "New Orleans Pelicans"}


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def build(games_path: Path) -> tuple[list[dict], list[str]]:
    games = []
    unknown: set[str] = set()
    with games_path.open(encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            home = ALIASES.get(r["home_team"], r["home_team"])
            away = ALIASES.get(r["visitor_team"], r["visitor_team"])
            if home not in ARENAS or away not in ARENAS:
                unknown.update(t for t in (home, away) if t not in ARENAS)
                continue
            games.append((r["date"][:10], r["game_id"], r["season"], home, away))
    games.sort()
    history: dict[str, list[tuple[date, str]]] = defaultdict(list)  # team -> [(date, venue team)]
    road_run: dict[str, int] = defaultdict(int)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out: list[dict] = []
    for ds, gid, season, home, away in games:
        d = date.fromisoformat(ds)
        for team, opp, is_home in ((home, away, 1), (away, home, 0)):
            past = history[team]
            prev_date, prev_venue = past[-1] if past else (None, None)
            rest = (d - prev_date).days if prev_date else None
            last4 = sum(1 for pd, _ in past if (d - pd).days <= 3) + 1
            last6 = sum(1 for pd, _ in past if (d - pd).days <= 5) + 1
            last7 = sum(1 for pd, _ in past if 1 <= (d - pd).days <= 7)
            here = ARENAS[home]
            km = tz = None
            prev_city = None
            if prev_venue:
                pv = ARENAS[prev_venue]
                prev_city = pv[0]
                km = round(_km((pv[1], pv[2]), (here[1], here[2])), 1)
                tz = here[3] - pv[3]
            road_run[team] = 0 if is_home else road_run[team] + 1
            out.append({
                "game_id": gid, "date": ds, "season": season, "team": team, "opponent": opp, "is_home": is_home,
                "days_rest": rest, "is_b2b": int(rest == 1) if rest is not None else None,
                "is_3_in_4": int(last4 >= 3), "is_4_in_6": int(last6 >= 4), "games_last_7": last7,
                "prev_city": prev_city, "travel_km": km, "tz_shift_hours": tz, "altitude_ft": here[4],
                "road_trip_game": road_run[team], "knowable_when": "schedule_derived", "collected_at": stamp,
            })
            past.append((d, home))
    return out, sorted(unknown)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--games", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    rows, unknown = build(args.games)
    if not rows:
        print("no rows built", flush=True)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if args.out.suffix == ".gz" else open
    with opener(args.out, "wt", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"rows={len(rows)} seasons={len({r['season'] for r in rows})} skipped_unknown_teams={unknown} -> {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

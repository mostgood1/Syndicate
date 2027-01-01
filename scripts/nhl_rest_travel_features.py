"""Schedule features for the NHL rest / travel test (plan: .syndicate/findings_2027-01-01_nhl_rebuild_1_rest_travel.md). Known before puck drop; no result is used.
`games.json` = {date: [{id, start, home, away, hs, as_, last}]} from the league's public score feed (regular season only)."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from datetime import datetime, timedelta, timezone

# arena latitude, longitude, standard UTC offset (fixed table, frozen 2027-01-01)
ARENA = {
    "ARI": (33.532, -112.261, -7), "ANA": (33.81, -117.88, -8), "BOS": (42.366, -71.062, -5), "BUF": (42.875, -78.876, -5), "CGY": (51.037, -114.052, -7), "CAR": (35.803, -78.722, -5),
    "CHI": (41.881, -87.674, -6), "COL": (39.749, -105.008, -7), "CBJ": (39.969, -83.006, -5), "DAL": (32.790, -96.810, -6), "DET": (42.341, -83.055, -5),
    "EDM": (53.547, -113.498, -7), "FLA": (26.158, -80.326, -5), "LAK": (34.043, -118.267, -8), "MIN": (44.945, -93.101, -6), "MTL": (45.496, -73.569, -5),
    "NSH": (36.159, -86.779, -6), "NJD": (40.734, -74.171, -5), "NYI": (40.723, -73.591, -5), "NYR": (40.751, -73.994, -5), "OTT": (45.297, -75.927, -5),
    "PHI": (39.901, -75.172, -5), "PIT": (40.439, -79.989, -5), "SJS": (37.333, -121.901, -8), "SEA": (47.622, -122.354, -8), "STL": (38.627, -90.203, -6),
    "TBL": (27.943, -82.452, -5), "TOR": (43.643, -79.379, -5), "UTA": (40.768, -111.901, -7), "VAN": (49.278, -123.109, -8), "VGK": (36.103, -115.178, -8),
    "WSH": (38.898, -77.021, -5), "WPG": (49.893, -97.144, -6)}


def miles(a: str, b: str) -> float:
    (la1, lo1, _), (la2, lo2, _) = ARENA[a], ARENA[b]
    p1, p2 = math.radians(la1), math.radians(la2)
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lo2 - lo1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


def local_date(start_utc: str, home: str):
    t = datetime.fromisoformat(start_utc.replace("Z", "+00:00")).astimezone(timezone.utc)
    return (t + timedelta(hours=ARENA[home][2])).date()


def season_of(day) -> int:
    return day.year if day.month >= 7 else day.year - 1


def build(*games_json: str) -> list[dict]:
    games = []
    for path in games_json:
        raw = json.load(open(path))
        games += [g for day in raw.values() for g in day if g.get("state") in ("OFF", "FINAL") and g.get("hs") is not None]
    for g in games:
        g["day"] = local_date(g["start"], g["home"])
    games.sort(key=lambda g: (g["start"], g["id"]))
    hist = defaultdict(list)          # (team, season) -> [(day, arena_of_game)]: rest and strength restart each season
    gd = defaultdict(list)            # (team, season) -> [goal diff per game so far]
    gt = defaultdict(list)            # (team, season) -> [total goals in its games so far]
    out = []
    for g in games:
        row = {"id": g["id"], "day": str(g["day"]), "home": g["home"], "away": g["away"], "hs": g["hs"], "as": g["as_"], "so": int(g.get("last") == "SO"), "last": g.get("last"), "season": season_of(g["day"])}
        ok = True
        ssn = row["season"]
        for side, team in (("h", g["home"]), ("a", g["away"])):
            h = [x for x in hist[(team, ssn)] if x[0] < g["day"]]
            if not h:
                ok = False
                row[f"{side}_first"] = 1
                continue
            prev_day, prev_arena = h[-1]
            gap = (g["day"] - prev_day).days
            row[f"{side}_b2b"] = int(gap == 1)
            row[f"{side}_rest"] = min(gap, 4)
            row[f"{side}_3in4"] = int(sum(1 for x in h if (g["day"] - x[0]).days <= 3) >= 2)
            row[f"{side}_miles"] = miles(prev_arena, g["home"]) if prev_arena != g["home"] else 0.0
            row[f"{side}_tz"] = ARENA[g["home"]][2] - ARENA[prev_arena][2]
            n = len(gd[(team, ssn)])
            row[f"{side}_n"] = n
            row[f"{side}_gd"] = sum(gd[(team, ssn)]) / n if n else 0.0
            row[f"{side}_gt"] = sum(gt[(team, ssn)]) / n if n else float("nan")
        row["usable"] = int(ok)
        out.append(row)
        hist[(g["home"], ssn)].append((g["day"], g["home"])); hist[(g["away"], ssn)].append((g["day"], g["home"]))
        gd[(g["home"], ssn)].append(g["hs"] - g["as_"]); gd[(g["away"], ssn)].append(g["as_"] - g["hs"])
        gt[(g["home"], ssn)].append(g["hs"] + g["as_"]); gt[(g["away"], ssn)].append(g["hs"] + g["as_"])
    return out

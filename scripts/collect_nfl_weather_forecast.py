"""Snapshot the NWS hourly forecast at kickoff for upcoming outdoor NFL games.

OFF BY DEFAULT and manual. The stored NFL schedule's temp and wind are the ACTUAL weather, known only after the
game; this adds what was FORECAST before it, stamped with when the forecast was issued, so a backtest can use it
honestly. Source: api.weather.gov (US National Weather Service): free, no key, public domain; it asks for an
identifying User-Agent and gentle use. Open-Meteo was considered and not used: its free tier is non-commercial
only, and real-money betting is a grey area under that licence.

    ~/venv/bin/python scripts/collect_nfl_weather_forecast.py --days 8 --out-dir DIR

Needs the nflverse schedule (downloaded here, one file) for who plays where and when. Games in a dome or with a
closed roof are skipped (roof ``dome``/``closed``); ``retractable`` roofs ('open' or 'closed' in the file) are
kept when the file says open, since the roof state is only known on game day. Outdoor stadiums only have a
forecast point; Toronto/London/Munich/etc. games are skipped (NWS covers the US only).
Appends ``<out-dir>/nfl_weather_forecast_<YYYY-MM-DD>.csv``: game_id, gameday, kickoff_et, home_team, stadium,
roof, forecast_issued_at (NWS updateTime), forecast_for (hour used), temp_f, wind_mph, wind_dir, precip_pct,
short_forecast, collected_at, knowable_when (=forecast_issued_at). Pause 1.5 s between requests; stops on 3
consecutive failures.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import time
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

GAMES = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
UA = "research-collector/1.0"
ET = ZoneInfo("America/New_York")
# home team -> (lat, lon), current home stadium (city-level accuracy is enough for a forecast grid)
STADIUMS = {
    "ARI": (33.53, -112.26), "ATL": (33.76, -84.40), "BAL": (39.28, -76.62), "BUF": (42.77, -78.79),
    "CAR": (35.23, -80.85), "CHI": (41.86, -87.62), "CIN": (39.10, -84.52), "CLE": (41.51, -81.70),
    "DAL": (32.75, -97.09), "DEN": (39.74, -105.02), "DET": (42.34, -83.05), "GB": (44.50, -88.06),
    "HOU": (29.68, -95.41), "IND": (39.76, -86.16), "JAX": (30.32, -81.64), "KC": (39.05, -94.48),
    "LA": (33.95, -118.34), "LAC": (33.95, -118.34), "LV": (36.09, -115.18), "MIA": (25.96, -80.24),
    "MIN": (44.97, -93.26), "NE": (42.09, -71.26), "NO": (29.95, -90.08), "NYG": (40.81, -74.07),
    "NYJ": (40.81, -74.07), "PHI": (39.90, -75.17), "PIT": (40.45, -80.02), "SEA": (47.60, -122.33),
    "SF": (37.40, -121.97), "TB": (27.98, -82.50), "TEN": (36.17, -86.77), "WAS": (38.91, -76.86),
}
COLUMNS = ["game_id", "gameday", "kickoff_et", "home_team", "stadium", "roof", "forecast_issued_at", "forecast_for",
           "temp_f", "wind_mph", "wind_dir", "precip_pct", "short_forecast", "collected_at", "knowable_when"]


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/geo+json, text/csv, */*"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def nws_hourly(lat: float, lon: float, pause: float) -> dict:
    """The NWS hourly forecast properties for a point (two requests, each preceded by ``pause`` seconds)."""
    time.sleep(pause)
    point = json.loads(get(f"https://api.weather.gov/points/{lat},{lon}"))["properties"]["forecastHourly"]
    time.sleep(pause)
    return json.loads(get(point))["properties"]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=8)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--pause", type=float, default=1.5)
    args = ap.parse_args()
    today = datetime.now(timezone.utc).date()
    last = today + timedelta(days=args.days)
    rows = csv.DictReader(io.StringIO(get(GAMES).decode("utf-8")))
    games = [g for g in rows if today.isoformat() <= g["gameday"] <= last.isoformat() and g["home_score"] == ""]
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    args.out_dir.mkdir(parents=True, exist_ok=True)
    target = args.out_dir / f"nfl_weather_forecast_{today.isoformat()}.csv"
    new = not target.exists()
    fails = 0
    out = []
    for g in games:
        home = g["home_team"]
        roof = (g.get("roof") or "").lower()
        if roof in ("dome", "closed") or home not in STADIUMS or g.get("location") not in ("Home", ""):
            continue  # indoors, unknown, or a neutral/foreign site (location Neutral)
        lat, lon = STADIUMS[home]
        try:
            fc = nws_hourly(lat, lon, args.pause)
            fails = 0
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
            fails += 1
            print(f"[failed] {g['game_id']}: {exc}", flush=True)
            if fails >= 3:
                print("stopping after 3 consecutive failures", flush=True)
                break
            continue
        hh, mm = (g.get("gametime") or "13:00").split(":")[:2]
        kick = datetime.fromisoformat(f"{g['gameday']}T{int(hh):02d}:{int(mm):02d}:00").replace(tzinfo=ET)
        best = None
        for p in fc.get("periods") or []:
            start = datetime.fromisoformat(p["startTime"])
            if start <= kick < start + timedelta(hours=1):
                best = p
                break
        if best is None:
            continue  # kickoff beyond the forecast window (about 7 days)
        wind = re.search(r"(\d+)(?:\s*to\s*(\d+))?", str(best.get("windSpeed") or ""))
        out.append({
            "game_id": g["game_id"], "gameday": g["gameday"], "kickoff_et": kick.strftime("%Y-%m-%dT%H:%M"),
            "home_team": home, "stadium": g.get("stadium") or "", "roof": roof,
            "forecast_issued_at": fc.get("updateTime") or "", "forecast_for": best["startTime"],
            "temp_f": best.get("temperature"), "wind_mph": (wind.group(2) or wind.group(1)) if wind else "",
            "wind_dir": best.get("windDirection") or "",
            "precip_pct": (best.get("probabilityOfPrecipitation") or {}).get("value"),
            "short_forecast": best.get("shortForecast") or "", "collected_at": stamp,
            "knowable_when": "forecast_issued_at"})
    with target.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerows(out)
    print(f"games_in_window={len(games)} rows={len(out)} -> {target}", flush=True)
    return 1 if fails >= 3 else 0


if __name__ == "__main__":
    raise SystemExit(main())

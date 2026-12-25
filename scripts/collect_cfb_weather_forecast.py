"""Snapshot the NWS hourly forecast at kickoff for upcoming outdoor college football bowls and playoff games.

OFF BY DEFAULT and manual. Same source and rules as ``collect_nfl_weather_forecast.py`` (National Weather Service,
free, no key, generic User-Agent, 1.5 s pauses, stop after 3 failures); the game list and each game's
indoor/outdoor flag come from ESPN's public postseason scoreboard (``seasontype=3``). A venue is skipped when
ESPN marks it indoor (this also skips retractable-roof stadiums, because ESPN files them as indoor) or when it is
not in the coordinate table below (listed in the log so it can be added). US venues only.

    ~/venv/bin/python scripts/collect_cfb_weather_forecast.py --days 8 --out-dir DIR

Appends ``<out-dir>/cfb_weather_forecast_<YYYY-MM-DD>.csv`` with the same weather columns as the NFL file:
event_id, kickoff_utc, matchup, venue, city, forecast_issued_at, forecast_for, temp_f, wind_mph, wind_dir,
precip_pct, short_forecast, collected_at, knowable_when (=forecast_issued_at).
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collect_nfl_weather_forecast as nfl  # noqa: E402

SCOREBOARD = "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?seasontype=3&limit=200"
# ESPN venue name -> (lat, lon); city-level accuracy is enough for a forecast grid. Add a row to cover a venue.
VENUES = {
    "Yankee Stadium": (40.83, -73.93), "Fenway Park": (42.35, -71.10), "Bank of America Stadium": (35.23, -80.85),
    "Hancock Whitney Stadium": (30.69, -88.12), "Mountain America Stadium": (33.43, -111.93),
    "Navy-Marine Corps Memorial Stadium": (38.98, -76.51), "Snapdragon Stadium": (32.78, -117.12),
    "Protective Stadium": (33.51, -86.81), "Camping World Stadium": (28.54, -81.40),
    "EverBank Stadium": (30.32, -81.64), "Nissan Stadium": (36.17, -86.77), "Raymond James Stadium": (27.98, -82.50),
    "Sun Bowl": (31.77, -106.51), "Rose Bowl": (34.16, -118.17), "Gerald J. Ford Stadium": (32.84, -96.78),
    "Casino Del Sol Stadium": (32.23, -110.95), "Simmons Bank Liberty Stadium": (35.12, -89.98),
    "FirstBank Stadium": (36.14, -86.80), "Hard Rock Stadium": (25.96, -80.24),
}
COLUMNS = ["event_id", "kickoff_utc", "matchup", "venue", "city", "forecast_issued_at", "forecast_for", "temp_f",
           "wind_mph", "wind_dir", "precip_pct", "short_forecast", "collected_at", "knowable_when"]


def scoreboard() -> dict:
    req = urllib.request.Request(SCOREBOARD, headers={"User-Agent": nfl.UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read()
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    return json.loads(body)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=8)
    ap.add_argument("--out-dir", required=True, type=Path)
    ap.add_argument("--pause", type=float, default=1.5)
    args = ap.parse_args()
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    horizon = now + timedelta(days=args.days)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    target = args.out_dir / f"cfb_weather_forecast_{now.strftime('%Y-%m-%d')}.csv"
    new = not target.exists()
    rows, fails, unknown = [], 0, []
    for ev in scoreboard().get("events") or []:
        kick = datetime.strptime(ev["date"][:16], "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
        comp = (ev.get("competitions") or [{}])[0]
        venue = comp.get("venue") or {}
        if not (now <= kick <= horizon) or ev["status"]["type"]["name"] != "STATUS_SCHEDULED" or venue.get("indoor"):
            continue
        name = venue.get("fullName") or ""
        if name not in VENUES:
            unknown.append(name)
            continue
        try:
            fc = nfl.nws_hourly(*VENUES[name], args.pause)
            fails = 0
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
            fails += 1
            print(f"[failed] {ev.get('shortName')}: {exc}", flush=True)
            if fails >= 3:
                print("stopping after 3 consecutive failures", flush=True)
                break
            continue
        best = next((p for p in fc.get("periods") or []
                     if datetime.fromisoformat(p["startTime"]) <= kick < datetime.fromisoformat(p["startTime"]) + timedelta(hours=1)), None)
        if best is None:
            continue
        wind = re.search(r"(\d+)(?:\s*to\s*(\d+))?", str(best.get("windSpeed") or ""))
        rows.append({
            "event_id": ev["id"], "kickoff_utc": kick.strftime("%Y-%m-%dT%H:%MZ"), "matchup": ev.get("shortName"),
            "venue": name, "city": (venue.get("address") or {}).get("city") or "",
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
        w.writerows(rows)
    print(f"rows={len(rows)} unknown_outdoor_venues={sorted(set(unknown))} -> {target}", flush=True)
    return 1 if fails >= 3 else 0


if __name__ == "__main__":
    raise SystemExit(main())

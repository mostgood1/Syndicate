"""Snapshot ESPN's public injury list for one or more sports, with the time we looked.

OFF BY DEFAULT and manual: nothing schedules it. One request per sport (default NHL), no key, no account, no
AI. Run it daily (or every few hours) and the snapshots accumulate into a history that can be used honestly:
a row's ``collected_at`` is when WE saw the status, so a backtest may use it only for games that start after it.

    ~/venv/bin/python scripts/collect_espn_injury_snapshot.py --sports nhl,nfl --out-dir DIR

Writes ``<out-dir>/<sport>/espn_injuries_<YYYY-MM-DD>.csv`` (rows append, header written once per file). Columns:

    sport, team, team_abbr, player, athlete_id, position, status, status_abbr, injury_type, detail,
    return_date, espn_status_date (ESPN's own timestamp for that status), collected_at, knowable_when

``knowable_when`` is ``snapshot_at_collected_at``. ESPN returns an empty list for NCAAB and soccer (measured
2026-12-25), so those sports are not offered. Default out-dir: ``<SYNDICATE_DATA_ROOT>/injury_snapshots``.
Pulls are paced (``--pause``, default 2 s) and the script stops on the first non-200 answer.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

URLS = {
    "nhl": "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries",
    "nba": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/injuries",
    "nfl": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/injuries",
    "cfb": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/injuries",
    "wnba": "https://site.api.espn.com/apis/site/v2/sports/basketball/wnba/injuries",
}
COLUMNS = ["sport", "team", "team_abbr", "player", "athlete_id", "position", "status", "status_abbr",
           "injury_type", "detail", "return_date", "espn_status_date", "collected_at", "knowable_when"]
UA = "syndicate-research-collector/1.0"


def fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)


def rows_for(sport: str, payload: dict, collected_at: str) -> list[dict]:
    out = []
    for team in payload.get("injuries") or []:
        for item in team.get("injuries") or []:
            ath = item.get("athlete") or {}
            ath_team = ath.get("team") or {}
            details = item.get("details") or {}
            kind = item.get("type") or {}
            out.append({
                "sport": sport, "team": team.get("displayName") or ath_team.get("displayName") or "",
                "team_abbr": ath_team.get("abbreviation") or "",
                "player": ath.get("displayName") or "", "athlete_id": ath.get("id") or item.get("id") or "",
                "position": (ath.get("position") or {}).get("abbreviation") or "",
                "status": item.get("status") or "", "status_abbr": kind.get("abbreviation") or "",
                "injury_type": details.get("type") or "", "detail": details.get("detail") or item.get("shortComment") or "",
                "return_date": details.get("returnDate") or "", "espn_status_date": item.get("date") or "",
                "collected_at": collected_at, "knowable_when": "snapshot_at_collected_at",
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sports", default="nhl")
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--pause", type=float, default=2.0)
    args = ap.parse_args()
    out_root = Path(args.out_dir) if args.out_dir else Path(os.environ.get("SYNDICATE_DATA_ROOT") or "data") / "injury_snapshots"
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    status = 0
    for i, sport in enumerate(s.strip() for s in args.sports.split(",") if s.strip()):
        if sport not in URLS:
            print(f"unknown sport {sport}; known {sorted(URLS)}", flush=True)
            status = 1
            continue
        if i:
            time.sleep(args.pause)
        try:
            payload = fetch(URLS[sport])
        except (urllib.error.URLError, TimeoutError, ValueError) as exc:
            print(f"[failed] {sport}: {exc}", flush=True)
            return 1  # stop on the first refusal; do not hammer
        rows = rows_for(sport, payload, stamp)
        target = out_root / sport / f"espn_injuries_{now.strftime('%Y-%m-%d')}.csv"
        target.parent.mkdir(parents=True, exist_ok=True)
        new = not target.exists()
        with target.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=COLUMNS)
            if new:
                w.writeheader()
            w.writerows(rows)
        print(f"[ok] {sport} rows={len(rows)} -> {target}", flush=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())

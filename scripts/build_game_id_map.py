#!/usr/bin/env python3
"""One table linking each game's odds-feed event id, its ESPN event id and its Kalshi game milestone id.

Spine = the ESPN scoreboard (teams, start time, status, id). Two more sources are attached by team names and start time:
the odds feed's event ids (read from the live data folder through the read-only login) and Kalshi's public ``milestones``
list (no key). Every attachment carries a ``match_*`` verdict: ``certain`` (both teams agree strongly, start within 40 min,
and no other game competes), ``probable`` (both teams agree but one only loosely, or start 40-120 min apart) or
``uncertain`` (anything else; the id is still shown but should not be trusted). Rows for odds events or Kalshi games with no ESPN
game keep an empty ``espn_id`` and ``match_*`` = ``none``. Nothing is guessed: a pair that scores below the floor stays unmatched.

Run: python scripts/build_game_id_map.py --out game_id_map.csv [--days-back 3 --days-ahead 3] [--offline-dir DIR]
The matching lives in syndicate/features/shared/game_id_map.py (the worker step uses the same code). Output only; it writes nothing to the app. Public endpoints are pulled slowly (2 s apart).
"""
from __future__ import annotations

import argparse
import csv
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from syndicate.features.shared import game_id_map as g

PROD = "/home/mostgood/syndicate-prod/data"


def pull_odds(days: List[str], nfl_week: Optional[int] = None) -> List:
    """The same odds files the worker step reads from the data root, read here through the read-only login."""
    def sh(cmd: str) -> List[str]:
        try:
            return subprocess.run(["ssh", "syndicate-ro", cmd], capture_output=True, text=True, timeout=120, check=True).stdout.splitlines()
        except subprocess.CalledProcessError:
            return []
    out: List = []
    for d in days:
        for sp, rel in (("ncaab", f"ncaab_source/raw_outputs/by_date/{d}/odds_{d}.csv"),
                        ("wncaab", f"wncaab_source/raw_outputs/by_date/{d}/odds_{d}.csv"),
                        ("nhl", f"nhl_source/data/odds/team/date={d}/oddsapi.csv"),
                        ("nba", f"nba_source/data/processed/oddsapi_player_props_{d}.csv")):
            out.append((f"{sp}:{d}", sh(f"cat {PROD}/{rel}")))
    if nfl_week:
        raw = "\n".join(sh(f"cat {PROD}/nfl_source/oddsapi_player_props_2026_wk{nfl_week}_raw.json"))
        try:
            ev = json.loads(raw).get("events", []) if raw else []
        except ValueError:
            ev = []
        out.append(("nfl:json", ["event_id,commence_time,home_team,away_team"] + [
            f"{e['id']},{e['commence_time']},{e['home_team']},{e['away_team']}" for e in ev if e.get("id")]))
    for lg in g.SOCCER:
        out.append((f"soccer:{lg}", sh(f"cat {PROD}/soccer_source/{lg}/api/odds/game_odds_current.csv")))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", required=True)
    ap.add_argument("--days-back", type=int, default=3)
    ap.add_argument("--days-ahead", type=int, default=3)
    ap.add_argument("--nfl-week", type=int, default=16, help="week of nfl_source/oddsapi_player_props_2026_wkNN_raw.json (0 = skip)")
    a = ap.parse_args(argv)
    today = datetime.now(timezone.utc).date()
    days = [(today + timedelta(days=d)).isoformat() for d in range(-a.days_back, a.days_ahead + 1)]
    spine = g.espn_games(days)
    kal = g.kalshi_items(f"{days[0]}T00:00:00Z")
    odds = g.odds_items(pull_odds(days, a.nfl_week))
    rows = g.build(spine, odds, kal)
    with open(a.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=g.COLUMNS)
        w.writeheader()
        w.writerows(rows)
    print(json.dumps({"rows": len(rows), "espn": len(spine), "odds": len(odds), "kalshi": len(kal)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

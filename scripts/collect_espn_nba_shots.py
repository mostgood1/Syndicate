#!/usr/bin/env python3
"""Per-shot court coordinates and wall-clock stamps for finished NBA games, from ESPN's public game summary.

For each game id in a list file (one ESPN event id per line) it fetches ``summary?event=<id>`` (2 s pause), keeps the plays
flagged ``shootingPlay`` with their ``coordinate`` {x, y}, the ESPN ``wallclock`` time of the play, period/clock, team and
shooter, and appends them to ``<out>/nba_espn_shots_<season>.csv``. Resumable: ids in ``<out>/_done.txt`` are skipped.
Stops on 403/429 (never works around a refusal) and after 10 consecutive failures. Off unless run.

ESPN's x runs across the court (0-50) and y along it; (24-25, 0) is the rim at the offensive end for the shooting team, so
it is NOT the NBA stats coordinate system and the two must not be mixed without a mapping.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={}"
COLS = ["game_id", "play_id", "seq", "period", "clock", "wallclock", "team_id", "shooter_id", "type", "scoring",
        "points_attempted", "score_value", "x", "y", "home_score", "away_score"]


def shots_from_summary(game_id: str, doc: dict) -> list:
    rows = []
    for p in doc.get("plays", []) or []:
        if not p.get("shootingPlay"):
            continue
        c = p.get("coordinate") or {}
        parts = p.get("participants") or []
        rows.append({"game_id": game_id, "play_id": p.get("id"), "seq": p.get("sequenceNumber"),
                     "period": (p.get("period") or {}).get("number"), "clock": (p.get("clock") or {}).get("displayValue"),
                     "wallclock": p.get("wallclock"), "team_id": (p.get("team") or {}).get("id"),
                     "shooter_id": ((parts[0] if parts else {}).get("athlete") or {}).get("id"),
                     "type": (p.get("type") or {}).get("text"), "scoring": bool(p.get("scoringPlay")),
                     "points_attempted": p.get("pointsAttempted"), "score_value": p.get("scoreValue"),
                     "x": c.get("x"), "y": c.get("y"), "home_score": p.get("homeScore"), "away_score": p.get("awayScore")})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ids", required=True, help="file with one ESPN event id per line")
    ap.add_argument("--out", required=True)
    ap.add_argument("--season", required=True, help="label used in the output file name, e.g. 2026_27")
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    done_p = out / "_done.txt"
    done = set(done_p.read_text().split()) if done_p.exists() else set()
    ids = [i for i in Path(a.ids).read_text().split() if i not in done]
    csv_p = out / f"nba_espn_shots_{a.season}.csv"
    fresh = not csv_p.exists()
    fails = 0
    with csv_p.open("a", newline="") as fh, done_p.open("a") as dh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if fresh:
            w.writeheader()
        for gid in ids:
            try:
                req = urllib.request.Request(URL.format(gid), headers={"User-Agent": "research-collector/1.0"})
                doc = json.load(urllib.request.urlopen(req, timeout=60))
            except urllib.error.HTTPError as exc:
                if exc.code in (403, 429):
                    print(f"refused {exc.code}; stopping", flush=True)
                    return 2
                fails += 1
                doc = None
            except (OSError, ValueError):
                fails += 1
                doc = None
            if doc is None:
                if fails >= 10:
                    print("10 failures in a row; stopping", flush=True)
                    return 1
                time.sleep(2)
                continue
            fails = 0
            w.writerows(shots_from_summary(gid, doc))
            fh.flush()
            dh.write(gid + "\n")
            dh.flush()
            time.sleep(2)
    print("done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Write the Most Likely page's candidate files from the saved book grids, outside the web app and the workers.

Run it by hand or from a schedule under the owner's own login. It reads ONE sport's grid at a time, writes only
`<data_root>/most_likely/<sport>_<date>.json` (temp file, then rename), and calls no outside service.

It skips a sport when: another run still holds the lock; the candidate file is already newer than the grid; or free memory is low.

    python scripts/refresh_most_likely_candidates.py --sports nba,nfl --dates today,tomorrow
Prints one JSON line per sport: candidates, seconds, peak memory (MB), or the skip reason.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import resource
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

MIN_FREE_MB = 1500


def free_mb() -> float:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return 1e9


def dates_of(spec: str) -> list[str]:
    now = datetime.now(ZoneInfo("America/Chicago"))
    m = {"yesterday": -1, "today": 0, "tomorrow": 1}
    return [(now + timedelta(days=m[x])).strftime("%Y-%m-%d") if x in m else x for x in spec.split(",") if x]


def run_one(sport: str, date_str: str, *, min_free_mb: float = MIN_FREE_MB) -> dict:
    from syndicate.features.shared import most_likely as ml
    from syndicate.features.scenario import saved_pulls as SP
    from syndicate.features.shared.book_grid_artifact import book_grid_artifact_path, read_book_grid_artifact

    gp = book_grid_artifact_path(sport, date_str)
    if not gp.exists():
        return {"sport": sport, "date": date_str, "skipped": "no grid"}
    cp = ml.candidates_path(sport, date_str)
    if cp.exists() and cp.stat().st_mtime >= gp.stat().st_mtime:
        return {"sport": sport, "date": date_str, "skipped": "candidate file is newer than the grid"}
    if free_mb() < min_free_mb:
        return {"sport": sport, "date": date_str, "skipped": f"low memory ({free_mb():.0f} MB free)"}
    t0 = time.time()
    grid = read_book_grid_artifact(sport, date_str)
    rows = [r for r in (grid or {}).get("rows") or [] if isinstance(r, dict)]
    del grid
    cands = ml.build_candidates(rows, sport)
    del rows
    saved = {}
    try:      # display only: a prop with no grid price gets the latest saved DraftKings/Fanatics pull (<= 90 min old, before kickoff), stamped with its capture time
        saved = SP.overlay(cands, SP.read_saved_pulls(sport, date_str) + SP.read_book_quotes(sport, date_str))
    except Exception as exc:  # noqa: BLE001  never stops the file being written
        saved = {"error": f"{type(exc).__name__}: {exc}"[:120]}
    ml.write_candidates(cands, sport, date_str)
    td = None
    try:      # anytime touchdown prices for Ask (a price only: no tested chance exists for it); its own small file, so the candidate file is unchanged
        td_rows = SP.anytime_rows(SP.read_anytime_td(sport, date_str), cands) if sport == "nfl" else []
        if sport == "nfl":
            SP.write_anytime(td_rows, sport, date_str)
        td = len(td_rows)
    except Exception as exc:  # noqa: BLE001
        td = f"error {type(exc).__name__}: {exc}"[:120]
    return {"sport": sport, "date": date_str, "candidates": len(cands), "saved_pulls": saved, "anytime_td_rows": td, "seconds": round(time.time() - t0, 2),
            "peak_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sports", default="nba,nfl,nhl,ncaab,wnba,mlb,ncaaf")
    ap.add_argument("--dates", default="today,tomorrow")
    ap.add_argument("--min-free-mb", type=float, default=MIN_FREE_MB)
    a = ap.parse_args(argv)
    from syndicate.features.shared.refresh_state_store import data_root

    lock_dir = data_root() / "most_likely"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock = open(lock_dir / ".refresh.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(json.dumps({"skipped": "a previous run is still going"}))
        return 0
    for sport in [x.strip().lower() for x in a.sports.split(",") if x.strip()]:
        for d in dates_of(a.dates):
            try:
                print(json.dumps(run_one(sport, d, min_free_mb=a.min_free_mb)), flush=True)
            except Exception as exc:  # one bad grid never stops the others
                print(json.dumps({"sport": sport, "date": d, "error": f"{type(exc).__name__}: {exc}"[:160]}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

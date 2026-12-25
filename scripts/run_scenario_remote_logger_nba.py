"""Laptop-side logger for NBA scenario views (all of a day's games), touching nothing on the live app.

Quotes: `ssh syndicate-ro cat <nba in-play grid for the ET date>` (read-only login) once a minute, copied into --out/dataroot so the
normal board code reads it. State and pregame total: ESPN public endpoints (worker-side code path, fetch_tonight=True). Writes only
under --out: views_nba_<date>.jsonl (graded later), state_nba_<date>.jsonl (every live game's score/clock each tick) and a
snapshot of the board. Stops after --max-hours, or once the day's games are all final.

    ~/venv/bin/python scripts/run_scenario_remote_logger_nba.py --out ~/scenario_run_nba --index nba_similar_index.json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
GRID_DIR = "/home/mostgood/syndicate-prod/data/nba_source/data/book_grid"


def et_date(offset_h: float = 0.0) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=5) + timedelta(hours=offset_h)).strftime("%Y-%m-%d")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True); ap.add_argument("--index", required=True); ap.add_argument("--every", type=float, default=60.0)
    ap.add_argument("--max-hours", type=float, default=30.0); ap.add_argument("--day", default=None)
    a = ap.parse_args(argv)
    out = Path(a.out).expanduser(); root = out / "dataroot"
    (root / "scenario").mkdir(parents=True, exist_ok=True)
    (root / "nba_source" / "data" / "book_grid").mkdir(parents=True, exist_ok=True)
    shutil.copy(Path(a.index).expanduser(), root / "scenario" / "nba_similar_index.json")
    os.environ["SYNDICATE_DATA_ROOT"] = str(root)
    from syndicate.features.scenario.board import build_board, view_rows
    from syndicate.features.scenario.sources import live_sources
    last: dict = {}
    t_end = time.time() + a.max_hours * 3600
    while time.time() < t_end:
        t0 = time.time()
        day = a.day or et_date()
        try:
            r = subprocess.run(["ssh", "-n", "syndicate-ro", f"cat {GRID_DIR}/book_grid_inplay_{day}.json"], capture_output=True, timeout=60)
            if r.returncode == 0 and r.stdout:
                (root / "nba_source" / "data" / "book_grid" / f"book_grid_inplay_{day}.json").write_bytes(r.stdout)
                board = build_board(live_sources("nba", fetch_tonight=True), "nba")
                rows = view_rows(board, last)
                with open(out / f"views_nba_{day}.jsonl", "a", encoding="utf-8") as fh:
                    for x in rows:
                        fh.write(json.dumps(x, separators=(",", ":"), default=str) + "\n")
                live = [g for g in board["games"] if g["status"] == "live"]
                with open(out / f"state_nba_{day}.jsonl", "a", encoding="utf-8") as fh:
                    for g in board["games"]:
                        su = g.get("state_used") or {}
                        fh.write(json.dumps({"ts": time.time(), "event_id": g["event_id"], "home": g["home"], "away": g["away"], "status": g["status"], "period": su.get("period"),
                                             "clock_seconds": su.get("clock_seconds"), "home_pts": su.get("home_pts"), "away_pts": su.get("away_pts"),
                                             "final": g.get("final")}) + "\n")
                (out / "snapshot_nba.json").write_text(json.dumps(board, separators=(",", ":"), default=str))
                print(f"LOGGER nba day={day} games={len(board['games'])} live={len(live)} logged={len(rows)} build_s={time.time() - t0:.1f}", flush=True)
            else:
                print("LOGGER no grid this tick", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"LOGGER error {type(exc).__name__}: {exc}", flush=True)
        time.sleep(max(1.0, a.every - (time.time() - t0)))
    return 0


if __name__ == "__main__":
    sys.exit(main())

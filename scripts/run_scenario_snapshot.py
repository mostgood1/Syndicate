"""Scenario snapshot worker: builds every game's whole-game view and writes ONE small file the page reads.

    ~/venv/bin/python scripts/run_scenario_snapshot.py --once                       # live sources
    ~/venv/bin/python scripts/run_scenario_snapshot.py --loop --interval 30         # keep it fresh
    ~/venv/bin/python scripts/run_scenario_snapshot.py --once --replay FIXTURE.json  # recorded inputs

Default off: nothing starts this on the fleet; loading it is the user's call. It never calls a sportsbook or an
odds API: it reads the in-play grid the live-odds worker already wrote, ESPN's public game state through the
app's own reader (one scoreboard read per tick), and the nflverse schedule file.
Prints per-tick wall time and peak RSS so its cost is measured, not guessed.
"""
from __future__ import annotations

import argparse
import json
import os
import resource
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


_LAST_LOGGED: dict = {}


def tick(sport: str, replay: str | None) -> dict:
    from syndicate.features.scenario.board import build_board
    from syndicate.features.scenario.sources import live_sources, replay_sources
    from syndicate.features.shared.refresh_state_store import data_root
    t0 = time.time()
    src = replay_sources(replay, sport) if replay else live_sources(sport, fetch_tonight=True)
    board = build_board(src, sport)
    board["source"] = "replay" if replay else "live"
    board["build_seconds"] = round(time.time() - t0, 3)
    out = Path(data_root()) / "scenario"
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / f"snapshot_{sport}.json.tmp"
    tmp.write_text(json.dumps(board, separators=(",", ":"), default=str))
    os.replace(tmp, out / f"snapshot_{sport}.json")
    from syndicate.features.scenario.board import view_rows
    for g in board.get("games", []):
        raw = (g.get("tonight") or {}).get("raw")
        if raw:
            with open(out / f"tonight_{g['event_id']}.jsonl", "a", encoding="utf-8") as fh:
                fh.write(json.dumps(raw, separators=(",", ":")) + "\n")
    rows = view_rows(board, _LAST_LOGGED)
    if rows:
        day = time.strftime("%Y-%m-%d", time.gmtime(board["built_at"]))
        with open(out / f"views_{sport}_{day}.jsonl", "a", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, separators=(",", ":"), default=str) + "\n")
    size = (out / f"snapshot_{sport}.json").stat().st_size
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    print(f"SCENARIO_SNAPSHOT sport={sport} games={len(board['games'])} build_s={board['build_seconds']} bytes={size} peak_rss_mb={rss:.0f}", flush=True)
    return board


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sport", default="nfl")
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--interval", type=float, default=30.0)
    ap.add_argument("--replay")
    a = ap.parse_args(argv)
    if not (a.once or a.loop):
        ap.error("pass --once or --loop")
    while True:
        try:
            tick(a.sport, a.replay)
        except Exception as exc:  # noqa: BLE001
            print(f"SCENARIO_SNAPSHOT_FAILED {type(exc).__name__}: {exc}", flush=True)
            if a.once:
                return 1
        if a.once:
            return 0
        time.sleep(a.interval)


if __name__ == "__main__":
    sys.exit(main())

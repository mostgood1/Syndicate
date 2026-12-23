#!/usr/bin/env python3
"""Plain check: which live soccer games have ledger rows but no sim, and why.

Read-only and light: it reads today's soccer live_gameline_ledger plus the tail
of the live-odds-worker log.  Run it where the fleet disk is mounted (inside
WSL), or pass --data-root / --log.

A game counts as "no sim" when it has live rows in the last --window minutes
and none of them carry a model probability.  The usual cause is the
`SOCCER_LENS_HOST_RESERVE granted=False` / `reason=low_headroom` guard in the
live lens tick (host memory), which the script reports from the log.

Exit 0 = every live game is simmed, 1 = at least one is not.  Never writes.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

LOG_TAIL_BYTES = 3_000_000


def _root(arg: str | None) -> Path:
    return Path(arg or os.environ.get("SYNDICATE_DATA_ROOT") or Path.home() / "syndicate-prod" / "data")


def games_without_sim(ledger: Path, now: dt.datetime, window_min: int):
    cutoff = now - dt.timedelta(minutes=window_min)
    seen = defaultdict(lambda: {"rows": 0, "modelled": 0, "last": None})
    with ledger.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
                ts = dt.datetime.fromisoformat(row["recorded_at"])
            except (ValueError, KeyError):
                continue
            if ts < cutoff or row.get("game_state") != "live":
                continue
            g = seen[f"{row.get('away_team')} @ {row.get('home_team')}"]
            g["rows"] += 1
            g["modelled"] += row.get("model_prob_raw") is not None
            g["last"] = max(filter(None, [g["last"], ts]))
    return {k: v for k, v in seen.items() if v["modelled"] == 0}


def latest_guard_reason(log: Path) -> str | None:
    if not log.exists():
        return None
    size = log.stat().st_size
    with log.open("rb") as fh:
        fh.seek(max(0, size - LOG_TAIL_BYTES))
        tail = fh.read().decode("utf-8", "replace").splitlines()
    for line in reversed(tail):
        if "sport=soccer ok=False" in line:
            return line[:400]
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data-root")
    ap.add_argument("--log")
    ap.add_argument("--window", type=int, default=30, help="minutes of ledger to read")
    a = ap.parse_args()
    now = dt.datetime.now(dt.timezone.utc)
    ledger = _root(a.data_root) / "soccer_source" / "data" / "live_gameline_ledger" / f"live_gameline_ledger_{now:%Y-%m-%d}.jsonl"
    if not ledger.exists():
        print(f"no ledger at {ledger}")
        return 2
    bad = games_without_sim(ledger, now, a.window)
    if not bad:
        print(f"OK: every live soccer game in the last {a.window} min has a model probability")
        return 0
    print(f"NO SIM ({len(bad)} games, last {a.window} min):")
    for name, v in sorted(bad.items()):
        print(f"  {name}: {v['rows']} rows, 0 modelled, last {v['last']:%H:%M:%S}Z")
    log = Path(a.log) if a.log else Path.home() / "syndicate-prod" / "logs" / "live-odds-worker.log"
    print("latest soccer lens refusal:", latest_guard_reason(log) or "none found in log tail")
    return 1


if __name__ == "__main__":
    sys.exit(main())

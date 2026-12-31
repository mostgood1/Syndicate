#!/usr/bin/env python3
"""The funnel's counts and lists as a SEPARATE JOB (not a worker). DEFAULT OFF; writes only `<data root>/signal_score/{counts,top,graded}.json` and `games/`.

Why a job: wiring the lists into the refresh-worker is a worker restart (PR 490's path). This runs from a crontab, nice'd, reads the population day files and (when
`signal_score/live_chance_switch.json` is {"on": true}) the live game-line ledgers, and calls the same `refresh_counts` the worker would, with its two switches turned on INSIDE THIS PROCESS
only. It touches no worker, no order path and no live env.

    # every 5 minutes
    */5 * * * * nice -n 19 ~/venv/bin/python scripts/run_signal_score_job.py --data-root ~/syndicate-prod/data --reports-root ~/syndicate-prod/data/reports

Switch: `<data root>/signal_score/job_switch.json` {"on": true} (or SYNDICATE_SIGNAL_SCORE_JOB=on). Off: one line, exit 0, nothing written.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def _switch(root: Path, name: str, env: str) -> bool:
    if str(os.environ.get(env) or "").strip().lower() in {"1", "true", "on", "yes"}:
        return True
    try:
        d = json.loads((root / "signal_score" / name).read_text(encoding="utf-8"))
        return bool(isinstance(d, dict) and d.get("on"))
    except (OSError, ValueError):
        return False


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--reports-root", default=None)
    ap.add_argument("--date", default=None, help="UTC day to count (default today)")
    a = ap.parse_args(argv)
    root = Path(a.data_root).expanduser()
    if not _switch(root, "job_switch.json", "SYNDICATE_SIGNAL_SCORE_JOB"):
        print("signal_score_job: switch off, nothing written", flush=True)
        return 0
    now = datetime.now(timezone.utc)
    date = a.date or now.strftime("%Y-%m-%d")
    os.environ["SYNDICATE_SIGNAL_SCORE_WRITE"] = "on"       # this process only
    os.environ["SYNDICATE_SIGNAL_SCORE_LISTS"] = "on"
    from syndicate.features.shared import live_college_chance as lcc
    from syndicate.features.shared import signal_score_counts as ssc

    lookup = None
    if _switch(root, "live_chance_switch.json", lcc.ENV_FLAG):
        lookup = lcc.lookup_from(lcc.load_latest(root, date))
    out = ssc.refresh_counts(date, now=now, reports_root=a.reports_root, data_root=root, live_chance=lookup)
    print(f"signal_score_job: {json.dumps({k: v for k, v in out.items() if k != 'totals'}, default=str)}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

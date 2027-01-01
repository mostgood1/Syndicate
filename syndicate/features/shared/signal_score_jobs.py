"""The funnel's two writers as ONE importable module, so a load bundle (syndicate/ files only) carries them. Run from the fleet checkout, nice'd, from cron:

    cd ~/Syndicate && nice -n 19 python -m syndicate.features.shared.signal_score_jobs rules --data-root <data> --passes 5 --every 10
    cd ~/Syndicate && nice -n 19 python -m syndicate.features.shared.signal_score_jobs lists --data-root <data> --reports-root <data>/reports

`scripts/run_signal_score_rules.py` and `scripts/run_signal_score_job.py` are thin shims over these. Both are DEFAULT OFF (switch files) and write one small file set atomically;
they import no worker, router or order path.

--- rules ---
Write `<data root>/signal_score/rules.json`: the live blowout-under rules as Watch / Opportunity / Place rows. A SEPARATE JOB, not a worker.

Runs from a crontab (nice'd), reads only the live box and lines files under `<data root>/scenario/` (the same ones the Ask page reads), calls the same `blowout.flag`, writes one
small file atomically. It never imports a worker, a router or an order path, so there is no restart and no betting path. DEFAULT OFF: it writes only when
`<data root>/signal_score/rules_switch.json` is {"on": true} (or SYNDICATE_SIGNAL_SCORE_RULES=on); otherwise it prints one line and exits 0.

    # every minute, five passes ten seconds apart (a quote has to be under 60 s old to count)
    * * * * * nice -n 19 ~/venv/bin/python scripts/run_signal_score_rules.py --data-root ~/syndicate-prod/data --passes 5 --every 10

--- lists ---
The funnel's counts and lists as a SEPARATE JOB (not a worker). DEFAULT OFF; writes only `<data root>/signal_score/{counts,top,graded}.json` and `games/`.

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
import time
from datetime import datetime, timezone
from pathlib import Path


def _switch(root: Path, name: str, env: str) -> bool:
    if str(os.environ.get(env) or "").strip().lower() in {"1", "true", "on", "yes"}:
        return True
    try:
        d = json.loads((root / "signal_score" / name).read_text(encoding="utf-8"))
        return bool(isinstance(d, dict) and d.get("on"))
    except (OSError, ValueError):
        return False


def rules_main(argv=None) -> int:
    from syndicate.features.shared import signal_score_rules as ssr
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--every", type=float, default=10.0)
    ap.add_argument("--force", action="store_true", help="write even when the switch is off (tests, a one-off look)")
    a = ap.parse_args(argv)
    root = Path(a.data_root).expanduser()
    for i in range(max(1, a.passes)):
        if not (a.force or ssr.rules_enabled(root)):
            print("signal_score_rules: switch off, nothing written", flush=True)
            return 0
        try:
            doc = ssr.build(root)
            path = ssr.write(root, doc)
            c = doc["counts"]
            print(f"signal_score_rules: watch {c['watch']} opportunity {c['opportunity']} place {c['place']} of {c['games_checked']} live games -> {path}", flush=True)
        except Exception as exc:  # a failed pass never leaves a half file (the write is atomic) and never stops the next pass
            print(f"signal_score_rules: pass failed {type(exc).__name__}: {exc}", flush=True)
        if i + 1 < a.passes:
            time.sleep(max(1.0, a.every))
    return 0


def default_day(now: datetime) -> str:
    """The board day the lists job counts when `--date` is not given. Population files are named by the CENTRAL board day, and UTC runs a day ahead
    from 6 PM CT (5:59 PM CT on 12-31 is 23:59Z on 12-31, but 6:01 PM CT is already 00:01Z on 01-01 and its files hold tomorrow's board)."""
    from syndicate.features.shared.game_time import slate_today
    return slate_today(now).isoformat()


def lists_main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", required=True)
    ap.add_argument("--reports-root", default=None)
    ap.add_argument("--date", default=None, help="board day to count, Central (default: today in America/Chicago)")
    a = ap.parse_args(argv)
    root = Path(a.data_root).expanduser()
    if not _switch(root, "job_switch.json", "SYNDICATE_SIGNAL_SCORE_JOB"):
        print("signal_score_job: switch off, nothing written", flush=True)
        return 0
    now = datetime.now(timezone.utc)
    date = a.date or default_day(now)
    os.environ["SYNDICATE_SIGNAL_SCORE_WRITE"] = "on"       # this process only
    os.environ["SYNDICATE_SIGNAL_SCORE_LISTS"] = "on"
    from syndicate.features.shared import live_college_chance as lcc
    from syndicate.features.shared import signal_score_counts as ssc

    lookup = None
    if _switch(root, "live_chance_switch.json", lcc.ENV_FLAG):
        lookup = lcc.lookup_from(lcc.load_latest(root, date))
    out = ssc.refresh_counts(date, now=now, reports_root=a.reports_root, data_root=root, live_chance=lookup)
    print(f"signal_score_job: {json.dumps({k: v for k, v in out.items() if k != 'totals'}, default=str)}", flush=True)
    from syndicate.features.shared import funnel_stage_counts as fsc
    print(f"signal_score_job: funnel {json.dumps(fsc.refresh(root, date, now), default=str)}", flush=True)     # the gate's own stages; off unless its switch file is on
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("rules", "lists"):
        print("usage: signal_score_jobs rules|lists [options]", file=sys.stderr)
        return 2
    return (rules_main if argv[0] == "rules" else lists_main)(argv[1:])


if __name__ == "__main__":
    sys.exit(main())

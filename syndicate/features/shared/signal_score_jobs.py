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


def lists_main(argv=None) -> int:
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
    reasons = None
    if _switch(root, "sport_reasons_switch.json", "SYNDICATE_SIGNAL_SCORE_SPORT_REASONS"):
        from syndicate.features.shared import college_reasons as cr

        from syndicate.features.shared import nba_reasons as nr
        from syndicate.features.shared import nhl_reasons as hr

        from syndicate.features.shared import nfl_reasons as fr

        by_sport = {"nba": nr.lookup(nr.Context(root, date)), "nhl": hr.lookup(hr.Context(root, date)), "nfl": fr.lookup(fr.Context(root, date))}
        college = cr.lookup(cr.Context(root, date))
        reasons = lambda rec: by_sport[rec["sport"]](rec) if rec.get("sport") in by_sport else college(rec)   # noqa: E731
    out = ssc.refresh_counts(date, now=now, reports_root=a.reports_root, data_root=root, live_chance=lookup, reasons=reasons)
    print(f"signal_score_job: {json.dumps({k: v for k, v in out.items() if k != 'totals'}, default=str)}", flush=True)
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in ("rules", "lists"):
        print("usage: signal_score_jobs rules|lists [options]", file=sys.stderr)
        return 2
    return (rules_main if argv[0] == "rules" else lists_main)(argv[1:])


if __name__ == "__main__":
    sys.exit(main())

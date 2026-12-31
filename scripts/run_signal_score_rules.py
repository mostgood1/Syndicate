#!/usr/bin/env python3
"""Write `<data root>/signal_score/rules.json`: the live blowout-under rules as Watch / Opportunity / Place rows. A SEPARATE JOB, not a worker.

Runs from a crontab (nice'd), reads only the live box and lines files under `<data root>/scenario/` (the same ones the Ask page reads), calls the same `blowout.flag`, writes one
small file atomically. It never imports a worker, a router or an order path, so there is no restart and no betting path. DEFAULT OFF: it writes only when
`<data root>/signal_score/rules_switch.json` is {"on": true} (or SYNDICATE_SIGNAL_SCORE_RULES=on); otherwise it prints one line and exits 0.

    # every minute, five passes ten seconds apart (a quote has to be under 60 s old to count)
    * * * * * nice -n 19 ~/venv/bin/python scripts/run_signal_score_rules.py --data-root ~/syndicate-prod/data --passes 5 --every 10
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from syndicate.features.shared import signal_score_rules as ssr  # noqa: E402


def main(argv=None) -> int:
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


if __name__ == "__main__":
    sys.exit(main())

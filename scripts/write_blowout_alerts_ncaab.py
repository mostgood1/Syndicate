#!/usr/bin/env python3
"""Fire and grade the men's blowout-under alerts (syndicate/features/scenario/blowout_alerts.py). Reads the two small files the college writers keep fresh; no network, no book, no model.
Default off: does nothing unless <data root>/scenario/blowout_alerts.json says {"on": true}. Run from the repo checkout:
    cd ~/Syndicate && PYTHONPATH=. python scripts/write_blowout_alerts_ncaab.py --loop 15      (until stopped; one pass: --once)
Nothing starts it by itself."""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=float, default=15.0)
    ap.add_argument("--root", default=os.environ.get("SYNDICATE_DATA_ROOT") or "")
    a = ap.parse_args()
    from syndicate.features.scenario import blowout_alerts as BA
    from syndicate.features.shared.refresh_state_store import data_root
    root = a.root or data_root()
    sig = BA.code_signature()
    me = Path(__file__).resolve()
    sig[str(me)] = (me.stat().st_mtime_ns, me.stat().st_size)       # this script itself, replaced by a later sitting, counts too
    while True:
        try:
            r = BA.update(root)
            if r.get("fired") or r.get("graded"):
                print(f"BLOWOUT_ALERTS fired={r['fired']} graded={r['graded']}", flush=True)
        except Exception as exc:  # noqa: BLE001
            print(f"BLOWOUT_ALERTS_FAILED {type(exc).__name__}: {exc}", flush=True)
        if a.once:
            return 0
        changed = BA.code_changed(sig)
        if changed:      # a load replaced code this loop already imported: leave cleanly, the schedule starts it again within 5 minutes with the new code
            print(f"BLOWOUT_ALERTS_RESTART code changed on disk: {', '.join(Path(f).name for f in changed[:6])}", flush=True)
            return 0
        time.sleep(max(5.0, a.loop))


if __name__ == "__main__":
    raise SystemExit(main())

"""Run the live feed writer for NFL and NBA (syndicate/features/live_feed/feed.py). Off unless SYNDICATE_LIVE_FEED_WRITER=1. One process, no heavy work:
one Kalshi batch request every 2 s (all live games of all sports in it), one scoreboard call every 5 s, one game list per sport every 5 min.

  SYNDICATE_LIVE_FEED_WRITER=1 python scripts/run_live_feed_writer.py [--sports nfl,nba] [--seconds N]
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.live_feed import feed  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sports", default="nfl,nba")
    ap.add_argument("--record", default="", help="append every change the writer fetched or wrote to this jsonl file (for timing tests; replaces a second poller)")
    ap.add_argument("--seconds", type=float, default=0.0, help="stop after this long (0 = run until killed)")
    a = ap.parse_args(argv)
    if not feed.enabled():
        print("live feed writer is off (set SYNDICATE_LIVE_FEED_WRITER=1)", flush=True)
        return 0
    from syndicate.features.shared.refresh_state_store import data_root
    shared = feed.KalshiShared(feed.Http(), time.time)
    writers = [feed.Writer(s.strip(), data_root(), record=Path(a.record) if a.record else None, shared=shared) for s in a.sports.split(",") if s.strip() in feed.PATH]
    end = time.time() + a.seconds if a.seconds else None
    print(f"LIVE_FEED started sports={[w.sport for w in writers]}", flush=True)
    while end is None or time.time() < end:
        for w in writers:
            w.step()
        time.sleep(0.25)
    return 0


if __name__ == "__main__":
    sys.exit(main())

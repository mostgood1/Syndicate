"""Run the live feed writer (syndicate/features/live_feed/feed.py). Off unless SYNDICATE_LIVE_FEED_WRITER=1. One process, no heavy work:
one Kalshi batch request every 2 s (all live games of all sports in it), one scoreboard call per sport every 5-10 s while a game is live
(a minute when none is), one game list per sport every 5 min.

  SYNDICATE_LIVE_FEED_WRITER=1 python scripts/run_live_feed_writer.py [--sports nba,nfl,ncaamb] [--seconds N] [--record FILE] [--supervise]

College sports need the game id map matcher (syndicate/features/shared/game_id_map.py, PR 492) or SYNDICATE_GAME_ID_MAP_MODULE=<path to that file>.
--supervise: run the writer as a child process; when it exits (crash, kill, error) log `LIVE_FEED writer_exited rc=... after=...s` and start it again
(at most 6 starts in 10 minutes, then stop with a log line). A heartbeat file `<data_root>/live/writer_heartbeat.json` is rewritten every 10 s, so a
dead writer shows as a stale file even when the supervisor itself was killed.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.live_feed import feed  # noqa: E402

DEFAULT_SPORTS = "nba,nfl,ncaamb"     # women's college basketball (no live data on Kalshi in the 12-28 test) and college football (ESPN was first) stay on ESPN; pass --sports to turn them on


def _heartbeat(root: Path, started: float, writers) -> None:
    try:
        p = root / "live" / "writer_heartbeat.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "started_at": started, "at": time.time(), "sports": [w.sport for w in writers],
                                   "kalshi_errors_in_a_row": writers[0].shared.errors if writers else 0, "kalshi_cooldown_s": writers[0].shared.cool if writers else 0}), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def run(a) -> int:
    from syndicate.features.shared.refresh_state_store import data_root
    root = data_root()
    shared = feed.KalshiShared(feed.Http(), time.time)
    writers = [feed.Writer(s.strip(), root, record=Path(a.record) if a.record else None, shared=shared) for s in a.sports.split(",") if s.strip() in feed.PATH]
    end = time.time() + a.seconds if a.seconds else None
    started, last_hb = time.time(), 0.0
    signal.signal(signal.SIGTERM, lambda *_: (print("LIVE_FEED sigterm, exiting", flush=True), sys.exit(0)))
    print(f"LIVE_FEED started sports={[w.sport for w in writers]} pid={os.getpid()}", flush=True)
    fails = 0
    while end is None or time.time() < end:
        for w in writers:
            try:
                w.step()
            except Exception as exc:  # noqa: BLE001 -- one sport's bug must not stop the others
                fails += 1
                print(f"LIVE_FEED step_failed sport={w.sport} {type(exc).__name__}: {str(exc)[:200]} n={fails}", flush=True)
                time.sleep(min(30.0, fails))
        if time.time() - last_hb >= 10:
            last_hb = time.time()
            _heartbeat(root, started, writers)
        time.sleep(0.25)
    return 0


def supervise(argv: list[str]) -> int:
    starts: list[float] = []
    while True:
        starts = [t for t in starts if time.time() - t < 600]
        if len(starts) >= 6:
            print("LIVE_FEED supervisor_giving_up 6 starts in 10 minutes", flush=True)
            return 1
        starts.append(time.time())
        t0 = time.time()
        rc = subprocess.call([sys.executable, str(Path(__file__).resolve())] + [x for x in argv if x != "--supervise"])
        print(f"LIVE_FEED writer_exited rc={rc} after={time.time() - t0:.0f}s at={time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}", flush=True)
        if rc == 0 and "--seconds" in argv:
            return 0
        time.sleep(10)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser()
    ap.add_argument("--sports", default=DEFAULT_SPORTS)
    ap.add_argument("--record", default="", help="append every change the writer fetched or wrote to this jsonl file (for timing tests; replaces a second poller)")
    ap.add_argument("--seconds", type=float, default=0.0, help="stop after this long (0 = run until killed)")
    ap.add_argument("--supervise", action="store_true")
    a = ap.parse_args(argv)
    if not feed.enabled():
        print("live feed writer is off (set SYNDICATE_LIVE_FEED_WRITER=1)", flush=True)
        return 0
    if a.supervise:
        return supervise(argv)
    return run(a)


if __name__ == "__main__":
    sys.exit(main())

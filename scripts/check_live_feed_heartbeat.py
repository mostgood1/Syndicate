"""Dead-man check for the live feed writer (syndicate/features/live_feed/feed.py). Read-only, no network.

  python scripts/check_live_feed_heartbeat.py [--json]      exit 0 healthy, 1 warn, 2 fail (writer dead)

Hook it into the fleet's watchdog (scripts/local_watchdog.py) as one more check once the writer is loaded; see docs/ai_context/live_feed_operations.md.
Does nothing (exit 0, says so) while SYNDICATE_LIVE_FEED_WRITER is off, so a default-off checkout never alerts.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.live_feed import feed  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    if not feed.enabled():
        print("live feed writer is off (SYNDICATE_LIVE_FEED_WRITER unset): nothing to check")
        return 0
    from syndicate.features.shared.refresh_state_store import data_root
    findings = feed.deadman(data_root())
    if a.json:
        print(json.dumps({"ok": not findings, "findings": findings}))
    else:
        for f in findings:
            print(f"{f['severity'].upper()} {f['finding']}: {f['message']}")
        if not findings:
            print("live feed writer healthy")
    return 2 if any(f["severity"] == "fail" for f in findings) else 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())

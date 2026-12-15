"""Fleet job `kalshi-lip-pilot`: the Kalshi liquidity-reward maker pilot's loop (lane portfolio-monitor, F24).

Started by the supervisor every 60 min (`local_production.SCHEDULED_JOBS`); loops one tick a minute for 58 minutes,
then exits so the next start re-reads the code and env. INERT unless `SYNDICATE_KALSHI_LIP_PILOT` is `shadow` or
`live`: off returns at once and sends no request. Module and rules: `syndicate/features/shared/kalshi_lip_pilot.py`.
Renices itself to 19. An exception in one tick is logged and the loop goes on; every pilot order carries a
20-minute expiry, so a dead loop leaves nothing resting for long.
"""
from __future__ import annotations

import os
import sys
import time
import traceback
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.shared import kalshi_lip_pilot as lip  # noqa: E402

TICK_SECONDS = 60.0
RUN_MINUTES = 58.0


def main() -> int:
    if lip.mode() == "off":
        return 0
    try:
        os.nice(19)
    except (AttributeError, OSError):
        pass
    started = time.monotonic()
    while time.monotonic() - started < RUN_MINUTES * 60:
        m = lip.mode()
        if m == "off":
            lip.log("STOP", reason="switch_off")
            return 0
        t0 = time.monotonic()
        try:
            lip.run_tick(lip.default_venue(live=(m == "live")))
        except Exception as exc:
            lip.log("TICK_ERROR", error=type(exc).__name__, detail=str(exc)[:200])
            traceback.print_exc()
        time.sleep(max(1.0, TICK_SECONDS - (time.monotonic() - t0)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

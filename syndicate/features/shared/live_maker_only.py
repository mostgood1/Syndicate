"""Live MAKER-ONLY pause: no new live taker order; the Kalshi maker pilot and live exits keep running.

USER DECISION 2026-12-08 15:46Z (decision card, relayed by the coordinator): "Pause now, then earn it".
Live returns on price-shopping orders had been negative (Test B LOOK 6, 2026-12-07: P1 Pinnacle >= +0.4pp
n 2,710 / 750 games, -6.8% flat, CI95 [-13.0, -0.6], FUTILITY; Kalshi pregame live 2,664 / 488 games -7.5%
[-11, -4]). The user wanted new live taker orders paused while the maker pilot, the only live line in profit,
kept going.

WHY A SWITCH AND NOT `SYNDICATE_EXECUTION_LIVE_ARMED=0`. Disarming stops three things at once:
  * the maker pilot (`kalshi_maker_pilot.pilot_enabled` needs the arm), which selects nothing of its own and
    only re-routes a pregame Kalshi order that the live plan was about to TAKE;
  * live exits (`execution_exits.exit_live_armed` is the exit arm AND the entry arm);
  * every taker entry.
This switch stops only the third. The arm stays set, the plan still runs, and the pilot still routes what it
accepts. Every other live order -- each Polymarket order, each Kalshi order the pilot declines (its day cap,
a held position, too close to kickoff), and each in-play entry -- is refused by name (`live_taker_paused`).

PAPER IS UNTOUCHED. The paper harness runs with mode=paper (`PAPER_ALONGSIDE_LIVE`), so the paper books keep
recording every bet the plan wanted. That record is what the paper-first cell gate reads to earn a cell back.

OFF unless `SYNDICATE_LIVE_MAKER_ONLY=on` (exact word, case-insensitive). Off, both seams are byte-identical.
Read per order, so a down/up is not needed for the code to see the key after the env changes. The fleet only
rebuilds env at `up`, though.
"""
from __future__ import annotations

import os

MODE_ENV = "SYNDICATE_LIVE_MAKER_ONLY"
REFUSAL = "live_taker_paused"


def enabled() -> bool:
    return str(os.environ.get(MODE_ENV) or "").strip().lower() == "on"

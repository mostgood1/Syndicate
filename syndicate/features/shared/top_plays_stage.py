"""Top plays by stage: the config the board page reads (display only, default OFF).

WHY (Amyn's standing rules, 2026-12-31): a sport reason comes before price, Fanatics leads, every page shows one verdict per bet, and the stages are Watch,
Opportunity, Place this bet. The board's Top plays rail ranked on price with the sim as a nudge, so it showed picks our own sim disagreed with and none at a
stage. With `SYNDICATE_TOP_PLAYS_STAGE` on, `static/shared/top_plays_stage.js` selects the cards by stage instead; this module only hands the page the stage
words and the board rule's stage FROM THE REGISTRY (`signal_rules`), so the page keeps no copy of them.

Off (absent or anything else) returns None and the page is unchanged. Nothing that places, sizes or gates an order reads this. Not a betting change.
"""
from __future__ import annotations

import os
from typing import Any

SWITCH = "SYNDICATE_TOP_PLAYS_STAGE"
MAX_WATCH = 6


def enabled() -> bool:
    """Env `SYNDICATE_TOP_PLAYS_STAGE` on, OR `data/scenario/top_plays_stage.json {"on": true}` (read live, so it turns on without a restart).
    An env value that is set and not on wins and keeps it off."""
    env = os.environ.get(SWITCH)
    if env is not None and str(env).strip():
        return str(env).strip().lower() in {"1", "true", "yes", "on"}
    try:
        import json
        from pathlib import Path

        from syndicate.features.shared.refresh_state_store import data_root

        return bool(json.loads((Path(data_root()) / "scenario" / "top_plays_stage.json").read_text(encoding="utf-8")).get("on", False))
    except Exception:  # noqa: BLE001 -- no file, or an unreadable one: off, as before
        return False


def config() -> dict[str, Any] | None:
    if not enabled():
        return None
    from syndicate.features.shared import signal_rules as sr

    vocab = sr.load()["definitions"]["stage"]["vocabulary"]
    return {
        "words": {"watch": vocab["watch"], "opportunity": "Opportunity", "place": vocab["place"], "better_price": sr.BETTER_PRICE},
        "colour": {k: sr.COLOUR[k] for k in ("watch", "opportunity", "place")},
        "rule": {"id": "board_suggested", "stage": sr.stage_of("board_suggested")},
        "max_watch": MAX_WATCH,
    }

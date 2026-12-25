"""Rules held as "unproven under current pricing" (live-rail owner, 2026-12-24). DEFAULT OFF, DISPLAY ONLY, web side only.

`SYNDICATE_RAIL_UNPROVEN_RULES` = comma-separated rule ids (either spelling: the Bet slip's `L_ncaaf_totals` and the rail's own
`G5_ncaaf_totals_any` are one rule, so name both). A named rule is hidden from the Bet slip panel (never a pick) and shows YELLOW, not
green, on the rail with "unproven under current pricing". The worker is NOT touched: `bet_slip.active_rules` / `_record_round` still
evaluate, log and grade a held rule, so its forward record keeps growing (that record is what can clear it). Later rules need only an
id here, no new code. This module is imported by web code only; nothing a worker runs reads it.
`SYNDICATE_NCAAF_TOTALS_GREEN_HOLD` (the college football owner's switch) names the two G5 ids.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

UNPROVEN_RULES_ENV = "SYNDICATE_RAIL_UNPROVEN_RULES"
NCAAF_TOTALS_GREEN_HOLD_ENV = "SYNDICATE_NCAAF_TOTALS_GREEN_HOLD"
NCAAF_TOTALS_GREEN_HELD_IDS = ("L_ncaaf_totals", "G5_ncaaf_totals_any")
#: Held when the variable is ABSENT (ON by default from 2026-12-25, Amyn: "Yes to warning on GitHub"). G5's record was earned on the replaced
#: 2.48 probability scale (PR 405 findings); `P_ncaaf_ev5_8`'s forward record is flat (+0.02 CLV over 15 games). Undo with no deploy:
#: SYNDICATE_RAIL_UNPROVEN_RULES=none. The worker still evaluates, logs and grades held rules; only the display hides them.
DEFAULT_HELD_IDS: tuple[str, ...] = NCAAF_TOTALS_GREEN_HELD_IDS + ("P_ncaaf_ev5_8",)
OFF_VALUES = {"none", "off", "0", "false", "no"}
NOT_A_PICK_KEY = "unproven_under_current_pricing"


def _switch_on(name: str, env: Mapping[str, str] | None) -> bool:
    return str((env if env is not None else os.environ).get(name) or "").strip().lower() in {"1", "on", "true", "yes"}


def held_rule_ids(env: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Rule ids held as unproven under current pricing; empty when off."""
    raw = (env if env is not None else os.environ).get(UNPROVEN_RULES_ENV)
    if raw is None:
        ids = list(DEFAULT_HELD_IDS)
    elif str(raw).strip().lower() in OFF_VALUES:
        ids = []
    else:
        ids = [part.strip() for part in str(raw).split(",") if part.strip()]
    if _switch_on(NCAAF_TOTALS_GREEN_HOLD_ENV, env):
        ids.extend(NCAAF_TOTALS_GREEN_HELD_IDS)
    return tuple(dict.fromkeys(ids))


def hide_held_picks(payload: Any, env: Mapping[str, str] | None = None) -> Any:
    """`/api/bet-slip`'s payload without picks of a held rule, each counted under `not_a_pick`. Unchanged when off."""
    held = held_rule_ids(env)
    if not held or not isinstance(payload, dict) or not isinstance(payload.get("picks"), list):
        return payload
    kept, hidden = [], 0
    for pick in payload["picks"]:
        if isinstance(pick, Mapping) and pick.get("rule_id") in held:
            hidden += 1
        else:
            kept.append(pick)
    if not hidden:
        return payload
    out = dict(payload)
    out["picks"] = kept
    counts = dict(out.get("not_a_pick") or {})
    counts[NOT_A_PICK_KEY] = counts.get(NOT_A_PICK_KEY, 0) + hidden
    out["not_a_pick"] = counts
    if not kept and "no_bet" in out:
        out["no_bet"] = True
    return out

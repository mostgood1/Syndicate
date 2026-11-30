"""The live stake MULTIPLIER: step 1 of the live bet-size step-up (2x), default OFF.

USER ASK 2026-11-29 (via the coordinator, "plan for the step up"): raise live bet
sizes. The plan (`.syndicate/plan_2026-11-29_live_stake_step_up.md`) stages it:
2x first, then further steps only on the scale-up gate's readings.

WHERE IT RUNS. In `pipeline.portfolio_commit.commit_live_venue_plan`, AFTER the
compounding step (stake = stake_fraction x the venue's capital, floored to one
contract) and after the $5-$10 band (off on the fleet since 11-02). So it
multiplies the stake that would otherwise be placed, one-contract floors
included: a floored one-contract bet becomes about two contracts. Which rows are
bet does not change -- every EV gate, the fee gate and the position cut ran
before this. Every executor cap still runs after it (per-order cap and its
balance cap, the event cap, day dollars and day orders).

WHAT IT DOES NOT TOUCH. The paper books, the main plan, and the in-play entry
path (`inplay_entries_live`, sized by `SYNDICATE_INPLAY_ENTRY_ORDER_DOLLARS`,
which is its own env line in the plan's step).

FUNDING. A multiplied stake never exceeds the cash that pays for it (the
order's Kalshi shard, or the venue's capital elsewhere, as compounding stamped
it). If that cash cannot even cover the un-multiplied stake, the stake is left
as it was and the executor's own balance checks decide, exactly as today.

SAFE DEFAULTS. Absent or blank => 1.0, nothing stamped, the plan byte-identical
to today. A value that does not parse, is <= 0, is under 1, or is above
`HARD_CEILING` => 1.0 as well, with the raw value recorded: an unknown must not
land on the permissive branch, and a typo of "20" must not become a 20x book.
Raising the ceiling is a code change on purpose -- each step past 2x is its own
reviewed, windowed betting change.
"""

from __future__ import annotations

import math
import os
from typing import Any, Mapping

from syndicate.features.shared.live_stake_band import funding_cash_of

MULTIPLIER_ENV = "SYNDICATE_LIVE_STAKE_MULTIPLIER"

# Step 1 of the plan. A later step raises this constant in its own reviewed change.
HARD_CEILING = 2.0

INVALID_UNPARSEABLE = "unparseable"
INVALID_BELOW_ONE = "below_one"
INVALID_ABOVE_CEILING = "above_ceiling"


def multiplier_config() -> dict[str, Any]:
    """`{"multiplier", "on", "raw", "invalid"}`; `on` only for 1 < value <= HARD_CEILING."""
    raw = str(os.environ.get(MULTIPLIER_ENV) or "").strip()
    if not raw:
        return {"multiplier": 1.0, "on": False, "raw": None, "invalid": None}
    try:
        value = float(raw)
    except ValueError:
        return {"multiplier": 1.0, "on": False, "raw": raw, "invalid": INVALID_UNPARSEABLE}
    if not math.isfinite(value):
        return {"multiplier": 1.0, "on": False, "raw": raw, "invalid": INVALID_UNPARSEABLE}
    if value < 1.0:
        # Below 1 would SHRINK the book. That is a real policy but not this knob's;
        # read it as a mistake rather than guess.
        return {"multiplier": 1.0, "on": False, "raw": raw, "invalid": INVALID_BELOW_ONE}
    if value > HARD_CEILING:
        return {"multiplier": 1.0, "on": False, "raw": raw, "invalid": INVALID_ABOVE_CEILING}
    return {"multiplier": value, "on": value > 1.0, "raw": raw, "invalid": None}


def apply_live_stake_multiplier(
    plan: dict[str, Any],
    *,
    venue: str,
    config: Mapping[str, Any] | None = None,
) -> None:
    """Multiply every live position's stake. In place; a no-op when off.

    Refuses nothing, so `sum(refusals) + positions == rows_in` is untouched.
    `plan["stake_multiplier"]` records what was applied (or why it was not).
    """
    cfg = dict(config or multiplier_config())
    if not cfg.get("on"):
        if cfg.get("invalid"):
            plan["stake_multiplier"] = {"on": False, "raw": cfg.get("raw"), "invalid": cfg.get("invalid")}
        return
    factor = float(cfg["multiplier"])
    before = 0.0
    after = 0.0
    multiplied = 0
    trimmed_to_funding = 0
    left_unfunded = 0
    for position in plan.get("positions") or []:
        if not isinstance(position, dict):
            continue
        prior = float(position.get("stake_dollars") or 0.0)
        before += prior
        if prior <= 0:
            after += prior
            continue
        stake = round(prior * factor, 2)
        funding = funding_cash_of(position, venue)
        record: dict[str, Any] = {"multiplier": factor, "stake_dollars_before": round(prior, 2), "funding_cash": funding}
        if funding is not None and stake > funding:
            if funding <= prior:
                stake = round(prior, 2)
                record["left_unfunded"] = True
                left_unfunded += 1
            else:
                stake = round(funding, 2)
                record["trimmed_to_funding"] = True
                trimmed_to_funding += 1
        record["stake_dollars"] = stake
        position["stake_multiplier"] = record
        if stake != round(prior, 2):
            multiplied += 1
            scale = stake / prior
            position["stake_dollars"] = stake
            attribution = position.get("attribution")
            if isinstance(attribution, dict):
                for key in ("stake_dollars_ev_only", "stake_dollars_sim_delta"):
                    if attribution.get(key) is not None:
                        attribution[key] = round(float(attribution[key]) * scale, 2)
        after += stake
    totals = dict(plan.get("totals") or {})
    totals["staked_dollars"] = round(after, 2)
    plan["totals"] = totals
    plan["stake_multiplier"] = {
        "on": True,
        "venue": venue,
        "multiplier": factor,
        "hard_ceiling": HARD_CEILING,
        "positions": sum(1 for p in plan.get("positions") or [] if isinstance(p, dict)),
        "multiplied": multiplied,
        "trimmed_to_funding": trimmed_to_funding,
        "left_unfunded": left_unfunded,
        "staked_dollars_before": round(before, 2),
        "staked_dollars_after": round(after, 2),
    }

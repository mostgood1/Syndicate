"""Stage A -- turn the Layer 2 shortlist into a COMMITTED portfolio.

A ranked board says "here are 108 rows, best first". A portfolio says "these
nine, at these dollars, totalling this". This module is the step between, and
it is the first thing in the system that converts a fraction into money.

**WORKER-SIDE. It must not be called from a request path**, and
`commit_portfolio` refuses if it is. That is CLAUDE.md's load-bearing rule, and
`layer2_board.py`'s header states the second, stronger reason: *a board computed
per request cannot be settled.* A portfolio computed per request cannot be
settled either, which would make Stage C's CLV gate impossible -- so the refusal
is protecting the measurement, not just the web dyno.

--------------------------------------------------------------------------
THE DEFECT THIS MODULE WAS WRITTEN AROUND, measured 2026-08-22
--------------------------------------------------------------------------

`_attach_board_stakes` (`intelligence_state.py:4216`) attaches `stake` to
`global_pool` -- the LAYER 1 pool. The Layer 2 shortlist is built separately by
`build_layer2_shortlist` from the market grid and is a different set of row
objects. **Layer 2 rows carry no `stake`, and never have.** Verified by reading
every `candidate["..."]` assignment in `layer2_board.py`: a shortlist row
carries `side`, `line`, `quote`, `game`, `projection`, `movement`, `ev_pct`,
`model_edge_pct`, `score`, `board_lane` -- and nothing else.

That matters far more than it looks, because of what `compute_bet_size` does
with a row that lacks its inputs (`bankroll_manager.py:115-127`):

    model_probability   absent -> defaults to 0.5
    implied_probability absent -> derived from `odds`, also absent -> 0.5
    edge = 0.5 - 0.5    = 0.0
    kelly_fraction      = 0.0
    stake               = $0

**Every position would be sized at exactly zero, silently, with no exception
and no log line** -- a portfolio that is empty because it was never fed,
presented identically to a portfolio that is empty because the model found
nothing. That is the exact failure `docs/ai_context/model_engine_standard.md`
exists for ("26 input fields the simulation reads and nothing feeds ... a
neutral default makes an unfed field indistinguishable from a working
feature").

So this module does three things instead of calling `compute_bet_size` on a raw
row:

1. **Derives the sizing inputs explicitly** (`sizing_inputs_from_row`), by
   inverting the board's own arithmetic rather than guessing.
2. **Refuses by name when an input is missing.** No neutral defaults. A row
   that cannot be sized is counted under a reason a person can read, so a small
   portfolio is always attributable.
3. **Is gated by an input checklist** (`scripts/portfolio_commit_input_checklist.py`)
   that walks `dataclasses.fields(SizingInputs)` -- never a name grep -- and
   exits non-zero if any field is unpopulated or unconsumed.

--------------------------------------------------------------------------
THE DERIVATION, and why it is exact rather than approximate
--------------------------------------------------------------------------

`ev_pct` on a shortlist row is `expected_value_pct(price, fair)`:

    ev/100 = p*profit - (1 - p)          [opportunity_signals.py:293]

which inverts exactly, given the same price the row was scored at:

    p_fair = (ev/100 + 1) / (profit + 1)

and `model_edge_pct` is `(model_prob - fair) * 100` in probability POINTS
(`prop_projections.py:978`, bounded by `_MODEL_EDGE_MAX_POINTS = 15.0`), so:

    p_model = p_fair + model_edge_pct/100

Both come off the row; neither is assumed.

**`odds` is passed to the sizer and `implied_probability` deliberately is NOT.**
`compute_bet_size` computes `edge / (decimal - 1)`, which equals textbook Kelly
`(p(b+1) - 1)/b` only when the subtracted probability is the price's OWN
implied probability including vig -- not the de-vigged consensus fair. Passing
`p_fair` there would look more sophisticated and would silently compute a
different, larger number. So the price goes in and the sizer derives its own
implied probability, exactly as its arithmetic assumes.

**`price_reliability` is applied HERE, explicitly, and not by handing it to the
sizer as `confidence`.** That was the first implementation and the input
checklist caught it as inert on the first run. Measured 2026-08-22:

    kelly_fraction 0.0241 -> stake 0.00151   (x0.25 Kelly, x0.25 credibility)
    cap_fraction   0.0446                    (0.02 + 0.03 x confidence)

`compute_board_stake` shrinks the RAW `kelly_fraction` and then applies
`cap_fraction` as a ceiling -- and `confidence` feeds only that ceiling, which
sits ~30x above the stake and therefore never binds. Dropping the trust weight
from 0.82 to 0.32 moved the cap 0.0446 -> 0.0296 and moved the stake **not at
all**. So `confidence` is structurally inert in this path, and passing
reliability through it would have looked wired and done nothing -- the exact
failure `model_engine_standard.md` was written for.

**This is a property of `bankroll_manager`, not of this adapter**, so it is also
true of `_attach_board_stakes` on the Layer 1 pool: whatever `confidence` a
board candidate carries, it does not move the served stake. `bankroll_manager.py`
is read-only for this lane -- recorded here and in `lanes.md`, not fixed.

`confidence` is still passed, because the cap should be right on the rare row
where it does bind. But the trust discount is applied as its own named
multiplier, and both the factor and the pre-discount fraction ride on the
position so the number can be argued with. They remain different quantities and
neither is ever published under the other's name (`learnings.md` 2026-08-21,
FORBIDDEN).
"""

from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass, fields as dataclass_fields
from datetime import datetime, timezone
from typing import Any, Mapping

from syndicate.features.bankroll_manager import apply_exposure_budgets, compute_board_stake
from syndicate.features.shared.clv_position_join import opening_key_for_row
# THE SIM VERDICT, IMPORTED RATHER THAN REIMPLEMENTED. See
# `_sim_view_of` for why this reaches for a private name, and why the
# import is at module scope with no `try` around it.
from syndicate.features.shared.layer2_board import _layer2_board_columns
# THE UNCERTAINTY VOCABULARY, IMPORTED. `live_gameline_join` owns the sigma, the
# refusal name and the Agresti-Coull standard error; restating any of the three
# here is how the live and pregame gates would drift apart (P2, 2026-09-08).
from syndicate.features.shared.live_gameline_join import (
    PRICEABLE_SIGMA,
    REASON_NOT_PRICEABLE,
    prob_std_err,
)
from syndicate.features.shared.opportunity_signals import staked_probability
from syndicate.features.shared.portfolio_settings import PortfolioSettings, resolve_settings
from syndicate.features.shared.request_path_guard import refuse_if_compute_in_request_path
from syndicate.features.shared.staked_probability_profile import (
    MARKET_BASIS_VERSION_PREFIX,
    STAKED_BASIS_BLEND,
    STAKED_BASIS_MARKET,
    UNFITTED_VERSION,
    StakedProbabilityProfile,
    load_staked_probability_profile,
)

# Carried onto every position so a committed bet can be found again -- in the
# shortlist it came from, in the ledger it lands in, and at the venue that
# fills it.
_POSITION_IDENTITY_FIELDS = (
    "sport",
    "event_id",
    "kind",
    "market",
    "segment",
    "player_name",
    "home_team",
    "away_team",
)

# `commence_time` USED TO BE IN THE TUPLE ABOVE AND IT PUT REAL MONEY ON THE
# BOARD TWICE.
#
# Measured 2026-08-30, live, found by the USER on Polymarket's own Orders
# screen:
#
#     C6H7WE0DPKDJ  $4.06  16:42:22Z  tsc-mlb-lad-det-2026-08-30-7pt5 under 7.5 @ -104
#     C6HN0XD92KDE  $5.44  17:19:26Z  tsc-mlb-lad-det-2026-08-30-7pt5 under 7.5 @ -104
#
# ~$9.12 resting where ONE bet was intended. Every identity field byte-identical
# except `commence_time`: `17:41:00Z -> 18:11:00Z`. The Dodgers-Tigers start was
# restated 30 minutes between board builds, `position_key` changed,
# `idempotency_key` is derived from it, and `record_order` saw a bet it had
# never seen.
#
# **THE GUARD DID NOT FAIL -- IT WAS NEVER CONSULTED.** `execution_ledger` says
# "the same bet computed twice yields the same key, so the second write is
# refused" and "`filled`, `submitted` and `failed` all mean the venue may hold
# this order". Both hold only while every hashed input is stable, and
# `commence_time` is the one input a sports feed is EXPECTED to restate.
#
# THE CLINCHER: `opening_key`, built for the same joining purpose, ALREADY
# excludes `commence_time` -- and it was identical across both orders. Two keys
# for the same bet disagreed about what a bet is, and the unstable one was the
# one driving idempotency. `event_id` already names the game; the tuple was
# mixing immutable facts about the BET with mutable attributes of the FIXTURE.
#
# THE TRIGGER THRESHOLD IS ZERO, and an earlier version of this comment said
# "every rain delay, postponement and doubleheader restatement", which
# UNDERSTATES IT badly enough to mislead. Framed as delays, a reader concludes
# this is rare and seasonal. It is neither: ANY restatement at all mints a new
# key, because the whole string is hashed.
#
#     +1 second   -> new key
#     +3m38s      -> new key
#     +30 min     -> new key
#
# A SECOND CONFIRMED INSTANCE, and this one FILLED AND LOST -- found by lane
# `position-key-commence-time-instability` grouping 398 live orders by
# `opening_key`, the stable identity:
#
#     HOU@NYY  h2h away  2026-08-26   BOTH FILLED, BOTH LOST
#       15:04:15  stake 3.41  fill 0.465  pnl -3.41   commence 23:05:00Z
#       01:33:16  stake 1.27  fill 0.040  pnl -0.78   commence 23:08:38Z
#
# **A 3m38s delta** -- ordinary feed jitter restating first pitch to the second,
# not a delay. **$0.78 of real loss on a bet nobody intended**, placed 2h33m
# AFTER first pitch into a 4-cent longshot on a game already in progress. It is
# also `h2h` with an empty `line`, so this is not confined to totals.
#
# TWO IS A FLOOR, NOT A COUNT: that scan only sees pairs where BOTH legs survive
# in the book sharing an `opening_key`. A pair whose other leg was hidden,
# refused, or aged out of retention is invisible to it.
#
# Raised by lane `position-key-commence-time-instability`; verified here against
# both key builders before changing anything.
_LEGACY_POSITION_IDENTITY_FIELDS = _POSITION_IDENTITY_FIELDS + ("commence_time",)


@dataclass(frozen=True)
class SizingInputs:
    """Everything the sizer needs, stated explicitly.

    One field per quantity, no optionals: a `SizingInputs` that exists is
    complete by construction, so "could not size this row" is expressed by
    returning None WITH a reason and never by a half-populated object. The
    checklist walks these fields, so adding one here forces it to be both
    populated and consumed or the gate fails.
    """

    american_price: float
    market_fair_probability: float
    model_probability: float
    price_reliability: float


def _as_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def _net_profit_per_unit(american: float) -> float | None:
    """Decimal odds minus one -- what a winning unit returns as profit."""
    if american == 0:
        return None
    return (american / 100.0) if american > 0 else (100.0 / abs(american))



# EVERY MODEL EDGE SIZES; ITS MEASURED RECORD SCALES IT.
# `[2026-10-05, user directive, lane stop-market-withholding]`: "WE HAVE TO STOP
# WITHHOLDING MARKETS! THIS IS A PRIME DIRECTIVE OF THE APP. All lines are judged
# individually - models are tested for accuracy but each bet is at the line level".
#
# This REPLACES two gates that zeroed the model's part of a stake by sport or by a
# market-level verdict, and both are deleted rather than defaulted off:
#   * `_PRICE_BASIS_SPORTS_DEFAULT = {"ncaaf"}` / `SYNDICATE_PORTFOLIO_PRICE_BASIS_SPORTS`
#     `[2026-09-18, user decision "Show edges, size on price"]` -- NCAAF never sized
#     on its model;
#   * `SYNDICATE_PORTFOLIO_SIM_SIZING` = `measured_only`
#     `[2026-09-19, user decision "All sports (Recommended)", lane sim-sizing-skill-gate]`
#     -- a model not measured as `beats_market` sized nothing (a sim-only row sized
#     to zero), unless the daily scorecard validated its bucket.
#
# Now the stake's model edge is `model_edge_pct x skill_reliability(note)`: the same
# multiplier `layer2_board._apply_skill_reliability` ranks the row by. It is 1.0 for
# an unmeasured model and for one without an established loss, and shrinks a model
# MEASURED as losing to the market toward `SKILL_FLOOR` (0.5). The accuracy test
# moves money in proportion; it never removes the line. Every other sizing guard is
# a property of the line and is unchanged (Kelly <= 0 refuses, the in-play fair
# guard, venue fee ceilings, the interval gate).
#
# THE STAKE READS THE POINT ESTIMATE, NOT ONLY THE ESTABLISHED LOSS
# `[2026-10-05, user decision "ship B with the point-estimate scaling"]`. Ranking
# (`skill_reliability`) moves only on a loss the CI ESTABLISHES, so a market whose
# measured record is negative but whose interval reaches zero ranks -- and would size
# -- at full weight. Measured that day on the served board: 73 soccer shots-on-target
# overs carried edges up to +14.6 on a model whose at-the-price ROI is -7.1%
# [-41.3%, +31.1%]. For MONEY the sizer uses the larger of the established loss and
# the point estimate's loss (`_point_loss_rel`), through the same gain and floor:
# SOT sizes at ~0.65x, anytime scorer (-29.5%) at the 0.5 floor. A market with no
# registry entry, or a non-negative point estimate, is unchanged.
SIM_SIZING_FULL = "full_model_edge"
SIM_SIZING_SCALED = "skill_scaled"


def _registry_entry(row: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """The `measured_market_skill` entry this row's market resolves to, or None.

    Same key shape `skill_note` uses (sport, market candidates, segment, phase), and
    the same refusal of a SUPERSEDED entry.
    """
    from syndicate.features.shared import measured_market_skill as mms

    projection = row.get("projection") if isinstance(row.get("projection"), Mapping) else {}
    sport = str(row.get("sport") or "").strip().lower()
    segment = str(row.get("segment") or "full").strip().lower() or "full"
    phase = mms.projection_phase(projection)
    for market_key in mms._market_key_candidates(row.get("market")):
        entry = mms.MEASURED_MARKET_SKILL.get((sport, market_key, segment, phase))
        if entry:
            return None if entry.get("superseded") else entry
    return None


def _point_loss_rel(entry: Mapping[str, Any] | None) -> float:
    """The relative loss the entry's POINT ESTIMATE shows, 0.0 when it shows none.

    ROI entries (one-sided, at the price): `-roi_model`. Brier / MAE entries:
    `(model - market) / market`, the unit-free scale `established_loss_rel` uses.
    """
    if not isinstance(entry, Mapping):
        return 0.0
    roi = _as_float(entry.get("roi_model"))
    if roi is not None and entry.get("brier_market") is None and entry.get("mae_market") is None:
        return max(0.0, -roi)
    for model_key, market_key in (("brier_model", "brier_market"), ("mae_model", "mae_market")):
        model = _as_float(entry.get(model_key))
        market = _as_float(entry.get(market_key))
        if model is not None and market is not None and market > 0:
            return max(0.0, (model - market) / market)
    return 0.0


def _sizing_skill_factor(row: Mapping[str, Any]) -> float:
    """The stake multiplier: the larger of the established and the point-estimate loss,
    through `measured_market_skill`'s gain and floor. 1.0 when neither shows a loss.

    Times the daily optimizer's validated per-cell factor in [0.5, 1.0] `[2026-10-05, lane
    daily-optimizer, user "wire phase 2"]` -- the same factor the row's rank carries
    (`layer2_board._apply_skill_reliability`). Never above 1.0, never 0: it sizes down, it never refuses.
    The two are independent evidence (market-level registry, per-cell graded population) and
    MULTIPLY: composite floor is SKILL_FLOOR x optimizer FACTOR_FLOOR = 0.25x; never 0.
    """
    from syndicate.features.shared.measured_market_skill import SKILL_FLOOR, SKILL_GAIN

    projection = row.get("projection")
    note = projection.get("model_skill") if isinstance(projection, Mapping) else None
    established = 0.0
    if isinstance(note, Mapping) and str(note.get("status") or "").strip().lower() == "measured":
        established = max(0.0, _as_float(note.get("established_loss_rel")) or 0.0)
    loss = max(established, _point_loss_rel(_registry_entry(row)))
    base = 1.0 if loss <= 0.0 else max(SKILL_FLOOR, 1.0 - SKILL_GAIN * loss)
    try:
        from syndicate.features.shared.optimizer_overlay import factor_for_row

        optimizer = factor_for_row(row)
    except Exception:
        optimizer = 1.0
    return base * optimizer


# THE FAIR'S OWN NOISE `[2026-10-06, lane published-negative-ev, user "Size by book count"]`.
# A price-shopping edge is `best price vs a consensus fair`, and that fair is built from the
# books that quote the line. Measured on the paper portfolio's 623 settled orders
# (2026-10-02..05, `findings_2026-10-06_published_negative_ev.md`): market-only orders lost
# -22.6% on lines with 1-2 books (181 orders, 88% of the whole loss), -11.3% with 3-4, +6.5%
# with 5-7, +42.6% with 8+ -- the winner's curse of selecting on a noisy estimate.
#
# PRE-REGISTERED, NOT FITTED: one book's price sits about one vig (~5 pp of EV) from fair, and
# a consensus of n books carries roughly that noise / sqrt(n). So a MARKET-ONLY row's EV is
# taken as `ev_pct - FAIR_NOISE_PP / sqrt(books_quoting)` for admission and for its Kelly
# probability. A property of the LINE (how many books form its fair), never of its market
# (2026-10-05 PRIME DIRECTIVE): a thin line still stakes when its edge clears its own noise.
# Model-backed rows are unchanged -- their edge does not come from the noisy fair.
# An unknown book count is treated as ONE book (unknown must not default permissive).
# `SYNDICATE_PORTFOLIO_FAIR_NOISE_PP=0` switches it off.
FAIR_NOISE_PP_DEFAULT = 5.0


def _fair_noise_pp() -> float:
    raw = str(os.environ.get("SYNDICATE_PORTFOLIO_FAIR_NOISE_PP") or "").strip()
    if not raw:
        return FAIR_NOISE_PP_DEFAULT
    try:
        return max(0.0, float(raw))
    except ValueError:
        return FAIR_NOISE_PP_DEFAULT


def _fair_noise_penalty_pct(row: Mapping[str, Any]) -> float:
    """EV points to take off a MARKET-ONLY row for the noise of its fair; 0.0 for a model-backed row."""
    if _sizing_model_edge(row) is not None:
        return 0.0
    noise = _fair_noise_pp()
    if noise <= 0.0:
        return 0.0
    quote = row.get("quote")
    books = _as_float(quote.get("books_quoting")) if isinstance(quote, Mapping) else None
    books = books if books is not None and books >= 1.0 else 1.0
    return noise / math.sqrt(books)


def _effective_ev_pct(row: Mapping[str, Any]) -> float | None:
    """`ev_pct` less the fair-noise penalty (market-only rows only)."""
    ev_pct = _as_float(row.get("ev_pct"))
    return None if ev_pct is None else ev_pct - _fair_noise_penalty_pct(row)


# THE FAIR'S MEASURED SIDE LEAN `[2026-11-29, lane fair-price-v2, user "Yes, build it" and the
# loan "Take the loan (Recommended)"]`. PRE-REGISTERED, NOT TUNED HERE:
# `.syndicate/findings_2026-11-29_nfl_prop_fair_lean_preregistration.md`.
#
# The board's fair for NFL player props leans to the over. Every graded two-sided over row on
# the cheat sheets, 10-15..11-27, trailed its fair by -3.4 [-6.7, -0.1] pts (89 games). The
# executor's own paper NFL prop orders: overs -4.8 [-8.4, -1.1], unders +4.5 [+0.8, +8.3]
# (125 games). The fair is two-sided, so the lean is the books' own, and a devig method
# cannot remove it.
#
# A CALIBRATION OF EACH LINE'S FAIR, NEVER A MARKET SWITCH (prime directive, learnings
# 2026-10-05). A row in a cell's scope is priced on
#     f_cal = sigmoid(logit(f) + s * LAMBDA),  s = +1 over / -1 under,
# with LAMBDA frozen at the pre-registration's maximum-likelihood fit. Every line is still
# decided on its own corrected EV. The shift acts where the fair-noise penalty acts: admission
# (its own refusal name, after the noise gate) and the market-only Kelly probability. Here it
# can refuse or shrink an over and size up an under that already clears the cut. It cannot
# admit an under whose raw EV did not; that needs the board's fair, which is not this seam.
#
# OFF UNLESS NAMED. `SYNDICATE_PORTFOLIO_FAIR_LEAN` absent, empty, or naming no cell below is
# the old behaviour bit for bit (unknown must not default permissive). `nfl_props` turns the
# one cell on. The number lives here, not in the env, so the frozen value cannot drift at load.
# A betting change: it loads only in a betting-change window, on the user's LOAD YES.
FAIR_LEAN_CELLS: dict[str, tuple[str, float]] = {
    # cell name: (sport, LAMBDA). Fit 10-15..11-27, 89 games: -0.1411, 95% [-0.277, -0.009].
    "nfl_props": ("nfl", -0.141),
}
_FAIR_LEAN_TWO_SIDED_METHODS = frozenset({"consensus", "sharp_anchor"})
_FAIR_LEAN_PHASE = "regular"


def _fair_lean_cells_enabled() -> frozenset[str]:
    raw = str(os.environ.get("SYNDICATE_PORTFOLIO_FAIR_LEAN") or "").strip().lower()
    if not raw:
        return frozenset()
    return frozenset(name for name in (part.strip() for part in raw.split(",")) if name in FAIR_LEAN_CELLS)


def _fair_lean_shift(row: Mapping[str, Any]) -> float:
    """The signed logit shift (s * LAMBDA) for a row an enabled cell covers; 0.0 for every other row.

    In scope only when ALL hold: the cell's sport; a player prop with an over/under side; a
    two-sided fair (`quote.fair_method`); a MARKET-ONLY row (no sizing model edge); and the
    game's Central date in the sport's regular season. An unknown date or phase is out of scope.
    """
    enabled = _fair_lean_cells_enabled()
    if not enabled or not isinstance(row, Mapping):
        return 0.0
    side = str(row.get("side") or "").strip().lower()
    if side not in ("over", "under"):
        return 0.0
    if _market_fair_family(row) != "prop" or _sizing_model_edge(row) is not None:
        return 0.0
    quote = row.get("quote")
    method = str(quote.get("fair_method") or "").strip().lower() if isinstance(quote, Mapping) else ""
    if method not in _FAIR_LEAN_TWO_SIDED_METHODS:
        return 0.0
    sport = str(row.get("sport") or "").strip().lower()
    for name in sorted(enabled):
        cell_sport, lam = FAIR_LEAN_CELLS[name]
        if sport != cell_sport:
            continue
        from syndicate.features.shared.season_phase import season_phase
        from syndicate.features.shared.timezone import central_date_from_iso

        day = central_date_from_iso(row.get("commence_time"))
        if day is None or season_phase(sport, day.isoformat()) != _FAIR_LEAN_PHASE:
            return 0.0
        return lam if side == "over" else -lam
    return 0.0


def _fair_lean_probability_shift(row: Mapping[str, Any], fair: float) -> float:
    """f_cal - f for `fair`, in probability units; 0.0 when no enabled cell covers the row."""
    shift = _fair_lean_shift(row)
    if not shift or not (0.0 < fair < 1.0):
        return 0.0
    logit = math.log(fair / (1.0 - fair)) + shift
    return 1.0 / (1.0 + math.exp(-logit)) - fair


def _fair_lean_ev_pct(row: Mapping[str, Any]) -> float:
    """EV points the calibration adds (an under) or takes off (an over); 0.0 out of scope."""
    if not _fair_lean_cells_enabled():
        return 0.0
    quote = row.get("quote")
    price = _as_float(quote.get("price")) if isinstance(quote, Mapping) else None
    ev_pct = _as_float(row.get("ev_pct"))
    profit = _net_profit_per_unit(price) if price is not None else None
    if ev_pct is None or profit is None:
        return 0.0
    fair = (ev_pct / 100.0 + 1.0) / (profit + 1.0)
    return _fair_lean_probability_shift(row, fair) * (profit + 1.0) * 100.0


from syndicate.features.shared import model_edge_off_cells as _off_cells_mod  # noqa: E402

MODEL_EDGE_OFF_CELLS_ENV = _off_cells_mod.ENV


def _model_edge_off_cells() -> frozenset[tuple[str, str]]:
    """See `model_edge_off_cells`: (sport, family) cells whose model edge must not size or admit a stake."""
    return _off_cells_mod.off_cells()


def _model_edge_off(row: Mapping[str, Any]) -> bool:
    return _off_cells_mod.is_off(row)


def _sizing_model_edge(row: Mapping[str, Any]) -> float | None:
    """The model edge the STAKE uses: the row's edge scaled by its measured record.

    None only when the row carries no model edge at all (or its cell is in `_model_edge_off_cells`).
    """
    edge = _as_float(row.get("model_edge_pct"))
    if edge is None or _model_edge_off(row):
        return None
    return edge * _sizing_skill_factor(row)


def _sim_sizing_basis(row: Mapping[str, Any]) -> str | None:
    """How this row's sim edge sized: None when it has no edge."""
    if _as_float(row.get("model_edge_pct")) is None:
        return None
    return SIM_SIZING_SCALED if _sizing_skill_factor(row) < 1.0 else SIM_SIZING_FULL


def _cut_rank_score(row: Mapping[str, Any]) -> float | None:
    """The score the `max_positions` cut orders by: the row's published Layer 2 score.

    Until 2026-10-05 a row whose sim edge was gated from sizing had its score
    re-derived without the sim term. Nothing is gated now (lane
    `stop-market-withholding`), and the published score already carries the
    model's measured record (`layer2_board._apply_skill_reliability`).
    """
    return _score_value(row)


def _market_fair_sports() -> frozenset[str]:
    """Sports allowed to size on MARKET FAIR when they carry no model edge.

    **DEFAULT EMPTY: absent means OFF and today's behaviour is byte-identical.**
    An allowlist rather than a global flag, because switching this on everywhere
    would begin sizing roughly 40% of the whole board -- every row that ranks on
    price alone, in every sport -- in one unreviewed step.

        SYNDICATE_PORTFOLIO_MARKET_FAIR_SPORTS=ncaaf

    WHY A SPORT WOULD WANT IT. NCAAF's margin model is gated off by a MEASURED
    17-sigma out-of-sample loss to the closing line (3.563 pts MAE over 2,233
    games), so `model_edge_pct` is never numeric -- 0 of 480 rows -- and every
    NCAAF row refuses `no_model_edge_pct`. That gate is about MODEL SKILL. It
    says nothing about PRICE DISPERSION, which needs no model: the edge is
    `fair - implied`, i.e. buying the best book's price against the no-vig
    consensus.
    """
    raw = str(os.environ.get("SYNDICATE_PORTFOLIO_MARKET_FAIR_SPORTS") or "").strip()
    if not raw:
        return frozenset()
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def _in_play_market_fair_allowed() -> bool:
    """May an IN-PLAY row be sized on market fair alone? Default NO.

    The market-fair edge is the best book's price against the no-vig consensus
    of every book that quoted. Before kickoff those quotes sit still, so the
    consensus describes one moment and the dispersion is real. During a game
    every play reprices the market and the books are captured at different
    moments, so the "best" price is disproportionately the one that has not
    updated yet.

    MEASURED 2026-09-12 on production's NCAAF live board (lane
    `layer2-live-scorecard-gate`): both sides of one total ranked +EV at the
    same instant on 2 of 8 two-sided live lines; 9 of 29 live markets carried
    more than one line at once; every sportsbook-priced live row was unclocked
    or over 900s since last observed; and 32 of 48 live +EV markets that could
    be re-checked were gone from the board within 10 minutes, against 13 of 258
    pregame. The live-money ledger held 15 NCAAF orders over 09-11/09-12 sized
    on this basis (how many were in play is not recoverable from its
    aggregates). `execute_portfolio._kalshi_price_for` does re-read the ask, but
    refuses only when our side got DEARER, so the fills it lets through are the
    ones the market moved against.

    A MODEL-edge row is untouched: this refuses the basis that needs no model,
    not live betting. Only the exact word `allow` in
    `SYNDICATE_PORTFOLIO_IN_PLAY_MARKET_FAIR` reverts, so an unrecognised value
    cannot silently re-admit these rows.
    """
    raw = str(os.environ.get("SYNDICATE_PORTFOLIO_IN_PLAY_MARKET_FAIR") or "").strip().lower()
    return raw == "allow"


# Per-CELL exceptions to the in-play market-fair refusal (user 2026-10-15: "go ahead and stake live NFL props and
# NCAAF totals"; lane `live-market-fair-cells`). Evidence: live Suggested re-graded on the Shin fair, 09-30..10-13
# (C:\tmp\edge-analyses\live-regrade) -- the only two cells positive under BOTH the fair in force and the Shin fair:
#     live NFL player props   +11.5% [+0.6, +23.1] (368 bets / 31 games)  /  +13.7% [0.0, +27.5] (302 / 31)
#     live NCAAF totals       +17.2% [+0.4, +34.0] (170 / 83)             /  +18.0% [+2.6, +33.8] (137 / 76)
# Every other in-play market-fair cell stays refused: live spreads read negative in 3 of 3 readings, h2h flips sign with
# the fair. Families exactly as that read defined them (`_market_fair_family`). The kill / promote reads are
# pre-registered in the lane; the cells are never re-cut after seeing forward data.
#     SYNDICATE_PORTFOLIO_IN_PLAY_MARKET_FAIR_CELLS=nfl:prop,ncaaf:totals    (the default when unset)
#     SYNDICATE_PORTFOLIO_IN_PLAY_MARKET_FAIR_CELLS=none                     (the full refusal again)
# A value that does not parse admits NOTHING: an unknown must not land on the permissive branch.
IN_PLAY_MARKET_FAIR_CELLS = frozenset({("nfl", "prop"), ("ncaaf", "totals")})
_MARKET_FAIR_FAMILIES = frozenset({"prop", "totals", "spreads", "h2h", "other_game"})


def _in_play_market_fair_cells() -> frozenset[tuple[str, str]]:
    raw = os.environ.get("SYNDICATE_PORTFOLIO_IN_PLAY_MARKET_FAIR_CELLS")
    if raw is None or not raw.strip():
        return IN_PLAY_MARKET_FAIR_CELLS
    cells = set()
    for part in raw.strip().lower().split(","):
        sport, _, family = part.strip().partition(":")
        if sport and family in _MARKET_FAIR_FAMILIES:
            cells.add((sport, family))
    return frozenset(cells)


def _market_fair_family(row: Mapping[str, Any]) -> str:
    """prop / totals / spreads / h2h / other_game -- the live re-grade's own definition, any segment."""
    if str(row.get("player_name") or "").strip() or str(row.get("kind") or "").strip().lower() == "prop":
        return "prop"
    market = str(row.get("market") or "").strip().lower()
    if market.startswith("totals") or (market.startswith("alternate_totals") and "corner" not in market):
        return "totals"
    if market.startswith("spreads") or market.startswith("alternate_spreads"):
        return "spreads"
    if market.startswith("h2h"):
        return "h2h"
    return "other_game"


_EXIT_HOLD: Any = None


def _refuses_key_player_out(row: Mapping[str, Any]) -> bool:
    """True for an IN-PLAY row on a game a key player has left, when the sim does not model the exit.

    Lane live-player-exit-gate (todo #814; loan, user 2026-11-17). Reads the SAME published live snapshot as the
    board's gamelines and the in-play entry hold (`live_player_exit_hold.ExitHold`), so a commit and a gameline
    cannot disagree about who is out. A game line is refused when the hold fails the game. A prop row is refused
    only when ITS player is one the hold names; a teammate's prop is left to the props join, which already
    shows it unpriced if needed. `off` / `pass` / `unknown` never refuse: an unreadable snapshot is the pre-gate
    behaviour, not a reason to drop every live row. Pregame rows are never read.
    """
    from syndicate.features.shared.opportunity_gate import game_state_of

    market_state = str(row.get("market_state") or "").strip().lower()
    if not (market_state == "live" or row.get("is_live") is True or game_state_of(row) == "live"):
        return False
    global _EXIT_HOLD
    if _EXIT_HOLD is None:
        from syndicate.features.shared.live_player_exit_hold import ExitHold

        _EXIT_HOLD = ExitHold()
    try:
        verdict = _EXIT_HOLD.check(row.get("sport"), row.get("home_team"), row.get("away_team"))
    except Exception:  # noqa: BLE001 -- the hold never costs a commit
        return False
    if verdict.get("verdict") != "fail":
        return False
    player = str(row.get("player_name") or "").strip()
    if not player and str(row.get("kind") or "").strip().lower() != "prop":
        return True
    from syndicate.features.shared.live_player_status import normalize_name

    out = {normalize_name(str(p).split(":")[1]) for p in verdict.get("players") or () if str(p).count(":") >= 2}
    return bool(player) and normalize_name(player) in out


def _refuses_in_play_market_fair(row: Mapping[str, Any]) -> bool:
    """True for an in-play row that would otherwise be sized on market fair alone.

    Scoped to the allowlisted sports on purpose: a row outside
    `_market_fair_sports()` is already refused `no_model_edge_pct`, and moving it
    to this counter would change a refusal count other readings depend on.
    """
    if _sizing_model_edge(row) is not None:
        return False
    if str(row.get("sport") or "").strip().lower() not in _market_fair_sports() and not _model_edge_off(row):
        return False
    if _in_play_market_fair_allowed():
        return False
    from syndicate.features.shared.opportunity_gate import game_state_of

    # `is_live` counts on its own: `game_state_of` resolves an EMPTY state text
    # to pregame before it reads `is_live`, and an in-play row whose state text
    # is missing must not land on the permissive branch.
    market_state = str(row.get("market_state") or "").strip().lower()
    in_play = market_state == "live" or row.get("is_live") is True or game_state_of(row) == "live"
    if not in_play:
        return False
    sport = str(row.get("sport") or "").strip().lower()
    return (sport, _market_fair_family(row)) not in _in_play_market_fair_cells()


_STARTED_REFUSAL_ENV = "SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME"
# States whose kickoff time can pass while the game has NOT started. A delayed game keeps its pregame price, so the
# clock alone must not refuse it. Matched as a substring so "Delayed", "Rain delay" and "Delayed - Weather" all pass.
_NOT_YET_STARTED_WORDS = ("delay", "warmup", "warm-up", "warm up")


def _refuse_started_game_on() -> bool:
    """Is the kickoff-clock refusal switched on? Default OFF (a betting change: it drops plan rows).

    Only the word `on` (or `1`, `true`, `yes`) enables it, so a typo cannot turn a gate on by accident.
    """
    raw = str(os.environ.get(_STARTED_REFUSAL_ENV) or "").strip().lower()
    return raw in ("on", "1", "true", "yes")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _refuses_started_game(row: Mapping[str, Any], *, now: datetime | None = None) -> bool:
    """True for a row carrying a PREGAME MODEL VIEW on a game that has started by ANY signal.

    Started means the grid says so (`market_state == "live"`, `is_live`, or a live game state) OR the row's own
    kickoff has passed. Pregame model view means the board's `sim_view` is not a `live_*` verdict: the sim that
    produced the edge priced the game as it stood before kickoff, so the edge describes a state of the game that no
    longer exists. The grid saying live does NOT excuse it: a pregame verdict on a live game is the case to stop
    (the 12-26 Virginia-Northwestern shape), and `in_play_market_fair` never sees it because it only judges rows with
    no model edge.

    The live Kalshi and Polymarket order builders refuse on the kickoff clock (`_refuse_after_commence`); the plan
    did not. Measured 2026-12-26 over 10-03..now, ledger de-duplicated: 14,949 paper orders carried a pregame sim
    verdict after kickoff.

    What this does NOT refuse, on purpose:
      * a row whose model view is LIVE (`live_agrees` / `live_disagrees` / `live_contradicts`): real live betting,
        left to its own gates (`in_play_market_fair`, `key_player_out`);
      * a row with NO model view (`unpriced` / `none`): not a pregame verdict, and the market-fair in-play cells are
        deliberate; `in_play_market_fair` owns them;
      * a delayed or warm-up game on the CLOCK signal alone: its kickoff time passes before it starts and its pregame
        price still holds (a grid-live signal still counts);
      * a row with no readable `commence_time` and no grid signal.
    Every sport: nothing here is sport-specific. A game rescheduled later that still carries its old
    `commence_time` is refused, the safe direction.
    """
    from syndicate.features.shared.opportunity_gate import _kickoff_has_passed, game_state_of

    market_state = str(row.get("market_state") or "").strip().lower()
    grid_live = market_state == "live" or row.get("is_live") is True or game_state_of(row) == "live"
    if not grid_live:
        state_text = str(row.get("game_state") or row.get("status_display") or row.get("status_context") or "").lower()
        if any(word in state_text for word in _NOT_YET_STARTED_WORDS):
            return False
        if not _kickoff_has_passed(row, now=now or _utcnow()):
            return False
    view = str(_sim_view_of(row).get("sim_view") or "")
    if not view or view in ("unpriced", "none") or view.startswith("live_"):
        return False
    return True


def sizing_basis_of(row: Mapping[str, Any]) -> str:
    """`"model_edge"` or `"market_fair"` -- what this row's stake is bet ON.

    Derived from the row rather than carried on `SizingInputs`, which is walked
    by a gating checklist that requires every field to be numeric.

    **IT MUST TRAVEL WITH THE POSITION.** Two strategies sharing one settlement
    pool cannot be told apart afterwards, and their ROIs are not comparable: a
    model-edge bet is a claim about the world, a market-fair bet is a claim
    about the price. Recording only the total would make the next accuracy read
    uninterpretable in exactly the way `#624` step 6 had to unpick.
    """
    return "model_edge" if _sizing_model_edge(row) is not None else "market_fair"


PREGAME_INTERVAL_GATE_ENV = "SYNDICATE_PREGAME_INTERVAL_GATE"


def pregame_interval_gate_enabled() -> bool:
    """Absent/false = off, and the sizer is bit-identical to before P2."""
    raw = str(os.environ.get(PREGAME_INTERVAL_GATE_ENV) or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def model_std_err_of(row: Mapping[str, Any], model_probability: float) -> tuple[float | None, str | None]:
    """The model's OWN standard error on this row, and where it came from.

    Two sources, tried in order, on the row and then on `row["projection"]`:

      `prob_std_err`   a standard error the projection already carries
                       (soccer's pregame gate, `8b6a1f4d`, publishes one);
      `sims_run`       a Monte Carlo trial count, from which
                       `live_gameline_join.prob_std_err` (Agresti-Coull) derives
                       `sqrt(p(1-p)/n)` off the RAW model probability.

    Returns `(None, None)` when neither exists. A 0.0 is treated as absent, for
    the reason `prob_std_err`'s own docstring gives: zero would read as perfect
    precision and make every edge clear the bar.
    """
    projection = row.get("projection")
    sources: tuple[Mapping[str, Any], ...] = (
        (row, projection) if isinstance(projection, Mapping) else (row,)
    )
    for source in sources:
        se = _as_float(source.get("prob_std_err"))
        if se is not None and se > 0.0:
            return se, "row_std_err"
    for source in sources:
        se = prob_std_err(model_probability, source.get("sims_run"))
        if se is not None and se > 0.0:
            return se, "sim_count"
    return None, None


def _interval_verdict(
    row: Mapping[str, Any], *, fair: float, raw_model: float
) -> tuple[str | None, dict[str, Any]]:
    """`(refusal_reason | None, breadcrumb)` for the pregame interval gate.

    THE RULE, borrowed from the live gate by import: the model's disagreement
    with the market must clear `PRICEABLE_SIGMA` of the model's own standard
    error, else the "edge" is indistinguishable from Monte Carlo noise and the
    row is refused under the live gate's name, `prob_interval_swamps_edge`.

    ABSENT UNCERTAINTY IS NOT ZERO UNCERTAINTY, AND IT IS NOT REFUSED HERE. A
    row that carries neither `prob_std_err` nor `sims_run` is ADMITTED by this
    gate and stamped `no_std_err`. That is a deliberate, named gap: refusing it
    would drop every sport whose projection has not yet published an interval
    in the same commit that adds the gate, and admitting it silently would hide
    that the gate never saw it. Closing the gap is a per-sport job (publish the
    interval), tracked separately -- this docstring is where the finding lives
    until it has an item number.
    """
    crumb: dict[str, Any] = {
        "gate": "off",
        "sigma": float(PRICEABLE_SIGMA),
        "prob_std_err": None,
        "std_err_basis": None,
        "edge_abs": None,
        "bar": None,
    }
    if not pregame_interval_gate_enabled():
        return None, crumb
    se, basis = model_std_err_of(row, raw_model)
    crumb["prob_std_err"] = se
    crumb["std_err_basis"] = basis
    crumb["edge_abs"] = abs(raw_model - fair)
    if se is None:
        crumb["gate"] = "no_std_err"
        return None, crumb
    bar = float(PRICEABLE_SIGMA) * se
    crumb["bar"] = bar
    if abs(raw_model - fair) < bar:
        crumb["gate"] = "refused"
        return REASON_NOT_PRICEABLE, crumb
    crumb["gate"] = "admitted"
    return None, crumb


def sizing_inputs_from_row(
    row: Mapping[str, Any], *, profile: StakedProbabilityProfile | None = None
) -> tuple[SizingInputs | None, str | None]:
    """Derive sizing inputs from a Layer 2 shortlist row, or say why not.

    Returns `(inputs, None)` or `(None, reason)`. Never returns a partially
    populated object and never substitutes a neutral default -- see the module
    docstring for what a neutral default costs here.

    The two-tuple form, kept for every existing caller. `sizing_inputs_with_provenance`
    is the same derivation with the P2 breadcrumb (blend beta, profile version,
    interval-gate verdict) as a third element.
    """
    inputs, reason, _ = sizing_inputs_with_provenance(row, profile=profile)
    return inputs, reason


def _empty_provenance() -> dict[str, Any]:
    return {
        "staked_probability_version": UNFITTED_VERSION,
        "blend_beta": 0.0,
        "model_probability_raw": None,
        "interval_gate": None,
    }


def sizing_inputs_with_provenance(
    row: Mapping[str, Any],
    *,
    profile: StakedProbabilityProfile | None = None,
    selected_date: str | None = None,
) -> tuple[SizingInputs | None, str | None, dict[str, Any]]:
    """`sizing_inputs_from_row`, plus HOW the model probability was derived.

    P2 (2026-09-08) added two things to the derivation, both inert by default:

      1. THE PREGAME INTERVAL GATE (`SYNDICATE_PREGAME_INTERVAL_GATE`), applied
         to the RAW model probability before any blend -- it is the SIM's claim
         that must clear the sim's own noise. See `_interval_verdict`.

      2. THE FITTED BLEND. `model_probability` is derived through
         `opportunity_signals.staked_probability(fair, raw_model, beta=...)`
         with `beta` from the versioned profile's cell for this row's
         (sport, market, segment). An absent or unfitted cell keeps the raw
         additive derivation `fair + model_edge_pct/100`, bit for bit -- read
         `staked_probability_profile.py` for why that fallback is the raw model
         and not the seam's own beta-0 market passthrough.

    Neither applies to a market-fair row (`model_edge_pct` absent, sport opted
    in): there is no model claim to gate and nothing to blend.

    `profile` is injectable so a commit loads it once for 108 rows; None loads
    (cached) from `staked_probability_profile.profile_path()`.
    """
    provenance = _empty_provenance()
    if not isinstance(row, Mapping):
        return None, "row_not_a_mapping", provenance

    quote = row.get("quote")
    price = _as_float(quote.get("price")) if isinstance(quote, Mapping) else None
    if price is None:
        return None, "no_quote_price", provenance
    profit = _net_profit_per_unit(price)
    if profit is None:
        return None, "unusable_price", provenance

    ev_pct = _as_float(row.get("ev_pct"))
    if ev_pct is None:
        # The row was ranked on something other than EV, or had no fair price to
        # score against. Either way there is no market probability to recover.
        return None, "no_ev_pct", provenance

    fair = (ev_pct / 100.0 + 1.0) / (profit + 1.0)
    if not (0.0 < fair < 1.0):
        return None, "derived_fair_probability_out_of_range", provenance

    # `_sizing_model_edge`, not the raw field: a price-basis sport's sim edge is
    # shown and ranked, never staked on. See `_PRICE_BASIS_SPORTS_DEFAULT`.
    model_edge_pct = _sizing_model_edge(row)
    has_model_view = model_edge_pct is not None
    if model_edge_pct is None:
        # Roughly 40% of the served board ranks on market EV and price shopping
        # alone -- 65 of 108 rows carried `model_edge_pct` when measured
        # 2026-08-16.
        #
        # **THE COMMENT THAT STOOD HERE WAS WRONG, AND IT IS WHY NOBODY TRIED.**
        # It said `model_probability` would equal `fair` so "Kelly would be
        # exactly zero anyway". Kelly differences the model against the PRICE,
        # not against fair (`bankroll_manager.py:135`,
        # `edge = model_probability - implied_probability`), and
        # `fair = (ev_pct/100 + 1)/(profit + 1)` equals the price-implied
        # probability ONLY at `ev_pct == 0`. Measured at -110:
        #
        #     ev  0%  -> fair 0.5238  implied 0.5238  stake 0.00000
        #     ev  3%  -> fair 0.5395  implied 0.5238  stake 0.00432
        #     ev  6%  -> fair 0.5552  implied 0.5238  stake 0.00865
        #
        # Zero only at zero EV. Sizing on `fair` bets `fair - implied`, the
        # PRICE-SHOPPING edge, which is a real quantity needing no model.
        #
        # STILL REFUSED BY DEFAULT. A sport opts in by name, because enabling it
        # globally would start sizing 40% of the board in one unreviewed step.
        if str(row.get("sport") or "").strip().lower() not in _market_fair_sports() and not _model_edge_off(row):
            return None, "no_model_edge_pct", provenance
        # The Kelly probability of a market-only row is its fair LESS the fair's own noise
        # (`_fair_noise_penalty_pct`): a 1-2-book "edge" sizes to ~0 through Kelly <= 0.
        penalty = _fair_noise_penalty_pct(row)
        provenance["fair_noise_penalty_pct"] = round(penalty, 4)
        # fair_adj = ((ev - penalty)/100 + 1)/(profit + 1) = fair - (penalty/100)/(profit + 1),
        # so the edge in probability points is -penalty/(profit + 1).
        model_edge_pct = -penalty / (profit + 1.0)
        # THE FAIR'S MEASURED SIDE LEAN (`FAIR_LEAN_CELLS`, default off): the calibrated fair's
        # difference from `fair`, added in probability points. The key is written only when the
        # shift applies, so a row out of scope keeps its provenance bit for bit.
        lean = _fair_lean_probability_shift(row, fair)
        if lean:
            provenance["fair_lean_pct"] = round(lean * (profit + 1.0) * 100.0, 4)
            model_edge_pct += lean * 100.0

    raw_model = fair + (model_edge_pct / 100.0)
    if not (0.0 < raw_model < 1.0):
        return None, "derived_model_probability_out_of_range", provenance
    provenance["model_probability_raw"] = raw_model
    model_probability = raw_model

    if has_model_view:
        refusal, crumb = _interval_verdict(row, fair=fair, raw_model=raw_model)
        provenance["interval_gate"] = crumb
        if refusal is not None:
            return None, refusal, provenance

        resolved_profile = profile if profile is not None else load_staked_probability_profile()[0]
        # PHASE-AWARE PROFILE READ (lane sim-stake-earned-profile, user decision (a) 2026-10-22).
        # With a slate date the profile is read on the 4-part `sport|market|segment|phase` key
        # ONLY, so a cell fitted on one season phase never stakes another. An unplaceable phase
        # reads as "unknown", which no fit writes, so it finds no fitted cell (the safe
        # direction). Without a date the read is the 3-part key, exactly as before.
        phase = None
        if selected_date:
            from syndicate.features.shared.season_phase import season_phase

            phase = season_phase(row.get("sport"), selected_date) or "unknown"
            provenance["staked_probability_phase"] = phase
        basis = resolved_profile.staked_basis(row.get("sport"), row.get("market"), row.get("segment"), phase=phase)
        if basis == STAKED_BASIS_BLEND:
            beta = resolved_profile.beta_for(row.get("sport"), row.get("market"), row.get("segment"), phase=phase)
            blended = staked_probability(fair, raw_model, beta=beta)
            if blended is not None and 0.0 < blended < 1.0:
                model_probability = blended
                provenance["blend_beta"] = beta
                provenance["staked_probability_version"] = resolved_profile.version
        elif basis == STAKED_BASIS_MARKET:
            # LANE `sim-stake-unfitted-market-only` (todo #704; loan of this block from lane
            # `published-negative-ev`): a cell with no fitted beta stakes the MARKET fair when
            # `SYNDICATE_STAKED_PROBABILITY_UNFITTED` says so -- beta 0, the price-shopping stake
            # `stake_attribution` computes as its EV-only counterfactual. Absent flag = `raw` = the
            # additive model above, bit for bit. Refuses nothing: the interval gate already ran.
            model_probability = fair
            provenance["staked_probability_version"] = MARKET_BASIS_VERSION_PREFIX + str(resolved_profile.version)

    score = row.get("score")
    price_reliability = _as_float(score.get("price_reliability")) if isinstance(score, Mapping) else None
    if price_reliability is None:
        return None, "no_price_reliability", provenance

    return (
        SizingInputs(
            american_price=price,
            market_fair_probability=fair,
            model_probability=model_probability,
            price_reliability=price_reliability,
        ),
        None,
        provenance,
    )


def sizing_candidate(row: Mapping[str, Any], inputs: SizingInputs) -> dict[str, Any]:
    """The mapping `compute_board_stake` actually reads, built explicitly.

    Deliberately NOT `{**row, ...}`. Splatting the row would let any future
    field on a shortlist row start steering the sizer by name collision --
    `bankroll_manager` reads `adjusted_edge`, `edge`, `confidence`,
    `volatility_score` and `odds` off whatever mapping it is handed. Listing the
    keys here means the sizer's inputs are exactly the four derived above plus
    the identity needed to group exposure, and adding a fifth is a visible edit.
    """
    return {
        # `implied_probability` is deliberately absent; the sizer derives it
        # from `odds`. See the module docstring.
        #
        # FEE-INCLUSIVE FOR A VENUE ROW: the price the sizer sees is what one $1
        # contract actually COSTS (venue price + fee), so Kelly sizes the bet that is
        # really being bought. The COMMITTED price (`inputs.american_price`, the
        # position's `price`) is left alone -- it is what the order is sent at.
        "odds": _fee_inclusive_odds(inputs.american_price, row.get("venue_fee_per_contract")),
        "model_probability": inputs.model_probability,
        # THE VISIBLE EDIT the docstring above promised (P2, 2026-09-08). Read by
        # `compute_bet_size` ONLY under `SYNDICATE_KELLY_ON_FAIR`; absent that
        # flag it is carried and ignored, and the module docstring's warning
        # about handing the sizer a fair still holds -- it is now a named
        # basis (`kelly_basis`) rather than a silent substitution.
        "fair_probability": inputs.market_fair_probability,
        # Feeds `cap_fraction` only, which almost never binds -- see the
        # module docstring. The real trust discount is applied by
        # `apply_price_reliability` below, not here.
        "confidence": inputs.price_reliability,
        # Read by `_exposure_group_key` so correlated legs on one game are
        # budgeted together rather than treated as independent.
        "sport": row.get("sport"),
        "sport_slug": row.get("sport"),
        "event_id": row.get("event_id"),
        # Read by `apply_exposure_budgets` to decide which leg in a game keeps
        # its full stake. The board's own blended score is the right ordering.
        "adjusted_score": _score_value(row),
    }


def _min_ev_tuner_state_for_commit() -> dict[str, Any]:
    """The per-cell min_ev overrides, read ONCE per commit -- and only in `apply` mode.

    Lane `min-ev-tuner-shadow`. In `shadow` (the fleet's mode: the key is unset) and
    `off` this returns {} without touching the store, and `_min_ev_cut` then returns
    the base for every row, so the commit is byte-identical to before the wiring.
    Any failure is {} too: an unreadable tuner state means the base cut, never a
    looser one.
    """
    try:
        from syndicate.features.shared.min_ev_tuner import MODE_APPLY, cell_clv_mode, load_state, tuner_mode

        # The whole-cell CLV rule (`SYNDICATE_MIN_EV_TUNER_CELL_CLV=apply`) reads the same state.
        return load_state() if MODE_APPLY in (tuner_mode(), cell_clv_mode()) else {}
    except Exception:  # noqa: BLE001 -- fail to the base, never to a looser cut
        return {}


def _min_ev_cut(
    row: Mapping[str, Any], base: float, selected_date: str, state: Mapping[str, Any]
) -> tuple[float, str]:
    """(cut line, `base` | `tuned_cell`) for one row. See `min_ev_tuner.effective_min_ev_pct`."""
    try:
        from syndicate.features.shared.min_ev_tuner import effective_min_ev_pct

        return effective_min_ev_pct(row, base_min_ev_pct=base, selected_date=selected_date, state=state)
    except Exception:  # noqa: BLE001
        return float(base), "base"


_FEE_VENUE_BOOKS = frozenset({"kalshi", "polymarket", "novig", "prophetx"})


def _require_net_of_fee() -> bool:
    import os

    return str(os.environ.get("SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE") or "").strip().lower() in {"1", "true", "yes", "on"}


def _row_book(row: Any) -> str:
    quote = row.get("quote") if isinstance(row, Mapping) and isinstance(row.get("quote"), Mapping) else {}
    return str(quote.get("bookmaker") or (row.get("bookmaker") if isinstance(row, Mapping) else "") or "").strip().lower()


def _is_fee_venue_row(row: Any) -> bool:
    return _row_book(row) in _FEE_VENUE_BOOKS


def _min_ev_net_of_fee_pct() -> float:
    """A venue row must beat this EV AFTER the venue's fee. 0.0 = "positive after fees".

    `SYNDICATE_PORTFOLIO_MIN_EV_NET_OF_FEE_PCT` overrides; an unreadable value falls back
    to 0.0 rather than to something permissive.
    """
    import os

    raw = str(os.environ.get("SYNDICATE_PORTFOLIO_MIN_EV_NET_OF_FEE_PCT") or "").strip()
    try:
        value = float(raw) if raw else 0.0
    except ValueError:
        return 0.0
    return value if value == value else 0.0


def _fee_inclusive_odds(american: Any, fee_per_contract: Any) -> Any:
    """American odds for a contract costing its price PLUS the venue's per-contract fee.

    Unchanged when there is no fee (every sportsbook row, every non-venue plan). If the
    fee would push the cost to $1 or more there is nothing to size, and the original
    price is returned so the sizer's own zero-edge handling applies unchanged.
    """
    fee = _as_float(fee_per_contract)
    price = _as_float(american)
    if not fee or fee <= 0 or price is None or price == 0:
        return american
    implied = 100.0 / (price + 100.0) if price > 0 else abs(price) / (abs(price) + 100.0)
    cost = implied + fee
    if not 0.0 < cost < 1.0:
        return american
    return (100.0 * (1.0 - cost) / cost) if cost < 0.5 else (-100.0 * cost / (1.0 - cost))


def _score_value(row: Mapping[str, Any]) -> float | None:
    score = row.get("score")
    if isinstance(score, Mapping):
        return _as_float(score.get("score"))
    return None


def position_key(row: Mapping[str, Any]) -> str:
    """A stable identity for one committed bet.

    Hashed over the identity tuple PLUS the side, the line and the book, because
    those three are what make it a different bet rather than a different view of
    the same market. `learnings.md` is explicit that a wrongly resolved identity
    "prices a projection against a different human being, which is worse at any
    stake than no bet" -- and this key is what Stage B's idempotency and Stage
    C's settlement join will both hang off, so it is an identity or it is
    nothing.
    """
    return _position_key_over(row, _POSITION_IDENTITY_FIELDS)


def legacy_position_key(row: Mapping[str, Any]) -> str:
    """The PRE-2026-08-30 key, with `commence_time` still in the tuple.

    Emitted alongside the real key so the duplicate guard can recognise orders
    placed before the fix. WITHOUT THIS, THE FIX CAUSES THE BUG IT REMOVES:
    `idempotency_key` takes `position_key` as its first component, so changing
    the formula changes the key of EVERY open position at once, and the very
    next commit would see the entire open book as bets it had never placed.

    One duplicate is what prompted this change; deploying it naively would have
    produced one per open position, simultaneously, on live money.

    Delete this and its plumbing once no ledger row predates the change --
    which is a date, not a judgement: no order older than the deploy remaining
    in a non-terminal state.
    """
    return _position_key_over(row, _LEGACY_POSITION_IDENTITY_FIELDS)


def _position_key_over(row: Mapping[str, Any], fields: tuple[str, ...]) -> str:
    quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
    parts = [str(row.get(field) or "") for field in fields]
    parts.append(str(row.get("side") or ""))
    parts.append(str(row.get("line") if row.get("line") is not None else ""))
    parts.append(str(quote.get("bookmaker") or ""))
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


_SIM_VIEW_FIELDS = ("sim_view", "sim_line_gap", "sim_probability_railed")


def _sim_view_of(row: Mapping[str, Any]) -> dict[str, Any]:
    """THE SIM'S OWN VERDICT on this row, in the board's own words.

    Returns all three keys always. In practice the board always reaches a
    verdict -- every branch of `_layer2_board_columns` sets one, and `"none"`
    is the verdict for a row it has nothing to say about -- so the `None`
    case here is the defensive one: it fires only if that function raises.
    On a STORED order `None` means something different and more common: the
    order was placed before this field existed. The
    caller stamps them onto the position, `execute_portfolio` copies them onto
    the `OrderRequest`, and `execution_ledger` persists them -- so a settled bet
    can be split by what the sim thought of it, which the 947 graded bets of
    2026-09-03 could not be.

    ONE RULE, ONE IMPLEMENTATION, AND THAT IS WHY THIS IMPORTS A PRIVATE NAME.
    `sim_view` is decided in `_layer2_board_columns`, which the BOARD calls
    (through `layer2_rows_to_board_cards`) on this same row object. Recomputing
    the rule here would be a second contract that can disagree with the first --
    the failure `layer2_rows_to_board_cards`'s own docstring names: "emitting a
    second, parallel card shape would be a second contract that can disagree
    with the first". The board attaches the verdict to `shortlist["cards"]`
    while the commit path prices `shortlist["rows"]`, and those are different
    objects, so there is nothing to read it off. Calling the board's own
    function is the only way an order records the verdict the board PUBLISHED
    rather than a lookalike computed twice.

    THE IMPORT IS AT MODULE SCOPE WITH NO `try` AROUND IT, deliberately. If
    that function is renamed this must fail LOUDLY at import rather than
    degrade to a null verdict on every order -- a silent null here is
    indistinguishable from "the sim had no view", which is the exact
    distinction these fields exist to carry. `tests/test_order_sim_view.py`
    pins the coupling so a rename is a red test, not a production surprise.

    `sim_probability_railed` IS TRI-STATE ON PURPOSE. `False` means the board
    computed a verdict and the probability was on-scale; `None` means no
    verdict was computed at all. The board omits the key entirely when a row is
    not railed, so mapping absent -> `False` here would fold "not asked" into
    "asked, and fine" -- the same conflation `_as_optional_float` refuses for a
    `0.0` edge one layer down.
    """
    quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
    score = row.get("score") if isinstance(row.get("score"), Mapping) else {}
    try:
        columns = _layer2_board_columns(row, quote, score)
    except Exception:
        # A verdict we could not compute must read as ABSENT, never as "the sim
        # had no view". Pricing a bet is not the place to raise over a display
        # column -- and it is not the place to invent one either.
        return {field: None for field in _SIM_VIEW_FIELDS}

    view = columns.get("sim_view")
    if not view:
        return {field: None for field in _SIM_VIEW_FIELDS}
    return {
        "sim_view": str(view),
        # SET ONLY ON A `contradicts` ROW. A contradiction is computed in
        # exactly the branch where `model_edge_pct` is None, so such a row
        # reaches an order only when it is sized on MARKET FAIR -- its sport is
        # named in `_market_fair_sports()` and it is not in play. The same holds
        # for `unpriced` and `none` (`paper_settlement.SIM_VIEW_MARKET_FAIR_ONLY`).
        #
        # THIS COMMENT USED TO SAY those rows could not reach an order and this
        # column would be null on 100% of orders. True with no sport
        # allowlisted; false from 2026-09-04 (`ncaaf`), and on 2026-09-16 (all
        # eight sports) the paper ledger held 37 `contradicts` orders for
        # 09-16..09-17. Its nullness is no longer evidence of anything.
        "sim_line_gap": _as_float(columns.get("sim_line_gap")),
        "sim_probability_railed": bool(columns.get("sim_probability_railed")),
    }


def commit_portfolio(
    rows: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
    *,
    selected_date: str,
    settings: PortfolioSettings | None = None,
    settled_sample_size_by_sport: Mapping[str, int] | None = None,
    prefer_placeable: bool = False,
    on_refuse: Any = None,
) -> dict[str, Any]:
    """Rank -> size -> budget -> cut. Returns the committed plan.

    Every row that does not make it is counted under a named reason, and the
    reasons sum to `rows_in`. That is not bookkeeping for its own sake: a plan
    with zero positions is a routine outcome (a thin slate, a strict floor) and
    an alarming one (nothing is being fed) and the only thing that tells them
    apart is which reason the rows landed under.
    """
    refuse_if_compute_in_request_path("commit_portfolio")

    resolved = settings or resolve_settings()
    samples = dict(settled_sample_size_by_sport or {})
    refusals: dict[str, int] = {}
    # WHICH MARKETS DIE WHERE. The bare `refusals` counter says 98 rows had no
    # model edge and 78 missed the EV floor; it cannot say whether those were
    # props or game lines, so "why are no prop positions being taken" is
    # unanswerable from it. Kalshi's inventory is prop-heavy -- its
    # `sources_offered` sample is batter_home_runs, strikeouts, player_threes --
    # which makes that exactly the question its refusals need to answer.
    #
    # Same defect twice fixed elsewhere tonight: a counter that names a problem
    # while withholding the data needed to act on it.
    refusals_by_market: dict[str, dict[str, int]] = {}
    # THE SAME CUT, ONE DIMENSION OVER, and it answers a question the market cut
    # cannot. Measured 2026-09-03 across 4 days and 4 venues: 6,312 of 6,722
    # in-scope rows (93.9%) were refused `no_model_edge_pct`, while the BOARD's
    # own projection join reported healthy coverage for MLB (1,472/1,645 = 89%)
    # and NFL (6,643/8,736 = 76%) on the same day. Those two readings cannot both
    # describe the same sport, and with no sport on the refusal there is no way
    # to tell which sports the venue-scoped misses belong to -- board coverage
    # does not transfer, because a venue plan only contains rows that venue
    # quotes. Without this the gap is unattributable and stays a guess.
    refusals_by_sport: dict[str, dict[str, int]] = {}
    rows_in = 0
    # Counted ON THE ROWS (see `sim_coverage` below), never derived from a
    # refusal counter: EV-only rows can be sized or refused for other reasons.
    rows_with_sim_edge = 0

    def refuse(reason: str, row: Any = None) -> None:
        refusals[reason] = refusals.get(reason, 0) + 1
        # THE LIVE VERDICT'S OBSERVER (`live_verdict.RefusalSink`, todo #861 step 3b): told which row was
        # refused and why, and read back by nothing here, so the plan is the same with or without it.
        if on_refuse is not None:
            on_refuse(row, reason)
        market = ""
        sport = ""
        if isinstance(row, Mapping):
            market = str(row.get("market") or "").strip().lower()
            sport = str(row.get("sport") or "").strip().lower()
        # `unkeyed` rather than dropping the count: a refusal whose row carries
        # no market is still a refusal, and silently omitting it would make the
        # per-market totals disagree with `refusals` for no visible reason.
        bucket = refusals_by_market.setdefault(reason, {})
        key = market or "unkeyed"
        bucket[key] = bucket.get(key, 0) + 1
        # Same `unkeyed` contract, for the same reason.
        sport_bucket = refusals_by_sport.setdefault(reason, {})
        sport_key = sport or "unkeyed"
        sport_bucket[sport_key] = sport_bucket.get(sport_key, 0) + 1

    # ONE profile read per commit, passed to every row. Absent artifact ==
    # `DEFAULT_PROFILE` == every beta 0.0 == the pre-P2 derivation, bit for bit.
    blend_profile, _blend_profile_meta = load_staked_probability_profile()

    # THE PER-CELL CUT (lane min-ev-tuner-shadow). One state read per commit, and
    # none at all unless SYNDICATE_MIN_EV_TUNER=apply. `min_ev_cut_sources` counts
    # which cut each row was judged against and `tuned_min_ev_refusals` the refusals
    # a TUNED cut made, so a reader can separate the two populations without guessing.
    min_ev_state = _min_ev_tuner_state_for_commit()
    min_ev_cut_sources: dict[str, int] = {}
    tuned_min_ev_refusals: dict[str, int] = {}

    # WHAT DECIDED EACH SIM EDGE'S RIGHT TO SIZE, counted on the rows that carry
    # one (lane `sim-sizing-skill-gate`). The production reading for the gate is
    # this counter plus `sim_share_of_stake` on the positions.
    sim_sizing: dict[str, int] = {}

    priced: list[dict[str, Any]] = []
    for row in rows or ():
        rows_in += 1
        if isinstance(row, Mapping) and _as_float(row.get("model_edge_pct")) is not None:
            rows_with_sim_edge += 1
            basis = _sim_sizing_basis(row) or "unknown"
            sim_sizing[basis] = sim_sizing.get(basis, 0) + 1
        if not isinstance(row, Mapping):
            refuse("row_not_a_mapping", None)
            continue

        # NO SPORT OR MARKET-FAMILY EXCLUSION HERE, BY USER DECISION (2026-09-16,
        # `learnings.md`, lane `portfolio-no-family-exclusion`): every row is judged
        # on its own sim edge, EV and stake. `#615`'s `sport:family` exclusion stood
        # here and refused 1,795 MLB prop rows by name on the 09-16 plan.
        # IN-PLAY PRICE SHOPPING (lane `layer2-live-scorecard-gate`). Before
        # pricing, for the same reason as the exclusion above: a refused row must
        # not be re-seated, and the counters below describe only rows in scope.
        # See `_in_play_market_fair_allowed` for the measurement.
        if _refuses_key_player_out(row):
            refuse("key_player_out", row)
            continue
        if _refuses_in_play_market_fair(row):
            refuse("in_play_market_fair", row)
            continue
        if _refuse_started_game_on() and _refuses_started_game(row):
            refuse("game_started", row)
            continue
        inputs, reason, provenance = sizing_inputs_with_provenance(
            row, profile=blend_profile, selected_date=selected_date
        )
        if inputs is None:
            refuse(reason or "unknown", row)
            continue

        ev_pct = _as_float(row.get("ev_pct"))
        min_ev_cut, min_ev_source = _min_ev_cut(row, resolved.min_ev_pct, selected_date, min_ev_state)
        min_ev_cut_sources[min_ev_source] = min_ev_cut_sources.get(min_ev_source, 0) + 1
        if ev_pct is None or ev_pct < min_ev_cut:
            refuse("below_min_ev_pct", row)
            if min_ev_source == "tuned_cell":
                tuned_min_ev_refusals["below_min_ev_pct"] = tuned_min_ev_refusals.get("below_min_ev_pct", 0) + 1
            continue
        # Its own refusal name, so the counter says how many bets the fair's noise alone removed.
        effective_ev = _effective_ev_pct(row)
        if effective_ev is None or effective_ev < min_ev_cut:
            refuse("below_min_ev_pct_after_fair_noise", row)
            if min_ev_source == "tuned_cell":
                tuned_min_ev_refusals["below_min_ev_pct_after_fair_noise"] = (
                    tuned_min_ev_refusals.get("below_min_ev_pct_after_fair_noise", 0) + 1
                )
            continue
        # THE FAIR'S MEASURED SIDE LEAN (`FAIR_LEAN_CELLS`, default off), by its own name, so the
        # counter says how many bets the calibration alone removed. An under's shift is positive
        # and never refuses here.
        fair_lean_ev = _fair_lean_ev_pct(row)
        if fair_lean_ev and effective_ev + fair_lean_ev < min_ev_cut:
            refuse("below_min_ev_pct_after_fair_lean", row)
            if min_ev_source == "tuned_cell":
                tuned_min_ev_refusals["below_min_ev_pct_after_fair_lean"] = (
                    tuned_min_ev_refusals.get("below_min_ev_pct_after_fair_lean", 0) + 1
                )
            continue
        # THE VENUE'S FEE COMES OFF BEFORE SUBMIT (user decision 2026-09-21: "we should
        # have the fee deduction prior to submit not at submit"). A venue-scoped row
        # carries its EV net of that venue's fee (`venue_scope`) and must still be
        # POSITIVE after it (user decision 2026-09-21, "Positive after fees"): the 2%
        # minimum above keeps applying to the venue price. Refused by its own name so
        # the counter says how many bets the fee alone removed. Rows with no venue fee
        # are unchanged.
        #
        # WHY NOT 2% AFTER THE FEE: measured on the 09-08..09-20 paper venue orders
        # (746 inside the ceiling), that bar kept 85 (0.0% ROI net of fees) and removed
        # 661 that returned +3.9% net; "positive after fees" keeps 415 (+4.2% net) and
        # drops 331 negative after the fee. Noisy either way -- the floor is a setting.
        ev_net = _as_float(row.get("ev_pct_net_of_fee"))
        if ev_net is not None and ev_net <= _min_ev_net_of_fee_pct():
            refuse("below_min_ev_pct_net_of_fee", row)
            continue
        # AN EXCHANGE ROW WITH NO AFTER-FEE VALUE IS REFUSED AND LOGGED (default off; `SYNDICATE_PORTFOLIO_REQUIRE_NET_OF_FEE`).
        # 4 of 7,259 rows on the 12-25 build slipped through here because `ev_net` was missing, so the gate above never
        # ran. Absent = off: the row passes exactly as before.
        if ev_net is None and _require_net_of_fee() and _is_fee_venue_row(row):
            refuse("missing_net_of_fee_ev", row)
            print(f"PORTFOLIO_REFUSE missing_net_of_fee_ev sport={row.get('sport')} "
                  f"book={_row_book(row)}", flush=True)
            continue

        sport = str(row.get("sport") or "").strip().lower()
        candidate = sizing_candidate(row, inputs)
        try:
            candidate["stake"] = compute_board_stake(
                candidate, settled_sample_size=samples.get(sport, 0)
            )
        except Exception:
            refuse("sizing_failed", row)
            continue
        # Stamped on the stake breadcrumb BEFORE `apply_price_reliability`
        # copies it, so the provenance rides every later view of this number.
        candidate["stake"].update(
            {
                "staked_probability_version": provenance["staked_probability_version"],
                "blend_beta": provenance["blend_beta"],
                "model_probability_raw": provenance["model_probability_raw"],
                "interval_gate": provenance["interval_gate"],
                # Why the sim did or did not size this stake. None: no sim edge.
                "sim_sizing": _sim_sizing_basis(row),
            }
        )
        if (_as_float(candidate["stake"].get("stake_fraction")) or 0.0) <= 0.0:
            refuse("zero_kelly_stake", row)
            continue
        apply_price_reliability(candidate, inputs)
        attribution = stake_attribution(
            row, inputs, settled_sample_size=samples.get(sport, 0), profile=blend_profile
        )
        priced.append(
            {"row": row, "inputs": inputs, "candidate": candidate, "attribution": attribution}
        )

    # Exposure budgeting BEFORE the count cut, so the per-game cap sees every
    # correlated leg rather than only the ones that survived truncation --
    # trimming first would let two legs of a three-leg group look independent.
    exposure = apply_exposure_budgets([item["candidate"] for item in priced])

    # THE CUT IS BY SCORE, AND IN A VENUE PLAN THAT IS NOT ENOUGH.
    #
    # A venue-scoped row priced from the AGGREGATOR carries no venue contract
    # id and can never be bought at that venue -- `scope_rows_to_venue` records
    # which book priced it in `price_source`. Ranking those against placeable
    # rows lets a bet we cannot make consume one of `max_positions` (12) slots
    # and push out one we can.
    #
    # Measured 2026-08-25 5:17:58 PM Central, the first Kalshi plan that ever
    # priced off Kalshi's own book: 161 of 233 rows were venue-priced, 40 were
    # cut here, and the single position that survived was
    # `price_source=aggregator` -- unplaceable, and holding the only slot that
    # mattered. `ORDER_PATH venue=kalshi` refused it `no_venue_ticker`.
    #
    # PLACEABILITY IS PRIMARY, NOT A TIEBREAK, and that is the whole decision:
    # an unplaceable row's score is a statement about a bet we cannot hold, so
    # ranking it above one we can optimises a book nobody can own. Nothing is
    # DROPPED -- aggregator rows still fill whatever slots remain, and the
    # restricted-vs-unrestricted comparison still has its full population.
    #
    # OFF BY DEFAULT so the main plan is provably unchanged: its rows carry no
    # `price_source` at all, and an implicit "is the field present" test would
    # make that guarantee depend on a field nobody set. The venue loop opts in.
    def _rank(item: Mapping[str, Any]) -> tuple[int, float]:
        # `_cut_rank_score`, not the raw score: a sim that may not size may not
        # win a slot either (lane `sim-sizing-skill-gate`).
        score = _cut_rank_score(item["row"])
        if score is None:
            score = float("-inf")
        if not prefer_placeable:
            return (0, score)
        placeable = str(item["row"].get("price_source") or "") == "venue_feed"
        return (1 if placeable else 0, score)

    priced.sort(key=_rank, reverse=True)
    if len(priced) > resolved.max_positions:
        for dropped in priced[resolved.max_positions :]:
            refuse("beyond_max_positions", dropped["row"])
        priced = priced[: resolved.max_positions]

    # The slate ceiling. Scaled proportionally rather than truncated: Kelly
    # fractions are meaningful relative to each other, so shrinking the whole
    # book preserves the portfolio's composition where dropping its tail would
    # change which bets are in it. The factor is reported so the reduction is
    # never silent.
    total_fraction = sum(
        _as_float((item["candidate"].get("stake") or {}).get("stake_fraction")) or 0.0
        for item in priced
    )
    ceiling = resolved.max_slate_exposure_fraction
    slate_scale = 1.0
    if total_fraction > ceiling and total_fraction > 0:
        slate_scale = ceiling / total_fraction

    positions: list[dict[str, Any]] = []
    sim_dollars = 0.0
    for item in priced:
        row, inputs, candidate = item["row"], item["inputs"], item["candidate"]
        stake = dict(candidate.get("stake") or {})
        pre_budget = _as_float(stake.get("stake_fraction_pre_exposure"))
        fraction = (_as_float(stake.get("stake_fraction")) or 0.0) * slate_scale
        dollars = round(fraction * resolved.bankroll_units, 2)
        if dollars < resolved.min_stake_units:
            # Not rounded up. A position too small to place is not a position,
            # and inflating it to the minimum would silently overbet the row
            # the sizer just said to bet least on.
            refuse("below_min_stake", row)
            continue
        # Scale the EV-only counterfactual by whatever the budgeting and the
        # slate ceiling did to the real stake, so the two are comparable at the
        # size actually committed rather than at the pre-budget one.
        raw = item["attribution"]
        budget_scale = (fraction / pre_budget) if pre_budget else 1.0
        # Quantise the counterfactual to the SAME precision the committed
        # fraction carries. `apply_exposure_budgets` rounds to 5dp and
        # `apply_price_reliability` to 6dp, and differencing across that
        # mismatch reported a 2e-06 artifact as a 0.15% sim contribution on a
        # row whose sim edge was exactly zero. A decomposition that invents a
        # component out of rounding is worse than none.
        ev_only = round(raw["_ev_only_basis"] * budget_scale, 5)
        sim_delta = round(fraction - ev_only, 6)
        # NOT clamped at zero. A small NEGATIVE sim edge still clears Kelly on a
        # good enough price, so the sim can legitimately SHRINK a position it
        # did not veto -- and that is exactly the kind of contribution S6 needs
        # to be able to score. Clamping would hide the sim's losses and keep
        # only its gains, which is how a component gets credited for an edge it
        # does not have.
        attribution = {
            "stake_fraction_ev_only": ev_only,
            "stake_fraction_sim_delta": sim_delta,
            "sim_share_of_stake": round(sim_delta / fraction, 4) if fraction else None,
            "stake_dollars_ev_only": round(ev_only * resolved.bankroll_units, 2),
            "stake_dollars_sim_delta": round(sim_delta * resolved.bankroll_units, 2),
            "side_picked_by": raw["side_picked_by"],
        }
        sim_dollars += attribution["stake_dollars_sim_delta"]
        quote = row.get("quote") if isinstance(row.get("quote"), Mapping) else {}
        position = {field: row.get(field) for field in _POSITION_IDENTITY_FIELDS}
        position.update(
            {
                # WHAT A POSITION *IS* AND WHAT IT *CARRIES* ARE TWO LISTS, and
                # this line used to be the only one. The projection above is
                # over the IDENTITY tuple, so the moment `commence_time` left
                # that tuple -- correctly, it had put ~$9.12 on the board where
                # one bet was intended -- it also left the position PAYLOAD,
                # the `OrderRequest` built from it, and every ledger row after.
                #
                # MEASURED 2026-08-31, a perfect temporal split across 59 live
                # orders and every sport:
                #     WITH commence_time    28   submitted 16:41:53 .. 18:59:26
                #     WITHOUT               31   submitted 19:05:14 .. 03:40:39
                # Zero overlap. It reads as a SOCCER gap (18 of 19 missing)
                # only because soccer's orders are the recent ones; MLB and
                # WNBA lose it identically after the cutover.
                #
                # It is restored HERE, in the carried block, and deliberately
                # NOT in `_POSITION_IDENTITY_FIELDS` -- putting it back there
                # would re-create the double-bet this repo just paid for. A
                # restated kickoff must not mint a new position; it must still
                # be legible on the order.
                "commence_time": row.get("commence_time"),
                "position_key": position_key(row),
                # Carried so `record_order` can recognise a pre-fix order. See
                # `legacy_position_key`.
                "legacy_position_key": legacy_position_key(row),
                # STAMPED FROM THE SAME ROW, IN THE SAME RUN. `record_openings`
                # wrote this row's opening moments earlier in
                # `layer2_shortlist.py`, from this same row -- so computing the
                # ledger's key here is exact by construction rather than a
                # reconstruction that has to be trusted. Stage C's whole gate is
                # a CLV number, and a CLV number needs the opening this bet was
                # taken against; `#505` is what a join keyed on a reconstruction
                # costs (4,560 `no_key_match` of 8,276). `None` when the row
                # cannot be keyed at all, which is the ledger's own rule applied
                # by the ledger's own code.
                "opening_key": opening_key_for_row(row),
                # THE SPORT'S OWN GAME ID, carried because live win/loss needs
                # it and `event_id` is not it. MLB's live feed is keyed by
                # `gamePk`; an order holding only the OddsAPI event id cannot
                # be looked up at all, which is what stopped `bet_status` from
                # having a resolver. Copied from whichever field the row
                # carries -- `gamePk` on MLB/NFL rows, `game_id` elsewhere.
                # DELIBERATELY NOT `row.get("game_pk")`, which the board sets
                # from `event_id` -- the OddsAPI hash, a different id space from
                # StatsAPI's numeric gamePk (`intelligence_contracts` documents
                # the split). Stamping it would produce a field that LOOKS
                # populated and is the wrong id, which is worse than None:
                # `bet_status_mlb` can recover a real gamePk from the matchup,
                # but only if it is not handed a plausible-looking wrong one
                # first. Leave this None when the row has no native id.
                "game_pk": row.get("gamePk") or row.get("game_id") or None,
                "side": row.get("side"),
                "line": row.get("line"),
                "book": quote.get("bookmaker"),
                # American odds, the price this was committed at. Stage B's
                # ledger records it again at submit time; a difference between
                # the two IS the slippage and must stay visible.
                "price": inputs.american_price,
                # DOLLARS. Named so it can never be confused with
                # bankroll_manager's `stake_units`, which is percent-of-bankroll
                # x 100 and is a different quantity entirely.
                "stake_dollars": dollars,
                "stake_fraction": round(fraction, 6),
                "ev_pct": _as_float(row.get("ev_pct")),
                "model_edge_pct": _as_float(row.get("model_edge_pct")),
                # WHAT THE SIM THOUGHT OF THIS ROW, alongside how much it
                # liked it. `model_edge_pct` is the sim's RATING and these are
                # its VERDICT, and the two are not the same claim: `#445`'s
                # `disagrees` says "worse than the price implies", while
                # `contradicts` says the projection points the OTHER WAY from
                # the side being taken. Split out so a settled book can be cut
                # by either.
                #
                # NOT DERIVABLE FROM WHAT IS ALREADY STORED, which is the test
                # `order-model-view` used to cut five fields to two: `sim_view`
                # is a function of `projection`, `side` and `line` as they were
                # AT COMMIT TIME, and the plan holding them is rewritten on
                # every board build -- minutes later there is nothing left to
                # recompute it from.
                **_sim_view_of(row),
                # THE PRICE COST OF BEING RESTRICTED TO THIS VENUE, carried
                # through from `venue_scope`. On an unrestricted row these are
                # absent and stay None -- there is no "best book elsewhere" when
                # the row already took the best book.
                #
                # These were being DROPPED here: `venue_scope` set them on the
                # scoped row, the position was built from an explicit field list
                # that did not name them, and paper2's comparison table read them
                # anyway. It rendered nothing for months because paper2 had zero
                # positions; the first slate that produced one 500'd the page.
                # Half of what the two-book comparison exists to show is exactly
                # this gap, so carrying them is the fix and the template guard is
                # only the seatbelt.
                "unrestricted_price": _as_float(row.get("unrestricted_price")),
                "unrestricted_ev_pct": _as_float(row.get("unrestricted_ev_pct")),
                "unrestricted_bookmaker": row.get("unrestricted_bookmaker"),
                "venue": row.get("venue"),
                # THE EV NET OF THE VENUE'S FEE that the net-of-fee floor judged this
                # row on (`venue_scope`). Carried so the ledger can record it (lane
                # paper-alongside-live copies it onto paper rows): the min_ev tuner's
                # net-floor RAISE reads it (findings_2026-10-19_min_ev_tuner_backtest.md,
                # pre-registration amendment 2026-10-20T18:54Z). None on an
                # unrestricted row, which has no venue fee.
                "ev_pct_net_of_fee": _as_float(row.get("ev_pct_net_of_fee")),
                "price_source": row.get("price_source"),
                # The exchange contract this position would be placed on. None
                # on an unrestricted row -- there is no single contract when the
                # price came from an aggregator's best-of-many.
                "venue_ticker": row.get("venue_ticker"),
                "model_probability": round(inputs.model_probability, 5),
                "market_fair_probability": round(inputs.market_fair_probability, 5),
                "price_reliability": round(inputs.price_reliability, 5),
                "board_score": _score_value(row),
                # THE S6 INPUT. See `stake_attribution` -- this is what lets
                # settlement decompose CLV by component. It was the stated
                # condition for raising `_SCORE_SIM_WEIGHT` off 0.0; the weight
                # is now 0.125 capped at 1.5, raised on a SCREEN
                # (`score_sim_weight_impact.py`: 0/286 negative-EV rows promoted)
                # rather than on this decomposition, which still has no settled
                # sample to run against.
                "attribution": attribution,
                # The full breadcrumb, so the number is inspectable rather than
                # trusted: which Kelly fraction, shrunk by how much, on what
                # settled evidence.
                "sizing": {
                    # WHAT THIS STAKE IS BET ON. Without it, model-edge and
                    # market-fair positions land in one settlement pool and
                    # their ROIs stop being separable -- two different claims
                    # averaged into one uninterpretable number.
                    "basis": sizing_basis_of(row),
                    # P2 (2026-09-08): what the model probability was
                    # differenced against, and how it was derived. All four
                    # read `implied` / `unfitted` / 0.0 / gate `off` unless a
                    # flag or a fitted profile says otherwise.
                    "kelly_basis": stake.get("kelly_basis"),
                    "staked_probability_version": stake.get("staked_probability_version"),
                    "blend_beta": stake.get("blend_beta"),
                    "model_probability_raw": stake.get("model_probability_raw"),
                    "interval_gate": stake.get("interval_gate"),
                    # Lane `sim-sizing-skill-gate`: why the sim did or did not size
                    # this stake. Stamped on the breadcrumb above, and it has to be
                    # listed here too, or the position never carries it.
                    "sim_sizing": stake.get("sim_sizing"),
                    "kelly_fraction": stake.get("kelly_fraction"),
                    "kelly_multiplier": stake.get("kelly_multiplier"),
                    "sample_credibility": stake.get("sample_credibility"),
                    "settled_sample_size": stake.get("settled_sample_size"),
                    "cap_fraction": stake.get("cap_fraction"),
                    "price_reliability_factor": stake.get("price_reliability_factor"),
                    "stake_fraction_pre_reliability": stake.get("stake_fraction_pre_reliability"),
                    "stake_fraction_pre_exposure": stake.get("stake_fraction_pre_exposure"),
                    "exposure_capped": stake.get("exposure_capped"),
                    "exposure_group_size": stake.get("exposure_group_size"),
                    "slate_scale_factor": round(slate_scale, 6),
                },
            }
        )
        positions.append(position)

    staked_dollars = round(sum(item["stake_dollars"] for item in positions), 2)
    return {
        "selected_date": selected_date,
        "generated_at": _utc_now(),
        "bankroll_units": resolved.bankroll_units,
        "settings": resolved.as_dict(),
        # Which min-EV cut each priced row met (`base` | `tuned_cell`), and the refusals a
        # tuned cut made. All `base` and {} unless SYNDICATE_MIN_EV_TUNER=apply.
        "min_ev_cut_sources": dict(sorted(min_ev_cut_sources.items())),
        "tuned_min_ev_refusals": dict(sorted(tuned_min_ev_refusals.items())),
        "positions": positions,
        "totals": {
            "positions": len(positions),
            "staked_dollars": staked_dollars,
            "staked_fraction": round(
                (staked_dollars / resolved.bankroll_units) if resolved.bankroll_units else 0.0, 6
            ),
            "slate_scale_factor": round(slate_scale, 6),
            "slate_exposure_ceiling_dollars": round(resolved.max_slate_exposure_units(), 2),
            # Plan-level answer to "how much of tonight's money is the model?"
            # -- reportable on the surface, and the aggregate S6 needs.
            "staked_dollars_sim_attributed": round(sim_dollars, 2),
            "sim_share_of_staked": (
                round(sim_dollars / staked_dollars, 4) if staked_dollars else None
            ),
            "positions_where_sim_picked_the_side": sum(
                1 for item in positions if item["attribution"]["side_picked_by"] == "simulation"
            ),
        },
        # THE SIM'S ACTUAL REACH, as a first-class number rather than something
        # to infer from the refusal counts.
        #
        # WHY IT IS REPORTED HERE AND NOWHERE ELSE. The board's own
        # `sim_component` is `_SCORE_SIM_WEIGHT * value_sim`, and it does not
        # answer this question even now that the weight is non-zero: it is a
        # CONTRIBUTION TO THE SCORE, bounded by `_SCORE_SIM_CAP_PCT`, not a count
        # of rows the sim reached.
        #
        # **THIS COMMENT SAID `sim_component` "can never be non-zero", AND THAT
        # IS FALSE.** It was true at `_SCORE_SIM_WEIGHT = 0.0` and the constant
        # is now 0.125. Measured on the served board 2026-09-04T01:2xZ: 25,830
        # rows carry a score breakdown and `sim_component` is **non-zero on
        # 5,108** of them (min -1.5000, median 0.2737, max 1.5000, 448 flagged
        # `sim_capped`). Anyone who read this line and concluded "the board is 0%
        # sim" inherited a claim that stopped being true when the constant moved.
        #
        # `rows_with_sim_edge` is the honest version: how many rows carried a
        # probability-space `model_edge_pct` at all. Measured on the served
        # shortlist 2026-08-16, that was 65 of 108. This counts it every run.
        #
        # COUNTED ON THE ROWS, NOT FROM `refusals["no_model_edge_pct"]`. That
        # derivation was exact only while every row without a sim edge was
        # refused for that reason. From 2026-09-16 (user decision, EV-only
        # staking in every sport) such a row can be SIZED or refused for another
        # reason, and the old number would have called that book 100% covered
        # (`tests/test_portfolio_commit_sim_coverage.py`).
        "sim_coverage": {
            "rows_in": rows_in,
            "rows_with_sim_edge": rows_with_sim_edge,
            "rows_without_sim_edge": rows_in - rows_with_sim_edge,
            "share_with_sim_edge": (
                round(rows_with_sim_edge / rows_in, 4)
                if rows_in
                else None
            ),
        },
        # Per sim-edge row: `full_model_edge` or `skill_scaled` (lane
        # `stop-market-withholding`, 2026-10-05). Sums to `rows_with_sim_edge`.
        "sim_sizing": {
            "mode": "skill_scaled_all",
            "by_basis": dict(sorted(sim_sizing.items())),
        },
        "rows_in": rows_in,
        "sized": len(priced),
        # Sums to `rows_in` together with `len(positions)`. A plan that cannot
        # account for every row it was given is not a plan.
        "refusals": dict(sorted(refusals.items())),
        "refusals_by_market": {
            reason: dict(sorted(markets.items(), key=lambda kv: (-kv[1], kv[0])))
            for reason, markets in sorted(refusals_by_market.items())
        },
        "refusals_by_sport": {
            reason: dict(sorted(markets.items(), key=lambda kv: (-kv[1], kv[0])))
            for reason, markets in sorted(refusals_by_sport.items())
        },
        "exposure": exposure,
    }


def stake_attribution(
    row: Mapping[str, Any],
    inputs: SizingInputs,
    *,
    settled_sample_size: int = 0,
    profile: StakedProbabilityProfile | None = None,
) -> dict[str, Any]:
    """How much of this stake is the SIM, and how much is price shopping.

    **This is the measurement `_SCORE_SIM_WEIGHT`'s own comment says nobody has
    been able to supply.** That comment (`opportunity_signals.py:352-390`) sets
    exactly one condition for raising the weight off 0.0: *"S6: `settled > 0`
    and CLV decomposed BY COMPONENT, so the EV term and the sim term can be
    compared on outcomes rather than on taste."* Decomposing CLV by component
    requires knowing, per bet, which component put the money there. Nothing
    recorded that, so the condition could never be met no matter how long
    settlement ran.

    The decomposition is exact rather than estimated, because the counterfactual
    is available: re-size the identical row with the sim's edge set to zero.
    What remains is the pure de-vig price edge -- the stake this position would
    have carried on line shopping alone.

        stake_fraction            full, as committed
        stake_fraction_ev_only    the same row with model_edge_pct = 0
        stake_fraction_sim_delta  the difference
        sim_share_of_stake        delta / full

    Measured 2026-08-22 on a representative row (`ev_pct 4.5`, `model_edge_pct
    3.2`, -110, reliability 0.82): full 0.003132, EV-only 0.001328, **sim share
    57.6%**. So the simulation is already the majority owner of the money in a
    committed position, while contributing exactly nothing to the ranking.

    **`side_picked_by` is the other half, and READ ITS SCOPE BEFORE QUOTING IT.**

    THE PREMISE THIS ARGUMENT WAS BUILT ON IS NO LONGER TRUE. It read: "at
    `_SCORE_SIM_WEIGHT = 0.0` the ranking provably cannot pick a side", because
    `blended_score` reduces to `ev_pct` and EV against a proportional de-vig is
    `1/overround - 1`, identical for every side of a market. That was correct at
    0.0. **The constant is 0.125, capped at 1.5 EV points** -- and the change was
    made FOR this reason: `opportunity_signals.py` records that at 0.0 the board
    "cannot pick a side at all" and that "any non-zero contribution makes the sim
    the entire tiebreak between two sides. That is the single largest behavioural
    change here and it is not a matter of degree." Measured on the served board
    2026-09-04: `sim_component` non-zero on **5,108 of 25,830** rows.

    **SO THE SIM NOW HAS TWO CHANNELS AND THIS FIELD SEES ONLY ONE.** The
    counterfactual below re-sizes the row with `model_edge_pct = 0`, which
    measures the SIZING channel. It does not model the RANKING channel at all.

    Therefore:
      * `side_picked_by == "simulation"` still means what it says -- the position
        exists only because the model said so; price alone would have sized it
        to zero.
      * `side_picked_by == "price_shopping"` means ONLY "price alone would have
        sized it too". It does NOT mean the sim had no hand in the row being
        there, because the sim may have ranked it onto the board in the first
        place. Do not read it as "the sim was not involved".

    What chooses a side downstream is still THIS module's refusals -- a row whose
    sim edge points the other way sizes to zero and is dropped as
    `zero_kelly_stake`. That part is unchanged and does not depend on the weight.
    """
    ev_only_row = dict(row)
    ev_only_row["model_edge_pct"] = 0.0
    ev_inputs, _ = sizing_inputs_from_row(ev_only_row, profile=profile)
    ev_only_fraction = 0.0
    if ev_inputs is not None:
        ev_candidate = sizing_candidate(ev_only_row, ev_inputs)
        ev_candidate["stake"] = compute_board_stake(
            ev_candidate, settled_sample_size=settled_sample_size
        )
        apply_price_reliability(ev_candidate, ev_inputs)
        ev_only_fraction = _as_float((ev_candidate.get("stake") or {}).get("stake_fraction")) or 0.0
    return {
        "stake_fraction_ev_only": round(ev_only_fraction, 6),
        # Filled in by the caller once exposure budgeting and the slate scale
        # have run, so the numbers describe the stake actually committed rather
        # than the pre-budget one.
        "_ev_only_basis": ev_only_fraction,
        "side_picked_by": "price_shopping" if ev_only_fraction > 0.0 else "simulation",
    }


def apply_price_reliability(candidate: dict[str, Any], inputs: SizingInputs) -> None:
    """Discount the stake by how much the PRICE can be trusted.

    Mutates `candidate["stake"]` in place, before `apply_exposure_budgets`,
    which reads the same `stake_fraction`. Records both the factor and the
    pre-discount value: a shrunk stake that cannot be un-shrunk on paper is a
    number nobody can check.

    Exists as its own step because `compute_board_stake` cannot do it -- see the
    module docstring for the measurement.
    """
    stake = dict(candidate.get("stake") or {})
    before = _as_float(stake.get("stake_fraction")) or 0.0
    factor = max(0.0, min(1.0, inputs.price_reliability))
    stake["stake_fraction_pre_reliability"] = round(before, 6)
    stake["price_reliability_factor"] = round(factor, 5)
    stake["stake_fraction"] = round(before * factor, 6)
    candidate["stake"] = stake


def sizing_input_field_names() -> tuple[str, ...]:
    """For the checklist. `dataclasses.fields`, never a name grep."""
    return tuple(f.name for f in dataclass_fields(SizingInputs))

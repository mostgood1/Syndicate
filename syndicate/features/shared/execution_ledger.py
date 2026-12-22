"""Stage B -- the record of what was actually placed, and the seam that places it.

**PAPER BY DEFAULT.** `mode` is `paper` unless something explicitly says
otherwise, and the paper path and the live path are THE SAME CODE with one
boolean between them. That is the whole point of the stage: a paper harness that
differs structurally from the live one proves nothing about the live one, so
going live is a flag flip rather than a rewrite.

--------------------------------------------------------------------------
IDEMPOTENCY IS THE LOAD-BEARING PROPERTY, NOT A NICETY
--------------------------------------------------------------------------

The placer must never run inside `refresh-worker`: that service has a documented
OOM-kill history (110 kills on 2026-08-07) and restarts mid-job. A restart
between "order submitted" and "order recorded" double-places real money. So:

1. **Write-ahead.** The record is persisted BEFORE the submit call, never after.
   A crash therefore leaves an order in `submitted` with no result, which is a
   state that can be reconciled against the venue. A crash after an unrecorded
   submit leaves nothing, which cannot.
2. **A deterministic idempotency key**, derived from the position identity and
   the slate date -- so the same bet computed twice produces the same key and
   the second write is refused rather than duplicated.
3. **Refusal, not overwrite.** `record_order` returns the EXISTING record when
   the key is already present. A retry is a no-op by construction rather than by
   the caller remembering to check.

`learnings.md` is explicit about why the key must be an identity and not a
label: *"a wrongly resolved join prices a projection against a different human
being, which is worse at any stake than no bet."* The same reasoning with money
attached.

--------------------------------------------------------------------------
STORAGE -- and why this path carries NO DATE TOKEN
--------------------------------------------------------------------------

Measured 2026-08-22 on `red-d88bvljbc2fs73epfhhg`: the keyvalue store is at
36.6% of 268.4 MB with ~170 MB headroom and `persistenceMode: journal_snapshot`,
so it journals AND snapshots to disk -- it is not a pure cache. That is what
makes it an acceptable home for this at all, and it reverses the earlier reading
of 96% which would have forced a Postgres and a three-service `blueprint_sync`.

But `_default_keyvalue_ttl_seconds` hands any path containing a date token a
**10-day TTL**, and a record of money placed must not expire. So
`_ledger_path()` is deliberately date-free, and the date lives INSIDE each
record instead. `portfolio_settings.py` makes the same choice for the same
reason, and a test pins it.

**The consequence is that this is one growing document**, which is exactly the
shape that produced the 4.9GB-chunk incident `shadow_candidate_ledger.py`
documents. Three bounds, all enforced here rather than trusted to a caller:

- **Lean records only.** The fields needed to identify, place and later grade an
  order -- never the candidate's full payload, which is what made the other
  ledger's records large enough to matter.
- **A hard record cap** with LOUD trimming: `trimmed` rides on every write and
  the trim is logged. A ledger that silently forgets is worse than one that
  refuses to grow.
- **A size check before the write**, well under the store's 8MB refusal
  ceiling, so growth is reported while it is merely growing rather than
  discovered as an opaque connection reset.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections.abc import Sequence
from typing import Any, Callable, Mapping

from syndicate.features.shared.refresh_state_store import (
    WriteConflict,
    compare_and_swap_json_file,
    read_json_file,
    read_json_file_result,
    reports_root,
    write_json_file,
)

PAPER = "paper"
LIVE = "live"

# Order lifecycle. `submitted` is the write-ahead state and is the one that
# matters: an order sitting in it after a restart was sent (or may have been)
# and its result is unknown, so it must be reconciled against the venue rather
# than retried.
STATUS_SUBMITTED = "submitted"
STATUS_FILLED = "filled"
STATUS_REJECTED = "rejected"
STATUS_FAILED = "failed"

# Bounds. See the storage note above.
#
# 3,000, down from 5,000 [2026-10-08, lane execution-ledger-keyvalue-growth,
# user-approved]. Trimmed rows now move to the disk archive, so the cap bounds only
# the live keyvalue document, not the history. Measured on the fleet that day:
# 1,173-1,461 B/order by date, so 5,000 sat at 6.7-7.3 MB (80-87% of the 8 MB
# refusal) and the next added field would have reached it. 3,000 holds 4.0-4.4 MB,
# about four days of paper at ~600 orders a day beside 552 live rows.
_MAX_RECORDS = 3000
_WARN_BYTES = 2 * 1024 * 1024  # a quarter of the store's 8MB refusal ceiling


def _store_max_bytes() -> int:
    """The store's REAL refusal ceiling, not a copy of it.

    `#643`: the size warning used to name a hardcoded "8MB". That number lives
    in `refresh_state_store._keyvalue_max_bytes()` and is overridable by
    `SYNDICATE_KEYVALUE_MAX_BYTES`, so a copy here would go stale silently and
    the warning would misreport exactly the threshold it exists to warn about.
    Falls back to the documented default if the private accessor ever moves --
    a warning that raises is worse than one that is slightly conservative.

    RESTORED 2026-09-03. `8add1bbe` added this; `04187cdf` -- a legitimate,
    unrelated change to this same file, committed from a tree that predated it
    -- silently reverted it, and production went on printing the old line while
    the fix sat merged on `main`. Caught only by checking the DEPLOYED FILE'S
    CONTENT rather than whether the commit was an ancestor: it was an ancestor,
    and the code was still gone.
    """
    try:
        from syndicate.features.shared.refresh_state_store import _keyvalue_max_bytes

        return int(_keyvalue_max_bytes())
    except Exception:
        return 8 * 1024 * 1024

# Only these fields are persisted per order. Anything not named here does not
# reach the ledger, which is the bound that keeps a growing document small.
_LEAN_FIELDS = (
    "idempotency_key",
    "position_key",
    "selected_date",
    "mode",
    "venue",
    "sport",
    "event_id",
    "market",
    "segment",
    "side",
    "line",
    "player_name",
    "book",
    # THE MATCHUP, carried because a placed order has to stay readable after the
    # position leaves the plan. Measured 2026-08-22: 14 orders sat on
    # `/portfolio/paper` as `MLB batter_hits over betrivers -112` -- a row nobody
    # could identify as a bet, because the plan that named the player and the
    # teams had been rewritten by the next board build. The ledger is the
    # durable record; if it needs another artifact to be legible, it is not one.
    "home_team",
    "away_team",
    "commence_time",
    # THE RE-PRICING KEY. `clv_opening_ledger`'s identity for this market, so an
    # order can be joined back to the board -- for a live mark now, and for the
    # close later -- without reconstructing anything. `#505` is what
    # reconstruction costs: 4,560 `no_key_match` of 8,276.
    "opening_key",
    # WHY THE BET WAS MADE. Two floats, and the bound they buy their way past is
    # real: without them the settled book cannot be split by whether a model view
    # was involved, which is the question 947 graded bets could not answer on
    # 2026-09-03. `model_probability` and `market_fair_probability` are NOT here
    # because they are exactly derivable from these plus `requested_price`.
    "model_edge_pct",
    "ev_pct",
    # THE SIM'S VERDICT on the row, next to its rating. Three fields, and the
    # bound they buy past is the same one the two above bought: without them
    # the settled book cannot be cut by what the sim SAID, only by how much it
    # liked the price -- and `layer2-sim-disagrees` declined to penalise a
    # contradicted row precisely because that cut did not exist. Measured cost
    # at the 5,000-record ceiling in `test_order_sim_view`.
    "sim_view",
    "sim_line_gap",
    "sim_probability_railed",
    # WHICH CHANNEL PUT THE MONEY HERE. `sim_view` says what the sim THOUGHT;
    # these say what it DID. They are the decomposition `_SCORE_SIM_WEIGHT`'s own
    # gate asks for -- "settled > 0 AND CLV decomposed by component" -- and
    # without them that gate cannot be run at any settled count, because the
    # numbers are computed on the plan position and were dropped at this
    # boundary. `settled` is 638 as of 2026-09-04, so the gate's first
    # precondition is met and only this one was missing.
    #
    # `side_picked_by` is `"simulation"` when the EV-only counterfactual would
    # have staked ZERO -- the position exists only because the model said so --
    # and `"price_shopping"` when price alone would have sized it too. READ ITS
    # SCOPE at `stake_attribution`: since `_SCORE_SIM_WEIGHT` is 0.125 and not
    # 0.0, `"price_shopping"` does NOT mean the sim was uninvolved, only that it
    # was not load-bearing for the SIZE.
    #
    # SIZE COST, because per-order bytes is the only number that can reach the
    # store's refusal ceiling: measured 1,094 B/order, cap 5,000 -> ~5.47MB, 65%
    # of the 8MB ceiling. These three add ~90 B/order -> ~1,184 B/order ->
    # ~5.92MB, 70%. Still BOUNDED by the record cap, +5pp of headroom spent.
    "side_picked_by",
    "stake_fraction_ev_only",
    "sim_share_of_stake",
    # WHAT THE STAKE WAS COMPUTED FROM [todo #722]. Retained for the same
    # reason as the three above, and for a measured one: the 2026-10-21 split
    # on `staked_probability_version` found 0 settled positions attributable to
    # a sizing basis out of 958 settled orders. +80 B/order measured, 50% ->
    # 53% of the 8 MB ceiling at the 3,000 cap. See `OrderRequest`.
    "staked_probability_version",
    "sizing_basis",
    # TAKER (None) vs the Kalshi maker pilot ("maker_pilot") [lane kalshi-maker-pilot]:
    # without it the scorecard cannot split the pilot's fills from taker fills.
    "execution_style",
    # The sport's own game id (MLB `gamePk`), needed to look up a live feed and
    # answer "is this bet winning". `event_id` is the odds-feed id and is not
    # interchangeable with it.
    "game_pk",
    # THE VENUE'S OWN IDENTIFIER for the contract, stamped at decision time
    # rather than resolved at submit time. An exchange order names a ticker, and
    # re-deriving that ticker seconds before sending money means re-deriving it
    # from a catalogue that may have moved -- so the thing we priced and the
    # thing we buy could differ with nothing recording that they did.
    "venue_ticker",
    # HOW THE BET ACTUALLY WENT. Distinct from `status` (what the ORDER did at
    # the venue) and from `venue_resolved_at` (when the SUBMIT resolved --
    # stamped ~400ms after submitting, hours before the game ends).
    # Conflating those two is the reason `settled_count` read 0 while orders
    # were filling normally: nothing had ever graded a WAGER.
    "outcome",
    "pnl_dollars",
    "settled_value",
    "graded_at",
    "requested_price",
    "requested_stake_dollars",
    "submitted_at",
    "status",
    "fill_price",
    "fill_stake_dollars",
    "fees_dollars",
    # WHERE A PAPER FEE CAME FROM -- `venue_fees.taker_fee_per_contract`'s basis
    # and its upper-bound flag. None on a live row, whose fee is the venue's own
    # charge. See `paper_fill_fee_fields`.
    "fee_basis",
    "fee_is_upper_bound",
    # WHEN THE SUBMIT RESOLVED -- the write-ahead record being closed with a
    # venue response. NOT when the bet was decided. Grading is `outcome` +
    # `graded_at`, and `paper_settlement` exists because that distinction was
    # lost once already ("`settled_count` has been 0 for as long as it has been
    # reported ... Nobody had written the grader").
    "venue_resolved_at",
    # DEPRECATED MIRROR of `venue_resolved_at`, kept only so stored rows and any
    # outside reader keep working. NOTHING IN THIS REPO READS IT -- verified by
    # grep 2026-08-26 -- and its sole measurable effect has been to mislead: a
    # peer session reading `settled_at` populated 400ms after `submitted_at` on
    # four OPEN orders reasonably concluded settlement was being faked, and
    # proposed it as the root cause of positions not reconciling. It was not; a
    # settlement sweep cannot be fooled by a field it never reads
    # (`settle_orders` keys on `outcome` and `status == "filled"`).
    #
    # A name that needs a warning in two module docstrings to defuse, and still
    # catches a careful reader with the source open, is not a documentation
    # problem. Write both, read neither, retire the liar.
    "settled_at",
    "venue_order_id",
    "error",
    # EARLIER ATTEMPTS ON THIS KEY. Lean by construction (absent on a first
    # submit, and every entry omits what it does not know), and load-bearing:
    # without it in this tuple the carry-forward in `record_order` would be
    # computed and then dropped by the projection -- an unfed field that looks
    # exactly like a working one. See `_prior_attempts_for_retry`.
    "prior_attempts",
    # THE VENUE'S QUOTE AT SUBMIT and WHEN THE ORDER FILLED [2026-11-19, lane
    # fill-quote-logging]. Present on EVERY row from creation (None until a LIVE
    # order fills them) so a paper row stays shaped exactly like a live one
    # (`test_a_paper_record_is_shaped_exactly_like_a_live_one`). See
    # `note_submit_quote` and `_stamp_filled_at`.
    "venue_quote_at_submit",
    "venue_filled_at",
    "venue_filled_at_basis",
)


class LedgerError(RuntimeError):
    """Raised only where continuing would risk placing money twice."""


@dataclass(frozen=True)
class OrderRequest:
    """One bet to place. Complete by construction -- no optionals on the fields
    that decide what gets placed, so a half-populated request cannot exist."""

    position_key: str
    selected_date: str
    venue: str
    sport: str
    event_id: str
    market: str
    side: str
    requested_price: float
    requested_stake_dollars: float
    line: float | None = None
    player_name: str | None = None
    book: str | None = None
    segment: str | None = None
    # Optional because orders placed before these existed have none, and an
    # absent matchup must read as absent rather than be invented. Everything
    # placed from here on carries them.
    home_team: str | None = None
    away_team: str | None = None
    commence_time: str | None = None
    #: The pre-2026-08-30 `position_key`, with `commence_time` still hashed in.
    #: Present only while pre-fix rows may still sit in the ledger; see
    #: `_legacy_idempotency_key`. None is normal for a caller that never had one.
    legacy_position_key: str | None = None
    opening_key: str | None = None
    game_pk: str | None = None
    # The venue's contract id (a Kalshi ticker). Optional because every order
    # placed so far is on paper against an aggregator, where there is no such
    # thing; required by the Kalshi adapter, which refuses by name without it.
    venue_ticker: str | None = None
    # ------------------------------------------------------------------
    # WHY THE BET WAS MADE. Without these an order records WHAT was bet and at
    # WHAT PRICE and never WHY, so the book cannot be split by whether a model
    # view was involved.
    #
    # MEASURED 2026-09-03: 947 settled paper bets, `game_line` +13.28% ROI over
    # 296 and `player_prop` -15.35% over 300 -- the opposite of the edge plan's
    # organising verdict, which holds that the market beats the sim on main
    # lines and that the edge lives in props. Whether that main-line result
    # belongs to the SIM or to the EXECUTION stack decides what the next month
    # of work is, and it was UNANSWERABLE: no query, no join, no reconstruction.
    # `#426` records that the board ranks on ARBITRAGE rather than the model and
    # that only 218 of 1,198 rows carry a `model_edge_pct` at all, so the two
    # populations are genuinely different and cannot be told apart after the
    # fact.
    #
    # The tempting shortcut is refuted in this repo's own code
    # (`portfolio_commit.py:696`): "I expected `no_model_edge_pct` to keep soccer
    # out of positions on its own. It does not: 4 soccer positions in the 7 days
    # to 2026-09-01." So a non-zero stake does NOT imply a model view.
    #
    # EVERY ONE OF THESE ALREADY EXISTS on the plan position at commit time and
    # was simply dropped here. Optional because orders placed before this
    # existed have none, and an absent view must read as absent rather than be
    # invented -- the same contract `home_team` above already follows.
    #
    # THEY ARE NOT IN `idempotency_key`, and must never be: that key is built
    # from an explicit field list precisely so a re-priced or re-scored row is
    # not mistaken for a new bet. A model view that moved between builds is the
    # same bet.
    # TWO FIELDS, NOT FIVE. `market_fair_probability` and `model_probability`
    # are EXACTLY derivable from these plus `requested_price`, which is already
    # stored -- `sizing_inputs_from_row` computes
    # `fair = (ev_pct/100 + 1) / (net_profit(price) + 1)` and
    # `model_probability = fair + model_edge_pct/100`. Storing them too would
    # widen a size-bounded document that is read-modify-written by two services
    # for nothing. `price_reliability` is a SIZING input and answers a different
    # question than attribution, so it stays out.
    model_edge_pct: float | None = None
    ev_pct: float | None = None
    # ------------------------------------------------------------------
    # WHAT THE SIM THOUGHT, as opposed to HOW MUCH it liked the price.
    # `model_edge_pct` above is a RATING; these are a VERDICT, and they are
    # different claims about the same bet:
    #
    #   agrees / disagrees      the sim rates this side better / worse than
    #                           the price implies  (a claim about VALUE)
    #   contradicts             the sim's own projection points the OTHER WAY
    #                           from the side being taken  (a claim about
    #                           DIRECTION -- `projected 67.8` under `Under 53.5`)
    #   neutral                 the sim landed exactly on the de-vigged price
    #   unpriced                the sim HAD a view and it could not be priced
    #                           into an edge -- typically a one-sided market,
    #                           so there is no two-sided fair (`36161e83` split
    #                           this out of `none` expressly so that persisting
    #                           the field here would not conflate the two)
    #   none                    the sim has no view on this row at all
    #   live_*                  the same verdict, from the LIVE re-sim
    #
    # WHY THEY ARE ON THE ORDER. `layer2-sim-disagrees` measured 71 of 141
    # NCAAF totals rows (50%) pointing the opposite way to the sim, 21 of them
    # carrying a POSITIVE score -- and then declined to put a score penalty on
    # any of it, because the measurement that would SIZE one does not exist:
    # settled ROI of contradicted rows against agreeing ones, within a sport
    # and market family. That measurement needs the verdict recorded AT COMMIT
    # TIME. Nothing recovers it afterwards: `sim_view` is a function of the
    # row's `projection`, `side` and `line`, and the plan carrying those is
    # rewritten on every board build.
    #
    # `"none"` IS NOT `None`. The string is the sim saying it has no view;
    # the null is us never having asked -- in practice an order placed
    # before this field existed, since every board row reaches one of the
    # verdicts above. Collapsing them would destroy the only distinction
    # these fields are here to make -- the same argument
    # `_as_optional_float` makes for keeping a real `0.0` apart from an
    # absent edge.
    #
    # ONLY SIX OF THE NINE CAN EVER LAND HERE. `contradicts`, `unpriced` and
    # `none` are all computed in the branch where `model_edge_pct` is None,
    # and `sizing_inputs_from_row` refuses that row by name before it is
    # sized -- so a stored order carries `agrees`, `disagrees`, `neutral` or
    # a `live_` form, and nothing else. That is a property of the COMMIT
    # GATE, not of this field, and it is what stops the `contradicts`-vs-
    # `agrees` ROI split from being answerable however long this runs.
    # `test_a_contradicted_row_still_cannot_become_an_order` pins it.
    #
    # NOT IN `idempotency_key`, and must never be, for the reason the two
    # fields above are not: that key is an explicit list precisely so a
    # re-scored row is not mistaken for a new bet. A verdict that moved between
    # board builds is the same bet. Pinned by test.
    sim_view: str | None = None
    # `projected - line`, in the market's own units, on a `contradicts` row.
    # NULL ON EVERY ORDER TODAY and that is the contract, not a defect: a
    # contradiction is computed exactly where `model_edge_pct` is None, and
    # `sizing_inputs_from_row` refuses that row by name before anything is
    # sized. Carried because the gate is a policy under review, and because a
    # column added after the gate moves says nothing about the bets before it.
    sim_line_gap: float | None = None
    # TRI-STATE. `True` = the sim returned a certainty (probability at or past
    # the repo's own 0.01/0.99 rails -- Rutgers at -3233 served `WIN% 0%` on
    # 2026-09-03). `False` = a verdict was computed and the probability was
    # on-scale. `None` = no verdict computed. Kept separate from `sim_view`
    # because the two are orthogonal: a row can be `agrees` AND railed, and
    # folding them would throw away whichever half was written second.
    sim_probability_railed: bool | None = None
    # ------------------------------------------------------------------
    # WHICH CHANNEL PUT THE MONEY HERE -- the sim's ACTION, not its opinion.
    #
    # `stake_attribution` computes these by re-sizing the row with
    # `model_edge_pct = 0` and comparing: `stake_fraction_ev_only` is what price
    # alone would have staked, `sim_share_of_stake` is the sim's share of what
    # was actually staked, and `side_picked_by` is `"simulation"` exactly when
    # the EV-only counterfactual is zero.
    #
    # NOT IN `idempotency_key`, same rule as every attribution field above: a
    # re-sized row is the same bet.
    side_picked_by: str | None = None
    stake_fraction_ev_only: float | None = None
    sim_share_of_stake: float | None = None
    # ------------------------------------------------------------------
    # WHAT THE STAKE WAS COMPUTED FROM  [todo #722, 2026-10-21, lane
    # `order-sizing-provenance`].
    #
    # `portfolio_commit` writes both onto the plan position under
    # `position["sizing"]` and they were dropped at this boundary -- the same
    # failure the fields above record, with the same consequence, and this one
    # was MEASURED: lane `published-negative-ev` armed a reading for
    # 2026-10-21 15:00Z to split settled outcomes on
    # `staked_probability_version`, and it returned **0 settled positions in
    # every cell**. Not underpowered: 958 of 3,000 ledger orders ARE settled
    # (576 of them live), and NONE could be attributed to a sizing basis,
    # because all 658 live orders were unjoinable to a plan -- 552 of them
    # carry no `position_key` at all.
    #
    # `sizing.basis`'s own comment at `portfolio_commit.py:1456` states the
    # purpose: "Without it, model-edge and market-fair positions land in one
    # settlement pool and their ROIs stop being separable -- two different
    # claims averaged into one uninterpretable number." It delivered that in
    # the PLAN and lost it at SETTLEMENT, which is the only place an ROI
    # exists. The plan is rewritten on every board build, so nothing recovers
    # it afterwards.
    #
    # SIZE COST, measured 2026-10-21 against the live ledger rather than
    # estimated: 1,341 B/order today (the 1,094 figure above has grown), +52
    # for the version and +80 for both -> 1,421 B/order. At `_MAX_RECORDS`
    # 3,000 that is 4.02 MB -> 4.26 MB, i.e. **50% -> 53%** of the store's 8 MB
    # refusal ceiling. Note the cap is already 3,000 and the ledger sits AT it,
    # so this does not widen the document's horizon, only each record.
    #
    # NOT IN `idempotency_key`, same rule as every field above: a row re-sized
    # under a new profile is the same bet.
    staked_probability_version: str | None = None
    sizing_basis: str | None = None
    # HOW THE ORDER WAS ENTERED [2026-10-24, user decision "C: Small live pilot",
    # lane kalshi-maker-pilot]. None = the normal taker entry; "maker_pilot" = a
    # resting post-only bid (`kalshi_maker_pilot`). Not in `idempotency_key`: the
    # same bet entered another way is still the same bet.
    execution_style: str | None = None


def execution_mode() -> str:
    """`paper` unless explicitly set to `live`.

    Any unrecognised value resolves to `paper`, and that direction is
    deliberate. The 2026-08-22 `SYNDICATE_REFRESH_STATE_BACKEND` incident is the
    counter-example: an unrecognised value there silently meant "local disk".
    Here the safe default is the one that spends no money, so a typo cannot
    switch this on.
    """
    raw = str(os.environ.get("SYNDICATE_EXECUTION_MODE") or "").strip().lower()
    return LIVE if raw == LIVE else PAPER


def live_execution_armed() -> bool:
    """A SECOND, independent switch for real money.

    Checked immediately before every submit rather than at startup. Two
    switches because one is a typo away from spending money, and because the
    kill switch has to be able to stop an in-flight slate, not just a restart.
    """
    raw = str(os.environ.get("SYNDICATE_EXECUTION_LIVE_ARMED") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def _ledger_path() -> Path:
    # NO DATE TOKEN -- see the module docstring. A dated path takes the store's
    # 10-day TTL and the record of what was placed would silently expire.
    return reports_root() / "intelligence" / "execution_ledger.json"


# --------------------------------------------------------------------------
# THE ARCHIVE: where rows go when the record cap moves them out of the document
# [2026-10-08, lane execution-ledger-keyvalue-growth]
# --------------------------------------------------------------------------
#
# MEASURED 2026-10-08 on the local fleet, keyvalue copy read read-only: 4,698
# orders / 6,255,391 B, 4,146 paper (all since 10-02, ~600 a day) and 552 live.
# `_MAX_RECORDS` keeps the document under the 8 MB refusal, but `_trim_to_cap`
# used to DROP the oldest paper rows outright -- ~600 decisions a day gone for
# good, while the all-time ROI, the credibility sample
# (`settled_decisions_by_sport`), the scorecard's 28-day staked window and both
# probability fitters read this ledger as if it were the whole history. An
# accumulator that silently loses records invents its aggregates.
#
# So a trimmed row is MOVED, not dropped: appended here BEFORE the document that
# omits it is written. If the append fails the rows stay in the document (over
# the cap, loudly) -- never in neither place.
#
# DISK, NOT KEYVALUE. Plain file IO, never `write_json_file`: an append-only
# archive has no business in the 8 MB-capped shared cache it exists to relieve
# (`#637` made the same call for `venue_odds/`). Every fleet role shares one
# `SYNDICATE_REPORTS_ROOT` (verified 2026-10-08 by hash: web, live-odds-worker,
# refresh-worker), and the daily data backup snapshots it. On a deployment whose
# services do NOT share a disk, each service archives what IT trimmed and the
# full-history readers see only their own service's archive -- a partial
# history, never a fabricated one.
#
# Sharded by the row's `selected_date` MONTH (the order's date, not the trim's)
# so no file grows without bound. A row can be archived twice -- a concurrent
# writer re-adding a row another process trimmed, or a CAS attempt that trimmed
# and then lost -- so readers keep the LAST copy per identity, and a row still in
# the live document always beats its archived copy.
_ARCHIVE_DIRNAME = "execution_ledger_archive"


def _archive_dir() -> Path:
    return reports_root() / "intelligence" / _ARCHIVE_DIRNAME


def _archive_shard(order: Mapping[str, Any]) -> str:
    stamp = str(order.get("selected_date") or "")[:7]
    return stamp if re.fullmatch(r"\d{4}-\d{2}", stamp) else "undated"


def _archive_rows(rows: Sequence[Mapping[str, Any]]) -> None:
    """Append `rows` to the disk archive, durably. Raises on any failure."""
    if not rows:
        return
    by_shard: dict[str, list[str]] = {}
    for row in rows:
        by_shard.setdefault(_archive_shard(row), []).append(
            json.dumps(row, separators=(",", ":"), sort_keys=True, default=str) + "\n"
        )
    directory = _archive_dir()
    directory.mkdir(parents=True, exist_ok=True)
    for shard, lines in sorted(by_shard.items()):
        with open(directory / f"orders_{shard}.jsonl", "a", encoding="utf-8") as handle:
            try:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            except ImportError:  # Windows dev box: one writer, no lock needed
                pass
            handle.write("".join(lines))
            handle.flush()
            os.fsync(handle.fileno())


# path -> ((mtime_ns, size), rows). A closed month's shard never changes, so a
# long-running reader parses each shard once; the current month's re-parses only
# after an append.
_ARCHIVE_PARSE_CACHE: dict[str, tuple[tuple[int, int], list[dict[str, Any]]]] = {}
_ARCHIVE_PARSE_LOCK = threading.Lock()


def _parse_shard(path: Path) -> list[dict[str, Any]]:
    stat = path.stat()
    stamp = (stat.st_mtime_ns, stat.st_size)
    with _ARCHIVE_PARSE_LOCK:
        cached = _ARCHIVE_PARSE_CACHE.get(str(path))
        if cached is not None and cached[0] == stamp:
            return cached[1]
    rows: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue  # a torn final line: the document still held that batch
            if isinstance(row, dict):
                rows.append(row)
    with _ARCHIVE_PARSE_LOCK:
        _ARCHIVE_PARSE_CACHE[str(path)] = (stamp, rows)
    return rows


# ---------------------------------------------------------------------------
# ARCHIVE-AWARE PAPER DEDUP  [2026-12-22, lane ledger-paper-dedup-archive]
# `_record_into_state` and `execution_guard.spent_today` read the LIVE document
# only. With live rows never trimmed, ~93 paper rows fit under `_MAX_RECORDS`, so
# a paper row rolls off the document within hours; the duplicate check then no
# longer sees it and the same bet is placed again (measured up to ~16 copies per
# key, findings_2026-12-22_ledger_cap_paper_rolloff.md), and the paper day cap
# stops binding because its rows are gone from the sum.
#
# SYNDICATE_LEDGER_ARCHIVE_DEDUP = off | shadow | on (absent or unknown = off).
#   shadow: count and print what `on` WOULD refuse / add; behave as `off`.
#   on:     a paper bet whose key is in the archive for its slate is a
#           duplicate; `spent_today(mode=paper)` adds the slate's archived rows.
# COST: one pass over the month shard per (shard, slate), then only the bytes
# appended since (byte offset). Lines are filtered by a substring test before
# any JSON parse. Live mode is never touched.
# ---------------------------------------------------------------------------
_ARCHIVE_DEDUP_ENV = "SYNDICATE_LEDGER_ARCHIVE_DEDUP"
_SLATE_ROWS: dict[tuple[str, str], dict[str, Any]] = {}
_SLATE_ROWS_LOCK = threading.Lock()
_SHADOW_COUNTS: dict[str, int] = {"would_refuse": 0, "spent_gap_calls": 0}


def archive_dedup_mode() -> str:
    raw = str(os.environ.get(_ARCHIVE_DEDUP_ENV) or "").strip().lower()
    return raw if raw in {"shadow", "on"} else "off"


def archived_paper_rows_for_slate(slate: str) -> dict[str, dict[str, Any]]:
    """{idempotency_key: last archived PAPER row} for one slate date. Incremental, read-only."""
    slate = str(slate or "")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", slate):
        return {}
    path = _archive_dir() / f"orders_{slate[:7]}.jsonl"
    if not path.is_file():
        return {}
    needle = f'"selected_date":"{slate}"'
    with _SLATE_ROWS_LOCK:
        entry = _SLATE_ROWS.get((str(path), slate))
        size = path.stat().st_size
        if entry is None or size < entry["offset"]:
            entry = {"offset": 0, "rows": {}}
            _SLATE_ROWS[(str(path), slate)] = entry
        if size > entry["offset"]:
            with open(path, "rb") as handle:
                handle.seek(entry["offset"])
                chunk = handle.read(size - entry["offset"])
            end = chunk.rfind(b"\n")
            if end >= 0:  # a torn tail is read again once its newline lands
                entry["offset"] += end + 1
                for raw in chunk[: end + 1].splitlines():
                    if needle.encode() not in raw:
                        continue
                    try:
                        row = json.loads(raw)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and row.get("mode") == PAPER and row.get("idempotency_key"):
                        entry["rows"][str(row["idempotency_key"])] = row
        return entry["rows"]


def archived_duplicate_for(request: "OrderRequest", match_keys: set[str]) -> dict[str, Any] | None:
    """The archived paper row that makes `request` a duplicate under `on`, else None."""
    rows = archived_paper_rows_for_slate(request.selected_date)
    for key in match_keys:
        hit = rows.get(key)
        if hit is not None and _blocks_a_new_attempt(hit):
            return hit
    return None


def archived_orders(months: Sequence[str] | None = None) -> list[dict[str, Any]]:
    """Every archived row (or only `months`' shards, "YYYY-MM"), last copy per
    identity, oldest shard first. Rows are shared with the parse cache: copy
    before mutating."""
    directory = _archive_dir()
    if not directory.is_dir():
        return []
    wanted = None if months is None else {f"orders_{m}.jsonl" for m in months}
    latest: dict[str, dict[str, Any]] = {}
    for path in sorted(directory.glob("orders_*.jsonl")):
        if wanted is not None and path.name not in wanted:
            continue
        for row in _parse_shard(path):
            identity = _order_identity(row)
            latest.pop(identity, None)  # re-insert at the newest copy's position
            latest[identity] = row
    return list(latest.values())


def full_history_orders() -> list[dict[str, Any]]:
    """The archive plus the live document: EVERY order ever recorded.

    For readers whose answer is an all-time or multi-week aggregate (ROI,
    credibility samples, fitters, the scorecard window). Operational readers --
    placement, idempotency, reconciliation, settlement of open rows -- keep
    `_load()`, which is the document they write back. Archived rows come first
    (they are older), and a row present in both is taken from the document."""
    return _with_archive(list(_load().get("orders") or []))


def _with_archive(live: list[dict[str, Any]], months: Sequence[str] | None = None) -> list[dict[str, Any]]:
    # Rows pass through untouched; a malformed one is the caller's to skip.
    present = {_order_identity(o) for o in live if isinstance(o, Mapping)}
    return [dict(o) for o in archived_orders(months) if _order_identity(o) not in present] + live


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def idempotency_key(request: OrderRequest) -> str:
    """Deterministic, and an IDENTITY rather than a label.

    Keyed on the position identity plus the slate date and venue: the same bet
    computed twice yields the same key, so the second write is refused. The
    PRICE is deliberately excluded -- a quote refresh must not look like a new
    order, or a slate that re-priced would place every bet again.
    """
    parts = [
        request.position_key,
        request.selected_date,
        request.venue,
        request.sport,
        request.event_id,
        request.market,
        request.side,
        "" if request.line is None else f"{float(request.line):g}",
        request.player_name or "",
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:24]


def _legacy_idempotency_key(request: OrderRequest) -> str | None:
    """The key this same bet would have had BEFORE `commence_time` left the
    position identity. None when the caller supplied no legacy key.

    WHY THE FIX NEEDS THIS. `idempotency_key` hashes `position_key` FIRST, so
    changing the position-key formula changes every order's identity at once.
    Without recognising the old shape, the first commit after the fix sees the
    ENTIRE OPEN BOOK as bets it has never placed -- one duplicate per open
    position, on live money, caused by the change that exists to stop
    duplicates.

    The duplicate that prompted the fix (`tsc-mlb-lad-det-2026-08-30-7pt5`,
    ~$9.12 resting as two legs) was one instance. Deploying without this would
    have been many, at once.
    """
    legacy = str(getattr(request, "legacy_position_key", "") or "").strip()
    if not legacy or legacy == request.position_key:
        return None
    parts = [
        legacy,
        request.selected_date,
        request.venue,
        request.sport,
        request.event_id,
        request.market,
        request.side,
        "" if request.line is None else f"{float(request.line):g}",
        request.player_name or "",
    ]
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:24]


# THE LOAD-TIME SNAPSHOT, so `_persist` can tell OUR edits from rows we merely
# read. Private, never serialised -- `_persist` strips it before writing.
#
# A fingerprint per order rather than a copy: ~40 bytes each against a 1.2MB
# ledger, so the whole baseline is ~60KB.
_BASELINE_KEY = "__baseline_fingerprints__"


def _order_identity(order: Mapping[str, Any]) -> str:
    """The key two writers must agree on to be talking about the same order.

    `idempotency_key` is it -- `find_order` and the duplicate check already
    treat it as identity, and `record_order` sets it on every row it writes.
    `position_key` is a fallback for any legacy row that predates it. A row with
    neither cannot be merged safely, so it gets a content hash: that makes it
    stable against itself and simply never matches another writer's copy, which
    is the conservative direction (it is carried, not silently dropped).
    """
    key = str(order.get("idempotency_key") or "").strip()
    if key:
        return f"idem:{key}"
    key = str(order.get("position_key") or "").strip()
    if key:
        return f"pos:{key}"
    return "hash:" + _order_fingerprint(order)


def _order_fingerprint(order: Mapping[str, Any]) -> str:
    try:
        blob = json.dumps(order, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:  # noqa: BLE001 -- a row we cannot serialise is a row we
        # cannot compare; returning a unique value makes it read as CHANGED,
        # which errs toward writing our copy rather than silently keeping a
        # stale one.
        return "unfingerprintable:" + str(id(order))
    return hashlib.sha1(blob.encode("utf-8", errors="replace")).hexdigest()


# THE OPEN PAPER BATCH'S ROWS, visible to READERS ON ITS OWN THREAD ONLY.
# [2026-09-18, lane paper-execution-ledger-batch] Before batching, each paper
# order was persisted before the next position was checked, so every read in
# between -- `execution_guard.check_order`'s account-wide `spent_today` above
# all -- counted the orders this run had already placed. A batch holds them
# unflushed, and a read of the STORE would undercount the run's own spend
# against the all-venues cap. So while a batch is open, `_load` on that thread
# answers from the batch. Every other thread, and `_read_for_merge` inside the
# compare-and-swap, still reads the store.
_BATCH_VIEW = threading.local()


def _batch_view_copy(state: Mapping[str, Any]) -> dict[str, Any]:
    """What `_load` returns while a batch is open: a copy, so a reader that
    mutates what it loaded cannot change the batch underneath it."""
    view = {
        "orders": [dict(o) for o in state.get("orders") or []],
        "created_at": state.get("created_at"),
        "last_blind_write": state.get("last_blind_write"),
    }
    if _BASELINE_KEY in state:
        view[_BASELINE_KEY] = dict(state[_BASELINE_KEY])
    return view


def _load() -> dict[str, Any]:
    open_batch = getattr(_BATCH_VIEW, "state", None)
    if open_batch is not None:
        return _batch_view_copy(open_batch)
    try:
        payload = read_json_file(_ledger_path())
    except Exception as exc:
        # A ledger we cannot READ must never be treated as an empty one -- that
        # would make every existing order look unplaced and invite a duplicate
        # of the entire slate. This is the one place the module refuses rather
        # than degrades.
        #
        # NEVER REACHED IN PRODUCTION, found 2026-09-10: `read_json_file` swallows
        # every read failure on BOTH backends and returns None, the same as an
        # absent key, so a store blip reads as an EMPTY ledger and this line
        # never runs. `_read_for_merge` is the strict read `_persist` needs.
        # Making THIS read strict changes ~20 callers, and is `#658`.
        raise LedgerError(f"execution ledger unreadable: {type(exc).__name__}: {exc}") from exc
    return _shape_loaded(payload)


def _read_for_merge() -> dict[str, Any]:
    """The merge's re-read. STRICT, where `_load` is not. `#656`.

    `read_json_file` returns the same None for a FAILED read as for an absent
    key, so `_load` hands back an EMPTY ledger on a store blip. For the merge
    that is the worst answer there is: merged onto nothing, our copy becomes
    the whole document, and under the compare-and-swap it commits atomically
    -- the key really was unchanged -- silently dropping every row anyone else
    wrote. So this read keeps the flag: a failed read is a failure, and
    `_merge_onto_current`'s retry and its loud fallback can actually run.
    """
    payload, ok = read_json_file_result(_ledger_path())
    if not ok:
        raise LedgerError(
            "execution ledger unreadable for the merge: the store read failed or held malformed JSON"
        )
    return _shape_loaded(payload)


def _shape_loaded(payload: Any) -> dict[str, Any]:
    """What `_load` and `_read_for_merge` both return: the rows, the
    document-level fields worth carrying, and the baseline."""
    if not isinstance(payload, Mapping):
        return {"orders": [], "created_at": _utc_now(), "last_blind_write": None, _BASELINE_KEY: {}}
    orders = payload.get("orders")
    rows = [dict(o) for o in orders if isinstance(o, Mapping)] if isinstance(orders, list) else []
    return {
        "orders": rows,
        "created_at": payload.get("created_at") or _utc_now(),
        # CARRIED, because a later healthy merge does not un-lose whatever a
        # blind write may have dropped. `_load` builds a fresh dict, so a field
        # it does not name is a field the next `_persist` silently erases --
        # which is how this stamp would have been write-only.
        "last_blind_write": payload.get("last_blind_write"),
        # WHAT THE STORE HELD WHEN WE READ IT. `_persist` diffs against this to
        # decide which rows are ours to write and which belong to whoever else
        # has touched the ledger since.
        _BASELINE_KEY: {_order_identity(o): _order_fingerprint(o) for o in rows},
    }


def _merge_onto_current(
    ours: list[dict[str, Any]],
    baseline: Mapping[str, str] | None,
    *,
    current_out: dict[str, Any] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Three-way merge of OUR orders onto whatever the store holds NOW.

    `current_out`, when given, receives the store's `last_blind_write` as read,
    a document-level field the row merge cannot carry. `_persist` uses it.

    ----------------------------------------------------------------------
    WHY THIS EXISTS: THE LEDGER WAS LOSING WRITES, MEASURED `#600`
    ----------------------------------------------------------------------

    `_persist` used to write the whole document blind. Two SERVICES hold this
    ledger -- refresh-worker settles and grades, live-odds-worker places and
    reconciles -- and both do `_load()` -> mutate -> `_persist()` with no lock,
    no compare-and-swap and no merge. Last writer won with whatever it had
    loaded, so a write could be minutes stale and still overwrite everything.

    MEASURED 2026-08-28, from the two services' own `KEYVALUE_WRITE_LARGE`
    sizes on one settlement pass:

        refresh-worker    17:40:47   1,276,178   08-26 graded=8
        refresh-worker    17:40:48   1,276,296   08-23 graded=1
        live-odds-worker  17:41:00   1,268,265   <- 12s later, 8,031 SMALLER
                                                    held there for 12 minutes

    The ledger moved BACKWARDS. live-odds-worker's copy was smaller than
    refresh-worker's write at 17:40:43, so its snapshot predated the whole
    burst: nine grades and every `grade_check` memo were discarded. On the
    record of real money, and silently -- the `SETTLED ... graded=9` line was
    perfectly true and the rows were ungraded a second later.

    ----------------------------------------------------------------------
    WHY A THREE-WAY MERGE AND NOT "OURS WINS PER ORDER"
    ----------------------------------------------------------------------

    Per-order last-writer-wins does NOT fix the measured case. live-odds-worker
    had every graded order in its state -- it loaded them before the grades
    existed -- so overlaying "its" orders would discard them exactly as before.
    The distinction that matters is not WHICH orders a writer holds but which
    it CHANGED, and that needs the load-time baseline `_load` now captures.

    So: a row we did not touch is left to whoever did. A row we changed is
    ours. A row we deleted is deleted -- unless somebody else changed it since,
    in which case theirs survives, because a deletion racing an update is the
    one case where dropping the row destroys information nobody can recover.

    STILL LAST-WRITER-WINS AT THE FIELD LEVEL when two writers change the SAME
    order in the same window. That is deliberate and it is not the bug being
    fixed: field-level union would resurrect fields that
    `venue_settlement`'s repairs deliberately CLEAR (`_VENUE_GRADE_FIELDS` is
    documented as "the only fields a repair may clear"). The blast radius goes
    from the whole document to one row, which is the whole point.
    """
    counts = {"ours": 0, "theirs": 0, "added": 0, "deleted": 0, "concurrent": 0}
    if baseline is None:
        # NO BASELINE MEANS NO MERGE IS POSSIBLE, and the honest thing is to
        # behave exactly as this function did before and say so. A caller that
        # built `state` by hand rather than via `_load()` has no snapshot to
        # diff against; guessing one would be worse than the old behaviour.
        counts["ours"] = len(ours)
        counts["no_baseline"] = 1
        return list(ours), counts

    # RETRIED, BECAUSE THIS READ DID NOT EXIST BEFORE THE FIX.
    #
    # Raised by lane `venue-join-refusal-visibility` reviewing this change: a
    # transient read failure here becomes THE CLOBBER. `_persist` never re-read
    # under the old code, so this failure mode is one the fix INTRODUCED, and
    # when it fires it does exactly the damage the fix exists to prevent.
    #
    # A bounded retry is the cheap half of the answer -- the store is a local
    # keyvalue read, so a second attempt costs nothing and covers the blip case
    # the reviewer was actually worried about.
    #
    # WHY NOT RAISE INSTEAD, which was the reviewer's suggestion and is what
    # `_load` itself does: refusing would lose OUR write rather than somebody
    # else's, and it would add an exception path to nine call sites that do not
    # expect one -- including `complete_order`, where dropping a recorded FILL
    # is worse than a rare wide write. Falling back is also strictly no worse
    # than the pre-fix behaviour, which blind-wrote every time. So it falls
    # back, loudly, and counts itself.
    current = None
    last_exc: Exception | None = None
    for _attempt in range(3):
        try:
            # STRICT since `#656` -- see `_read_for_merge`. Through `_load` this
            # read could not fail: a store blip came back as an empty ledger and
            # the merge below ran onto nothing, a blind write that neither this
            # retry nor the stamp ever saw.
            current = _read_for_merge()
            break
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
    if current is None:
        if not baseline:
            # OUR OWN LOAD SAW AN EMPTY LEDGER, and now the store cannot be read.
            # `_load` returns empty on a failed read, so `ours` is very likely
            # only the rows the caller just added. Writing that blind REPLACES
            # THE WHOLE LEDGER with them: every placed order forgotten, and the
            # duplicate guard with it. Refusing loses one write; the fallback
            # below would lose all of them. Raised by lane
            # write-ahead-build-refusal, 2026-09-10.
            print(
                f"[execution_ledger] MERGE_READ_FAILED {type(last_exc).__name__}: {last_exc}"
                " -- 3 attempts, and our own load saw an EMPTY ledger: REFUSED, because a"
                " blind write of this copy would replace the whole ledger",
                flush=True,
            )
            raise LedgerError(
                "execution ledger unreadable for the merge, and this writer's own load was "
                "empty: refusing a write that would replace the whole ledger"
            ) from last_exc
        print(
            f"[execution_ledger] MERGE_READ_FAILED {type(last_exc).__name__}: {last_exc}"
            " -- 3 attempts, writing our whole copy, concurrent edits may be lost",
            flush=True,
        )
        counts["ours"] = len(ours)
        counts["merge_failed"] = 1
        return list(ours), counts

    if current_out is not None:
        current_out["last_blind_write"] = current.get("last_blind_write")
    theirs = current.get("orders") or []
    ours_by_key = {_order_identity(o): o for o in ours}
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()

    for row in theirs:
        key = _order_identity(row)
        seen.add(key)
        stored_print = _order_fingerprint(row)
        was = baseline.get(key)
        if was is not None and stored_print != was:
            counts["concurrent"] += 1
        mine = ours_by_key.get(key)
        if mine is None:
            if key in baseline and (was is None or stored_print == was):
                # WE DELETED IT and nobody has touched it since. `record_order`
                # pops a `rejected` row to free the retry, and that deletion
                # must survive a merge or a transient refusal becomes permanent.
                counts["deleted"] += 1
                continue
            # Either it is new to us, or we deleted it while somebody else
            # updated it. Keep theirs: a deletion racing an update is the one
            # case where dropping the row destroys information.
            merged.append(row)
            counts["theirs"] += 1
            continue
        if _order_fingerprint(mine) == was:
            # WE DID NOT TOUCH THIS ROW. Whatever the store holds now is either
            # unchanged or somebody else's newer write -- either way it is not
            # ours to overwrite. THIS IS THE LINE THAT FIXES `#600`.
            merged.append(row)
            counts["theirs"] += 1
        else:
            merged.append(mine)
            counts["ours"] += 1

    for row in ours:
        key = _order_identity(row)
        if key not in seen:
            merged.append(row)
            counts["added"] += 1

    return merged, counts


class OperatorResolutionError(ValueError):
    """The operator's finding could not be applied. Names why."""


# What an operator may say about an order the system cannot settle itself.
#
# TWO VALUES, NOT A FREE STRING. This writes to the money record, and "whatever
# the caller typed" is not a vocabulary -- an unrecognised finding must be a
# refusal, not a stored surprise.
RESOLUTION_NOT_PLACED = "not_placed"
RESOLUTION_PLACED = "placed"
_RESOLUTIONS = (RESOLUTION_NOT_PLACED, RESOLUTION_PLACED)


def resolve_unknown_submit(
    idempotency_key: str, finding: str, *, note: str | None = None
) -> dict[str, Any]:
    """Record what a human saw on the venue's own screen. THE ONLY WAY OUT.

    ----------------------------------------------------------------------
    WHY THIS EXISTS: A WARNING WITH NO EXIT IS A WARNING NOBODY READS
    ----------------------------------------------------------------------

    An order that failed with no venue answer and no `venue_order_id` cannot be
    settled by anything this system can call. Polymarket publishes no route:
    `GET /v1/orders` answers `501 UNIMPLEMENTED` and the per-order read needs
    the id the 503 lost. `probe_unknown_polymarket_positions` says so in its own
    docstring -- "Returns a report for a human to act on... The only thing that
    settles these is the venue's own UI."

    So `/portfolio` grew a red banner that was PERMANENT BY CONSTRUCTION. It
    described real exposure ($8.21 across two orders on 2026-08-27) and offered
    no way to clear it, ever. `[user 2026-08-28]` "these items need to get
    resolved - we cant just keep these as front facing errors." Correct: this
    file already argues that "a warning that fires on the system working
    correctly teaches the reader to ignore the warning", and a warning that
    cannot be actioned is the same defect reached from the other side.

    `not_placed` -> the venue's screen showed nothing, so no position exists.
    The row becomes `rejected`, which is ALREADY the status meaning "never
    reached the venue": `is_non_position` recognises it, the day's budget stops
    charging for it, and `record_order` will let the position be retried. That
    last part matters -- freeing the exposure without freeing the retry is half
    a fix, which this module already learned once.

    `placed` -> a position exists. The row keeps its stake and stays counted as
    exposure; only the "we do not know" claim is retired. It is NOT graded here:
    what it settles for is the venue's business and `settle_from_venue`'s.

    THE ORIGINAL `error` AND `status` ARE PRESERVED under `pre_resolution_*`.
    An operator can be wrong, and a record that overwrites what actually
    happened leaves nothing to reverse.
    """
    finding = str(finding or "").strip().lower()
    if finding not in _RESOLUTIONS:
        raise OperatorResolutionError(
            f"unknown_finding: {finding!r} -- expected one of {list(_RESOLUTIONS)}"
        )
    key = str(idempotency_key or "").strip()
    if not key:
        raise OperatorResolutionError("no_idempotency_key")

    state = _load()
    for order in state.get("orders") or []:
        if str(order.get("idempotency_key") or "") != key:
            continue
        if order.get("outcome"):
            # Something graded it while the operator was looking. Their finding
            # is about an open question that is no longer open, and overwriting
            # a settled row on it would be worse than refusing.
            raise OperatorResolutionError(f"already_settled: outcome={order.get('outcome')}")
        order["operator_resolution"] = {
            "finding": finding,
            "note": (str(note).strip() or None) if note else None,
            "at": _utc_now(),
        }
        if finding == RESOLUTION_NOT_PLACED:
            order.setdefault("pre_resolution_status", order.get("status"))
            order.setdefault("pre_resolution_error", order.get("error"))
            order["status"] = STATUS_REJECTED
        _persist(state)
        print(
            f"[execution_ledger] OPERATOR_RESOLUTION key={key} finding={finding}"
            f" venue={order.get('venue')} ticker={order.get('venue_ticker')}"
            f" stake={order.get('requested_stake_dollars')}",
            flush=True,
        )
        return dict(order)
    raise OperatorResolutionError(f"order_not_found: {key}")


def acknowledge_grade_conflict(
    idempotency_key: str, *, note: str | None = None
) -> dict[str, Any]:
    """Mark a venue-vs-scoreboard disagreement as SEEN. Changes no money.

    `_check_venue_grade` raises a red banner when the venue's settlement
    contradicts the actual game result -- on a moneyline, that the position was
    on the other team. It is the right alarm and it had no exit: the venue paid
    what it paid, nothing re-grades it, so the banner was permanent.

    ACKNOWLEDGING IS NOT RE-GRADING, and the distinction is the whole point.
    The dollars stand -- they are what the venue actually moved, and rewriting
    them on our own reading is precisely what `_check_venue_grade` refuses to
    do. What this records is that a human has looked, so a NEW disagreement is
    visibly different from three known ones. A count that never falls cannot
    signal anything.
    """
    key = str(idempotency_key or "").strip()
    if not key:
        raise OperatorResolutionError("no_idempotency_key")

    state = _load()
    for order in state.get("orders") or []:
        if str(order.get("idempotency_key") or "") != key:
            continue
        check = order.get("grade_check")
        if not isinstance(check, Mapping) or check.get("agrees") is not False:
            raise OperatorResolutionError("not_a_grade_conflict")
        updated = dict(check)
        updated["acknowledged_at"] = _utc_now()
        if note:
            updated["acknowledged_note"] = str(note).strip() or None
        order["grade_check"] = updated
        _persist(state)
        print(
            f"[execution_ledger] GRADE_CONFLICT_ACKNOWLEDGED key={key}"
            f" ticker={order.get('venue_ticker')}"
            f" venue_said={check.get('venue_outcome')} game_said={check.get('our_outcome')}",
            flush=True,
        )
        return dict(order)
    raise OperatorResolutionError(f"order_not_found: {key}")


# The fields an operator grade writes, kept as they were under `pre_operator_grade`.
_OPERATOR_GRADE_FIELDS = ("outcome", "pnl_dollars", "settled_by", "settled_at_venue", "graded_at", "held_side")


def operator_grade_from_venue(
    idempotency_key: str,
    *,
    market_result: str,
    settled_at_venue: Any,
    evidence: Mapping[str, Any],
    note: str,
    venue: str = "kalshi",
) -> dict[str, Any]:
    """Grade ONE live fill from the venue's own settled result, where the venue
    grader has a NAMED refusal it cannot get past. An operator's act, with its
    evidence kept on the row.

    WHY IT EXISTS. Key `970ec063` bought 1 NO on `KXNFLGAME-26OCT25MIANYJ-NYJ`
    @ 0.43 in play on 2026-10-25; Kalshi settled `market_result=no` at 20:01:52Z,
    so it WON. The settlement row also carried `yes_count_fp=0.01`: our own
    take-profit exit `x403f59b5` (venue order `01a17426`) was filled 0.01 of 1
    contract, and `kalshi_orders._int_or_none` read 0.01 as 0, so the exit was
    recorded `dead`. `grade_kalshi_settlement` refuses `both_sides_held`,
    `_both_sides_is_our_partial_close` needs a FILLED exit of 0.01 and found a
    dead one, and the score grader has no score for an h2h NO -- so nothing
    could ever grade the row. Sixteen days later its order aged out of Kalshi's
    order routes and the reconciler logged it every pass.

    WHAT IT DECIDES AND WHAT IT DOES NOT. The OUTCOME is the venue's: the
    order's own leg against `market_result` (`_kalshi_outcome_from_leg`, the
    rule the both-legs path grades with), never an operator's opinion. The
    MONEY is this order's own fill (`_derived_pnl`), the arithmetic the venue
    grader uses whenever it cannot hand the venue's total to one row -- right
    here, because the row's revenue also covers a leg this order never held.
    The operator supplies the result, the evidence and a note; all of it is
    stored on the row with the time, and every field it overwrites is kept
    under `pre_operator_grade`, as `resolve_unknown_submit` keeps
    `pre_resolution_*`. `settled_by` is `venue` because the result is the
    venue's word; `operator_grade` says who wrote it.

    Refuses (OperatorResolutionError): no note, a result that is not yes/no,
    not found, not LIVE, another venue, already graded, not `filled`, a leg it
    cannot map, or a P&L it cannot derive from the order's own fill.
    """
    from syndicate.features.shared import venue_settlement as vs

    result = str(market_result or "").strip().lower()
    if result not in {"yes", "no"}:
        raise OperatorResolutionError(f"unsupported_market_result:{result or 'absent'}")
    text = str(note or "").strip()
    if not text:
        raise OperatorResolutionError("note_required: an operator grade must say why")
    key = str(idempotency_key or "").strip()
    if not key:
        raise OperatorResolutionError("no_idempotency_key")
    venue_name = str(venue or "").strip().lower()

    state = _load()
    for order in state.get("orders") or []:
        if str(order.get("idempotency_key") or "") != key:
            continue
        if str(order.get("mode") or "") != LIVE:
            raise OperatorResolutionError(f"not_live: mode={order.get('mode')}")
        if not str(order.get("venue") or "").strip().lower().startswith(venue_name):
            raise OperatorResolutionError(f"venue_mismatch: {order.get('venue')} != {venue_name}")
        if order.get("outcome"):
            raise OperatorResolutionError(f"already_settled: outcome={order.get('outcome')}")
        if str(order.get("status") or "") != STATUS_FILLED:
            raise OperatorResolutionError(f"not_filled: status={order.get('status')}")
        leg = vs._order_side_key(venue_name, order)
        outcome = vs._kalshi_outcome_from_leg(result, leg)
        if outcome is None:
            raise OperatorResolutionError(f"unmappable_leg: {leg!r}")
        pnl = vs._derived_pnl(order, outcome)
        if pnl is None:
            raise OperatorResolutionError("pnl_not_derivable: no fill stake or fill price on the row")
        at = _utc_now()
        order["pre_operator_grade"] = {field: order.get(field) for field in _OPERATOR_GRADE_FIELDS}
        order["outcome"] = outcome
        order["pnl_dollars"] = pnl
        order["settled_by"] = "venue"
        order["settled_at_venue"] = settled_at_venue
        order["graded_at"] = at
        order["held_side"] = leg
        order["operator_grade"] = {
            "market_result": result,
            "outcome": outcome,
            "pnl_dollars": pnl,
            "pnl_basis": "own_fill",
            "evidence": dict(evidence or {}),
            "note": text,
            "at": at,
        }
        _persist(state)
        print(
            f"[execution_ledger] OPERATOR_GRADE key={key} venue={order.get('venue')}"
            f" ticker={order.get('venue_ticker')} leg={leg} market_result={result}"
            f" outcome={outcome} pnl={pnl}",
            flush=True,
        )
        return dict(order)
    raise OperatorResolutionError(f"order_not_found: {key}")


_OPERATOR_FILL_FIELDS = (
    "status", "contracts", "fill_price", "fill_stake_dollars", "fees_dollars", "venue_status",
    "venue_open", "venue_remaining_count", "venue_order_id", "reconciled_at", "reconciled_from",
)


def operator_fill_from_venue(
    idempotency_key: str,
    *,
    seen: Mapping[str, Any],
    note: str,
    venue: str = "kalshi",
) -> dict[str, Any]:
    """Record ONE live order's fill from the venue's own per-order read, where the
    venue GRADED it before any reconcile pass saw it fill. An operator's act, with
    its evidence kept on the row.

    WHY IT EXISTS [2026-11-17, lane stuck-kalshi-fill-repair]. Key `f8b62e6a` sent an
    immediate-or-cancel order for 4 NO on `KXNHLGAME-26NOV13NSHVGK-NSH` at 05:55:45Z
    on 2026-11-14, late in the game. It filled at once (Kalshi: `executed`,
    `fill_count_fp=4.00`, taker cost $1.76, fee $0.069), but the row stayed
    `submitted`. Kalshi settled the market at 05:59:19Z and `settle_from_venue`
    graded the row `lost`, pnl -1.829 (= -(1.76 + 0.069)), before a reconcile pass
    had read the fill. `reconcile_live_orders` only takes rows whose outcome is
    None, so from then on nothing could ever fill in status, contracts or price.
    `unreconciled_orders` named it as UNRECONCILABLE_ORDER on every pass, and
    `/portfolio` listed it as unreconciled, for three days.

    WHAT IT DECIDES AND WHAT IT DOES NOT. The FILL is the venue's: `seen` is the
    reconciler's own normalized view of the venue's order (`_venue_reader`'s view
    over `_venue_single_order_reader`'s result), and the fields written are exactly
    the ones `reconcile_live_orders` writes for a filled order. The OUTCOME, P&L and
    settlement fields are NOT touched: the venue already graded the row. Every
    field it overwrites is kept under `pre_operator_fill`, and the evidence, the
    note and the time under `operator_fill`.

    Refuses (OperatorResolutionError): no note, not found, not LIVE, another venue,
    not `submitted`, NOT already graded (an ungraded row is ordinary reconcile's
    job), a view that names a different order, a venue state other than `filled`,
    no filled contracts, or a fill whose dollars are absurd against the stake.
    """
    text = str(note or "").strip()
    if not text:
        raise OperatorResolutionError("note_required: an operator fill must say why")
    key = str(idempotency_key or "").strip()
    if not key:
        raise OperatorResolutionError("no_idempotency_key")
    venue_name = str(venue or "").strip().lower()
    view = dict(seen or {})

    state = _load()
    for order in state.get("orders") or []:
        if str(order.get("idempotency_key") or "") != key:
            continue
        if str(order.get("mode") or "") != LIVE:
            raise OperatorResolutionError(f"not_live: mode={order.get('mode')}")
        if not str(order.get("venue") or "").strip().lower().startswith(venue_name):
            raise OperatorResolutionError(f"venue_mismatch: {order.get('venue')} != {venue_name}")
        if str(order.get("status") or "") != STATUS_SUBMITTED:
            raise OperatorResolutionError(f"not_submitted: status={order.get('status')}")
        if order.get("outcome") is None:
            raise OperatorResolutionError("not_graded: an ungraded order is reconcile_live_orders' job")
        client_id = str(view.get("client_order_id") or "")
        venue_id = str(view.get("order_id") or "")
        if client_id != key and (not venue_id or venue_id != str(order.get("venue_order_id") or "")):
            raise OperatorResolutionError(
                f"identity_mismatch: view client_order_id={client_id!r} order_id={venue_id!r}"
            )
        if view.get("state") != "filled":
            raise OperatorResolutionError(f"not_filled_at_venue: state={view.get('state')!r}")
        try:
            contracts = float(view.get("filled_count"))
        except (TypeError, ValueError):
            contracts = 0.0
        if contracts <= 0:
            raise OperatorResolutionError(f"no_filled_contracts: {view.get('filled_count')!r}")
        price = _price_as_probability(view.get("fill_price"))
        stake = view.get("fill_cost_dollars")
        if stake is None and price is not None:
            stake = round(contracts * float(price), 2)
        try:
            requested = float(order.get("requested_stake_dollars") or 0.0)
        except (TypeError, ValueError):
            requested = 0.0
        if stake is not None and requested > 0 and float(stake) > requested * _FILL_DOLLAR_ABSURD:
            raise OperatorResolutionError(f"absurd_fill: {stake} against a {requested} stake")
        before = str(order.get("status") or "")
        at = _utc_now()
        order["pre_operator_fill"] = {field: order.get(field) for field in _OPERATOR_FILL_FIELDS}
        order.update({
            "status": STATUS_FILLED,
            "contracts": view.get("filled_count"),
            "fill_price": price,
            "fill_stake_dollars": stake,
            "fees_dollars": view.get("fees_dollars", order.get("fees_dollars")),
            "venue_status": view.get("venue_status"),
            "venue_open": bool(view.get("open_at_venue")),
            "venue_remaining_count": view.get("remaining_count"),
            "venue_order_id": venue_id or order.get("venue_order_id"),
            "reconciled_at": at,
            "reconciled_from": before,
        })
        _stamp_filled_at(order, at, "operator")
        order["operator_fill"] = {
            "evidence": {k: view.get(k) for k in (
                "order_id", "client_order_id", "ticker", "state", "venue_status", "filled_count",
                "remaining_count", "fill_price", "fill_cost_dollars", "fees_dollars",
                "taker_fill_cost_dollars", "maker_fill_cost_dollars", "yes_price", "no_price",
            )},
            "note": text,
            "at": at,
        }
        _persist(state)
        print(
            f"[execution_ledger] OPERATOR_FILL key={key} venue={order.get('venue')}"
            f" ticker={order.get('venue_ticker')} contracts={order.get('contracts')}"
            f" fill_price={price} fill_stake={stake} outcome={order.get('outcome')} (unchanged)",
            flush=True,
        )
        return dict(order)
    raise OperatorResolutionError(f"order_not_found: {key}")


# `#656`. How many times `_persist` re-reads, re-merges and re-SETs before it
# stops insisting on atomicity for one write. Five conflicts in a row need five
# other SETs landing in five consecutive ~0.3-0.5 s windows; the densest burst
# measured, 2026-09-04 18:27:24-25, held three SETs across all services in 1.1 s.
_CAS_MAX_ATTEMPTS = 5

# One `LEDGER_CAS_ACTIVE` line per process. A persist with no conflict prints
# nothing, so without it a deployed CAS reads exactly like an undeployed one
# until the first collision.
_cas_announced = False


# ---------------------------------------------------------------------------
# ARCHIVING SETTLED LIVE ROWS  [2026-12-22, lane ledger-paper-dedup-archive, DEFAULT OFF]
# Live rows are never trimmed, so 2,907 of the 3,000 slots are live and only ~93 are left for paper.
# SYNDICATE_LEDGER_ARCHIVE_SETTLED_LIVE_DAYS=N (absent / 0 / unparseable = off) lets `_trim_to_cap`
# move a live row to the archive once it is OLD (selected_date more than N days back), FILLED, graded
# (outcome and pnl_dollars set), not resting at the venue and not an unresolved submit. Nothing else.
# It only runs when the document is over the cap, after settled paper rows and before ungraded paper
# rows. Every reader of the whole live book must read the document PLUS the archive
# (`live_orders_full`) -- the `/api/portfolio/live` route does.
# ---------------------------------------------------------------------------
_ARCHIVE_LIVE_DAYS_ENV = "SYNDICATE_LEDGER_ARCHIVE_SETTLED_LIVE_DAYS"


def archive_settled_live_days() -> int:
    try:
        days = int(str(os.environ.get(_ARCHIVE_LIVE_DAYS_ENV) or "0").strip())
    except ValueError:
        return 0
    return days if days > 0 else 0


def _live_row_archivable(order: Mapping[str, Any], cutoff: str) -> bool:
    if str(order.get("mode") or "") != LIVE or str(order.get("status") or "") != STATUS_FILLED:
        return False
    # won / lost / push only: a void can be superseded later (`_void_superseded`), and a row in the archive is
    # never re-graded by `venue_settlement`, which reads the document.
    if str(order.get("outcome") or "") not in {"won", "lost", "push"} or order.get("pnl_dollars") is None:
        return False
    if order.get("venue_open") or order.get("venue_remaining_count"):
        return False
    day = str(order.get("selected_date") or "")
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}", day)) and day < cutoff


def _live_archive_cutoff(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")


def live_orders_full() -> list[dict[str, Any]]:
    """EVERY live order: the document plus archived live rows (the whole-book readers' source)."""
    return [o for o in full_history_orders() if str(o.get("mode") or "") == LIVE]


def _trim_to_cap(
    orders: list[dict[str, Any]], cap: int
) -> tuple[list[dict[str, Any]], int, dict[str, int], int, list[dict[str, Any]]]:
    """Fit the document to `cap` by moving out the oldest PAPER rows, and nothing else.

    [2026-10-08, lane execution-ledger-keyvalue-growth] SETTLED paper rows go
    first, oldest first; an UNGRADED paper row leaves only once no settled one is
    left to take. The rows leaving are returned so `_persist` can archive them
    before the write (see `_archive_rows`): a row that leaves ungraded can no
    longer be graded, because settlement writes this document, not the archive.

    [2026-09-15, lane execution-ledger-live-trim] The cap used to drop the
    oldest rows of ANY mode. Paper volume (about 230 orders a day) holds the
    ledger at the cap, so every write pushed out the oldest rows, and real-money
    fills went with them: 20 live Polymarket fills placed 09-01..09-04 had
    vanished from the served book while `TRIMMED dropped=1` ran all day.

    Only a row whose mode is exactly `paper` may be dropped. A live row, or one
    whose mode is missing or unrecognised, is a record of money until proven
    otherwise and is kept even if that leaves the document over the cap; the
    caller logs that as a tripwire instead. Live rows are a few a day at about
    1 KB each, so they cannot approach the store's 8 MB ceiling on any horizon
    that matters.

    Returns (kept, dropped count, dropped rows by mode, rows still over the cap).
    """
    over = len(orders) - cap
    if over <= 0:
        return orders, 0, {}, 0, []
    drop: set[int] = set()
    live_days = archive_settled_live_days()
    live_cutoff = _live_archive_cutoff(live_days) if live_days else ""
    # passes: settled paper, then (only when switched on) old graded live rows, then ungraded paper
    for pass_name in ("settled_paper", "old_live", "ungraded_paper"):
        if pass_name == "old_live" and not live_days:
            continue
        for index, order in enumerate(orders):
            if len(drop) >= over:
                break
            if index in drop:
                continue
            if pass_name == "old_live":
                if _live_row_archivable(order, live_cutoff):
                    drop.add(index)
                continue
            if str(order.get("mode") or "") != PAPER:
                continue
            if pass_name == "settled_paper" and order.get("outcome") is None:
                continue
            drop.add(index)
    dropped_by_mode: dict[str, int] = {}
    for index in drop:
        mode = str(orders[index].get("mode") or "")
        dropped_by_mode[mode] = dropped_by_mode.get(mode, 0) + 1
    kept = [order for index, order in enumerate(orders) if index not in drop]
    dropped = [order for index, order in enumerate(orders) if index in drop]
    return kept, len(drop), dropped_by_mode, max(0, len(kept) - cap), dropped


def _persist(state: dict[str, Any]) -> dict[str, Any]:
    # MERGE BEFORE THE TRIM, not after. The cap is a property of the document
    # actually being written, and trimming our copy first would drop rows the
    # merge is about to re-add from the store.
    #
    # THE MERGE-READ AND THE SET ARE ONE COMPARE-AND-SWAP. `#656`, 2026-09-10.
    # `#600`'s merge re-read the store and then SET, with nothing atomic between
    # the two, so a SET landing in that ~0.3-0.5 s window was overwritten by our
    # stale copy of every row we "kept theirs". Measured 2026-09-04: three
    # orders in 1.1 s, and live order `6bc5617c` reverted to `submitted` froze
    # placement on both venues for six days. The merge now runs INSIDE
    # `compare_and_swap_json_file`: if anything wrote the ledger after our
    # merge-read began, our SET does not happen, and we re-read and re-merge.
    # The three-way rules themselves are unchanged.
    global _cas_announced
    baseline = state.pop(_BASELINE_KEY, None)
    ours = list(state.get("orders") or [])
    fields = {k: v for k, v in state.items() if k != "orders"}
    written: dict[str, Any] = {}

    def _build(attempt: int) -> dict[str, Any]:
        # ONCE PER ATTEMPT, from `fields` every time: a stamp or a trim from an
        # attempt that never landed must not leak into the one that does.
        current: dict[str, Any] = {}
        orders, merge_counts = _merge_onto_current(ours, baseline, current_out=current)
        doc = dict(fields)
        if doc.get("last_blind_write") is None and current.get("last_blind_write") is not None:
            # A DOCUMENT-level field, so the row merge cannot carry it. `fields`
            # is as old as the caller's `_load()`; the store's copy is as of this
            # attempt. Erasing a stamp would erase the one durable record that
            # a write was lost.
            doc["last_blind_write"] = current["last_blind_write"]
        if merge_counts.get("merge_failed"):
            # STAMPED INTO THE DOCUMENT, NOT ONLY LOGGED.
            #
            # Raised by lane `venue-join-refusal-visibility`: a log line is
            # ephemeral, and this repo has burned itself on log-only evidence
            # more than once -- Render's log API is spotty and a 03:00 blind
            # write that nobody was watching for leaves no trace at all. So the
            # fact that a write MAY have lost concurrent edits survives as state.
            #
            # Same instinct as `reclassified_from`, `fill_stake_dollars_before_
            # repair` and `pre_resolution_status`: keep the fact that a
            # correction happened, not just the correction.
            #
            # NOT SURFACED AS A BANNER. `[user 2026-08-28]` has just been shown
            # why an un-actionable red state is worse than none -- there is no
            # operator action that repairs a lost update, so this is evidence for
            # whoever is diagnosing, reachable through `ledger_summary`, and
            # nothing more.
            doc["last_blind_write"] = {
                "at": _utc_now(),
                "reason": "merge_read_failed_after_retries",
                "orders_written": len(orders),
            }
        # No `else` branch: `_load` carries `last_blind_write` forward, so a
        # healthy write preserves it rather than clearing it. A successful merge
        # later does not un-lose whatever the blind one may have dropped.
        untrimmed = orders
        orders, trimmed, dropped_by_mode, protected_over, dropped = _trim_to_cap(orders, _MAX_RECORDS)
        archive_error = None
        if dropped:
            # WRITE-AHEAD: the archive gets the rows before the document that
            # omits them is SET. Per attempt, so a CAS retry may archive a row
            # twice; `archived_orders` keeps one copy per identity.
            try:
                _archive_rows(dropped)
            except Exception as exc:  # noqa: BLE001
                # NOWHERE TO PUT THEM, SO THEY STAY. Over the cap beats lost.
                archive_error = f"{type(exc).__name__}: {exc}"
                orders, trimmed, dropped_by_mode = untrimmed, 0, {}
                protected_over = max(0, len(orders) - _MAX_RECORDS)
        doc["orders"] = orders
        doc["updated_at"] = _utc_now()
        written.clear()
        written.update(doc=doc, counts=merge_counts, trimmed=trimmed,
                       dropped_by_mode=dropped_by_mode, protected_over=protected_over,
                       archive_error=archive_error)
        return doc

    try:
        cas = compare_and_swap_json_file(_ledger_path(), _build, max_attempts=_CAS_MAX_ATTEMPTS)
    except WriteConflict as exc:
        # EVERY ATTEMPT LOST. Falling back to ONE non-atomic merge and SET --
        # the pre-`#656` behaviour -- rather than raising: `complete_order` is
        # one of nine callers, and a refused write there drops a recorded FILL,
        # which strands the order exactly as the race does. Loud and stamped,
        # like `merge_read_failed`, because it is the one path left that can
        # lose a concurrent write.
        cas = None
        doc = _build(exc.attempts + 1)
        doc["last_blind_write"] = {
            "at": _utc_now(),
            "reason": "cas_retries_exhausted",
            "orders_written": len(doc["orders"]),
            "attempts": exc.attempts,
        }
        write_json_file(_ledger_path(), doc)
        print(
            f"[execution_ledger] LEDGER_CAS_EXHAUSTED attempts={exc.attempts}"
            " -- every compare-and-swap lost to a concurrent write; wrote ONE"
            " non-atomic merge instead, so a write landing in that window is lost"
            " (stamped last_blind_write.reason=cas_retries_exhausted)",
            flush=True,
        )

    doc = written["doc"]
    merge_counts = written["counts"]
    trimmed = written["trimmed"]
    orders = doc["orders"]
    if cas is not None:
        if not _cas_announced:
            _cas_announced = True
            print(
                f"[execution_ledger] LEDGER_CAS_ACTIVE backend={cas.backend}"
                f" max_attempts={_CAS_MAX_ATTEMPTS} -- the merge-read and the SET"
                " are one compare-and-swap (#656)",
                flush=True,
            )
        if cas.conflicts:
            # THE FIX CATCHING A REAL COLLISION. Each conflict is a write that
            # landed inside this persist's merge-read->SET window and, before
            # `#656`, would have been overwritten by our stale copy.
            print(
                f"[execution_ledger] LEDGER_CAS conflicts={cas.conflicts}"
                f" attempts={cas.attempts} backend={cas.backend}",
                flush=True,
            )
    if merge_counts.get("concurrent") or merge_counts.get("merge_failed"):
        # WHAT THE MERGE ACTUALLY RESCUED. Printed only when the store had
        # changed under us, because a line on every write would be constant
        # noise -- and the write itself is already evidenced by
        # `KEYVALUE_WRITE_LARGE`, so silence here is not ambiguous about
        # whether the persist happened.
        print(
            f"[execution_ledger] LEDGER_MERGE concurrent={merge_counts.get('concurrent', 0)}"
            f" kept_theirs={merge_counts.get('theirs', 0)}"
            f" wrote_ours={merge_counts.get('ours', 0)}"
            f" added={merge_counts.get('added', 0)}"
            f" deleted={merge_counts.get('deleted', 0)}"
            f"{' MERGE_FAILED' if merge_counts.get('merge_failed') else ''}",
            flush=True,
        )
    if trimmed:
        print(
            f"[execution_ledger] TRIMMED dropped={trimmed} kept={len(orders)} cap={_MAX_RECORDS}"
            f" dropped_by_mode={written.get('dropped_by_mode') or {}}"
            f" archived_to={_archive_dir().name}/",
            flush=True,
        )
    if written.get("archive_error"):
        print(
            f"[execution_ledger] LEDGER_ARCHIVE_FAILED error={written['archive_error']}"
            f" kept={len(orders)} cap={_MAX_RECORDS} -- the rows the cap would have moved"
            " stay in the document; nothing was dropped",
            flush=True,
        )
    if written.get("protected_over"):
        print(
            f"[execution_ledger] LEDGER_OVER_CAP_PROTECTED over={written['protected_over']} kept={len(orders)}"
            f" cap={_MAX_RECORDS} -- rows that are not paper exceed the cap on their own; none was dropped",
            flush=True,
        )
    # The caller's `state` becomes the document that was WRITTEN -- merged,
    # trimmed and stamped -- exactly as the in-place version left it.
    state.update(doc)
    serialized = json.dumps(state, separators=(",", ":"))
    size = len(serialized.encode("utf-8", errors="replace"))
    if size >= _WARN_BYTES:
        # `#643`, RESTORED 2026-09-03 after `04187cdf` reverted it -- see the
        # note on `_store_max_bytes` below.
        #
        # This line used to end "-- the store refuses at 8MB", which is true and
        # reads as an approaching outage. It is not one: `_MAX_RECORDS` trims
        # BEFORE this serialization, so the payload is bounded by
        # (bytes-per-order x cap), not by uptime. Measured on live-odds-worker:
        # 1,094 B/order over three readings spanning 1.92h (1093.6 / 1094.1 /
        # 1094.0 -- flat), and `TRIMMED` had never fired in 72h. At the cap that
        # projects to ~5.47MB, 65% of the ceiling, so growth in COUNT cannot
        # reach it.
        #
        # So the line reports the JOIN that decides it -- per-order size against
        # the cap -- because that is the only number that can make the ceiling
        # reachable, and it is invisible in a total.
        per_order = size / len(orders) if orders else float(size)
        projected_at_cap = int(per_order * _MAX_RECORDS)
        ceiling = _store_max_bytes()
        bounded = projected_at_cap < ceiling
        print(
            f"[execution_ledger] SIZE_WARNING bytes={size} warn_at={_WARN_BYTES} "
            f"orders={len(orders)} bytes_per_order={per_order:.0f} "
            f"cap={_MAX_RECORDS} projected_at_cap={projected_at_cap} ceiling={ceiling} "
            + (
                f"-- BOUNDED: the record cap holds this to {projected_at_cap * 100 // ceiling}% "
                "of the refusal ceiling, so this is not an approaching outage"
                if bounded
                else "-- UNBOUNDED: at the record cap this EXCEEDS the refusal ceiling; "
                "the cap no longer protects the write and orders will fail to persist"
            ),
            flush=True,
        )
    state["trimmed"] = trimmed
    return state


def find_order(key: str) -> dict[str, Any] | None:
    for order in _load().get("orders") or []:
        if order.get("idempotency_key") == key:
            return order
    return None


# A `failed` order the venue refused BECAUSE IT WAS NOT TRADING AT ALL.
#
# `failed` is normally terminal, and the comment in `record_order` says exactly
# why: the venue may hold the order, so re-sending is how one bet becomes two.
# That reasoning is about UNCERTAINTY, and these two codes remove it. A 409
# `exchange_is_paused` / `trading_is_paused` is the exchange stating it accepted
# nothing from anyone -- no contract exists, no money moved, and the next tick
# can safely ask again. It is the same epistemic position as `rejected`, which
# is already freed for retry.
#
# MEASURED 2026-08-27: 5 live Kalshi orders died this way in one day, all
# terminal, none retried. The market was fine, the price was fine and the
# balance was fine -- the exchange was briefly paused and the candidate was
# discarded permanently.
#
# DELIBERATELY NOT EVERY 4xx, though the budget path exempts all of them as
# refusals. `market_not_found` and `insufficient_balance` are also answers the
# venue gave, but re-asking cannot change either one, so retrying them would
# just burn a tick forever. Only transient EXCHANGE STATE belongs here; a code
# is added to this list when re-asking is capable of a different answer.
_RETRYABLE_VENUE_STATE = re.compile(
    r'"code"\s*:\s*"(exchange_is_paused|trading_is_paused)"', re.IGNORECASE
)


def _is_retryable_venue_pause(order: Mapping[str, Any]) -> bool:
    """`failed` only because the exchange was not trading. Safe to re-send."""
    if str(order.get("status") or "") != STATUS_FAILED:
        return False
    return bool(_RETRYABLE_VENUE_STATE.search(str(order.get("error") or "")))


# How many earlier attempts a row keeps. Bounded because this is a ledger row
# that gets rewritten on every retry, not an audit log -- and an unbounded list
# on a hot key is how a 1.2MB ledger becomes a problem nobody predicted.
_MAX_PRIOR_ATTEMPTS = 10


def _prior_attempts_for_retry(order: Mapping[str, Any]) -> list[dict[str, Any]]:
    """What the attempt we are about to DELETE actually did.

    ----------------------------------------------------------------------
    THE RETRY WAS ERASING THE EVIDENCE THAT THE RETRY WAS RISKY
    ----------------------------------------------------------------------

    `resolve_unknown_submit` promises, in its own docstring: "THE ORIGINAL
    `error` AND `status` ARE PRESERVED under `pre_resolution_*`. An operator can
    be wrong, and a record that overwrites what actually happened leaves nothing
    to reverse."

    It could not keep that promise. `not_placed` is the ONLY thing that sets
    `rejected`, and `rejected` is (with a retryable pause) the ONLY thing that
    makes `record_order` pop the row -- so the pop deleted `operator_resolution`,
    `pre_resolution_status` and `pre_resolution_error` in exactly the case they
    were written for. The two functions were designed against each other.

    MEASURED 2026-08-29, and the contrast is the proof rather than the theory.
    Order `5c53789d4d21d05fc501b05d` (`tsc-mls-nyr-phi-2026-08-29-3pt5`, $1.84)
    took `http_503 {"code":14}` at 21:06:37 with no order id, was resolved
    `not_placed` by a human at 21:22:00, was retried at 21:25:39 and FILLED as
    `C60JWBG0WKDK`. The surviving row showed a clean first-try fill: no 503, no
    16 minutes of unknown exposure, no human judgement call. Meanwhile two
    orders resolved `not_placed` on 2026-08-28 STILL carry full provenance --
    because the board never re-proposed them, so `record_order` was never called
    again. **The guarantee held only where it did not matter.**

    WHY IT MATTERS: `not_placed` is a HUMAN'S READING of a venue screen, and the
    order it releases is one we were told may already exist. If that reading is
    wrong the retry books a second position, and the row that would let anyone
    notice is the one being popped. Balance readings settled this instance --
    Polymarket buying power held flat at 96.05 across the 503 and fell only
    after the retry filled -- but that is evidence gathered AFTERWARDS, and it
    only exists because the worker logs happened to persist.

    Chains rather than replaces: a key retried twice keeps both attempts,
    newest last, bounded by `_MAX_PRIOR_ATTEMPTS`. Absent fields are simply
    absent -- a compact row beats a wall of nulls, and every reader here already
    treats a missing key as "not known".
    """
    prior = order.get("prior_attempts")
    attempts: list[dict[str, Any]] = [dict(a) for a in prior if isinstance(a, Mapping)] if isinstance(prior, list) else []

    # The PRE-RESOLUTION values where an operator overwrote them, because those
    # are what actually happened at the venue. `status`/`error` after a
    # `not_placed` are the operator's conclusion, not the venue's answer.
    entry: dict[str, Any] = {
        "submitted_at": order.get("submitted_at"),
        "status": order.get("pre_resolution_status") or order.get("status"),
        "error": order.get("pre_resolution_error") or order.get("error"),
        "replaced_at": _utc_now(),
    }
    # Only when we held one. A retry after a LOST RESPONSE has no id, and that
    # absence is the whole reason the attempt was in question.
    if str(order.get("venue_order_id") or "").strip():
        entry["venue_order_id"] = order.get("venue_order_id")
    # THE HUMAN'S CALL, carried verbatim. This is the field whose loss makes a
    # wrong resolution unreviewable.
    if isinstance(order.get("operator_resolution"), Mapping):
        entry["operator_resolution"] = dict(order["operator_resolution"])
    # The other route to `rejected` (`reclassify_build_errors`), kept for the
    # same reason -- a correction nobody can see is indistinguishable from a
    # rewrite.
    if order.get("reclassified_from"):
        entry["reclassified_from"] = order.get("reclassified_from")
        entry["reclassified_at"] = order.get("reclassified_at")

    attempts.append(entry)
    return attempts[-_MAX_PRIOR_ATTEMPTS:]


def record_order(request: OrderRequest, *, mode: str | None = None) -> tuple[dict[str, Any], bool]:
    """WRITE-AHEAD. Persist the order as `submitted` BEFORE anything is sent.

    Returns `(record, created)`. `created` is False when the key already
    existed, in which case the EXISTING record comes back untouched -- a retry
    is a no-op by construction rather than by the caller remembering to check.
    """
    state = _load()
    record, created = _record_into_state(state, request, mode=mode)
    if created:
        _persist(state)
    return record, created


def _record_into_state(
    state: dict[str, Any], request: OrderRequest, *, mode: str | None = None
) -> tuple[dict[str, Any], bool]:
    """`record_order` against a ledger ALREADY LOADED, writing nothing.

    [2026-09-18, lane paper-execution-ledger-batch] Split out so that
    `PaperLedgerBatch` places a whole paper run on ONE loaded state with the
    same duplicate, legacy-key and rejected-retry rules a single order gets. Two
    copies of those rules would drift, and a drifted duplicate rule is how one
    bet becomes two. Mutates `state` in place; the caller decides when to
    `_persist` it.
    """
    key = idempotency_key(request)
    # BOTH SHAPES. A pre-fix row carries the legacy key and must still be
    # recognised as THIS bet -- see `_legacy_idempotency_key`. Matching either
    # is a duplicate; a fresh row is always written under the NEW key, so the
    # legacy shape ages out on its own rather than needing a migration.
    legacy_key = _legacy_idempotency_key(request)
    match_keys = {key} | ({legacy_key} if legacy_key else set())
    orders = state.get("orders") or []
    # WHAT THE ATTEMPT WE ARE REPLACING ACTUALLY DID. Empty unless a row is
    # popped below -- see `_prior_attempts_for_retry`.
    prior_attempts: list[dict[str, Any]] = []
    for index, order in enumerate(orders):
        if order.get("idempotency_key") not in match_keys:
            continue
        if order.get("idempotency_key") != key:
            print(
                "[execution_ledger] LEGACY_KEY_MATCH"
                f" position_key={request.position_key!r}"
                f" matched_on={order.get('idempotency_key')!r}"
                f" status={order.get('status')!r}"
                " -- a PRE-FIX row for this bet; refused as a duplicate rather"
                " than re-placed (commence_time left the position identity"
                " 2026-08-30)",
                flush=True,
            )
        if _blocks_a_new_attempt(order):
            return order, False
        # A REJECTED ORDER NEVER REACHED THE VENUE, so re-attempting it cannot
        # double anything -- and refusing to is how a transient refusal becomes
        # permanent. Measured 2026-08-24T12:46Z: the Zebby Matthews order was
        # correctly reclassified `rejected` after the dead-route 410, its $1.58
        # was released, and the very next tick still reported
        # `placed=0 duplicates=1` -- because the RECORD still existed. Freeing
        # the budget without freeing the retry is half a fix.
        #
        # Only `rejected`. `filled`, `submitted` and `failed` all mean the
        # venue may hold this order, and re-sending any of them is how one bet
        # becomes two.
        prior_attempts = _prior_attempts_for_retry(order)
        orders.pop(index)
        state["orders"] = orders
        break

    if (mode or execution_mode()) == PAPER:
        dedup = archive_dedup_mode()
        if dedup != "off":
            try:
                archived_hit = archived_duplicate_for(request, match_keys)
            except OSError as exc:  # an unreadable archive never blocks placement
                archived_hit = None
                print(f"[execution_ledger] ARCHIVE_DEDUP read_failed {type(exc).__name__}", flush=True)
            if archived_hit is not None:
                if dedup == "on":
                    return archived_hit, False
                _SHADOW_COUNTS["would_refuse"] += 1
                if _SHADOW_COUNTS["would_refuse"] in (1, 10, 100) or _SHADOW_COUNTS["would_refuse"] % 1000 == 0:
                    print(
                        "[execution_ledger] ARCHIVE_DEDUP shadow would_refuse="
                        f"{_SHADOW_COUNTS['would_refuse']} slate={request.selected_date}",
                        flush=True,
                    )

    record = {
        "idempotency_key": key,
        "position_key": request.position_key,
        "selected_date": request.selected_date,
        "mode": (mode or execution_mode()),
        "venue": request.venue,
        "sport": request.sport,
        "event_id": request.event_id,
        "market": request.market,
        "side": request.side,
        "line": request.line,
        "player_name": request.player_name,
        "book": request.book,
        "segment": request.segment,
        "home_team": request.home_team,
        "away_team": request.away_team,
        "commence_time": request.commence_time,
        "opening_key": request.opening_key,
        "game_pk": request.game_pk,
        "venue_ticker": request.venue_ticker,
        # WHY, alongside what and at what price. See `OrderRequest`.
        "model_edge_pct": request.model_edge_pct,
        "ev_pct": request.ev_pct,
        # WHAT THE SIM THOUGHT of the row this bet came from. See
        # `OrderRequest` for why a verdict is not the same claim as a rating,
        # and why `"none"` must not collapse into `None`.
        "sim_view": request.sim_view,
        "sim_line_gap": request.sim_line_gap,
        "sim_probability_railed": request.sim_probability_railed,
        "side_picked_by": request.side_picked_by,
        "stake_fraction_ev_only": request.stake_fraction_ev_only,
        "sim_share_of_stake": request.sim_share_of_stake,
        # WHAT THE STAKE WAS COMPUTED FROM [todo #722]. See `OrderRequest` for
        # the measurement that made these necessary; without them a settled
        # outcome cannot be split by sizing basis at all.
        "staked_probability_version": request.staked_probability_version,
        "sizing_basis": request.sizing_basis,
        # TAKER (None) vs the maker pilot, so the scorecard can split them.
        "execution_style": request.execution_style,
        # Ungraded until something grades it. `None` rather than absent so the
        # field is present on every record and a summary cannot mistake "no such
        # key" for "not settled yet".
        "outcome": None,
        "pnl_dollars": None,
        "settled_value": None,
        "graded_at": None,
        "requested_price": request.requested_price,
        "requested_stake_dollars": request.requested_stake_dollars,
        "submitted_at": _utc_now(),
        "status": STATUS_SUBMITTED,
        "fill_price": None,
        "fill_stake_dollars": None,
        # Present from creation so a summary cannot mistake "no such key" for
        # "no fee" -- the same reason `outcome` is None rather than absent.
        # Filled in by reconciliation from the venue's own charge.
        "fees_dollars": None,
        "fee_basis": None,
        "fee_is_upper_bound": None,
        "venue_resolved_at": None,
        "settled_at": None,
        "venue_order_id": None,
        "error": None,
        # Filled in for LIVE orders only; see `_LEAN_FIELDS` [lane fill-quote-logging].
        "venue_quote_at_submit": None,
        "venue_filled_at": None,
        "venue_filled_at_basis": None,
        # EVERY EARLIER ATTEMPT ON THIS KEY. Empty for a first submit; see
        # `_prior_attempts_for_retry` for why a retry must not drop it.
        "prior_attempts": prior_attempts,
    }
    state.setdefault("orders", []).append({k: record[k] for k in _LEAN_FIELDS})
    return record, True


def complete_order(
    key: str,
    *,
    status: str,
    fill_price: float | None = None,
    fill_stake_dollars: float | None = None,
    venue_order_id: str | None = None,
    error: str | None = None,
    fee_fields: Mapping[str, Any] | None = None,
    quote_at_submit: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Close out a write-ahead record with what actually happened."""
    state = _load()
    updated = _complete_in_state(
        state,
        key,
        status=status,
        fill_price=fill_price,
        fill_stake_dollars=fill_stake_dollars,
        venue_order_id=venue_order_id,
        error=error,
        fee_fields=fee_fields,
        quote_at_submit=quote_at_submit,
    )
    if updated is not None:
        _persist(state)
    return updated


def _complete_in_state(
    state: dict[str, Any],
    key: str,
    *,
    status: str,
    fill_price: float | None = None,
    fill_stake_dollars: float | None = None,
    venue_order_id: str | None = None,
    error: str | None = None,
    fee_fields: Mapping[str, Any] | None = None,
    quote_at_submit: Mapping[str, Any] | None = None,
) -> dict[str, Any] | None:
    """`complete_order` against a ledger ALREADY LOADED, writing nothing.

    Split out with `_record_into_state` for the same reason: one copy of the
    fields a completion sets. Mutates `state` in place.
    """
    updated = None
    for order in state.get("orders") or []:
        if order.get("idempotency_key") != key:
            continue
        order["status"] = status
        order["fill_price"] = fill_price
        order["fill_stake_dollars"] = fill_stake_dollars
        order["venue_order_id"] = venue_order_id
        order["error"] = error
        # BOTH, for now. The new name is the true one; the old is a mirror so
        # no stored row or outside consumer changes shape under them.
        resolved_at = _utc_now()
        order["venue_resolved_at"] = resolved_at
        order["settled_at"] = resolved_at
        # PAPER ONLY: the fee a real fill at this venue would have paid. A live
        # fill's fee comes from the venue's own charge via reconciliation, so
        # live callers never pass this. See `paper_fill_fee_fields`.
        for field, value in (fee_fields or {}).items():
            order[field] = value
        # THE VENUE'S QUOTE AT SUBMIT and THE FILL TIME, live rows only. See
        # `note_submit_quote` and `_stamp_filled_at` for why they exist.
        if quote_at_submit:
            order["venue_quote_at_submit"] = dict(quote_at_submit)
        if status == STATUS_FILLED:
            _stamp_filled_at(order, resolved_at, "submit_response")
        updated = dict(order)
        break
    return updated


def _stamp_filled_at(order: dict[str, Any], at: str, basis: str) -> None:
    """Record WHEN a LIVE order became filled, once  [2026-11-19, lane fill-quote-logging].

    The row had no fill time. `venue_resolved_at` is when the SUBMIT resolved and
    `reconciled_at` is overwritten on every reconcile pass, so a resting order
    that filled hours later (the maker pilot) left its fill time only in a log
    line that rotates away in ~3.5 days. Measured 2026-11-18: 0 of 35 maker-pilot
    fills carried a fill time, and the pilot's pre-registered re-judge is judged
    on the edge AT FILL (`findings_2026-11-18_s3_maker_entry.md`).

    `basis` says how good the time is: `submit_response` (the order filled on the
    submit itself) or `reconcile_observed` (the first reconcile pass that saw the
    fill, so up to one pass late). Paper rows are left alone: a paper fill is its
    decision time by construction. Not a betting change: nothing reads it to
    place, size, hold or exit.
    """
    if str(order.get("mode") or "") != LIVE or order.get("venue_filled_at"):
        return
    order["venue_filled_at"] = at
    order["venue_filled_at_basis"] = basis


def _place_paper_into_state(
    state: dict[str, Any],
    request: OrderRequest,
    *,
    mode: str,
    tags: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], bool]:
    """`place_order`'s PAPER branch against a ledger ALREADY LOADED.

    Record, then fill at the requested price -- the same two steps
    `place_order` takes, on one state instead of two load/persist round trips.
    Returns `(row, created)`: the existing row for a duplicate, else the
    completed row, which is what `place_order` returns.

    `tags` are the paper row's approach fields (`selection`, `season_phase`,
    `paper_alongside_live`; lane paper-alongside-live), written on a NEW row
    only. Paper only, and outside `_LEAN_FIELDS`, so a live row's shape is
    unchanged. Not part of `idempotency_key`: a tag never makes a new bet.
    """
    record, created = _record_into_state(state, request, mode=mode)
    if not created:
        return record, False
    completed = _complete_in_state(
        state,
        record["idempotency_key"],
        status=STATUS_FILLED,
        fill_price=request.requested_price,
        fill_stake_dollars=request.requested_stake_dollars,
        venue_order_id=None,
        fee_fields={**paper_fill_fee_fields(request), **dict(tags or {})},
    )
    return (completed or record), True


class PaperLedgerBatch:
    """ONE ledger read and ONE write for a whole PAPER run.

    [2026-09-18, lane paper-execution-ledger-batch] `run_execution` used to pay
    a full `_load` of this ledger per POSITION (`_status_of`, then `place_order`
    -> `record_order` again, duplicates included), plus two `_persist`
    compare-and-swaps per new order. MEASURED on refresh-worker 2026-09-18, at
    6.1 MB and 5,000 rows: a duplicate-only run took about 0.45 s per position
    (novig, 17 positions, 7.9 s). One build places 1 unrestricted plus 4 paper2
    books, about 238 positions, so paper execution held the board thread for a
    median 189-304 s per build, against 45-67 s on 09-15.

    Same rules, fewer round trips: `status_of` is `find_order` on the loaded
    rows, and `place` is `place_order`'s paper branch through the shared
    `_record_into_state` / `_complete_in_state`. Rows placed earlier in the run
    are visible to later positions, exactly as they were after each write --
    including to readers the loop calls between positions, because `_load` on
    this thread answers from the open batch (`_BATCH_VIEW`). That is what keeps
    `check_order`'s account-wide `spent_today` counting this run's own orders.

    `flush` writes through the unchanged `_persist`, so the three-way merge
    inside the compare-and-swap still keeps every row another writer touched.
    Holding one read for the run widens the window between our read and our
    write from one order to one run; that window is the case the merge exists
    for, and the rows this batch changes are its own paper rows.

    PAPER ONLY. A live order is recorded BEFORE it is sent, one at a time,
    because the write-ahead row is what survives a crash mid-send. Batching
    that would defer the record past the send, so the constructor refuses.
    """

    def __init__(self, mode: str) -> None:
        if mode == LIVE:
            raise ValueError(
                "PaperLedgerBatch is paper-only: a live order must be recorded before it is sent"
            )
        self.mode = mode
        self._state: dict[str, Any] | None = None
        self._pending = 0
        self._loaded()

    def _loaded(self) -> dict[str, Any]:
        if self._state is None:
            # From the STORE, never from another batch's view left on this thread.
            _BATCH_VIEW.state = None
            self._state = _load()
            # Readers on this thread now see this batch's rows, flushed or not.
            _BATCH_VIEW.state = self._state
        return self._state

    def rows(self) -> list[dict[str, Any]]:
        """The loaded ledger rows, this run's placements included. Read-only use."""
        return list(self._loaded().get("orders") or [])

    def status_of(self, request: OrderRequest) -> str | None:
        key = idempotency_key(request)
        for order in self._loaded().get("orders") or []:
            if order.get("idempotency_key") == key:
                return str(order.get("status") or "")
        return None

    def place(self, request: OrderRequest, *, tags: Mapping[str, Any] | None = None) -> dict[str, Any]:
        row, created = _place_paper_into_state(self._loaded(), request, mode=self.mode, tags=tags)
        if created:
            self._pending += 1
        return row

    def flush(self) -> int:
        """Persist everything placed since the last flush in ONE write; returns how many.

        Always closes the batch's view, written or not, so no reader on this
        thread goes on seeing rows the store does not hold. A later `place`
        re-reads the store: `_persist` consumed the load-time baseline.
        """
        pending, state = self._pending, self._state
        self._state = None
        self._pending = 0
        if getattr(_BATCH_VIEW, "state", None) is state:
            _BATCH_VIEW.state = None
        if not pending or state is None:
            return 0
        _persist(state)
        return pending


def _blocks_a_new_attempt(order: Mapping[str, Any]) -> bool:
    """A row under this bet's key that makes a new attempt a DUPLICATE.

    Only `rejected` (and a `failed` the exchange refused while paused) frees
    the key: `filled`, `submitted` and `failed` all mean the venue may hold the
    order. Shared by `record_order` and `place_order`'s pre-build check, so the
    two cannot disagree about what a duplicate is.
    """
    return str(order.get("status") or "") != STATUS_REJECTED and not _is_retryable_venue_pause(order)


REFUSAL_HELD_OTHER_SLATE = "already_held_other_slate"


def cross_slate_dedupe_enabled() -> bool:
    """Default ON. `off`/`0`/`false` restores per-slate keys as the only duplicate check."""
    raw = str(os.environ.get("SYNDICATE_EXECUTION_CROSS_SLATE_DEDUPE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def held_position_for(request: OrderRequest) -> dict[str, Any] | None:
    """A LIVE order for this same bet on ANOTHER slate that the venue may hold, or None.

    ONE BET, ONE ORDER, HOWEVER MANY SLATES PLAN IT  [2026-10-20, user decision,
    lane future-dated-live-orders-scope, todo #707]. `idempotency_key` hashes
    `selected_date`, and the Layer 2 shortlist keeps NFL/NCAAF/soccer games up to
    six days out, so a Saturday game Suggested on Thursday's, Friday's and
    Saturday's slates was three keys and three live orders. Measured on paper
    over 10-02..10-19, restricted to orders placed while their slate was today:
    5.8% of Kalshi and 5.0% of Polymarket positions were ordered on more than one
    slate, 8.0% / 8.8% of staked dollars (findings_2026-10-20_future_dated_live_orders).

    A SEPARATE CHECK, NOT A NEW KEY. Dropping `selected_date` from
    `idempotency_key` would re-key every open order at once -- the failure
    `_legacy_idempotency_key` exists to prevent. This only refuses.

    Matched on `position_key` (date-free and commence-free since 2026-08-30) or
    its legacy shape, same venue, mode live, a DIFFERENT `selected_date` (the
    same slate is `_blocking_record_for`'s job). "May be held" is
    `_blocks_a_new_attempt`, reused rather than restated, minus any row
    `execution_guard.is_non_position` (THE one definition) says never opened a
    position: a venue 4xx has no contract behind it, so it holds nothing. A line move is a new `position_key`
    and is NOT caught here, by design: a different line is a different bet.
    """
    if not cross_slate_dedupe_enabled():
        return None
    from syndicate.features.shared.execution_guard import is_non_position

    keys = {str(request.position_key or "").strip()}
    legacy = str(getattr(request, "legacy_position_key", "") or "").strip()
    if legacy:
        keys.add(legacy)
    keys.discard("")
    if not keys:
        return None
    venue = str(request.venue or "")
    slate = str(request.selected_date or "")
    for order in _load().get("orders") or []:
        if str(order.get("mode") or "") != LIVE or str(order.get("venue") or "") != venue:
            continue
        if str(order.get("selected_date") or "") == slate:
            continue
        if str(order.get("position_key") or "").strip() not in keys:
            continue
        if _blocks_a_new_attempt(order) and not is_non_position(order):
            return order
    return None


REFUSAL_HELD_VENUE_CONTRACT = "already_held_venue_contract"


def venue_contract_dedupe_enabled() -> bool:
    """Default ON. `off`/`0`/`false` leaves position identity as the only duplicate key."""
    raw = str(os.environ.get("SYNDICATE_EXECUTION_VENUE_CONTRACT_DEDUPE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def venue_leg_of(venue: Any, side: Any, market: Any, line: Any) -> str:
    """The leg an order buys AT THE VENUE: Kalshi's own `yes`/`no`, else our side label.

    Kalshi's is read through `kalshi_orders._side_to_kalshi` -- the mapping the
    order body is built with -- so this can never call two orders one contract
    that the venue would treat as opposite legs, or vice versa. An unmappable
    side keeps its own label rather than guessing a leg.
    """
    raw = str(side or "").strip().lower()
    if str(venue or "").strip().lower() == "kalshi":
        try:
            from syndicate.features.shared.kalshi_orders import _side_to_kalshi

            return _side_to_kalshi(side, market, line)
        except Exception:  # noqa: BLE001 -- unmappable: compare raw labels
            return f"side:{raw}"
    return raw


def held_venue_contract_for(request: OrderRequest) -> dict[str, Any] | None:
    """A LIVE order on the SAME venue contract and leg that the venue may hold, or None.

    ONE CONTRACT, ONE ORDER  [2026-10-21, lane future-dated-live-orders-scope].
    Measured on the fleet 2026-10-21: `KXNBASPREAD-26OCT21DALHOU-HOU10`, away 9.5,
    was bought TWICE 11 s apart (13:38:41Z / 13:38:50Z, $0.49 each) because two
    plan rows -- market `spreads` and `spreads_alt`, same side and line -- resolve
    to the same ticker. `idempotency_key` and `position_key` both hash `market`,
    so neither the same-slate duplicate check nor `held_position_for` (D1) saw one
    bet. The venue contract is the identity the account actually holds.

    Keyed on (venue, venue_ticker, venue leg), any `selected_date`. The request's
    OWN key (and its legacy shape) is skipped: a re-run of the same bet is the
    duplicate path's job and keeps its own counter. "May be held" is
    `_blocks_a_new_attempt` minus `execution_guard.is_non_position`, as for D1.
    A top-up of a held contract is refused here too, as D1 refuses one.
    """
    if not venue_contract_dedupe_enabled():
        return None
    ticker = str(getattr(request, "venue_ticker", "") or "").strip().upper()
    if not ticker:
        return None
    from syndicate.features.shared.execution_guard import is_non_position

    venue = str(request.venue or "")
    leg = venue_leg_of(venue, request.side, request.market, request.line)
    own = {idempotency_key(request)}
    legacy = _legacy_idempotency_key(request)
    if legacy:
        own.add(legacy)
    for order in _load().get("orders") or []:
        if str(order.get("mode") or "") != LIVE or str(order.get("venue") or "") != venue:
            continue
        if str(order.get("venue_ticker") or "").strip().upper() != ticker:
            continue
        if order.get("idempotency_key") in own:
            continue
        if venue_leg_of(venue, order.get("side"), order.get("market"), order.get("line")) != leg:
            continue
        if _blocks_a_new_attempt(order) and not is_non_position(order):
            return order
    return None


def _blocking_record_for(request: OrderRequest) -> dict[str, Any] | None:
    """The row `record_order` would hand back as a duplicate, found WITHOUT
    writing. The first row under the key or its legacy shape decides, as it
    does there."""
    match_keys = {idempotency_key(request)}
    legacy_key = _legacy_idempotency_key(request)
    if legacy_key:
        match_keys.add(legacy_key)
    for order in _load().get("orders") or []:
        if order.get("idempotency_key") in match_keys:
            return order if _blocks_a_new_attempt(order) else None
    return None


def _refusal_token(exc: BaseException) -> str:
    """A bounded COUNTER KEY for a refused build.

    `verify_order_paths`' rule: an `OrderBuildError` -- three venues each
    define one, so it is matched by NAME -- or anything declaring
    `venue_contacted = False` carries its reason as the text before the first
    colon. Anything else is keyed by its class. Never by the message: that
    carries tickers and prices, and a counter keyed on it is unbounded.
    """
    if type(exc).__name__ == "OrderBuildError" or getattr(exc, "venue_contacted", True) is False:
        token = str(exc).split(":", 1)[0].strip()
        if token and " " not in token:
            return token
    return type(exc).__name__


def _build_before_record(
    request: OrderRequest, submit: Callable[[OrderRequest], dict[str, Any]] | None
) -> tuple[Callable[[], dict[str, Any]] | None, tuple[str, str] | None]:
    """`(send, None)`, or `(None, (token, message))` with NOTHING sent.

    A build resolves and assembles; it never sends an order. Every two-phase
    adapter keeps that contract, and it is why ANY exception here is a refusal
    rather than the conservative `failed` an exception from a SEND earns:
    `venue_contacted` defaults to True because a send that blew up may have
    landed, and a build cannot have.
    """
    # Both switches, per order rather than at startup, so the kill switch can
    # stop an in-flight slate.
    if not live_execution_armed():
        return None, (
            "live_not_armed",
            "live mode requested but SYNDICATE_EXECUTION_LIVE_ARMED is not set",
        )
    if submit is None:
        return None, ("no_venue_adapter", "live mode requested with no venue adapter wired")
    build = getattr(submit, "build", None)
    if not callable(build):
        # A SINGLE-PHASE adapter. Nothing about it can be validated before the
        # write, so it keeps the old order: record, then submit.
        return (lambda: submit(request)), None
    try:
        return build(request), None
    except Exception as exc:  # noqa: BLE001 -- a build never sends; see above
        return None, (_refusal_token(exc), f"{type(exc).__name__}: {exc}")


def _unrecorded_refusal(request: OrderRequest, token: str, message: str) -> dict[str, Any]:
    """The answer for an order refused before its row existed.

    NOT A LEDGER ROW, and `recorded=False` says so -- a caller that needs to
    know must not have to infer it. `status` reads `rejected`, which is what
    the old path completed these rows as, so a caller that reads only the
    status is told what it always was.
    """
    return {
        "idempotency_key": idempotency_key(request),
        "position_key": request.position_key,
        "selected_date": request.selected_date,
        "mode": LIVE,
        "venue": request.venue,
        "venue_ticker": request.venue_ticker,
        "status": STATUS_REJECTED,
        "error": message,
        "recorded": False,
        "refusal": token,
    }


# The `error` reconciliation stamps when the VENUE refused an order it received
# (`venue_{venue_status}` in the dead branch of `reconcile_live_orders`).
_VENUE_REJECTED_ERROR = "venue_order_state_rejected"


def _same_amount(a: Any, b: Any) -> bool:
    try:
        return abs(float(a) - float(b)) < 1e-9
    except (TypeError, ValueError):
        return False


def _venue_rejected_unchanged(request: OrderRequest) -> str | None:
    """Why this order must not be sent again, or None when a send may proceed.

    `rejected` means "never reached the venue" everywhere it is written by US
    (a 410 route, a 503, a build refusal), and those are rightly retried. A
    VENUE `ORDER_STATE_REJECTED` is different: the venue received this exact
    body and refused it, and nothing about sending it again changes that.
    Measured 2026-09-15 on live-odds-worker: `aec-nfl-phi-ten-2026-09-20` NO
    6.53 @ 0.245 was re-submitted on every pass from 05:18Z and rejected
    instantly 34 times, holding $1.60 of buying power as `submitted` for part
    of every pass.

    ONLY WHILE UNCHANGED. The idempotency key excludes price and stake, so a
    re-priced or re-sized position under the same key is a different order and
    is sent. A row missing either figure is treated as changed -- the old
    behaviour -- rather than blocking on an unknown.
    """
    order = find_order(idempotency_key(request))
    if order is None or order.get("status") != STATUS_REJECTED:
        return None
    if str(order.get("error") or "").strip().lower() != _VENUE_REJECTED_ERROR:
        return None
    if not (
        _same_amount(order.get("requested_price"), request.requested_price)
        and _same_amount(order.get("requested_stake_dollars"), request.requested_stake_dollars)
    ):
        return None
    return (
        f"the venue rejected this exact order (venue_order_id={order.get('venue_order_id')!r}"
        f" price={request.requested_price} stake={request.requested_stake_dollars});"
        " not re-sent until its price or stake changes"
    )


# THE VENUE'S QUOTE AT SUBMIT  [2026-11-19, lane fill-quote-logging, user "Approve loan"].
#
# The executor already reads the venue's live market immediately before every
# Kalshi order (`execute_portfolio._kalshi_price_for`), and that read carries both
# legs' bid and ask and the size at the touch. Only our leg's ask was kept, and
# nothing was stored, so 48% of live fills had no recorded own-side quote and the
# opposite leg was never recorded at all. That blinded every spread, CLV and
# adverse-selection test on half the book (`plan_2026-11-18_profit_learning_program.md`
# item I2; study S6 had the venue move on only 36-42% of orders).
#
# The price read runs inside the adapter's BUILD, before `record_order` writes the
# row, so it hands its quote here keyed by the order's idempotency key and
# `place_order` attaches it when it completes the row. Bounded, and popped on every
# path, so a refused or duplicate order cannot leave a quote behind for another.
# Not a betting change: nothing reads it to place, size, hold or exit.
_SUBMIT_QUOTES: dict[str, dict[str, Any]] = {}
_SUBMIT_QUOTES_MAX = 512


def note_submit_quote(request: OrderRequest, quote: Mapping[str, Any]) -> None:
    """Remember the venue quote the executor priced `request` from, until its row completes."""
    try:
        key = idempotency_key(request)
    except Exception:  # noqa: BLE001 -- a logging aid must never stop an order
        return
    if not quote:
        return
    _SUBMIT_QUOTES.pop(key, None)
    while len(_SUBMIT_QUOTES) >= _SUBMIT_QUOTES_MAX:
        _SUBMIT_QUOTES.pop(next(iter(_SUBMIT_QUOTES)))
    _SUBMIT_QUOTES[key] = dict(quote)


def _take_submit_quote(key: str) -> dict[str, Any] | None:
    return _SUBMIT_QUOTES.pop(key, None)


def place_order(
    request: OrderRequest,
    *,
    submit: Callable[[OrderRequest], dict[str, Any]] | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    """The one seam money goes through. Same code in paper and in live.

    Order of operations is the whole safety argument: record first, send
    second, complete third. The send is only ever made for an order this call
    newly created -- an already-recorded key returns its existing record
    without touching the venue.

    ----------------------------------------------------------------------
    LIVE BUILDS BEFORE IT RECORDS  [2026-09-10, lane write-ahead-build-refusal]
    ----------------------------------------------------------------------

    The write-ahead row exists for an order that MAY have reached the venue.
    One the builder refuses never can, so it gets no row. An adapter exposing
    `build(request) -> send` is built first, and a refusal there -- like a
    disarmed worker or a missing adapter -- returns `_unrecorded_refusal` with
    nothing written.

    That row is the one a lost update stranded. On 2026-09-04 a Polymarket
    order refused at build (`market_unresolved_for_position`) was completed
    `rejected` at 18:27:25.083. At 25.228 refresh-worker's paper write put the
    write-ahead copy back: `_persist` merges on a fresh read and then SETs,
    and nothing between the two is atomic, so a SET landing in that window is
    overwritten by the stale copy. The reverted row carried `error=None`, so no
    rule keyed on a recorded build error could have cleared it. Any
    unreconciled live order blocks every venue, and nothing reconciles an
    order with no venue id. Both venues were frozen six days, until an operator
    resolved it. A row that is never written cannot be stranded.

    A SINGLE-PHASE adapter (a bare callable, as every test double is) keeps the
    old order: record, then submit, and a refusal inside the submit is
    completed `rejected`.
    """
    resolved_mode = mode or execution_mode()
    if resolved_mode != LIVE:
        record, created = record_order(request, mode=resolved_mode)
        if not created:
            return record
        # PAPER: the fill is the price that was available at decision time.
        # Same shape as a real fill so nothing downstream can tell them apart
        # except by `mode`, which is what makes the paper run evidence about
        # the live one.
        return complete_order(
            record["idempotency_key"],
            status=STATUS_FILLED,
            fill_price=request.requested_price,
            fill_stake_dollars=request.requested_stake_dollars,
            venue_order_id=None,
            fee_fields=paper_fill_fee_fields(request),
        ) or record

    # LIVE. A duplicate is answered by its existing row BEFORE anything is
    # built: a build can read the venue (Kalshi's live price), and a position
    # already placed must neither pay that read every pass nor be refused as
    # though it were new. `record_order` still makes the final call.
    existing = _blocking_record_for(request)
    if existing is not None:
        return existing

    # NOT RE-SENT UNCHANGED AFTER THE VENUE SAID NO  [2026-09-15, lane
    # polymarket-rejected-resubmit-loop, user decision "do all 3"]. Before the
    # build, so a refused order pays no market or book read either.
    venue_said_no = _venue_rejected_unchanged(request)
    if venue_said_no is not None:
        return _unrecorded_refusal(request, "venue_rejected_unchanged", venue_said_no)

    # ONLY A QUOTE THIS BUILD READ  [2026-11-29, lane kalshi-submit-quote-source]. A
    # quote saved under this key BEFORE the build is dropped here, so the row can
    # carry only one its own build read. The every-cycle dry run
    # (`execute_portfolio.verify_order_paths`) reads each Kalshi position through
    # `_kalshi_price_for`, which saves a quote; a taker build saves its own over it,
    # but a build that saves none inherited the dry run's. Measured on the fleet's
    # live Kalshi orders from 2026-11-24T13:00Z: maker-pilot rows' quote was read
    # 8.9-13.6 s before submit, taker rows' 0.1-1.4 s.
    _take_submit_quote(idempotency_key(request))
    send, refusal = _build_before_record(request, submit)
    if refusal is not None:
        _take_submit_quote(idempotency_key(request))
        return _unrecorded_refusal(request, *refusal)

    record, created = record_order(request, mode=resolved_mode)
    quote = _take_submit_quote(record["idempotency_key"])
    if not created:
        return record

    try:
        result = send() or {}
    except Exception as exc:
        # The order STAYS recorded and is marked failed rather than deleted. A
        # submit that raised may still have reached the venue, so the record is
        # the only thing that makes reconciliation possible.
        #
        # UNLESS THE ADAPTER SAYS IT NEVER GOT THERE. An adapter can raise
        # before sending anything -- a stake below one contract, a price out of
        # range, no venue price at all -- and it marks those `venue_contacted =
        # False`. Those are REJECTED, which is the status for a refusal made
        # without a venue call: not charged against the day's budget, and not
        # blocking the next run as unreconciled.
        #
        # The distinction is not cosmetic. Measured 2026-08-24T00:34Z: two
        # orders that never left the process were recorded `failed` and charged
        # $7.02 against a $40 daily cap. A systematic build error would have
        # spent an entire day's budget without one request reaching Kalshi, and
        # the day would have ended looking like it had traded.
        #
        # Default is TRUE -- an exception that says nothing about whether it
        # sent is treated as though it might have.
        contacted = bool(getattr(exc, "venue_contacted", True))
        return complete_order(
            record["idempotency_key"],
            status=STATUS_FAILED if contacted else STATUS_REJECTED,
            error=f"{type(exc).__name__}: {exc}",
            quote_at_submit=quote,
        ) or record

    return complete_order(
        record["idempotency_key"],
        status=str(result.get("status") or STATUS_FILLED),
        fill_price=result.get("fill_price"),
        fill_stake_dollars=result.get("fill_stake_dollars"),
        venue_order_id=result.get("venue_order_id"),
        quote_at_submit=quote,
    ) or record


def execution_state_path():
    from syndicate.features.shared.refresh_state_store import reports_root

    # NO DATE TOKEN: a date-tokened path takes the keyvalue store's 10-day TTL,
    # and this must survive a quiet week. Same choice as the ledger itself.
    return reports_root() / "intelligence" / "execution_state.json"


def record_execution_state(*, recorded_by: str) -> dict[str, Any]:
    """Stamp THIS process's execution switches and caps where web can read them.

    THE WEB SERVICE CANNOT ANSWER THIS QUESTION. The switches and the caps are
    environment variables on the WORKER; the web process has none of them, so
    reading its own env reports `mode=paper armed=no job=off` and the DEFAULT
    caps -- all true of web, and all worthless to a person looking at a live
    book. Measured 2026-08-24: `/portfolio/live` showed "LIVE MODE OFF" and
    "$25 per order / $100 a day" while the worker was live, armed, and capped
    at $10 and $40.

    This is the identical defect the paper page had in August, when it printed
    "COMMIT JOB off" beside filled orders it had just rendered. The fix there
    was for the worker to stamp `job_state` into the plan and for the page to
    say which source it was showing; this is that fix for the live surface.

    Written on every execution tick rather than at boot, so `recorded_at` is
    also a heartbeat: state from forty minutes ago is not current state, and
    the page can say so instead of presenting it as now.
    """
    from syndicate.features.shared.execution_guard import kill_switch_engaged, limits
    from syndicate.features.shared.refresh_state_store import write_json_file
    from pipeline.execute_portfolio import execution_enabled

    try:
        switch = kill_switch_engaged()
    except Exception as exc:
        # Fail closed, and say why -- an unreadable switch is an engaged one.
        switch = {"engaged": True, "source": "read_failed", "detail": type(exc).__name__}

    mode = execution_mode()
    state = {
        "recorded_by": str(recorded_by),
        "recorded_at": _utc_now(),
        "execution_mode": mode,
        "live_armed": live_execution_armed(),
        "execution_enabled": execution_enabled(),
        "kill_switch": switch,
        "limits": limits(mode),
        "venue": str(os.environ.get("SYNDICATE_EXECUTION_VENUE") or "").strip(),
    }
    try:
        write_json_file(execution_state_path(), state)
    except Exception as exc:
        return {"status": "error", "reason": f"{type(exc).__name__}: {exc}"}
    return {"status": "ok", **state}


def read_execution_state() -> dict[str, Any] | None:
    """The worker's stamped state, or None if it has never written one.

    None is a real answer and the caller must render it as "we do not know",
    never as "off" -- those license opposite actions.
    """
    from syndicate.features.shared.refresh_state_store import read_json_file

    try:
        state = read_json_file(execution_state_path())
    except Exception:
        return None
    return state if isinstance(state, dict) and state.get("recorded_at") else None


def reclassify_presend_failures() -> dict[str, Any]:
    """Correct orders recorded `failed` that never reached the venue.

    NOT A DELETE, AND DELIBERATELY SO. The two rows this exists for are real
    events: the system decided to bet, built an order, and the builder refused
    it before any request was sent. That happened, and a ledger that forgets it
    stops being a record -- the same reason a graded bet is never re-graded.

    What is WRONG is the status. `failed` means "may have reached the venue",
    so `spent_today` charges it and `unreconciled_orders` can block the next
    live run. `rejected` is the status for a refusal made without a venue call.
    The code now records this correctly (adapters raise with
    `venue_contacted = False`), but rows written before that fix carry the old
    status and keep charging a budget nothing spent -- $7.02 of a $40 daily cap
    on 2026-08-24, for two orders that never left the process.

    NARROW ON PURPOSE. Only `failed` rows whose error names a build error are
    touched, because that prefix is itself the proof no request was sent -- it
    is raised while assembling the order. Anything else keeps the conservative
    reading: a status we cannot prove is safe stays `failed`.

    Idempotent -- a corrected row is no longer `failed`, so a second call is a
    no-op. Returns what it changed, including the zero.
    """
    state = _load()
    changed: list[dict[str, Any]] = []
    for order in state.get("orders") or []:
        if str(order.get("status") or "") != STATUS_FAILED:
            continue
        error = str(order.get("error") or "")
        # The prefix IS the evidence. `OrderBuildError` is raised before the
        # request is assembled, so it cannot have reached a venue.
        #
        # A 410 on a DEPRECATED ENDPOINT is the same kind of proof from the
        # other end: the route is gone, so nothing was created behind it.
        # Measured 2026-08-24T08:01Z -- a real, correctly built order (Zebby
        # Matthews under 4.5 strikeouts, $1.58) died there, and because the
        # ledger records it `failed` it can never be retried: `place_order`
        # finds the key, returns the record, and never contacts the venue.
        # A dead route would otherwise poison every position it touched,
        # permanently, and charge the day's budget for each one.
        #
        # NARROW ON PURPOSE. Only this code, not 4xx or 5xx generally -- a 500
        # may well have been processed, and a status we cannot prove is safe
        # stays `failed`.
        recoverable = error.startswith("OrderBuildError:") or (
            "http_410" in error and "deprecated_v1_order_endpoint" in error
        )
        if not recoverable:
            continue
        order["status"] = STATUS_REJECTED
        order["reclassified_at"] = _utc_now()
        # The original status is kept rather than overwritten silently: a
        # correction nobody can see is indistinguishable from a rewrite.
        order["reclassified_from"] = STATUS_FAILED
        changed.append(
            {
                "idempotency_key": order.get("idempotency_key"),
                "selected_date": order.get("selected_date"),
                "stake_dollars": order.get("requested_stake_dollars"),
                "error": error,
            }
        )

    if changed:
        _persist(state)
    return {"status": "ok", "reclassified": len(changed), "orders": changed}


def _requested_contracts(order: Mapping[str, Any]) -> float | None:
    """How many contracts the stake could have bought, at the price we asked.

    The upper bound on any honest fill. Derived rather than stored because the
    ledger records dollars and a price, not a count -- `contracts_for_stake`
    does this same floor at order-build time, and this must agree with it.
    """
    try:
        stake = float(order.get("requested_stake_dollars") or 0.0)
    except (TypeError, ValueError):
        return None
    if stake <= 0:
        return None

    # THE PRICE MAY BE AMERICAN ODDS, AND USUALLY IS.
    #
    # This required `0 < price < 1` and returned None otherwise, with the
    # comment "no bound is better than a wrong one". That reasoning is right
    # and its effect was that the bound was NEVER COMPUTED for Polymarket --
    # every order there carries American odds (`requested_price=-108.0`), so
    # the guard returned None on the venue we actually trade. "A fill cannot be
    # larger than the order" was present, documented, and inert.
    #
    # Same shape as the slippage guard, which compared American odds against
    # probabilities and so refused on negative odds and passed silently on
    # positive ones. A guard that cannot read its input is not a guard.
    price = _price_as_probability(order.get("requested_price"))
    if price is None:
        return None

    # UNFLOORED, and deliberately not `contracts_for_stake`. That helper floors
    # to WHOLE contracts, which is right for Kalshi and wrong here: a real
    # 2.65-contract Polymarket fill against a floor of 2 would be refused as
    # `implausible` and left unbooked -- turning a guard against phantom
    # positions into a cause of missing real ones. `stake / price` is the true
    # upper bound at either venue, since a whole-contract fill is never more
    # than the fractional one.
    return stake / price


def _price_as_probability(value: Any) -> float | None:
    """A price as a probability, whether it arrived as odds or a probability.

    Both forms genuinely occur: the board stores American odds, the venues
    quote probability dollars. Magnitude decides -- a probability is strictly
    inside (0, 1) and American odds are conventionally at least 100 from zero.
    Anything between is AMBIGUOUS and returns None rather than being guessed,
    because a guessed unit here is a guessed bound.
    """
    if value is None:
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed:
        return None
    if 0.0 < parsed < 1.0:
        return parsed
    if abs(parsed) >= 100.0:
        from syndicate.features.shared.prophetx_client import american_to_probability

        return american_to_probability(parsed)
    return None


# THE FEE A PAPER FILL WOULD HAVE PAID  [2026-10-06, lane published-negative-ev]
#
# Before this, every paper order recorded `fees_dollars = None` and settled
# with the fee charged as zero -- 623 settled orders on 2026-10-02..05, most of
# them at exchanges. A paper book that pays no fees overstates the strategy by
# exactly the venue's cut.
#
# ONE FEE SCHEDULE. The per-contract fee is `venue_fees.taker_fee_per_contract`,
# the same call the board's `score_v2` and the venue plans make, so the fee a
# paper fill pays is the fee the row was scored and sized against. A venue that
# function does not charge (every sportsbook, and any exchange whose schedule
# it has not measured) records 0.0 with basis "none" -- the module's own
# answer, not a second table here. The fee is a property of the VENUE the line
# fills at, never a reason to drop the line.
#
# GATED BY CONSTRUCTION ON FILLS FROM NOW ON: this runs only at a paper fill,
# so no order filled before it is rewritten. Those keep `fees_dollars = None`
# and no `fee_basis`, which `paper_settlement.grade_order` reads as "unknown,
# charged as zero" exactly as before.
FEE_BASIS_UNPRICEABLE = "unpriceable"


def _fee_venue(venue: Any, book: Any) -> str:
    """Where the fill happens: the book that quoted the price.

    `paper` is the unrestricted book's ledger name, not a venue, and
    `paper:<venue>` is a scoped shadow book whose venue is the suffix.
    """
    book_text = str(book or "").strip().lower()
    if book_text:
        return book_text
    venue_text = str(venue or "").strip().lower()
    if venue_text.startswith("paper:"):
        return venue_text.split(":", 1)[1]
    return venue_text


def _fill_is_in_play(commence_time: Any) -> bool | None:
    """Whether a fill happening NOW is in-play: None when the kickoff is unknown or unparseable."""
    try:
        start = datetime.fromisoformat(str(commence_time).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) >= start


def paper_fill_fee_fields(request: Any) -> dict[str, Any]:
    """`{fees_dollars, fee_basis, fee_is_upper_bound}` for a paper fill.

    Accepts an `OrderRequest` or an order row. Never raises: a fill must not be
    lost to a fee we could not price. An unpriceable fill records
    `fees_dollars = None` (unknown) -- never 0.0, which would claim the venue
    charged nothing.
    """
    from syndicate.features.shared import venue_fees

    def _get(name: str) -> Any:
        if isinstance(request, Mapping):
            return request.get(name)
        return getattr(request, name, None)

    fill_price = _get("fill_price")
    if fill_price is None:
        fill_price = _get("requested_price")
    stake = _get("fill_stake_dollars")
    if stake is None:
        stake = _get("requested_stake_dollars")
    prob = _price_as_probability(fill_price)
    try:
        stake_value = float(stake)
    except (TypeError, ValueError):
        stake_value = None
    if prob is None or stake_value is None or not (stake_value > 0) or not (0.0 < prob < 1.0):
        return {"fees_dollars": None, "fee_basis": FEE_BASIS_UNPRICEABLE, "fee_is_upper_bound": None}
    fee_venue = _fee_venue(_get("venue"), _get("book"))
    if fee_venue == "prophetx":
        # ProphetX charges 2% of net winnings ON A WIN, at settlement -- nothing is taken at the fill.
        # `paper_settlement.grade_order` charges it from this basis (venue_fees, 2026-10-06).
        return {"fees_dollars": 0.0, "fee_basis": venue_fees.PROPHETX_SETTLEMENT_BASIS, "fee_is_upper_bound": False}
    try:
        per_contract, basis, bound = venue_fees.taker_fee_per_contract(
            fee_venue,
            prob,
            venue_ref=_get("venue_ticker"),
            sport=_get("sport"),
            market=_get("market"),
            segment=_get("segment"),
            in_play=_fill_is_in_play(_get("commence_time")),
        )
    except Exception as exc:  # noqa: BLE001 -- see docstring
        return {
            "fees_dollars": None,
            "fee_basis": f"fee_error:{type(exc).__name__}",
            "fee_is_upper_bound": None,
        }
    contracts = stake_value / prob
    raw = contracts * float(per_contract)
    fees = venue_fees.ceil_to_fee_precision(raw) if raw > 0 else 0.0
    return {"fees_dollars": fees, "fee_basis": basis, "fee_is_upper_bound": bool(bound)}


def _venue_reader(venue: str):
    """The read side of a venue adapter.

    POLYMARKET WAS MISSING AND THAT TOOK THE LIVE PATH DOWN. This said "Only
    Kalshi has one", so a Polymarket order recorded `submitted` could never be
    corrected -- and an unreconciled order blocks live mode on EVERY venue, not
    only its own. Measured 2026-08-25T16:40:00Z, from one resting Polymarket
    order:

        BLOCKED_ON_UNRECONCILED count=1 keys=['1984a57ed28e1cd5ccad8b16']
        EXECUTION status=blocked reason=unreconciled_orders scope=kalshi
        EXECUTION status=blocked reason=unreconciled_orders scope=polymarket

    A gap in the read side is not a missing feature; it is a latch. Nothing in
    the system could clear that state, because the only thing that clears it is
    a venue read that did not exist.
    """
    name = str(venue or "").strip().lower()
    if name.startswith("kalshi"):
        from syndicate.features.shared import kalshi_orders as adapter
    elif name.startswith("polymarket"):
        from syndicate.features.shared import polymarket_us_orders as adapter
    else:
        return None, None, "unknown"
    # THE COVERAGE COMES WITH THE READER, not from its result. A zero-candidate
    # pass has to decide whether an orphan scan is possible BEFORE it makes the
    # call -- asking a per-order reader for a list it does not have would 501
    # every cycle and turn "nothing to do" into a recurring error.
    return (
        adapter.fetch_orders,
        adapter.venue_order_view,
        getattr(adapter, "ORDER_READ_COVERAGE", "unknown"),
    )


# HOW MANY PER-ORDER RECOVERY READS ONE PASS MAY MAKE. Bounded because a book
# read that returns nothing would otherwise fan out into one request per
# candidate, every cycle, forever. When the budget binds it is REPORTED -- a
# silent truncation here would read as "we looked at all of them".
_NOT_FOUND_SINGLE_READ_BUDGET = 8


def _venue_single_order_reader(venue: str):
    """The PER-ORDER read, or `None` where the adapter has none.

    Separate from `_venue_reader` deliberately: that returns the LIST reader and
    has other callers, and this is a fallback used at exactly one site.

    `kalshi_orders.fetch_orders` already says what this is for -- "The LIST is
    the primary instrument for reconciliation and THE SINGLE READ IS THE
    FALLBACK". The fallback was built, documented, and never called. That gap
    is what latched live execution on 2026-08-30T19:47:34Z.
    """
    name = str(venue or "").strip().lower()
    if name.startswith("kalshi"):
        from syndicate.features.shared import kalshi_orders as adapter
    elif name.startswith("polymarket"):
        from syndicate.features.shared import polymarket_us_orders as adapter
    else:
        return None
    return getattr(adapter, "fetch_order", None)


# ------------------------------------------------------------------------------
# AGED OUT AT THE VENUE IS NOT MISSING.
# ------------------------------------------------------------------------------
#
# MEASURED 2026-11-10/11 on live-odds-worker. Kalshi stopped serving order
# `01a1740e` (key `970ec063`, 1 NO filled 2026-10-25 17:14Z) from BOTH the orders
# list and `GET /portfolio/orders/{id}` between 09:54Z and 10:00Z on 11-10 --
# ~15.7 days after the fill -- while `/portfolio/fills` and
# `/portfolio/settlements` still listed it. The row was `filled` / `executed` /
# remaining 0 from an earlier POSITIVE read, and still ungraded (its settlement
# was refused), so it stayed a candidate: every pass spent a per-order read on it
# and printed RECONCILE_SINGLE_READ_FAILED ("still unaccounted for") about an
# order whose venue state can no longer change. 276 lines by 23:49Z; the
# watchdog's `exec:log_errors:orders:kalshi` went red at 5:01 PM CT and stayed red.
#
# Only a row the VENUE already called terminal qualifies, and only on a 404
# `not_found` -- never a 5xx, a timeout or an unreadable answer. A `submitted`
# row NEVER qualifies: an order we cannot account for might be a live position,
# and placing again could double it. That guard is unchanged.
AGED_OUT_ENV = "SYNDICATE_RECONCILE_AGED_OUT"  # absent = on; "off" restores the read-every-pass behaviour
_VENUE_TERMINAL_STATUSES = frozenset({"executed", "filled", "canceled", "cancelled"})
# One RECONCILE_AGED_OUT line per key per process -- the point is to stop a line
# per pass, not to rename it.
_AGED_OUT_ANNOUNCED: set[str] = set()


def _aged_out_enabled() -> bool:
    return str(os.environ.get(AGED_OUT_ENV) or "").strip().lower() != "off"


def _venue_terminal_fill(order: Mapping[str, Any]) -> bool:
    """A row an earlier POSITIVE venue read left `filled` with nothing working:
    venue status executed/canceled, remaining 0, and a venue id it was read by."""
    if str(order.get("status") or "") != STATUS_FILLED:
        return False
    if str(order.get("venue_status") or "").strip().lower() not in _VENUE_TERMINAL_STATUSES:
        return False
    if not str(order.get("venue_order_id") or "").strip():
        return False
    try:
        remaining = float(order.get("venue_remaining_count"))
    except (TypeError, ValueError):
        return False
    return remaining == 0


def _is_venue_not_found(reason: Any) -> bool:
    """The per-order read's NAMED 404 -- `KalshiAuthError: http_404: <url>:
    {"error":{"code":"not_found",...}}` on the fleet 2026-11-11. Nothing else is
    evidence that the venue dropped the order."""
    text = str(reason or "").lower()
    return bool(re.search(r"\bhttp_404\b", text)) and "not_found" in text


def _announce_aged_out(key: str, order: Mapping[str, Any], venue: str) -> None:
    if key in _AGED_OUT_ANNOUNCED:
        return
    _AGED_OUT_ANNOUNCED.add(key)
    print(
        f"[execution_ledger] RECONCILE_AGED_OUT key={key} venue={venue}"
        f" venue_order_id={order.get('venue_order_id')} status={order.get('status')}"
        f" venue_status={order.get('venue_status')} outcome={order.get('outcome')}"
        f" aged_out_at={order.get('venue_aged_out_at')} -- venue-terminal since an earlier"
        " positive read, and the venue no longer serves it by id: aged out, not unaccounted"
        " for. Not read again; logged once per process.",
        flush=True,
    )


# How far past the requested stake a fill may land before it is refused as a
# parse error. Generous on purpose: fees and rounding ride along in the venue's
# numbers, and the failure this bound exists to catch is a fixed-point scale
# error -- off by 100x or 1000x, never by 5%.
_FILL_DOLLAR_TOLERANCE = 1.25

# VENUE ROUNDING, not a real overfill. Kalshi sells whole contracts and
# Polymarket sells hundredths (`minimumTradeQty: 0.01`), so a venue count is
# reported to two decimals while ours is a raw quotient. One cent of a
# contract of slack costs nothing against a guard whose target is a 100x
# fixed-point scale error.
_FILL_COUNT_TOLERANCE = 0.01

#: The contract-count multiple that is a UNIT ERROR rather than a good fill.
#: Mirrors `_FILL_DOLLAR_ABSURD` and exists for the same reason: the failure
#: being guarded against is an `_fp` fixed-point scale error, which lands ~100x
#: out, so anything near 1x is a real fill. The rounding epsilon above is for
#: comparing a venue's 2-decimal report against our raw float -- it was never a
#: plausibility band, and using it as one halted both venues twice.
_FILL_COUNT_ABSURD = 10.0

# ABOVE THIS MULTIPLE OF THE STAKE, THE NUMBER IS A UNIT ERROR, NOT A FILL.
#
# The `_fp` scale worry this guard exists for is 100x or 1e6x. An overspend of
# 33% is a BAD FILL -- real, confirmed by the venue, and money that has already
# moved. Refusing to record it does not unwind it; it strands the order at
# `submitted` forever, understates exposure, and stops reconcile converging.
#
# Measured 2026-08-26T03:43:08Z, the fill that forced this split:
#
#   venue_count=30.46 fill_price=0.345 filled_dollars=10.5087
#   stake_ceiling=9.9 requested_stake=7.92
#
# The venue held it as ORDER_STATE_FILLED while our ledger showed $0.00 --
# `venue_orders=7 stamped=6 implausible=1`. The venue was right and the ledger
# was hiding a live position, which is the opposite of what a safety guard
# should do.
_FILL_DOLLAR_ABSURD = 10.0


# OUR IDEMPOTENCY KEYS, BY SHAPE. `idempotency_key` is
# `sha1(...).hexdigest()[:24]` -- 24 lowercase hex characters, no dashes.
#
# THIS EXISTS BECAUSE `bool(client_order_id)` WAS USED AS "IS THIS OURS", and it
# reported `orphans_ours=6` at 2026-08-26T15:21Z -- six positions of real money
# supposedly opened by this system and lost from the ledger. All six were
# `KXMVECROSSCATEGORY` PARLAYS, a series `kalshi_client._COMBINATORIAL_SERIES_PREFIXES`
# explicitly excludes because "the board does not bet parlays". This system has
# no code path that can place one. Their ids are UUID-shaped
# (`64643034-3834-3635-...`); ours are 24 bare hex characters.
#
# A field the venue lets ANY client set is not an identity claim on its own --
# the Kalshi app stamps one too. Six phantom missing positions, produced by the
# counter written to stop exactly that class of false alarm.
_OUR_KEY_LENGTH = 24
_HEX = frozenset("0123456789abcdef")


def _is_our_key(client_order_id: Any) -> bool:
    text = str(client_order_id or "").strip()
    return len(text) == _OUR_KEY_LENGTH and all(ch in _HEX for ch in text)


def repair_odds_unit_stakes(*, dry_run: bool = False) -> dict[str, Any]:
    """Re-derive stakes stamped from a price that was AMERICAN ODDS.

    THE DEFECT THIS CLEANS UP AFTER is fixed above, in the reconciler's price
    fallback. This exists because the bad value PERSISTS: the affected order is
    already `filled`, so no later reconciliation re-stamps it, and
    `spent_today` keeps feeding the wrong number to `check_order`.

    MEASURED 2026-08-27: one Polymarket order carried
    `fill_price=104.0, contracts=3.34, fill_stake_dollars=347.36` against a
    `requested_stake_dollars` of 1.64, and the guard consequently believed
    $368.97 of a $100.01 day cap was spent when ~$23 actually was.

    THE PREDICATE IS PROVABLE, NOT HEURISTIC. A fill price is a price per
    contract on a binary market, so it is strictly inside (0, 1) BY
    CONSTRUCTION -- a contract settling at $1 cannot trade at $104. Any stored
    `fill_price >= 1` is therefore not a price at all, and the stake computed
    from it is wrong with certainty rather than by suspicion. Nothing here
    inspects magnitude to decide whether a number "looks too big".

    NARROW, because this writes to a money record:

      * only rows whose `fill_price` is outside (0, 1) -- the impossible ones;
      * only where `_price_as_probability` can convert it, so an ambiguous unit
        is left alone rather than guessed;
      * only `contracts * converted_price`, the same arithmetic the reconciler
        would have done with the right unit;
      * the ORIGINAL value is kept in `fill_stake_dollars_before_repair`, so the
        change is auditable and never silently overwrites the record.
    """
    counters: dict[str, Any] = {"scanned": 0, "repaired": 0, "skipped_ambiguous": 0,
                                "skipped_not_live": 0, "before": 0.0, "after": 0.0}
    try:
        state = _load()
    except Exception as exc:
        return {"status": "error", "reason": f"{type(exc).__name__}: {exc}", **counters}

    changed = False
    for order in (state.get("orders") or []):
        # LIVE ONLY, and this is a correctness bound rather than a scope
        # preference. A PAPER fill is stamped by `place_order` as
        # `fill_price=requested_price, fill_stake_dollars=requested_stake_dollars`
        # -- the dollars come straight from the request and are never computed
        # from a price, so there is nothing here to correct. Its `fill_price`
        # is legitimately American odds and its stake is legitimately right.
        #
        # Today those rows are skipped anyway because `complete_order` takes no
        # `contracts` argument, so paper rows carry none. That is an ACCIDENT of
        # the current signature, not a guarantee: the moment anything stamps
        # `contracts` on a paper row, this function would replace a correct
        # `requested_stake_dollars` with `contracts * price` and quietly rewrite
        # the paper book. Measured 2026-08-27: 832 rows reached the old
        # `skipped_ambiguous` branch, and every one was paper.
        if str(order.get("mode") or "") != LIVE:
            counters["skipped_not_live"] += 1
            continue
        raw_price = order.get("fill_price")
        if raw_price is None:
            continue
        try:
            price = float(raw_price)
        except (TypeError, ValueError):
            continue
        if 0.0 < price < 1.0:
            continue  # a real probability price -- nothing to do
        counters["scanned"] += 1

        converted = _price_as_probability(price)
        contracts = order.get("contracts")
        if converted is None or contracts is None:
            counters["skipped_ambiguous"] += 1
            continue
        try:
            stake = round(float(contracts) * float(converted), 2)
        except (TypeError, ValueError):
            counters["skipped_ambiguous"] += 1
            continue

        before = order.get("fill_stake_dollars")
        try:
            counters["before"] += float(before or 0.0)
        except (TypeError, ValueError):
            pass
        counters["after"] += stake
        order["fill_stake_dollars_before_repair"] = before
        order["fill_stake_dollars"] = stake
        order["fill_price"] = converted
        counters["repaired"] += 1
        changed = True

    counters["before"] = round(counters["before"], 2)
    counters["after"] = round(counters["after"], 2)
    if changed and not dry_run:
        try:
            _persist(state)
        except Exception as exc:
            return {"status": "error", "reason": f"{type(exc).__name__}: {exc}", **counters}
    return {"status": "ok", **counters}


def reconcile_live_orders(*, limit: int = 100, venue: str = "kalshi") -> dict[str, Any]:
    """Correct the live ledger from what the VENUE says, not from what we sent.

    ------------------------------------------------------------------
    WHY THIS EXISTS AND WHY IT IS NOT OPTIONAL
    ------------------------------------------------------------------

    A submit response describes the moment of submission. It cannot describe
    what the order did afterwards, and a limit order's whole point is that it
    does something afterwards. Two failures follow from treating the submit as
    the final word, and we have now had one of each:

    1. MEASURED 2026-08-24T13:12Z -- our ledger read `filled` for an order
       Kalshi showed as resting with `Filled: 0`. Found by the USER looking at
       the Kalshi UI. No log said anything was wrong, because from inside the
       process nothing was: we had recorded exactly what we decided to record.
    2. The mirror image, which has not bitten yet and will: an order correctly
       recorded `submitted`, which FILLS an hour later. Settlement never grades
       it, P&L never books it, and the position is real the entire time.

    Neither is fixable by writing the submit path more carefully. Both need a
    second read.

    ------------------------------------------------------------------
    THE VENUE IS THE AUTHORITY -- BUT ONLY WHEN IT ANSWERS
    ------------------------------------------------------------------

    A FETCH FAILURE MUST NEVER MODIFY A RECORD. Absence in a failed read is not
    absence at the venue, and the difference is a live position deleted out of
    our own books. So: a failed fetch returns an error and changes nothing; an
    order missing from a SUCCESSFUL read is counted `not_found` and still
    changes nothing, because the list is capped at `limit` and an older order
    legitimately ages out of it. Only a positive statement about a specific
    order can move that order.

    `unknown` is treated the same way. A venue status we have never mapped is
    not evidence in either direction, and guessing is what produced (1).

    Idempotent: a second pass over unchanged orders reports zero changes.
    """
    fetch, view, declared_coverage = _venue_reader(venue)
    if fetch is None:
        return {"status": "skipped", "reason": f"no_reader_for_venue:{venue}"}

    state = _load()
    orders = state.get("orders") or []
    candidates = [
        o
        for o in orders
        if str(o.get("mode") or "") == LIVE
        and str(o.get("status") or "") in (STATUS_SUBMITTED, STATUS_FILLED)
        and o.get("outcome") is None
        and str(o.get("venue") or "").strip().lower().startswith(str(venue).strip().lower())
    ]
    if not candidates and declared_coverage != "book":
        # NOTHING TO CORRECT AND NOTHING TO DISCOVER. A per-order reader can
        # only see the ids it is handed, and with no candidates there are none
        # -- the call would fall through to a list route this venue does not
        # implement and error every cycle.
        return {
            "status": "ok",
            "candidates": 0,
            "changed": 0,
            "orders": [],
            "coverage": declared_coverage,
            "orphans": None,
        }
    if not candidates:
        # A BOOK READER STILL READS. An empty ledger is the state where an
        # orphan is MOST dangerous, not least: nothing here is open, so nothing
        # would ever prompt a look, while the venue may be holding a live
        # position from a submit whose response we lost. Falling through to the
        # scan below costs one read and is the only thing that can find it.
        print(
            f"[execution_ledger] RECONCILE_ORPHAN_SCAN_ONLY venue={venue}"
            " candidates=0 -- reading the book anyway",
            flush=True,
        )

    # THE IDS WE HOLD, handed to the reader. Kalshi lists the whole book in one
    # call and ignores these; Polymarket publishes no list route at all --
    # `GET /v1/orders` answers `code: 12` UNIMPLEMENTED -- and reads one order
    # at a time via `GET /v1/order/{orderId}`. A reader that cannot be told
    # WHICH orders matter can only be a list reader, so the contract carries
    # them and each venue uses what it needs.
    #
    # A CANDIDATE WITH NO VENUE ID IS STILL A CANDIDATE. The submit response
    # can be lost -- that is the case the write-ahead record exists for -- and
    # such an order has no id to fetch by. It is simply absent from a per-order
    # read and counts `not_found`, which changes nothing. That is the correct
    # outcome and not a silent one: `not_found` is reported.
    read = fetch(
        limit=limit,
        order_ids=[
            str(o.get("venue_order_id") or "").strip()
            for o in candidates
            if str(o.get("venue_order_id") or "").strip()
        ],
    )
    if read.get("status") != "ok":
        # Reported, not raised, and NOTHING WRITTEN. The caller is a periodic
        # loop; a venue that is briefly unreachable must leave the ledger
        # exactly as it found it.
        print(
            f"[execution_ledger] RECONCILE_READ_FAILED venue={venue}"
            f" candidates={len(candidates)} reason={read.get('reason')}",
            flush=True,
        )
        return {
            "status": "error",
            "reason": read.get("reason"),
            "candidates": len(candidates),
            "changed": 0,
        }

    by_client: dict[str, dict[str, Any]] = {}
    by_venue_id: dict[str, dict[str, Any]] = {}
    for raw in read.get("orders") or []:
        seen = view(raw)
        client = str(seen.get("client_order_id") or "").strip()
        if client:
            by_client[client] = seen
        venue_id = str(seen.get("order_id") or "").strip()
        if venue_id:
            by_venue_id[venue_id] = seen

    changed: list[dict[str, Any]] = []
    not_found = 0
    unknown = 0
    implausible = 0
    stamped = 0
    resting: list[dict[str, Any]] = []
    # THE FALLBACK READ, wired at last. See `_venue_single_order_reader`.
    single_read = _venue_single_order_reader(venue) if declared_coverage == "book" else None
    recovered = 0
    recovery_budget = _NOT_FOUND_SINGLE_READ_BUDGET
    recovery_skipped = 0
    aged_out = 0
    aged_out_stamped = 0
    aged_out_on = _aged_out_enabled()

    for order in candidates:
        key = str(order.get("idempotency_key") or "")
        # OUR key first. `client_order_id` IS the idempotency key by
        # construction, so it matches even for an order whose submit response
        # was lost and whose venue id we therefore never learned -- the case
        # the write-ahead record exists for.
        seen = by_client.get(key) or by_venue_id.get(str(order.get("venue_order_id") or ""))
        if seen is None and single_read is not None:
            # ------------------------------------------------------------------
            # A BOOK READ ANSWERS "IS IT OPEN", NOT "DOES IT EXIST".
            # ------------------------------------------------------------------
            #
            # `kalshi_orders.fetch_orders` covers "the whole OPEN book", so an
            # order that FILLED or was CANCELLED is legitimately absent from a
            # perfectly successful read. Before this, that absence counted
            # `not_found` and fell straight to `continue` -- which skips the
            # stamp at the bottom of this loop. `unreconciled_orders()` blocks on
            # orders that are `submitted` and not stamped RECENTLY, so an order
            # the book can never show again blocked live execution on EVERY
            # venue, permanently, with nothing in the system able to clear it.
            #
            # MEASURED 2026-08-30: `candidates` 17 -> 18 at 19:47:28 with
            # `not_found=1` and `stamped` stuck at 17; every EXECUTION line for
            # the next 18 minutes was `status=blocked reason=unreconciled_orders`
            # on BOTH venues, and the key appeared in 7 log lines of which 7 were
            # `BLOCKED_ON_UNRECONCILED` and none was a reconcile line.
            #
            # This is the THIRD instance of one family in six days -- the module
            # already says it: "A gap in the read side is not a missing feature;
            # it is a latch." The single read is the documented fallback and was
            # simply never called.
            #
            # THE SAFE DIRECTION IS UNCHANGED. This does not stop blocking on an
            # unknown order; it goes and RESOLVES the unknown. An order we still
            # cannot account for after asking about it directly keeps blocking,
            # which is correct -- placing again could double a live position.
            venue_id = str(order.get("venue_order_id") or "").strip()
            terminal = aged_out_on and _venue_terminal_fill(order)
            if terminal and order.get("venue_aged_out_at"):
                # ALREADY ESTABLISHED on an earlier pass: venue-terminal, and the
                # venue answered 404 for it. Nothing a read could return would
                # change it, so it spends no budget and prints no per-pass line.
                aged_out += 1
                _announce_aged_out(key, order, venue)
                continue
            if not venue_id:
                # Nothing to fetch BY. The write-ahead record exists precisely
                # for a lost submit response, and such an order has no venue id.
                # It keeps blocking, and it is named rather than silent.
                print(
                    f"[execution_ledger] RECONCILE_NO_VENUE_ID key={key}"
                    f" venue={venue} -- cannot be resolved by a per-order read;"
                    " it will keep blocking until it is resolved by an operator",
                    flush=True,
                )
            elif recovery_budget <= 0:
                recovery_skipped += 1
            else:
                recovery_budget -= 1
                single = single_read(venue_id)
                if isinstance(single, Mapping) and single.get("status") == "ok":
                    raw_single = single.get("order")
                    if raw_single is not None:
                        seen = view(raw_single)
                        recovered += 1
                        print(
                            f"[execution_ledger] RECONCILE_RECOVERED key={key}"
                            f" venue={venue} venue_order_id={venue_id}"
                            f" state={seen.get('state')!r} -- absent from the OPEN"
                            " book, found by the per-order read",
                            flush=True,
                        )
                else:
                    reason = single.get("reason") if isinstance(single, Mapping) else "unreadable"
                    if terminal and _is_venue_not_found(reason):
                        # AGED OUT, see `_venue_terminal_fill`. Stamped so later
                        # passes skip it; the row's status, fill and outcome are
                        # untouched -- grading is settlement's business.
                        now_stamp = _utc_now()
                        order["venue_aged_out_at"] = now_stamp
                        order["reconciled_at"] = now_stamp
                        aged_out += 1
                        aged_out_stamped += 1
                        _announce_aged_out(key, order, venue)
                        continue
                    print(
                        f"[execution_ledger] RECONCILE_SINGLE_READ_FAILED key={key}"
                        f" venue={venue} venue_order_id={venue_id} reason={reason!r}"
                        " -- still unaccounted for, so it KEEPS blocking",
                        flush=True,
                    )
        if seen is None:
            not_found += 1
            # ABSENT FROM THE OPEN BOOK IS NOT ABSENT FROM THE VENUE.
            # `fetch_orders` covers the OPEN book, so a FILLED or CANCELLED
            # order is legitimately missing from a completely successful read.
            # The recovery above is what resolves this -- a per-order read --
            # and its three refusing paths (RECONCILE_NO_VENUE_ID,
            # RECONCILE_SINGLE_READ_FAILED, recovery_skipped) deliberately KEEP
            # BLOCKING, because an order we cannot account for might be a live
            # position and placing again could double it.
            #
            # A previous version of this branch auto-resolved `no venue id +
            # book coverage` to `rejected`, reasoning it was 'provably never
            # sent'. THAT WAS WRONG and it overrode all three refusals above:
            # an order that FILLED after a lost submit response has no venue
            # id, is not in the OPEN book, and would have been marked rejected
            # -- deleting a real position from the money record. Only an
            # operator resolution may make that call.
            #
            # ---------------------------------------------------------------
            # ONE CASE IS PROVABLE, AND ONLY ONE: NO TICKER.
            # ---------------------------------------------------------------
            #
            # `venue_ticker` is what `place_order` SENDS. An order with none was
            # never submittable -- `execute_portfolio` rejects it every tick with
            # an OrderBuildError on the missing ticker and nothing ever reaches
            # the venue. So it cannot be a live position, cannot be doubled, and
            # cannot be the lost-submit-response case above, because THAT order
            # necessarily HAS a ticker: it could not have been built without one.
            #
            # That is the whole difference from the version that was reverted.
            # "No venue id" is consistent with BOTH never-sent AND
            # filled-after-a-lost-response, so it proves nothing. "No venue id
            # AND no ticker" is consistent with only the first.
            #
            # MEASURED 2026-08-30: `3243b1c994b6a445ae917a45` halted live
            # execution on BOTH venues for 55 minutes, and production logged it
            # every tick as `LIVE_ORDER status=rejected venue=kalshi ticker=None
            # market=spreads_alt`. That line reads `record["venue_ticker"]`, so
            # the field is confirmed against what the ledger actually stores.
            #
            # WHICH FIELD, SPELT OUT, BECAUSE THE REVERTED VERSION GOT IT WRONG:
            # its log printed `order.get("ticker")` -- a key this record does not
            # have -- so it reported `ticker=None` for EVERY order whether or not
            # one existed. A predicate keyed to that would have matched
            # everything: silently permissive. The stored field is
            # `venue_ticker` (`record_order`, and `_LEAN_FIELDS`).
            venue_order_id = str(order.get("venue_order_id") or "").strip()
            venue_ticker = str(order.get("venue_ticker") or "").strip()
            never_submittable = (
                not venue_order_id
                and not venue_ticker
                and declared_coverage == "book"
            )
            print(
                "[execution_ledger] RECONCILE_NOT_FOUND"
                f" key={key!r} venue={venue!r} venue_ticker={venue_ticker or None!r}"
                f" venue_order_id={venue_order_id or None!r}"
                f" coverage={declared_coverage} never_submittable={never_submittable}"
                " -- the venue read succeeded and does not contain this order",
                flush=True,
            )
            if never_submittable:
                # `rejected` is ALREADY the status meaning "never reached the
                # venue": `is_non_position` recognises it, the day's budget stops
                # charging for it, and `record_order` lets the position be
                # retried. The same resting place
                # `resolve_unknown_submit(..., not_placed)` gives an operator,
                # reached automatically ONLY where the evidence is conclusive.
                order.setdefault("pre_resolution_status", order.get("status"))
                order.setdefault("pre_resolution_error", order.get("error"))
                order["status"] = STATUS_REJECTED
                order["auto_resolution"] = {
                    "finding": RESOLUTION_NOT_PLACED,
                    "by": "reconcile_never_submittable",
                    "coverage": declared_coverage,
                    "at": _utc_now(),
                }
                changed.append(
                    {
                        "idempotency_key": key,
                        "ticker": order.get("venue_ticker"),
                        "from": order.get("pre_resolution_status"),
                        "to": STATUS_REJECTED,
                        "venue_status": "never_submittable",
                        "contracts": order.get("contracts"),
                        "fill_price": order.get("fill_price"),
                        "fees_dollars": order.get("fees_dollars"),
                    }
                )
                print(
                    f"[execution_ledger] RECONCILE_NEVER_SUBMITTABLE key={key!r}"
                    " -- no ticker and no venue id: never sendable, so it cannot"
                    " be a position. Marked rejected to clear the block.",
                    flush=True,
                )
            continue

        venue_state = seen.get("state")
        if venue_state == "unknown":
            unknown += 1
            print(
                f"[execution_ledger] RECONCILE_UNKNOWN_STATUS key={key}"
                f" venue_status={seen.get('venue_status')!r} -- left untouched",
                flush=True,
            )
            continue

        before = str(order.get("status") or "")
        if venue_state == "filled":
            contracts = seen.get("filled_count")

            # A FILL CANNOT BE LARGER THAN THE ORDER -- IN DOLLARS. `fill_count_fp`
            # carries an undocumented `_fp` suffix, and if that is a fixed-point
            # scale rather than a plain count, a 2-contract fill arrives as some
            # large number and booking it claims a position orders of magnitude
            # beyond anything the stake could buy. The guard against that is
            # worth keeping.
            #
            # BUT IT WAS BOUNDED IN CONTRACTS, AND CONTRACTS ARE NOT THE
            # INVARIANT. A better fill price buys MORE contracts for the same
            # money, which is price improvement -- the good outcome -- and this
            # read it as a parse failure. Measured 2026-08-25 6:50:34 PM
            # Central, and it halted all trading on BOTH venues:
            #
            #   RECONCILE_COUNT_IMPLAUSIBLE venue_count=5.82 requested=5.221
            #   BLOCKED_ON_UNRECONCILED count=1
            #   EXECUTION status=blocked reason=unreconciled_orders  (x2 venues)
            #
            # `over 6.5 TB@DET`, +127, $2.30. +127 is 0.4405, so $2.30 sized
            # 5.221 contracts. The venue filled at 0.395 -- $2.30 / 0.395 = 5.82.
            # Every number is correct and the order was refused for being
            # cheaper than planned.
            #
            # The DOLLAR bound catches the `_fp` scale error just as well (a
            # fixed-point count times any sane price blows past the stake by
            # orders of magnitude) without punishing a good fill. Tolerance is
            # generous because fees and rounding ride along; the failure this
            # guards against is 100x, not 2%.
            requested_contracts = _requested_contracts(order)
            fill_price = _price_as_probability(seen.get("fill_price"))
            filled_dollars = (
                None if (contracts is None or fill_price is None)
                else float(contracts) * float(fill_price)
            )
            stake_ceiling = None
            try:
                stake = float(order.get("requested_stake_dollars") or 0.0)
                if stake > 0:
                    stake_ceiling = stake * _FILL_DOLLAR_TOLERANCE
            except (TypeError, ValueError):
                stake_ceiling = None

            over_budget = False
            if filled_dollars is not None and stake_ceiling is not None:
                # TWO BANDS, NOT ONE. Over the tolerance is an OVERSPEND -- a
                # real fill that cost more than planned, which gets recorded
                # and flagged. Only an absurd multiple is a unit error, and
                # only that is refused.
                #
                # One band meant a 33% overspend was treated exactly like a
                # 1,000,000x parse failure: both stranded. A confirmed fill
                # must reach the ledger, because the money moved whether we
                # write it down or not, and the day budget cannot charge for
                # what it cannot see.
                bound = "dollars"
                implausible_count = filled_dollars > stake * _FILL_DOLLAR_ABSURD
                over_budget = (not implausible_count) and filled_dollars > stake_ceiling
            else:
                # NO READABLE FILL PRICE -- STILL BOUND IN DOLLARS, using OUR
                # OWN LIMIT as the per-contract ceiling.
                #
                # **THE PREMISE BELOW IS WRONG AND THE CORRECTION MATTERS.** A
                # venue probe of `C65VD0R72KDG` on 2026-08-30T15:40:16Z returned
                # `avgPx 0.2350`. **The venue DID report a fill price.** Ours
                # read None because `polymarket_us_orders`'s FILL_ABOVE_LIMIT
                # guard WITHHELD it: 0.2350 > 0.22 + 0.01, so it fired and
                # nulled the field. This branch is therefore reached by OUR OWN
                # withholding far more often than by venue silence, and
                # "Polymarket gave no price" was never established.
                #
                # The withholding is arguably CORRECT here and is not being
                # changed: that order is `side=ORDER_SIDE_SELL`,
                # `intent=ORDER_INTENT_BUY_SHORT`, and whether 0.2350 against a
                # 0.22 limit is a violation or price improvement depends on the
                # side convention this module has already had wrong in BOTH
                # directions. Withholding a price we cannot validate is right.
                #
                # BUT THE JUSTIFICATION FOR THIS BOUND IS WEAKER THAN IT READS.
                # "A BUY cannot fill above its own limit" does not hold for a
                # SELL or a short, so `contracts * requested_price` is NOT
                # proven to be an upper bound in general. It DID hold on this
                # order -- bound $3.4828 against an actual $3.0856 -- and the
                # absurd band still catches unit errors, which is what this
                # guard exists for. Treat it as a serviceable bound with a
                # known gap, not a proof.
                #
                # THIS BRANCH CARRIED THE 2026-08-25 DEFECT THE DOLLAR BRANCH
                # ABOVE WAS WRITTEN TO REMOVE. It compared CONTRACTS against a
                # ROUNDING epsilon (`_FILL_COUNT_TOLERANCE`, 0.01) while its own
                # comment said "the failure this guards against is a fixed-point
                # scale error, which is 100x". Those two statements cannot both
                # be true, and the epsilon won.
                #
                # MEASURED IN PRODUCTION 2026-08-30T03:31:37Z, live money, and
                # it halted BOTH venues for ~11 hours:
                #
                #   RECONCILE_COUNT_IMPLAUSIBLE bound=contracts
                #     venue_count=13.13  requested=10.8953
                #     fill_price=None    raw_fill_price=None
                #   BLOCKED_ON_UNRECONCILED count=2
                #
                # 13.13/10.8953 = 1.21x. That is PRICE IMPROVEMENT -- more
                # contracts for the same money -- which is the good outcome, and
                # this refused it as a parse failure. Exactly what the comment
                # 40 lines above condemns, on the path that comment did not fix.
                # An order refused here can never be stamped, so it blocks every
                # live slate indefinitely: the gate cannot self-clear.
                #
                # WHY THE LIMIT PRICE IS A LEGITIMATE BOUND, not a guess. A BUY
                # cannot fill above the price we ourselves sent -- this repo
                # asserts it elsewhere as the one thing it can prove without
                # knowing the venue's side convention (`polymarket_us_orders`'s
                # FILL_ABOVE_LIMIT check, which WITHHOLDS a price that violates
                # it). So `contracts * requested_price` is an UPPER BOUND on
                # dollars actually spent. If even that upper bound is inside the
                # tolerance, the fill is provably fine. Price improvement makes
                # the true figure smaller, never larger.
                #
                # That also makes the fallback agree with what
                # `polymarket_us_orders` already documents as the intent of
                # withholding a price: "reconciliation falls back to the price
                # we ASKED for -- a known number". It did not; it fell back to
                # a different invariant.
                #
                # THROUGH `_price_as_probability`. The board stores AMERICAN
                # odds; reading `requested_price` raw multiplies contracts by
                # 104 instead of 0.49, which is the units bug measured
                # 2026-08-27 that booked $347.36 against a $1.64 stake.
                bound = "dollars_at_limit"
                limit_price = _price_as_probability(order.get("requested_price"))
                filled_dollars = (
                    None if (contracts is None or limit_price is None)
                    else float(contracts) * float(limit_price)
                )
                if filled_dollars is not None and stake_ceiling is not None:
                    implausible_count = filled_dollars > stake * _FILL_DOLLAR_ABSURD
                    over_budget = (not implausible_count) and filled_dollars > stake_ceiling
                else:
                    # NEITHER a price nor a stake. Now there is genuinely nothing
                    # to bound in dollars, so the contract comparison is all that
                    # is left -- but against the ABSURD-MULTIPLE band, not the
                    # rounding epsilon. A `_fp` scale error is ~100x; 1.21x is
                    # not the failure mode and must not be refused as one.
                    bound = "contracts_absurd"
                    implausible_count = (
                        contracts is not None
                        and requested_contracts is not None
                        and float(contracts)
                        > float(requested_contracts) * _FILL_COUNT_ABSURD
                    )
            if implausible_count:
                implausible += 1
                # THE NUMBERS THE BRANCH ACTUALLY COMPARED, not a pair that
                # merely describes the order. The previous line printed
                # `venue_count` and `requested` for BOTH bounds -- but on the
                # dollar branch neither of those is what was compared, so a
                # reader (this one, twice) works backwards from two numbers
                # that cannot produce the verdict. A counter that names a
                # problem while withholding its data is a recurring defect in
                # this repo; this is that defect, in the code that halts
                # trading.
                print(
                    f"[execution_ledger] RECONCILE_COUNT_IMPLAUSIBLE key={key}"
                    f" bound={bound}"
                    f" venue_count={contracts} requested={requested_contracts}"
                    f" fill_price={fill_price} raw_fill_price={seen.get('fill_price')!r}"
                    f" filled_dollars={filled_dollars} stake_ceiling={stake_ceiling}"
                    f" requested_stake={order.get('requested_stake_dollars')!r}"
                    f" requested_price={order.get('requested_price')!r}"
                    " -- left untouched; check the `_fp` unit",
                    flush=True,
                )
                continue

            if over_budget:
                # RECORDED AND NAMED, not refused. The fill is real; this line
                # is what makes the overspend findable instead of inferred from
                # a stake that quietly does not match.
                print(
                    f"[execution_ledger] RECONCILE_FILL_OVER_BUDGET key={key}"
                    f" filled_dollars={filled_dollars} stake_ceiling={stake_ceiling}"
                    f" requested_stake={order.get('requested_stake_dollars')!r}"
                    f" venue_count={contracts} fill_price={fill_price}"
                    " -- BOOKED; the money moved, the ledger follows",
                    flush=True,
                )

            after = STATUS_FILLED
            # The venue's own fill price where it gave one, ours where it did
            # not. Never the requested price when the venue disagrees with it:
            # a fill at a better price is money we would otherwise not book.
            # THROUGH `_price_as_probability`, EVERY TERM. The board stores
            # AMERICAN ODDS and the venues quote probability dollars, so a
            # fallback that reads `requested_price` raw is multiplying contracts
            # by a number like 104 instead of 0.49.
            #
            # MEASURED IN PRODUCTION 2026-08-27, and it took a venue outage to
            # expose it. Polymarket US began returning `http_500` on
            # `/v1/order/{id}`, so `seen.get("fill_price")` was None; the order
            # had no prior fill, so the second term was None; and the third
            # returned `requested_price=104.0`. The stamp became
            # `3.34 contracts * 104.0 = $347.36` for an order whose
            # `requested_stake_dollars` was **$1.64**.
            #
            # Converted, the same row is `3.34 * american_to_probability(104)`
            # = `3.34 * 0.4902` = $1.64 -- the requested stake exactly, which is
            # what makes this a units bug rather than a pricing one.
            #
            # WHY IT IS NOT MERELY A REPORTING ERROR. `spent_today` feeds
            # `check_order`, so the guard believed $368.97 of a $100.01
            # Polymarket day cap was spent when the real figure was ~$23. The
            # next genuinely new Polymarket position would have been refused on
            # a budget that was never spent, and the venue would have looked
            # quiet for a reason that was not real. The sibling branch above
            # already converts (see `fill_price = _price_as_probability(...)`);
            # this one did not, and only the fallback path reaches it -- so it
            # stayed latent until the venue stopped answering.
            #
            # A price whose unit is AMBIGUOUS still returns None and leaves the
            # stake unstamped, which is the safe direction: an absent number is
            # visible, a confidently wrong one is not.
            price = _price_as_probability(seen.get("fill_price"))
            if price is None:
                price = _price_as_probability(order.get("fill_price"))
            if price is None:
                price = _price_as_probability(order.get("requested_price"))

            # WHAT KALSHI BILLED, in preference to what we can reconstruct.
            # `count * price` was always arithmetic over two numbers we parsed;
            # `taker_fill_cost_dollars + maker_fill_cost_dollars` is the charge
            # itself.
            stake = seen.get("fill_cost_dollars")
            if stake is None and contracts is not None and price is not None:
                try:
                    # FLOAT, NOT INT. Kalshi sells WHOLE contracts, so `int()`
                    # was harmless there and wrong the moment a second venue
                    # arrived: Polymarket sells fractional ones
                    # (`minimumTradeQty: 0.01`).
                    #
                    # MEASURED 2026-08-25T18:21:25Z, the first real Polymarket
                    # fill: 2.65 contracts at $0.52 is $1.38, and the run
                    # reported `spent={'dollars': 1.04}` -- because
                    # `int(2.65) * 0.52` is `2 * 0.52`. A 25% under-count of
                    # real money against a daily cap, silently, on every
                    # fractional fill.
                    #
                    # Under-counting spend is the dangerous direction: the cap
                    # exists to bound what the account can lose, and a cap fed
                    # a number smaller than reality lets the account exceed it.
                    stake = round(float(contracts) * float(price), 2)
                except (TypeError, ValueError):
                    stake = None
            new_fields = {
                "status": after,
                "fill_price": price,
                "fill_stake_dollars": stake,
                "contracts": contracts,
                # FEES ARE REAL MONEY AND WERE MODELLED AS ZERO EVERYWHERE.
                # Kalshi took $0.02 on a $1.08 fill -- ~1.9%, against edges
                # this system will happily act on at 3%. They arrive on every
                # order read (`taker_fees_dollars`, `maker_fees_dollars`), so
                # the only reason they were absent from the ledger is that
                # nothing carried them across.
                "fees_dollars": seen.get("fees_dollars"),
                "error": None,
            }
        elif venue_state == "resting":
            # THE PHANTOM-FILL REPAIR. The order exists and has traded nothing,
            # so every fill field on it is a number nobody should believe.
            resting.append(
                {
                    "idempotency_key": key,
                    "order_id": seen.get("order_id"),
                    "ticker": order.get("venue_ticker") or seen.get("ticker"),
                    "side": order.get("side"),
                    "yes_price": seen.get("yes_price"),
                    "no_price": seen.get("no_price"),
                    "submitted_at": order.get("submitted_at"),
                    # For the kickoff cancel in `cancel_stale_resting_orders`.
                    "commence_time": order.get("commence_time"),
                    # A maker-pilot post is MEANT to rest below the ask; the stale
                    # pass must not read that as a dead price [lane kalshi-maker-pilot].
                    "execution_style": order.get("execution_style"),
                    # The pilot's fair-move cancel maps the leg like the order body does,
                    # with market and line [lane maker-pilot-fair-cancel].
                    "market": order.get("market"),
                    "line": order.get("line"),
                }
            )
            after = STATUS_SUBMITTED
            new_fields = {
                "status": after,
                "fill_price": None,
                "fill_stake_dollars": None,
                "contracts": 0,
                # Nothing traded, so nothing was charged. Left as None rather
                # than 0.0: "no fee because no fill" and "a fill that cost
                # nothing" are different claims.
                "fees_dollars": None,
            }
        else:  # dead
            # Cancelled or expired with nothing filled: no exposure, no
            # position, and the idempotency key is free again. `rejected` is
            # the status that means exactly that, and it releases the budget
            # this order has been charging.
            after = STATUS_REJECTED
            new_fields = {
                "status": after,
                "fill_price": None,
                "fill_stake_dollars": None,
                "contracts": 0,
                "fees_dollars": None,
                "error": f"venue_{seen.get('venue_status') or 'dead'}",
            }

        stamp = {
            **new_fields,
            # OPEN-NESS IS ORTHOGONAL TO STATUS, and stamping it here is what
            # lets the page count what is actually working at the venue. A
            # partially filled row is `filled` AND open; a resting row is
            # `submitted` AND open; a completely filled row is neither.
            "venue_open": bool(seen.get("open_at_venue")),
            "venue_remaining_count": seen.get("remaining_count"),
            "venue_status": seen.get("venue_status"),
            "venue_order_id": seen.get("order_id") or order.get("venue_order_id"),
            "reconciled_at": _utc_now(),
        }
        # Only a REAL difference counts as a CHANGE. Re-stamping an unchanged
        # row every tick would make the log say work happened on every pass and
        # make "did anything move" unanswerable.
        #
        # BUT THE STAMP IS STILL WRITTEN. Measured 2026-08-24T15:04:08Z: the
        # first version persisted only when something moved, so `reconciled_at`
        # was discarded in exactly the steady state it exists for -- a resting
        # order read successfully, agreeing with the ledger, and therefore never
        # marked as read. `RECONCILE ... changed=0` and
        # `BLOCKED_ON_UNRECONCILED count=1` fired in the same second, on the
        # same order, and live execution stayed jammed.
        #
        # "Nothing changed" and "nothing was learned" are different facts. The
        # freshness stamp records the second one, and it is the whole basis on
        # which a known-resting order stops blocking.
        moved = any(order.get(field) != value for field, value in new_fields.items())
        order.update(stamp)
        stamped += 1
        if not moved:
            continue
        if before != after:
            order["reconciled_from"] = before
            # THE FILL TIME, once, on the transition INTO filled (a resting maker
            # post, a partial). A row the submit marked filled but the venue shows
            # never traded (the phantom-fill repair above) loses the stamp. See
            # `_stamp_filled_at` [lane fill-quote-logging].
            if after == STATUS_FILLED:
                _stamp_filled_at(order, stamp["reconciled_at"], "reconcile_observed")
            elif before == STATUS_FILLED and order.get("venue_filled_at"):
                order["venue_filled_at"] = None
                order["venue_filled_at_basis"] = f"cleared_{after}"
        changed.append(
            {
                "idempotency_key": key,
                "ticker": order.get("venue_ticker"),
                "from": before,
                "to": after,
                "venue_status": seen.get("venue_status"),
                "contracts": order.get("contracts"),
                "fill_price": order.get("fill_price"),
                "fees_dollars": order.get("fees_dollars"),
                "execution_style": order.get("execution_style"),
                "maker_fill_cost_dollars": seen.get("maker_fill_cost_dollars"),
                "taker_fill_cost_dollars": seen.get("taker_fill_cost_dollars"),
            }
        )

    # `stamped OR changed`. This was `if stamped:` alone, which was correct only
    # by coincidence: every path that CHANGED an order also stamped it, so the
    # two always moved together. `RECONCILE_NOT_FOUND_RESOLVED` is the first
    # that changes without stamping -- there is nothing to stamp, the order was
    # never at the venue -- and under the old condition its write was computed,
    # logged as `submitted->rejected`, and then silently dropped. A mutation
    # that is logged but not persisted is worse than one that never happened,
    # because the log says it did.
    if stamped or changed or aged_out_stamped:
        _persist(state)
    if changed:
        for row in changed:
            print(
                f"[execution_ledger] RECONCILED key={row['idempotency_key']}"
                f" ticker={row['ticker']} {row['from']}->{row['to']}"
                f" venue_status={row['venue_status']!r}"
                f" contracts={row['contracts']} fill_price={row['fill_price']}"
                f" fees={row['fees_dollars']}",
                flush=True,
            )
            if row.get("execution_style"):
                from syndicate.features.shared.kalshi_maker_pilot import reconcile_line

                pilot = reconcile_line(row)
                if pilot:
                    print(pilot, flush=True)
    # ------------------------------------------------------------------
    # THE OTHER DIRECTION: A POSITION THE VENUE HOLDS AND WE DO NOT.
    # ------------------------------------------------------------------
    #
    # Everything above walks OUR rows and asks the venue about each. That can
    # only ever correct a row we already have. The mirror failure -- an order
    # live at the venue with no row here at all -- is invisible to it, and it
    # is real money: a submit whose response was lost leaves a write-ahead row
    # with no venue id, and a submit that never got written at all leaves
    # nothing.
    #
    # MEASURED 2026-08-26T12:57Z, which is why this exists: Kalshi returned
    # `venue_orders=33` while we asked about `candidates=4`. Twenty-nine orders
    # on our own account were read into memory every cycle and never compared
    # to anything.
    #
    # ONLY MEANINGFUL ON A BOOK READ. Polymarket publishes no list route
    # (`GET /v1/orders` answers `code: 12` UNIMPLEMENTED) so its reader fetches
    # exactly the ids we hand it -- `venue_orders == candidates` is a tautology
    # there, not a reconciliation, and an orphan count of 0 from it would be a
    # false assurance rather than a finding. The coverage is asked for, not
    # inferred from the counts, because the counts are exactly what a
    # per-order read makes uninformative.
    #
    # NOTHING IS WRITTEN. This reports; it does not invent ledger rows from
    # venue data. What it buys is that the gap becomes a number somebody can
    # see, instead of a silence.
    coverage = str(read.get("coverage") or "unknown")
    orphans: list[dict[str, Any]] = []
    if coverage == "book":
        # THE WHOLE LIVE LEDGER, not just the candidates. A filled or settled
        # order is legitimately in the venue's book and is not an orphan; only
        # a venue order matching NO row we hold is.
        known_keys = {
            str(o.get("idempotency_key") or "").strip()
            for o in orders
            if str(o.get("mode") or "") == LIVE
        }
        known_keys.discard("")
        known_ids = {
            str(o.get("venue_order_id") or "").strip()
            for o in orders
            if str(o.get("mode") or "") == LIVE
        }
        known_ids.discard("")
        for raw in read.get("orders") or []:
            seen = view(raw)
            client = str(seen.get("client_order_id") or "").strip()
            venue_id = str(seen.get("order_id") or "").strip()
            if client and client in known_keys:
                continue
            if venue_id and venue_id in known_ids:
                continue
            orphans.append(
                {
                    "order_id": venue_id,
                    "client_order_id": client,
                    "ticker": seen.get("ticker"),
                    "venue_status": seen.get("venue_status"),
                    "filled_count": seen.get("filled_count"),
                    # WHICH KIND OF ORPHAN, and the whole point of the split.
                    #
                    # Every order this system places stamps the idempotency key
                    # as `client_order_id`. So:
                    #
                    #   no client id     -> not ours. Placed by hand in the
                    #                       venue's UI, or predating the
                    #                       stamp. Account history, not a
                    #                       tracking failure.
                    #   client id we do  -> OURS, and the ledger row is gone.
                    #   not hold            That is real money this system
                    #                       opened and cannot see.
                    #
                    # Measured 2026-08-26T13:18Z: `orphans=26`, every sampled
                    # row with `client_order_id: ''` and dated 08-07 or 08-23,
                    # across NFL/WNBA/MLB. Reported as one number it reads as
                    # "26 positions we do not know about", which is alarming
                    # and probably wrong. A count that cannot distinguish the
                    # benign case from the serious one is not actionable in
                    # either direction.
                    "ours": _is_our_key(client),
                }
            )
        if orphans:
            ours = [o for o in orphans if o["ours"]]
            # THREE BUCKETS, because two could not tell these apart. A venue
            # order carrying SOMEONE ELSE'S client id is not the same fact as
            # one carrying none: the first says another client of this account
            # placed it, the second says the venue's own UI did. Neither is
            # money we lost. Only `ours` is.
            foreign = [o for o in orphans if not o["ours"] and o["client_order_id"]]
            unclaimed = len(orphans) - len(ours) - len(foreign)
            # THE ROWS, NOT JUST THE COUNT. A counter that names a problem
            # while withholding its data is the defect this repo keeps
            # relearning; an orphan is only actionable if you can see which
            # ticker it is.
            print(
                f"[execution_ledger] RECONCILE_ORPHANS venue={venue}"
                f" n={len(orphans)} ours={len(ours)}"
                f" foreign_client={len(foreign)} unclaimed={unclaimed}"
                # OURS FIRST IN THE SAMPLE. With a flat cap at 5 the serious
                # rows can be crowded out by benign history and never printed.
                f" sample_ours={ours[:5]} sample_foreign={foreign[:2]}"
                f" sample_unclaimed={[o for o in orphans if not o['ours'] and not o['client_order_id']][:2]}"
                " -- at the venue, absent from our ledger; NOTHING WRITTEN"
                " (ours=OUR KEY SHAPE, ledger row LOST -- the only alarming one;"
                " foreign_client=another client of this account;"
                " unclaimed=no client id, placed in the venue UI)",
                flush=True,
            )

    print(
        f"[execution_ledger] RECONCILE venue={venue} candidates={len(candidates)}"
        f" venue_orders={len(read.get('orders') or [])} changed={len(changed)}"
        f" not_found={not_found} unknown={unknown} implausible={implausible}"
        # RECOVERED is the whole point of the per-order fallback, and SKIPPED
        # says the budget bound -- a truncation nobody can see reads as full
        # coverage.
        f" recovered={recovered} recovery_skipped={recovery_skipped}"
        f" aged_out={aged_out}"
        f" stamped={stamped}"
        # COVERAGE ON THE SAME LINE AS THE COUNTS IT QUALIFIES. Read without
        # it, `not_found=0 venue_orders=15` on a per-order venue looks exactly
        # like a clean full-book reconciliation and is not one.
        f" coverage={coverage}"
        f" orphans={len(orphans) if coverage == 'book' else 'n/a'}"
        # THE ONE THAT MATTERS, ON THE SUMMARY LINE. `orphans=26` alone cannot
        # say whether anything is wrong; `orphans_ours` can.
        f" orphans_ours={len([o for o in orphans if o['ours']]) if coverage == 'book' else 'n/a'}",
        flush=True,
    )
    return {
        "status": "ok",
        "candidates": len(candidates),
        "changed": len(changed),
        "not_found": not_found,
        # Returned as well as logged: a caller that can see the log line but
        # not the number cannot assert on it, and these two are exactly what
        # a test of the latch has to check.
        "recovered": recovered,
        "recovery_skipped": recovery_skipped,
        # Venue-terminal fills the venue no longer serves by id (`_venue_terminal_fill`);
        # counted here instead of `not_found`, which they are not.
        "aged_out": aged_out,
        "unknown": unknown,
        "implausible": implausible,
        "stamped": stamped,
        "coverage": coverage,
        # `None`, not `[]`, when the read cannot see orphans at all. An empty
        # list would say "we looked and there were none".
        "orphans": orphans if coverage == "book" else None,
        # Handed out rather than acted on here: reconciliation READS the venue
        # and must stay something safe to run anywhere. Cancelling is a WRITE,
        # and it gets its own call and its own log line.
        "resting": resting,
        "orders": changed,
    }


def _float_env(name: str, default: float) -> float:
    raw = (os.environ.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    # Non-positive is read as a typo rather than as "zero window". A zero here
    # would mean every reconciliation is instantly stale, i.e. the exact
    # behaviour the setting exists to change, reached by fat-fingering it.
    return value if value > 0 else default


def _reconciled_recently(order: Mapping[str, Any], *, within_seconds: float) -> bool:
    stamp = str(order.get("reconciled_at") or "").strip()
    if not stamp:
        return False
    try:
        seen = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return False
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - seen).total_seconds() <= within_seconds


def _age_seconds(stamp: Any) -> float | None:
    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        seen = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc) - seen).total_seconds()


def _market_price_for_side(ticker: Any, side: Any) -> float | None:
    """What we would PAY, right now, on our leg of this market."""
    from syndicate.features.shared.kalshi_client import fetch_market
    from syndicate.features.shared.kalshi_orders import _side_to_kalshi

    try:
        contract_side = _side_to_kalshi(side)
    except Exception:
        return None
    read = fetch_market(str(ticker or ""))
    if read.get("status") != "ok":
        return None
    market = read.get("market") or {}
    field = "yes_ask_dollars" if contract_side == "yes" else "no_ask_dollars"
    try:
        value = float(market.get(field))
    except (TypeError, ValueError):
        return None
    return value if 0.0 < value < 1.0 else None


def _resting_price_for_side(row: Mapping[str, Any]) -> float | None:
    """What we are resting at, on our leg. Kalshi hands over both legs."""
    from syndicate.features.shared.kalshi_orders import _side_to_kalshi

    try:
        contract_side = _side_to_kalshi(row.get("side"))
    except Exception:
        return None
    price = row.get("yes_price") if contract_side == "yes" else row.get("no_price")
    try:
        value = float(price)
    except (TypeError, ValueError):
        return None
    return value if 0.0 < value < 1.0 else None


def kickoff_cancel_enabled() -> bool:
    """Default ON. `off`/`0`/`false` leaves pregame Kalshi orders resting through kickoff."""
    raw = str(os.environ.get("SYNDICATE_EXECUTION_CANCEL_AT_KICKOFF") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _utc_now_dt() -> datetime:
    return datetime.now(timezone.utc)


def _parse_instant(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def _pregame_order_past_kickoff(row: Mapping[str, Any], now: datetime) -> bool:
    """Sent before kickoff, and kickoff has passed. False when either stamp is unreadable."""
    commence = _parse_instant(row.get("commence_time"))
    submitted = _parse_instant(row.get("submitted_at"))
    if commence is None or submitted is None:
        return False
    return submitted < commence <= now


# Order ids this process has already cancelled at kickoff. The ledger moves a
# cancelled order to `rejected` only when the NEXT reconcile reads the venue's
# `canceled`, so a lagging read can hand the same order back as `resting` one
# tick later. Remembering the id keeps the pass idempotent across ticks: one
# DELETE per order, not one per tick until the venue catches up. In-process on
# purpose -- after a restart the worst case is one extra cancel, which the venue
# refuses harmlessly.
_KICKOFF_CANCELLED: set[str] = set()


def cancel_pregame_resting_at_kickoff(
    resting: Sequence[Mapping[str, Any]], *, now: datetime | None = None
) -> dict[str, Any]:
    """Cancel every resting Kalshi order that was SENT PREGAME once its game has kicked off.

    A PREGAME ORDER EXPIRES AT KICKOFF  [2026-10-20, user decision, lane
    future-dated-live-orders-scope, todo #707]. Kalshi orders are
    good-till-canceled (`kalshi_orders._V2_TIME_IN_FORCE`), so a pregame order
    that rests -- for minutes, or for the six days a forward NFL / NCAAF / soccer
    bet can sit -- fills after kickoff at its PREGAME price, exactly when the
    game has moved through it. Polymarket already expires at kickoff
    (good-till-date in `polymarket_us_orders`). The v2 body we have a contract
    for has no expiry field, so this is a cancel.

    `resting` is `reconcile_live_orders(venue="kalshi")["resting"]`, which the
    executor reads every tick. `cancel_stale_resting_orders` is NOT that path:
    it runs only from the worker's boot dump, so it cannot be the kickoff clock.

    - An order SUBMITTED in-play (the in-play cells) is never touched: only
      `submitted_at < commence_time <= now`.
    - An unreadable stamp leaves the order alone -- acting on missing
      information is the failure this layer refuses.
    - A failed cancel changes nothing; the ledger moves only when the next
      reconcile reads `canceled` from the venue, as for every other cancel.
    - Bounded per pass by `SYNDICATE_EXECUTION_MAX_CANCELS` (default 3), the
      same cap as the stale pass.
    """
    if not kickoff_cancel_enabled():
        return {"status": "skipped", "reason": "disabled", "cancelled": 0}
    from syndicate.features.shared.kalshi_orders import cancel_order

    moment = now or _utc_now_dt()
    limit = int(_float_env("SYNDICATE_EXECUTION_MAX_CANCELS", 3.0))
    due = [
        row
        for row in resting or ()
        if _pregame_order_past_kickoff(row, moment)
        and str(row.get("order_id") or "") not in _KICKOFF_CANCELLED
    ]
    cancelled: list[dict[str, Any]] = []
    failed = 0
    for row in due[:limit]:
        print(
            f"[execution_ledger] CANCEL_AT_KICKOFF key={row.get('idempotency_key')}"
            f" ticker={row.get('ticker')} side={row.get('side')}"
            f" submitted_at={row.get('submitted_at')} commence={row.get('commence_time')}",
            flush=True,
        )
        result = cancel_order(row.get("order_id"))
        if result.get("status") != "ok":
            failed += 1
            print(
                f"[execution_ledger] CANCEL_FAILED key={row.get('idempotency_key')}"
                f" reason={result.get('reason')} -- order left resting",
                flush=True,
            )
            continue
        if row.get("order_id"):
            _KICKOFF_CANCELLED.add(str(row.get("order_id")))
        cancelled.append({"idempotency_key": row.get("idempotency_key"), "ticker": row.get("ticker")})
    if due:
        print(
            f"[execution_ledger] KICKOFF_CANCEL_PASS resting={len(resting or ())} due={len(due)}"
            f" cancelled={len(cancelled)} failed={failed} deferred={max(0, len(due) - limit)}",
            flush=True,
        )
    return {"status": "ok", "due": len(due), "cancelled": len(cancelled), "failed": failed,
            "orders": cancelled}


def cancel_stale_resting_orders(resting: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Pull resting orders off the book once their price has stopped existing.

    ------------------------------------------------------------------
    WHY AGE AND PRICE, AND WHY BOTH
    ------------------------------------------------------------------

    A limit order that has not filled is not automatically wrong -- that is
    what a limit is for, and cancelling one the moment the market ticks would
    churn the book and never let a good price come to us. What makes one dead
    is that it has sat there long enough to have had its chance AND the market
    has left the price behind. Either alone is a bad rule; together they name
    exactly the order nobody would leave standing.

    MEASURED 2026-08-24: the Zebby Matthews order rested from ~12:58Z at $0.54
    for NO while the market moved to $0.56. It could not fill at that price and
    was never going to, and it held its own idempotency key hostage -- so the
    marketable-limit path could not re-place it either, because the ledger
    correctly saw a live order at the venue.

    ------------------------------------------------------------------
    WHAT MAKES A VENUE WRITE SAFE TO RUN ON A LOOP
    ------------------------------------------------------------------

    - NO PRICE, NO CANCEL. If the live market cannot be read, the order stays.
      Cancelling on an unreadable price is acting on the absence of
      information, which is the failure this whole layer keeps refusing.
    - A FAILED CANCEL CHANGES NOTHING. The order is still resting and can
      still fill; marking it dead would free a key the venue still holds, and
      that is how one bet becomes two. Only a successful DELETE moves the row.
    - BOUNDED PER PASS. `SYNDICATE_EXECUTION_MAX_CANCELS` (default 3) caps it,
      so a bad rule cannot empty the book before anyone reads a log.
    - Every cancel is logged by name, including the refusals.

    Cancelling costs nothing at Kalshi -- an unfilled order carries no fee --
    so the asymmetry runs the right way: a cancel we should not have made costs
    a re-place, a fill we should not have taken costs the stake.
    """
    from syndicate.features.shared.kalshi_orders import cancel_order

    max_age = _float_env("SYNDICATE_EXECUTION_RESTING_MAX_AGE_SECONDS", 900.0)
    band = _float_env("SYNDICATE_EXECUTION_RESTING_PRICE_BAND", 0.01)
    limit = int(_float_env("SYNDICATE_EXECUTION_MAX_CANCELS", 3.0))

    cancelled: list[dict[str, Any]] = []
    too_young = 0
    at_market = 0
    unreadable = 0
    failed = 0
    maker_pilot = 0

    for row in resting:
        # THE MAKER PILOT RESTS BELOW THE ASK ON PURPOSE [2026-10-24 user decision
        # "C: Small live pilot", lane kalshi-maker-pilot]. Its lifetime is the venue
        # expiry at commence, the kickoff cancel and the fair-move cancel
        # (`kalshi_maker_pilot.review_resting`, per tick in `execute_portfolio`),
        # never this pass. Measured
        # 2026-10-25 16:29:44Z: the first pilot post (resting 0.46, market 0.47,
        # age 2759 s) was cancelled here as stale six days before its kickoff.
        if row.get("execution_style") == "maker_pilot":
            maker_pilot += 1
            continue
        if len(cancelled) >= limit:
            print(
                f"[execution_ledger] CANCEL_CAPPED limit={limit}"
                " -- remaining resting orders left for the next pass",
                flush=True,
            )
            break

        age = _age_seconds(row.get("submitted_at"))
        if age is None or age < max_age:
            too_young += 1
            continue

        resting_price = _resting_price_for_side(row)
        market_price = _market_price_for_side(row.get("ticker"), row.get("side"))
        if resting_price is None or market_price is None:
            unreadable += 1
            print(
                f"[execution_ledger] CANCEL_SKIPPED_NO_PRICE key={row.get('idempotency_key')}"
                f" ticker={row.get('ticker')} resting={resting_price} market={market_price}",
                flush=True,
            )
            continue

        drift = round(market_price - resting_price, 4)
        if abs(drift) < band:
            at_market += 1
            continue

        print(
            f"[execution_ledger] CANCEL_STALE key={row.get('idempotency_key')}"
            f" ticker={row.get('ticker')} side={row.get('side')}"
            f" resting={resting_price} market={market_price} drift={drift:+}"
            f" age_s={age:.0f}",
            flush=True,
        )
        result = cancel_order(row.get("order_id"))
        if result.get("status") != "ok":
            failed += 1
            print(
                f"[execution_ledger] CANCEL_FAILED key={row.get('idempotency_key')}"
                f" reason={result.get('reason')} -- order left resting",
                flush=True,
            )
            continue
        cancelled.append(
            {
                "idempotency_key": row.get("idempotency_key"),
                "ticker": row.get("ticker"),
                "resting_price": resting_price,
                "market_price": market_price,
                "drift": drift,
                "age_seconds": round(age, 0),
            }
        )

    # THE LEDGER IS NOT UPDATED HERE. The next reconciliation pass reads the
    # venue, sees `canceled`, and moves the row to `rejected` through the one
    # path that is allowed to change a status -- the venue's own word. Writing
    # it here would be this module believing its own API call over the book,
    # which is the habit that produced the phantom fill.
    if cancelled or failed or unreadable:
        print(
            f"[execution_ledger] CANCEL_PASS resting={len(resting)}"
            f" cancelled={len(cancelled)} failed={failed} unreadable={unreadable}"
            f" too_young={too_young} at_market={at_market} maker_pilot={maker_pilot}",
            flush=True,
        )
    return {
        "status": "ok",
        "cancelled": len(cancelled),
        "failed": failed,
        "unreadable": unreadable,
        "too_young": too_young,
        "at_market": at_market,
        "maker_pilot": maker_pilot,
        "orders": cancelled,
    }


def unreconciled_orders() -> list[dict[str, Any]]:
    """Orders whose result is UNKNOWN -- sent, or possibly sent, with nothing
    since. A restart mid-submit produces exactly these, and they must be
    checked against the venue rather than retried.

    A RESTING ORDER WE HAVE JUST READ FROM THE VENUE IS NOT ONE OF THESE, and
    the distinction is load-bearing. `submitted` carries two meanings that look
    identical in the ledger: "we do not know what happened" and "we know
    precisely what happened -- it is sitting on the book unfilled". The first
    must block a new live slate, because placing on top of it risks doubling.
    The second must not, or the first limit order that rests for an afternoon
    jams live execution until someone edits the ledger by hand.

    `reconcile_live_orders` is what tells them apart, and its stamp is what is
    read here. The freshness window matters: a reconciliation from yesterday
    says nothing about now, so a stale stamp falls back to blocking. Blocking
    is the safe direction and stays the default for everything this cannot
    positively account for.
    """
    window = _float_env("SYNDICATE_EXECUTION_RECONCILE_FRESH_SECONDS", 900.0)
    stale = [
        order
        for order in _load().get("orders") or []
        if order.get("status") == STATUS_SUBMITTED
        and not _reconciled_recently(order, within_seconds=window)
    ]

    # ONLY BLOCK ON WHAT A RECONCILER CAN ACTUALLY EXAMINE.
    #
    # THE DEADLOCK THIS REMOVES, measured 2026-08-30. This predicate was
    # STRICTLY BROADER than `reconcile_live_orders`'s candidate filter:
    #
    #     blocks here      status == submitted AND stale
    #     candidate there  mode == LIVE
    #                  AND status in (submitted, filled)
    #                  AND outcome is None
    #                  AND venue prefix matches the venue being reconciled
    #
    # An order failing one of those three extra conditions blocked live
    # execution FOREVER and was never looked at. Production, that day:
    # `08e9385059f46852b160eeab` appeared in 39 log lines across the day, EVERY
    # one `BLOCKED_ON_UNRECONCILED` and not one a reconcile line, while both
    # venues reported `implausible=0` and everything stamped. Nothing in the
    # system could clear it, because the only thing that clears it never saw
    # it.
    #
    # `_venue_reader`'s own docstring already names this class from a different
    # instance: "A gap in the read side is not a missing feature; it is a
    # latch." This is that, one layer out.
    #
    # WHAT IS RELAXED, and only where relaxing is provably safe:
    #   mode != LIVE          a PAPER order must never halt live execution.
    #   outcome is not None   the order is resolved; there is nothing to learn.
    # Neither can be a live position of unknown state, so neither is evidence
    # that placing again risks doubling -- which is the ONLY thing this block
    # exists to prevent.
    #
    # WHAT STILL BLOCKS: an order at a venue we cannot read. That IS a genuine
    # unknown and blocking stays the safe direction -- but it is a latch, so it
    # is now NAMED on every pass instead of looking like ordinary
    # reconciliation lag. A halt nobody can attribute is how twelve hours go by.
    blocking: list[dict[str, Any]] = []
    for order in stale:
        ok, why = _reconcilable(order)
        if ok:
            blocking.append(order)
            continue
        if why == "no_reader_for_venue":
            blocking.append(order)
        print(
            "[execution_ledger] UNRECONCILABLE_ORDER"
            f" key={order.get('idempotency_key')!r} venue={order.get('venue')!r}"
            f" mode={order.get('mode')!r} outcome={order.get('outcome')!r}"
            f" reason={why}"
            f" blocks_live={why == 'no_reader_for_venue'}"
            " -- no reconcile pass will ever examine this order",
            flush=True,
        )
    return blocking


def _reconcilable(order: Mapping[str, Any]) -> tuple[bool, str]:
    """Could ANY `reconcile_live_orders` pass examine this order? `(ok, why_not)`.

    Mirrors that function's candidate filter deliberately. The two predicates
    drifting apart is what produced the deadlock documented above, so they are
    written to be read together -- if the candidate filter changes, this must.
    """
    if str(order.get("mode") or "") != LIVE:
        return False, "mode_not_live"
    if order.get("outcome") is not None:
        return False, "outcome_already_set"
    fetch, _view, _coverage = _venue_reader(str(order.get("venue") or ""))
    if fetch is None:
        return False, "no_reader_for_venue"
    return True, ""


def ledger_summary(selected_date: str | None = None) -> dict[str, Any]:
    state = _load()
    orders = state.get("orders") or []
    if selected_date:
        # A past date's rows may have been moved to the archive by the record
        # cap; its month's shard is enough to find them.
        orders = [o for o in _with_archive(list(orders), [str(selected_date)[:7]])
                  if o.get("selected_date") == selected_date]
    return _summary_of(orders, selected_date, state)


def _summary_of(orders: Sequence[Mapping[str, Any]], selected_date: str | None, state: Mapping[str, Any]) -> dict[str, Any]:
    by_status: dict[str, int] = {}
    staked = 0.0
    for order in orders:
        status = str(order.get("status") or "unknown")
        by_status[status] = by_status.get(status, 0) + 1
        if status == STATUS_FILLED:
            try:
                staked += float(order.get("fill_stake_dollars") or 0.0)
            except (TypeError, ValueError):
                pass
    return {
        "selected_date": selected_date,
        "orders": len(orders),
        "by_status": dict(sorted(by_status.items())),
        "filled_stake_dollars": round(staked, 2),
        # `None` on a healthy ledger. Non-null means a persist could not read
        # the current document and wrote blind, so concurrent edits from the
        # other service may have been lost at that timestamp. See `_persist`.
        "last_blind_write": state.get("last_blind_write"),
        "modes": sorted({str(o.get("mode") or "unknown") for o in orders}),
        "unreconciled": sum(1 for o in orders if o.get("status") == STATUS_SUBMITTED),
    }

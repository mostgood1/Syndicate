"""Stage B runner: take a committed portfolio plan and place it, on paper.

Worker-side, dark by default, and **deliberately a separate entrypoint from the
commit job**. Deciding and placing are different failures with different blast
radii: a bad commit writes a wrong plan you can read and discard, a bad
execution spends money. Keeping them in one process makes it easy to ship a
change to one and restart the other.

**NEVER RUN THIS INSIDE `refresh-worker`.** That service has a documented
OOM-kill history (110 kills on 2026-08-07) and restarts mid-job; a restart
between submit and record is what the write-ahead in `execution_ledger` exists
to survive, and giving it a stable host is the cheaper half of the same
problem.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import threading
import time
from collections.abc import Sequence
from datetime import datetime, timezone
from typing import Any, Mapping

from syndicate.features.shared.execution_ledger import (
    LIVE,
    PAPER,
    STATUS_FAILED,
    STATUS_FILLED,
    STATUS_SUBMITTED,
    OrderRequest,
    PaperLedgerBatch,
    execution_mode,
    ledger_summary,
    live_execution_armed,
    place_order,
    unreconciled_orders,
)

# The venue every paper order is booked against. Named rather than blank so a
# paper record is never mistaken for one that reached a real venue.
PAPER_VENUE = "paper"


def execution_enabled() -> bool:
    raw = str(os.environ.get("SYNDICATE_EXECUTION_ENABLED") or "").strip().lower()
    return raw in {"1", "true", "yes", "on"}


def paper_alongside_live_enabled() -> bool:
    """Default ON. `off`/`0`/`false`/`no` restores the old refusal.

    THE PAPER BOOKS STOPPED AT GO-LIVE  [2026-10-20, lane paper-alongside-live].
    The fleet's `local_production.env` sets `SYNDICATE_EXECUTION_MODE=live` for
    EVERY role, refresh-worker included, so from 2026-10-19 10:55 AM CT the inline
    paper harness refused every build (`REFUSED_LIVE_INLINE`, 634 lines by
    2026-10-20 15:41Z) and no paper order was recorded. The paper venue books are
    the only evidence the edge can be measured on (917 settled bets before the
    stop), so live mode must not silence them.

    Absent means ON because the permissive branch here spends nothing: the
    inline caller can only ever book PAPER (`PaperLedgerBatch` refuses live), and
    live placement stays on live-odds-worker, untouched.
    """
    raw = str(os.environ.get("SYNDICATE_PAPER_ALONGSIDE_LIVE") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


# WHICH SELECTION RULE PICKED A PAPER ROW, stamped on the row so a study can cut by
# regime without inferring it from a timestamp. `suggested_only` is
# `portfolio_commit.suggested_rows` (since 2ecf7c2e, 2026-10-13 11:35 CT); a plan
# with no `suggested_gate` carries no claim, so the row gets None, not a guess.
SELECTION_SUGGESTED_ONLY = "suggested_only"


def _paper_selection(plan: Mapping[str, Any], normalized: str, scoped: bool) -> str | None:
    gate = plan.get("suggested_gate")
    if not isinstance(gate, Mapping) and scoped:
        # paper2's venue plans are committed from the SAME gated rows as the
        # unrestricted plan in the same build, and only the unrestricted plan
        # stores the gate.
        try:
            from pipeline.portfolio_commit import read_portfolio_plan

            main = read_portfolio_plan(normalized)
        except Exception:
            main = None
        gate = (main or {}).get("suggested_gate") if isinstance(main, Mapping) else None
    return SELECTION_SUGGESTED_ONLY if isinstance(gate, Mapping) else None


LADDER_TAG_FIELDS = ("ev_band", "ev_net_pct", "ladder_reason", "stake_basis", "price_source")


def _venue_book_tags(position: Mapping[str, Any]) -> dict[str, Any]:
    """A `paper:<venue>` row's net-of-fee EV at the venue price, when its position carries one.

    Read by the min_ev tuner's net-floor RAISE side (its pre-registration
    2026-10-20T18:54Z). Absent stays absent: no fee figure, no field.
    """
    net = _as_optional_float(position.get("ev_pct_net_of_fee"))
    return {} if net is None else {"ev_net_pct": round(net, 4)}


def _ladder_tags(position: Mapping[str, Any]) -> dict[str, Any]:
    """The ladder's band tags, copied from its plan position onto the paper row."""
    return {field: position.get(field) for field in LADDER_TAG_FIELDS}


def _paper_row_tags(request: OrderRequest, *, selection: str | None, alongside_live: bool) -> dict[str, Any]:
    """The approach tags on a PAPER row: selection rule, season phase, live context."""
    from syndicate.features.shared.season_phase import season_phase

    return {
        "selection": selection,
        "season_phase": season_phase(request.sport, request.selected_date),
        # True for a row booked while the fleet trades live, so the study can
        # tell the regimes apart; the live order for the same bet, if any, is a
        # SEPARATE row under the bare venue name with `mode=live`.
        "paper_alongside_live": bool(alongside_live),
    }


def _venue_ticker_of(position: Mapping[str, Any]) -> str | None:
    """The venue's contract id as a STRING, whatever shape the plan stored.

    --------------------------------------------------------------------------
    THE DICT IS STRINGIFIED HERE, AND THAT IS WHERE IT WENT WRONG
    --------------------------------------------------------------------------

    This was `str(position.get("venue_ticker")).strip()`. `venue_scope.py:190`
    stamps `ticker_resolver(row)` verbatim, and the two venues return different
    shapes: Kalshi a string ticker, Polymarket a dict
    `{slug, tick_size, minimum_trade_qty}` -- because `order_body` REFUSES to
    infer the last two and the resolver is the only thing holding them.

    So a Polymarket position arrived here as a dict and left as the string
    `"{'slug': 'aec-mlb-tex-cws-2026-08-25', 'tick_size': 0.005, ...}"`, which
    is TRUTHY, sails past every `if not slug` guard, and is then looked up in
    the slate as a slug. MEASURED 2026-08-25 15:50:40Z, after the deploy that
    was supposed to fix this:

        POLYMARKET_MARKET_NOT_FOUND
          slug={'slug': 'aec-mlb-tex-cws-2026-08-25', 'tick_size': 0.005, ...}

    **The first fix read the dict inside `_polymarket_resolve_market`, which is
    one layer too late** -- by then `str()` had already run here, and
    `isinstance(raw_ticker, Mapping)` was False on a string that merely looked
    like a dict. The log line said so plainly and is the only reason this was
    caught on the same slate rather than assumed fixed.

    Normalised at the BOUNDARY instead, so `OrderRequest.venue_ticker` holds
    what its type says: a string. `tick_size` and `minimum_trade_qty` are not
    carried on the request -- `_polymarket_resolve_market` reads both from the
    slate row, which is the venue's own current answer and outranks a value
    captured a refresh earlier.
    """
    raw = position.get("venue_ticker")
    if isinstance(raw, Mapping):
        # Polymarket. An entry with no slug is not a contract id, and returning
        # `"{}"` would be the same truthy-garbage bug in a smaller costume.
        return str(raw.get("slug") or "").strip() or None
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def _as_optional_float(value: object) -> float | None:
    """`None` for anything that is not a number, INCLUDING a blank string.

    Absence must survive as absence. A row with no model view has to record
    `None`, never `0.0` -- a zero edge is a real claim ("the model agrees with
    the market exactly") and would be indistinguishable from "no model ran".
    That distinction is the entire point of carrying these fields.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_optional_str(value: object) -> str | None:
    """`None` for absent or blank, the text otherwise. Never the string "None".

    `sim_view` carries `"none"` as a REAL verdict -- the sim was asked and had
    no view -- so the absent case has to stay `None` and must not be stringified
    into something that sorts alongside it. A `str(value)` here would put the
    literal `"None"` in the ledger and a later `GROUP BY sim_view` would show it
    as a fourth verdict nobody wrote.
    """
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text or None


def _as_optional_bool(value: object) -> bool | None:
    """Tri-state. `None` stays `None`; anything else is its truthiness.

    `sim_probability_railed` distinguishes "computed, on-scale" (`False`) from
    "never computed" (`None`), so the absent case cannot be folded onto the
    permissive branch -- a `bool(value)` would map both onto `False` and the
    ledger would report a rail check that never ran as a rail check that
    passed.
    """
    if value is None:
        return None
    return bool(value)


IN_GAME_FAIR_SOURCE = "in_game"


def _in_game_fair(position: Mapping[str, Any]) -> bool:
    """True only when the plan position says its fair was priced from in-game data."""
    return isinstance(position, Mapping) and str(position.get("fair_source") or "").strip() == IN_GAME_FAIR_SOURCE


def _kalshi_pregame_only_enabled() -> bool:
    """Default ON. `off`/`0`/`false` lets a live Kalshi entry through after kickoff again."""
    raw = str(os.environ.get("SYNDICATE_EXECUTION_KALSHI_PREGAME_ONLY") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def _order_from_position(position: Mapping[str, Any], selected_date: str, venue: str) -> OrderRequest | None:
    """One committed position -> one order request, or None with nothing placed.

    Every field the request needs is required. A position missing any of them is
    SKIPPED rather than defaulted, for the reason Stage A refuses rather than
    defaults: a neutral value here is a real bet on something we could not
    identify.
    """
    position_key = str(position.get("position_key") or "").strip()
    event_id = str(position.get("event_id") or "").strip()
    market = str(position.get("market") or "").strip()
    side = str(position.get("side") or "").strip()
    sport = str(position.get("sport") or "").strip()
    try:
        price = float(position["price"])
        stake = float(position["stake_dollars"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (position_key and event_id and market and side and sport) or stake <= 0:
        return None
    line = position.get("line")
    try:
        line_value = None if line is None else float(line)
    except (TypeError, ValueError):
        line_value = None
    return OrderRequest(
        position_key=position_key,
        selected_date=selected_date,
        venue=venue,
        sport=sport,
        event_id=event_id,
        market=market,
        side=side,
        requested_price=price,
        requested_stake_dollars=stake,
        line=line_value,
        player_name=(str(position.get("player_name")).strip() or None) if position.get("player_name") else None,
        book=(str(position.get("book")).strip() or None) if position.get("book") else None,
        segment=position.get("segment"),
        # Copied onto the order so the bet stays legible and re-priceable once
        # the plan that described it has been rewritten -- which happens on
        # every board build, i.e. every few minutes. See `_LEAN_FIELDS`.
        home_team=position.get("home_team"),
        away_team=position.get("away_team"),
        commence_time=position.get("commence_time"),
        # WHY THIS BET WAS MADE. All five are already on the plan position --
        # `portfolio_commit` computes them from `SizingInputs` and writes them
        # there -- and were being dropped at this boundary, which is why the
        # settled book cannot be split by model view. Absent stays absent: a
        # row with no model view must record none, not a zero, because zero is
        # a real edge and `None` is the absence of one.
        model_edge_pct=_as_optional_float(position.get("model_edge_pct")),
        ev_pct=_as_optional_float(position.get("ev_pct")),
        # WHAT THE SIM THOUGHT, alongside how much it liked the price. Same
        # boundary, same failure if dropped: `portfolio_commit._sim_view_of`
        # stamps these on the position from the board's own
        # `_layer2_board_columns`, and an order that does not carry them cannot
        # be split by the sim's verdict after the fact -- the plan that held
        # the projection is rewritten on the next board build.
        #
        # ABSENT STAYS ABSENT, and for `sim_view` the trap is sharper than for
        # a float: `"none"` is the sim SAYING it has no view, `None` is us not
        # having asked. `_as_optional_str` keeps them apart; a `str()` cast
        # would turn a missing verdict into the string "None" and a `or ""`
        # would turn it into a third thing that is neither.
        sim_view=_as_optional_str(position.get("sim_view")),
        sim_line_gap=_as_optional_float(position.get("sim_line_gap")),
        sim_probability_railed=_as_optional_bool(position.get("sim_probability_railed")),
        # NESTED, unlike every field above it. `portfolio_commit` puts these
        # under `position["attribution"]`, so a flat `position.get(...)` reads
        # None forever and the column ships inert -- the failure mode this repo
        # calls "presence is not reachability". The flat read is kept as a
        # fallback for a producer that ever promotes them.
        side_picked_by=_as_optional_str(
            (position.get("attribution") or {}).get("side_picked_by")
            if isinstance(position.get("attribution"), dict)
            else position.get("side_picked_by")
        ),
        stake_fraction_ev_only=_as_optional_float(
            (position.get("attribution") or {}).get("stake_fraction_ev_only")
            if isinstance(position.get("attribution"), dict)
            else position.get("stake_fraction_ev_only")
        ),
        sim_share_of_stake=_as_optional_float(
            (position.get("attribution") or {}).get("sim_share_of_stake")
            if isinstance(position.get("attribution"), dict)
            else position.get("sim_share_of_stake")
        ),
        # WHAT THE STAKE WAS COMPUTED FROM  [todo #722, 2026-10-21, lane
        # `order-sizing-provenance`]. NESTED under `position["sizing"]`, so the
        # same flat-read trap as `attribution` above applies: a plain
        # `position.get("staked_probability_version")` reads None forever and
        # the column ships inert.
        #
        # Why it is here at all: lane `published-negative-ev` armed a reading
        # to split settled outcomes on this field and got **0 settled
        # positions in every cell** out of 958 settled orders, because all 658
        # live orders were unjoinable to a plan (552 carry no `position_key`).
        # The field exists on the position -- verified 2026-10-21 across the
        # kalshi, novig and prophetx venue plans, every position carrying both
        # -- and died at this boundary.
        #
        # ABSENT STAYS ABSENT. `_as_optional_str` keeps a missing version from
        # becoming the string "None"; there is no sensible default, because
        # "unfitted" is a REAL profile and inventing it would mislabel the
        # population this reading exists to separate.
        staked_probability_version=_as_optional_str(
            (position.get("sizing") or {}).get("staked_probability_version")
            if isinstance(position.get("sizing"), dict)
            else position.get("staked_probability_version")
        ),
        sizing_basis=_as_optional_str(
            (position.get("sizing") or {}).get("basis")
            if isinstance(position.get("sizing"), dict)
            else position.get("sizing_basis")
        ),
        # THE PRE-2026-08-30 KEY, and WITHOUT THIS LINE THE MIGRATION GUARD IS
        # INERT. `portfolio_commit` emits it and `record_order` checks it, but
        # the request in between never carried it -- so `_legacy_idempotency_key`
        # returned None on every order and the dual-key check was decoration.
        #
        # Caught in production 2026-08-30 18:41Z, on the first executor cycle
        # after the fix deployed: `placed=0 duplicates=8` on kalshi and
        # `duplicates=1` on polymarket looked like the guard working, and
        # `LEGACY_KEY_MATCH` had fired ZERO times. Those duplicates matched on
        # the plan's STORED keys, which still predate the change -- the real
        # test arrives on the next plan rebuild, when fresh keys are computed
        # and nothing would have matched the ledger's pre-fix rows.
        #
        # `presence != reachability`: three modules each held a correct half and
        # the chain was never joined.
        legacy_position_key=position.get("legacy_position_key"),
        opening_key=position.get("opening_key"),
        game_pk=(str(position.get("game_pk")).strip() or None)
        if position.get("game_pk") is not None
        else None,
        # THE EXCHANGE CONTRACT, stamped by `venue_scope` at decision time from
        # the same match that supplied the price. None on an unrestricted row --
        # there is no single contract when the price came from an aggregator's
        # best-of-many, which is exactly why the Kalshi adapter refuses without
        # one rather than picking a plausible ticker at submit time.
        venue_ticker=_venue_ticker_of(position),
    )


def run_execution(
    selected_date: str,
    *,
    force: bool = False,
    inline: bool = False,
    venue_scope: str | None = None,
    book: str | None = None,
) -> dict[str, Any]:
    """Place today's committed plan. Returns a status payload, never raises.

    `book="ladder"` books the venue's PAPER LADDER (`paper_ladder`) under
    `paper:<venue>:ladder`: paper only, scoped only, refused in live mode.

    `force` bypasses only the enablement flag. It does NOT bypass the mode, the
    live arm, or the unreconciled check -- a convenience flag that can reach
    real money is not a convenience.

    **`inline=True` REFUSES LIVE MODE STRUCTURALLY.** It is passed by the one
    caller that runs inside the intelligence-state build on `refresh-worker`,
    and it exists because this module's own contract says the placer must never
    run there: that service has 110 OOM kills on record and restarts mid-job,
    which is what the write-ahead exists to survive rather than something to
    invite. Paper cannot double-spend, so the harness that generates Stage C's
    evidence is safe inline; real money has to move to its own service.

    Enforced HERE rather than by configuration, because "set the env var
    correctly" is exactly the guarantee that failed on 2026-08-22 when an
    unrecognised value for a different key silently meant something else.

    **With the env live, `inline=True` books PAPER instead of refusing**
    (`paper_alongside_live_enabled`, default on; lane paper-alongside-live). The
    structural guarantee is unchanged: an inline run can never place a live order,
    because its mode is forced to paper and `PaperLedgerBatch` refuses live.

    **`venue_scope` places `paper2`'s venue-restricted plan instead of the
    unrestricted one.** The two books must stay separable at every level or the
    comparison they exist for is destroyed, so a scoped run reads a different
    plan artifact AND books its orders under a different `venue`
    (`paper:kalshi`, not `paper`). `idempotency_key` already includes `venue`,
    so the same position placed in both books yields two distinct keys and
    neither is refused as the other's duplicate -- a property worth stating
    because if it were false, paper2 would silently suppress the main book's
    orders rather than fail visibly.
    """
    # A PAPER RUN'S NEW ROWS ARE HELD IN ONE LOADED LEDGER AND WRITTEN ONCE
    # (`PaperLedgerBatch`, lane paper-execution-ledger-batch). The body flushes
    # before its summary; this `finally` is the exception path, so a raise
    # mid-slate still keeps what was placed before it, as the per-order writes
    # did. A wrapper rather than a `try` around the loop, so the loop is not
    # re-indented.
    batches: list[PaperLedgerBatch] = []
    try:
        return _run_execution(
            selected_date, force=force, inline=inline, venue_scope=venue_scope, batches=batches,
            book=book,
        )
    finally:
        for batch in batches:
            try:
                batch.flush()
            except Exception as exc:  # noqa: BLE001 -- never mask the original raise
                print(f"[execute_portfolio] PAPER_FLUSH_FAILED {type(exc).__name__}: {exc}", flush=True)


PAPER_BUILD_BATCH_ENV = "SYNDICATE_PAPER_BUILD_BATCH"
_BUILD_BATCH = threading.local()


def paper_build_batch_enabled() -> bool:
    """Default OFF. Lane `portfolio-monitor` `[2026-12-08]`."""
    return str(os.environ.get(PAPER_BUILD_BATCH_ENV) or "").strip().lower() in {"1", "true", "yes", "on"}


@contextlib.contextmanager
def paper_build_batch():
    """ONE paper-ledger load and ONE write for every paper run inside the block (one board build).

    `PaperLedgerBatch` already made each `run_execution` one read and one write, but a build makes several
    paper runs (the unrestricted book, each `paper:<venue>` book, each ladder), so it still rewrote the
    whole ledger once per run that placed anything. Measured by the decision-engine owner 12-08: 3-5
    rewrites of a 5.9 MB ledger, ~7.2 s a build; the fleet log shows 380 `_persist` writes from the paper
    path against 19 from settlement. Inside this block the runs share one batch and the write happens at
    the exit, through the unchanged `_persist` (same compare-and-swap, same three-way merge).

    PAPER ONLY, like the batch itself: a live run never joins it (`PaperLedgerBatch` refuses live), and
    `_paper_batch_for_run` only shares a batch of the SAME mode. Off (the default), this yields and does
    nothing, so every run keeps its own batch and flush. Not a betting change: it moves when paper rows
    are written, never which bets are placed.
    """
    if not paper_build_batch_enabled():
        yield None
        return
    holder: dict[str, Any] = {"batch": None}
    prior = getattr(_BUILD_BATCH, "holder", None)
    _BUILD_BATCH.holder = holder
    try:
        yield holder
    finally:
        _BUILD_BATCH.holder = prior
        batch = holder.get("batch")
        if batch is not None:
            try:
                written = batch.flush()
                print(f"[execute_portfolio] PAPER_BUILD_BATCH_FLUSHED rows={written}", flush=True)
            except Exception as exc:  # noqa: BLE001 -- a flush failure must not mask the caller's raise
                print(f"[execute_portfolio] PAPER_FLUSH_FAILED build_batch {type(exc).__name__}: {exc}", flush=True)


def _paper_batch_for_run(mode: str, batches: list[PaperLedgerBatch]) -> tuple[PaperLedgerBatch | None, bool]:
    """(batch, shared). Live: no batch. Inside `paper_build_batch`: the build's batch, opened by the
    first paper run. Otherwise a batch of this run's own, flushed by the run as before."""
    if mode == LIVE:
        return None, False
    holder = getattr(_BUILD_BATCH, "holder", None)
    if holder is not None:
        batch = holder.get("batch")
        if batch is None or batch.mode != mode:
            if batch is not None:
                batch.flush()
            batch = PaperLedgerBatch(mode)
            holder["batch"] = batch
        return batch, True
    batch = PaperLedgerBatch(mode)
    batches.append(batch)
    return batch, False


def _run_execution(
    selected_date: str,
    *,
    force: bool,
    inline: bool,
    venue_scope: str | None,
    batches: list[PaperLedgerBatch],
    book: str | None = None,
) -> dict[str, Any]:
    normalized = str(selected_date or "").strip()
    if not normalized:
        return {"status": "skipped", "reason": "no_date"}
    if not (force or execution_enabled()):
        return {"status": "skipped", "reason": "disabled", "date": normalized}

    mode = execution_mode()
    alongside_live = False
    if inline and mode == LIVE and paper_alongside_live_enabled():
        # PAPER ALONGSIDE LIVE  [2026-10-20, lane paper-alongside-live]. The env
        # says live because live-odds-worker places real orders; THIS caller is
        # the paper harness and books the paper books only. Every row it writes
        # says `mode=paper` under a `paper`/`paper:<venue>` name, so it is never
        # read as a live order -- `spent_today`, `held_position_for` and the
        # unreconciled gate all filter on `mode=live`. Loud, once per run, so
        # the log says which book this was.
        mode = PAPER
        alongside_live = True
        print(
            f"[execute_portfolio] PAPER_ALONGSIDE_LIVE date={normalized}"
            f" venue_scope={str(venue_scope or '').strip().lower() or 'unrestricted'}"
            " -- env is live; refresh-worker books the paper book only,"
            " live placement stays on live-odds-worker",
            flush=True,
        )
    if inline and mode == LIVE:
        # Loud, not silent: a live-configured worker that quietly fell back to
        # paper would produce a ledger nobody could trust the `mode` field on.
        # Reached only with SYNDICATE_PAPER_ALONGSIDE_LIVE=off.
        print(
            "[execute_portfolio] REFUSED_LIVE_INLINE date="
            f"{normalized} -- live placement must not run inside refresh-worker; "
            "run it from its own service",
            flush=True,
        )
        return {
            "status": "skipped",
            "reason": "live_mode_refused_inline",
            "date": normalized,
        }

    # ASK THE VENUE FIRST. Everything below this line reasons about our own
    # ledger -- the stranded-order gate, the daily budget, the duplicate check
    # -- and all of it is only as true as the ledger is. A resting order that
    # filled since the last run is a position we hold and do not know about; a
    # phantom fill is a position we do not hold and do believe in. Both are
    # corrected here, before any decision is made on top of them.
    #
    # Live only: paper orders have no venue to ask.
    #
    # NEVER FATAL. A venue that will not answer leaves the ledger untouched and
    # the run continues under the conservative reading -- which is exactly what
    # the gate below enforces, since an unreconciled order still blocks.
    if mode == LIVE:
        try:
            from syndicate.features.shared.execution_ledger import reconcile_live_orders

            # THE VENUE WE ARE ABOUT TO PLACE ON, not the default. This called
            # `reconcile_live_orders()` bare, and its `venue` defaults to
            # `"kalshi"` -- so a Polymarket order was never asked about and its
            # `submitted` row could not clear. Measured 2026-08-25T16:40:00Z:
            # one resting Polymarket order blocked BOTH scopes, and the block
            # was self-sustaining because the read that lifts it never ran.
            #
            # Both venues every pass, not just `venue`: the gate below is
            # global -- ANY unreconciled live order blocks this run whatever
            # venue it belongs to -- so reconciling only our own would leave us
            # blocked by a row we deliberately declined to ask about.
            for reconcile_venue in ("kalshi", "polymarket"):
                outcome = reconcile_live_orders(venue=reconcile_venue)
                if str(outcome.get("status") or "") != "ok":
                    print(
                        f"[execute_portfolio] RECONCILE venue={reconcile_venue}"
                        f" status={outcome.get('status')}"
                        f" reason={outcome.get('reason')}",
                        flush=True,
                    )
                # A PREGAME KALSHI ORDER EXPIRES AT KICKOFF  [2026-10-20, user
                # decision, lane future-dated-live-orders-scope, todo #707].
                # Kalshi orders are good-till-canceled; this reconcile is the
                # only per-tick read of what rests (`cancel_stale_resting_orders`
                # runs from the worker's boot dump only). Kalshi's own pass only,
                # so the Polymarket pass does not repeat the cancels; Polymarket
                # expires at kickoff on its own (good-till-date).
                if (
                    reconcile_venue == "kalshi"
                    and str(venue_scope or "").strip().lower() == "kalshi"
                    and outcome.get("resting")
                ):
                    from syndicate.features.shared import execution_ledger as _ledger

                    # Own guard: a failed cancel pass must not skip the
                    # Polymarket reconcile that follows in this loop.
                    kicked: set[Any] = set()
                    try:
                        kickoff = _ledger.cancel_pregame_resting_at_kickoff(outcome["resting"])
                        kicked = {o.get("idempotency_key") for o in kickoff.get("orders") or ()}
                    except Exception as exc:  # noqa: BLE001 -- never fatal, like the reconcile
                        print(
                            f"[execute_portfolio] KICKOFF_CANCEL_FAILED {type(exc).__name__}: {exc}",
                            flush=True,
                        )
                    # THE MAKER PILOT'S FAIR-MOVE CANCEL  [2026-10-31 user "Yes, build
                    # it", lane maker-pilot-fair-cancel]. Here because this is the only
                    # per-tick read of what rests; it judges sightings the PREVIOUS pass
                    # recorded (`observe_plan_position`, below). Rows the kickoff cancel
                    # just pulled are not cancelled twice.
                    pilot_rows = [
                        row for row in outcome["resting"]
                        if row.get("execution_style") == "maker_pilot"
                        and row.get("idempotency_key") not in kicked
                    ]
                    if pilot_rows:
                        try:
                            from syndicate.features.shared.kalshi_maker_pilot import review_resting

                            review_resting(pilot_rows)
                        except Exception as exc:  # noqa: BLE001 -- never fatal, like the reconcile
                            print(
                                f"[execute_portfolio] MAKER_PILOT_FAIR_REVIEW_FAILED {type(exc).__name__}: {exc}",
                                flush=True,
                            )
                # A POLYMARKET TAKER ORDER THE BOOK HAS LEFT  [2026-11-21, user via the
                # fleet-watcher: "yes, add the Polymarket stale cancel to the 12-08 queue",
                # lane polymarket-stale-cancel]. This is the only per-tick read of what
                # rests at Polymarket; `cancel_stale_resting_orders` is Kalshi-only and
                # runs from the worker's boot dump. Polymarket's own scope only, so the
                # Kalshi run's reconcile of Polymarket does not repeat it. DEFAULT OFF:
                # `polymarket_stale_cancel.mode()` reads absent as off.
                if (
                    reconcile_venue == "polymarket"
                    and str(venue_scope or "").strip().lower() == "polymarket"
                    and outcome.get("resting")
                ):
                    try:
                        from syndicate.features.shared.polymarket_stale_cancel import (
                            cancel_stale_polymarket_resting,
                        )

                        cancel_stale_polymarket_resting(outcome["resting"])
                    except Exception as exc:  # noqa: BLE001 -- never fatal, like the reconcile
                        print(
                            f"[execute_portfolio] POLYMARKET_STALE_CANCEL_FAILED {type(exc).__name__}: {exc}",
                            flush=True,
                        )
        except Exception as exc:
            print(
                f"[execute_portfolio] RECONCILE_FAILED {type(exc).__name__}: {exc}",
                flush=True,
            )

    # UNRECONCILED ORDERS BLOCK A NEW RUN, in live mode only. An order left in
    # the write-ahead state was sent, or may have been, with an unknown result.
    # Placing a fresh slate on top of that risks doubling it. Paper mode cannot
    # double-spend, so it is not blocked -- but it still reports the count.
    try:
        stranded = unreconciled_orders()
    except Exception as exc:
        return {"status": "error", "reason": f"ledger_unreadable: {exc}", "date": normalized}
    if stranded and mode == LIVE:
        print(
            f"[execute_portfolio] BLOCKED_ON_UNRECONCILED count={len(stranded)} "
            f"keys={[o.get('idempotency_key') for o in stranded[:5]]}",
            flush=True,
        )
        return {
            "status": "blocked",
            "reason": "unreconciled_orders",
            "date": normalized,
            "unreconciled": len(stranded),
        }

    from pipeline.portfolio_commit import read_portfolio_plan

    # Resolved before the plan read: it decides WHICH plan is read.
    scope = str(venue_scope or "").strip().lower()

    # LIVE MUST READ THE VENUE-RESTRICTED PLAN. Measured 2026-08-24T00:34Z: the
    # worker called `run_execution(date)` with no scope, so live mode read the
    # UNRESTRICTED plan and tried to place a SOCCER TOTAL and an MLB SPREAD on
    # Kalshi -- markets the join never paired, carrying no venue ticker and
    # priced at some other book. Both failed at order build, so nothing reached
    # the venue; that was the last guard in the chain doing the work, not a
    # design.
    #
    # The unrestricted plan is a different book with a different meaning: its
    # prices come from whichever bookmaker was best, and a position in it is
    # not a claim that THIS venue quotes the market at all. Sending it to one
    # venue is a category error, and the failure mode if a price ever did
    # resolve is a real bet on a market nothing matched to the board row.
    #
    # Refused rather than defaulted, because guessing the scope here would make
    # the wrong plan reachable again through a different door.
    if mode == LIVE and not scope:
        print(
            "[execute_portfolio] LIVE_WITHOUT_VENUE_SCOPE date="
            f"{normalized} -- refusing to place the unrestricted plan at one venue",
            flush=True,
        )
        return {
            "status": "skipped",
            "reason": "live_mode_requires_venue_scope",
            "date": normalized,
        }
    # THE PAPER LADDER IS PAPER ONLY, and a scoped book (lane paper-alongside-live).
    # Refused before any plan is read, so no configuration can route it to a venue.
    ladder = str(book or "").strip().lower() == "ladder"
    if ladder and (mode == LIVE or not scope):
        return {
            "status": "skipped",
            "reason": "ladder_is_paper_only" if mode == LIVE else "ladder_requires_venue_scope",
            "date": normalized,
        }
    plan_source = "unrestricted"
    if scope:
        from pipeline import portfolio_commit as _plans

        if mode == LIVE:
            # THE LIVE PLAN, committed over only the rows this venue can take
            # (`portfolio_commit.commit_live_venue_plan`). paper2's venue plan
            # is a comparison book that keeps uncontracted rows on purpose, and
            # placing it spent the plan's positions on bets the `no_venue_ticker`
            # refusal below then stopped -- 16 of 20 on 2026-09-11T04:59:04Z.
            plan, plan_source = _plans.read_placeable_plan_for_venue(normalized, scope)
            if plan_source != _plans.PLAN_SOURCE_LIVE:
                # Loud, because the fallback is the OLD behaviour and must not
                # quietly become the permanent one.
                print(
                    f"[execute_portfolio] LIVE_PLAN_ABSENT date={normalized} venue={scope}"
                    " -- no live plan; placing paper2's venue plan, whose uncontracted"
                    " rows the no_venue_ticker refusal still stops",
                    flush=True,
                )
        else:
            # PAPER IS UNCHANGED: a scoped paper run books paper2's comparison
            # book, uncontracted rows included, exactly as before.
            if ladder:
                plan = _plans.read_ladder_plan_for_venue(normalized, scope)
                plan_source = "ladder"
            else:
                plan = _plans.read_portfolio_plan_for_venue(normalized, scope)
                plan_source = "paper2"
    else:
        plan = read_portfolio_plan(normalized)
    if not isinstance(plan, dict):
        print(f"[execute_portfolio] NO_PLAN date={normalized} plan_source={plan_source}", flush=True)
        return {"status": "skipped", "reason": "no_plan", "date": normalized, "plan_source": plan_source}

    positions = plan.get("positions")
    if not isinstance(positions, list):
        return {"status": "skipped", "reason": "plan_has_no_positions_key", "date": normalized}

    # LIVE VENUE COMES FROM THE SCOPE, NEVER FROM THE ENV VAR.
    #
    # This read `os.environ["SYNDICATE_EXECUTION_VENUE"]` directly. That was
    # already redundant -- the comment six lines down says "in live mode the
    # venue IS the scope" -- and it was correct only for as long as the env var
    # held exactly one venue equal to the scope it was called with.
    #
    # MEASURED 2026-08-25T00:13:26Z, the first tick after the var became a
    # list: both venues refused with
    # `no_adapter_for_venue:kalshi,polymarket`. The loop passed `scope=kalshi`
    # and `scope=polymarket` correctly; this line then looked past the argument
    # and read the WHOLE STRING back out of the environment, so
    # `_venue_submitter` was asked for an adapter named "kalshi,polymarket" and
    # there is none. Kalshi, which had been placing, stopped placing.
    #
    # It fails CLOSED, which is the only reason this was cheap: an unknown
    # venue name resolves to no adapter and `place_order` rejects rather than
    # falling through to a paper fill wearing a live mode. Still a regression,
    # and the fix is to trust the argument that was passed in.
    venue = PAPER_VENUE if mode != LIVE else scope
    if scope and mode != LIVE:
        # Suffixed rather than replaced: the record must still say PAPER at a
        # glance, and `mode` alone would not distinguish the two paper books.
        #
        # PAPER ONLY. In live mode the venue IS the scope -- suffixing produced
        # `kalshi:kalshi`, which resolves to no adapter, so the first live run
        # after the scope became mandatory would have refused every order with
        # `no_adapter_for_venue:kalshi:kalshi`. Caught by the existing live
        # tests the moment the scope was threaded through, which is the whole
        # reason they name the adapter lookup explicitly.
        venue = f"{venue}:{scope}"
        if ladder:
            from syndicate.features.shared.paper_ladder import ladder_venue_name

            venue = ladder_venue_name(scope)
    if mode == LIVE and not venue:
        return {"status": "skipped", "reason": "live_mode_with_no_venue_configured", "date": normalized}

    from syndicate.features.shared.execution_ledger import STATUS_REJECTED
    from syndicate.features.shared.execution_guard import (
        check_order,
        guarded_submit,
        limits,
        spent_today,
    )

    # THE VENUE ADAPTER. `None` in paper mode -- `place_order` never calls it
    # there, and passing one would make paper and live differ in the one seam
    # that must not differ.
    #
    # Wrapped in `guarded_submit` so the kill switch is re-checked with nothing
    # between the check and the call: a switch pulled during a twelve-order loop
    # has to stop order four, not order one.
    submitter = None
    if mode == LIVE:
        submitter = _venue_submitter(venue)
        if submitter is None:
            return {
                "status": "skipped",
                "reason": f"no_adapter_for_venue:{venue}",
                "date": normalized,
            }
        submitter = guarded_submit(submitter)

    caps = limits(mode, venue=venue)
    # Seeded ONCE from the ledger and then incremented per placement. Seeded
    # rather than started at zero, because a restart mid-slate must not hand the
    # day its budget back; incremented rather than re-read, because a re-read
    # between two placements in the same loop would still miss the one just
    # made if the store lags, and the local count cannot.
    from syndicate.features.shared.execution_guard import budget_day_for_check

    used = spent_today(budget_day_for_check(normalized, mode), venue=venue, mode=mode)
    print(
        f"[execute_portfolio] LIMITS date={normalized} mode={mode} venue={venue} "
        f"already={used} caps={caps}",
        flush=True,
    )

    # ONE LEDGER READ AND ONE WRITE PER PAPER RUN  [2026-09-18, lane
    # paper-execution-ledger-batch]. This loop used to load the whole ledger
    # once per position in `_status_of` and again in `place_order`, and write it
    # twice per new order. At 6.1 MB that held refresh-worker's board thread for
    # a median 189-304 s per build. Live keeps its per-order write-ahead through
    # `place_order`: a live row must exist before its send does.
    batch, shared_batch = _paper_batch_for_run(mode, batches)
    # Paper rows carry their approach tags; live rows keep their exact shape.
    selection = _paper_selection(plan, normalized, bool(scope)) if batch is not None else None
    # THE LADDER IS THE COMPLEMENT OF THE VENUE BOOK, across builds too: a bet the
    # `paper:<venue>` book already holds for this slate is not booked again here.
    held_by_venue_book: set[tuple[str, str]] = set()
    if ladder and batch is not None:
        selection = "ladder"
        main_book = f"{PAPER_VENUE}:{scope}"
        held_by_venue_book = {
            (str(o.get("position_key") or ""), str(o.get("selected_date") or ""))
            for o in batch.rows()
            if str(o.get("venue") or "") == main_book and str(o.get("status") or "") != STATUS_REJECTED
        }

    placed = 0
    filled = 0
    failed = 0
    duplicates = 0
    retried = 0
    # Orders whose stake was cut down to the per-order cap (see the trim below).
    trimmed = 0
    skipped = 0
    # Every refusal is COUNTED BY NAME. A single `skipped` number cannot tell a
    # plan that named nothing bettable from a cap that stopped a good slate, and
    # those want opposite responses.
    refused: dict[str, int] = {}
    # Live orders this loop sent, per event_id (lane live-event-concentration).
    ec_placed: dict[str, list[dict[str, Any]]] = {}
    for position in positions:
        if not isinstance(position, Mapping):
            skipped += 1
            refused["not_a_mapping"] = refused.get("not_a_mapping", 0) + 1
            continue
        request = _order_from_position(position, normalized, venue)
        if request is None:
            skipped += 1
            refused["incomplete_position"] = refused.get("incomplete_position", 0) + 1
            continue
        # The plan still names this contract, at this fair -- recorded BEFORE every
        # gate below, so a position refused for its slate, band or event cap is
        # not mistaken for one the plan dropped (lane maker-pilot-fair-cancel).
        if mode == LIVE and str(venue).strip().lower() == "kalshi":
            from syndicate.features.shared.kalshi_maker_pilot import observe_plan_position

            observe_plan_position(request)
        if ladder and (request.position_key, normalized) in held_by_venue_book:
            skipped += 1
            refused["held_by_venue_book"] = refused.get("held_by_venue_book", 0) + 1
            continue

        # NO CONTRACT, NO ORDER -- AND NO LEDGER ROW.  [2026-09-10, user decision]
        #
        # A live position with no `venue_ticker` can never be built: Kalshi's
        # `order_body` raises `no_venue_ticker`, and Polymarket's resolver needs
        # the slug and raises `market_unresolved_for_position`. Both refusals
        # happen INSIDE `place_order`, which has already written the write-ahead
        # `submitted` row by then. So every pass wrote one row per unbuildable
        # position and then completed it `rejected`.
        #
        # That write-ahead is what froze BOTH venues for six days. On
        # 2026-09-04T18:27:25Z a Polymarket position with no slug was written,
        # refused at build and logged `rejected` (`LIVE_ORDER ... ticker=None`,
        # and `POLYMARKET_NO_SLUG ... type=NoneType` the same instant) -- and
        # the stored row still read `submitted` on 2026-09-10. A lost update,
        # PROVEN 2026-09-10 (lane `write-ahead-build-refusal`): `_persist`
        # merges on a fresh read and then SETs, with nothing atomic between,
        # and refresh-worker's paper SET at 18:27:25.228 carried the copy it
        # had read before live-odds-worker's `rejected` SET at 25.083.
        # Any unreconciled live order blocks every placement on every venue
        # (`BLOCKED_ON_UNRECONCILED`), and nothing reconciles an order that never
        # got a venue id, so it held until an operator resolved it. The first
        # unblocked pass that day wrote 8 more such rows -- 8 NCAAF positions,
        # every one `OrderBuildError: no_venue_ticker` -- each another chance to
        # strand.
        #
        # Refused here, by name, before anything is written: a lost update
        # cannot strand a row that does not exist. PAPER is unchanged -- it fills
        # the unrestricted plan, which carries no venue contracts at all.
        if mode == LIVE and not request.venue_ticker:
            skipped += 1
            refused["no_venue_ticker"] = refused.get("no_venue_ticker", 0) + 1
            print(
                f"[execute_portfolio] REFUSED_NO_VENUE_TICKER venue={venue}"
                f" sport={getattr(request, 'sport', None)}"
                f" market={getattr(request, 'market', None)}"
                f" player={getattr(request, 'player_name', None)!r}"
                f" side={getattr(request, 'side', None)}"
                f" line={getattr(request, 'line', None)}"
                f" price_source={position.get('price_source')!r}"
                f" {_ev_fields_of(position)}"
                " -- no venue contract on this position; nothing written",
                flush=True,
            )
            continue

        # THE TICKER MUST BE FOR THIS GAME  [2026-10-20, user decision "Guard +
        # fix the join", relayed from session 332cb014; lane
        # future-dated-live-orders-scope]. 38 of 106 board Kalshi tickers on
        # 10-20 carried another game's date; the order's ticker comes from a
        # different join that was right today, and nothing refused it if it
        # slipped. The ticker's date must equal the game's US/Eastern date.
        # Fail-closed, refused by name, nothing written. See
        # `kalshi_ticker_date_guard`.
        if mode == LIVE and venue == "kalshi":
            from syndicate.features.shared.kalshi_ticker_date_guard import ticker_date_refusal

            date_refusal, date_detail = ticker_date_refusal(
                request.venue_ticker,
                getattr(request, "commence_time", None),
                away_team=getattr(request, "away_team", None),
                home_team=getattr(request, "home_team", None),
                sport=getattr(request, "sport", None),
            )
            if date_refusal is not None:
                skipped += 1
                refused[date_refusal] = refused.get(date_refusal, 0) + 1
                print(
                    f"[execute_portfolio] REFUSED_TICKER_DATE_{'MISMATCH' if date_refusal.endswith('mismatch') else 'UNVERIFIABLE'}"
                    f" venue={venue} ticker={request.venue_ticker!r}"
                    f" commence_time={getattr(request, 'commence_time', None)!r}"
                    f" away={getattr(request, 'away_team', None)!r} home={getattr(request, 'home_team', None)!r}"
                    f" sport={getattr(request, 'sport', None)} market={getattr(request, 'market', None)}"
                    f" side={getattr(request, 'side', None)} line={getattr(request, 'line', None)}"
                    f" detail={date_detail} -- ticker is not for this game's date; nothing written",
                    flush=True,
                )
                continue

        # NO KALSHI ENTRY AFTER KICKOFF  [2026-10-20 ~23:10Z, user decision
        # "Block after kickoff (Recommended)", relayed from session 332cb014;
        # lane future-dated-live-orders-scope]. Kalshi had no after-commence
        # check at order time, only the plan-time `in_play_market_fair` judged on
        # the row's state at BUILD. Measured: a plan built 23:02:14Z, minutes
        # after 23:00Z kickoffs, placed KXNCAAFSPREAD-26OCT20MOSUDEL-DEL4
        # (11 @0.50) and DEL3 (1 @0.41) at 23:07-23:09Z -- in-play, on pregame
        # fair prices. Polymarket's rule, reused rather than restated
        # (`polymarket_us_orders._refuse_after_commence`): at or after
        # commence_time refuses `game_started`, an unreadable or missing
        # commence_time refuses `commence_unknown`. ENTRIES ONLY -- exits and
        # reconciles do not pass through here. In-play entries come back through
        # the in-play program once it has a measured in-game fair.
        # Switch `SYNDICATE_EXECUTION_KALSHI_PREGAME_ONLY`, absent = ON.
        if mode == LIVE and venue == "kalshi" and _kalshi_pregame_only_enabled():
            from syndicate.features.shared.polymarket_us_orders import (
                OrderBuildError as _CommenceRefusal,
                _refuse_after_commence,
            )

            try:
                _refuse_after_commence(request)
            except _CommenceRefusal as exc:
                token = str(exc).split(":", 1)[0].strip() or "game_started"
                # THE IN-GAME EXEMPTION  [2026-10-20, user: "we should be actively
                # buying AND selling when games are live based on smart profitable
                # positioning"]. What this block stops is a PREGAME fair traded
                # after kickoff. A plan position whose fair was priced from in-game
                # data says so with `fair_source == "in_game"` -- stamped on the
                # plan POSITION by the in-play program's entry path (lane in-play;
                # nothing sets it today, so everything after kickoff refuses).
                # Exact string only: any other value, or absent, is pregame.
                # `commence_unknown` is NOT exempted -- an unknown kickoff stays
                # refused whatever priced the fair.
                if token == "game_started" and _in_game_fair(position):
                    print(
                        f"[execute_portfolio] AFTER_COMMENCE_IN_GAME_FAIR venue={venue}"
                        f" ticker={request.venue_ticker!r}"
                        f" commence_time={getattr(request, 'commence_time', None)!r}"
                        f" fair_source={position.get('fair_source')!r} -- in-game fair, entry allowed",
                        flush=True,
                    )
                else:
                    skipped += 1
                    refused[token] = refused.get(token, 0) + 1
                    print(
                        f"[execute_portfolio] REFUSED_AFTER_COMMENCE venue={venue} reason={token}"
                        f" ticker={request.venue_ticker!r}"
                        f" commence_time={getattr(request, 'commence_time', None)!r}"
                        f" away={getattr(request, 'away_team', None)!r} home={getattr(request, 'home_team', None)!r}"
                        f" sport={getattr(request, 'sport', None)} market={getattr(request, 'market', None)}"
                        f" side={getattr(request, 'side', None)} line={getattr(request, 'line', None)}"
                        f" detail={exc} -- Kalshi entries are pregame only; nothing written",
                        flush=True,
                    )
                    continue

        # ONE BET, ONE ORDER, HOWEVER MANY SLATES PLAN IT  [2026-10-20, user
        # decision, lane future-dated-live-orders-scope, todo #707]. The
        # shortlist keeps NFL/NCAAF/soccer games up to six days out and
        # `idempotency_key` hashes the slate date, so a forward bet already held
        # from yesterday's slate was a NEW key today. Refused by name before the
        # trim and before anything is written; the same slate's re-run is still
        # `duplicates`, which `held_position_for` deliberately does not see.
        if mode == LIVE:
            from syndicate.features.shared.execution_ledger import (
                REFUSAL_HELD_OTHER_SLATE,
                held_position_for,
            )

            held = held_position_for(request)
            if held is not None:
                skipped += 1
                refused[REFUSAL_HELD_OTHER_SLATE] = refused.get(REFUSAL_HELD_OTHER_SLATE, 0) + 1
                print(
                    f"[execute_portfolio] REFUSED_HELD_OTHER_SLATE venue={venue}"
                    f" ticker={getattr(request, 'venue_ticker', None)!r}"
                    f" sport={getattr(request, 'sport', None)}"
                    f" market={getattr(request, 'market', None)}"
                    f" side={getattr(request, 'side', None)}"
                    f" line={getattr(request, 'line', None)}"
                    f" held_slate={held.get('selected_date')} held_status={held.get('status')}"
                    f" held_key={held.get('idempotency_key')}"
                    " -- this bet is already held from another slate; nothing written",
                    flush=True,
                )
                continue

            # ONE CONTRACT, ONE ORDER  [2026-10-21, lane
            # future-dated-live-orders-scope]. Two plan rows labelled `spreads`
            # and `spreads_alt` (same side, same line) resolved to ONE Kalshi
            # ticker and were bought twice, 11 s apart: KXNBASPREAD-26OCT21DALHOU-
            # HOU10. Position identity hashes `market`, so neither the duplicate
            # check nor D1 saw one bet. Keyed on (venue, ticker, venue leg), any
            # slate; this bet's own key is left to the duplicate path.
            from syndicate.features.shared.execution_ledger import (
                REFUSAL_HELD_VENUE_CONTRACT,
                held_venue_contract_for,
            )

            held_contract = held_venue_contract_for(request)
            if held_contract is not None:
                skipped += 1
                refused[REFUSAL_HELD_VENUE_CONTRACT] = refused.get(REFUSAL_HELD_VENUE_CONTRACT, 0) + 1
                print(
                    f"[execute_portfolio] REFUSED_HELD_VENUE_CONTRACT venue={venue}"
                    f" ticker={getattr(request, 'venue_ticker', None)!r}"
                    f" market={getattr(request, 'market', None)}"
                    f" side={getattr(request, 'side', None)} line={getattr(request, 'line', None)}"
                    f" held_market={held_contract.get('market')} held_slate={held_contract.get('selected_date')}"
                    f" held_status={held_contract.get('status')} held_key={held_contract.get('idempotency_key')}"
                    " -- this venue contract is already held under another plan label; nothing written",
                    flush=True,
                )
                continue

        # NO PAPER ENTRY AFTER TIP-OFF ON A PREGAME VIEW  [2026-12-23, lane portfolio-monitor; coordinator, NBA props
        # owner]. Measured on this ledger, NBA/WNBA player props since 10-20: 9,139 of 51,830 paper orders were
        # written 0-176 min AFTER tip-off. 8,608 carry a LIVE `sim_view` (the live lens priced them from in-game
        # data) and are left alone; 531 carry a pregame view (neutral/agrees/disagrees/none), whose model number is
        # a pregame projection set against a post-tip quote -- a false edge that skews every paper read. Refused by
        # name, nothing written. PAPER only, entries only. `SYNDICATE_PAPER_AFTER_TIP_GUARD=on`; absent = off.
        if mode == PAPER:
            reason = paper_after_tip_refusal(request, position)
            if reason:
                skipped += 1
                refused[reason] = refused.get(reason, 0) + 1
                continue

        # ENTRY PRICE BAND  [user 2026-10-23, "Band: 40c-75c only", lane
        # live-min-stake-five]. price_bucket_audit (dbbf3ebe), 11,713 graded
        # paper orders 10-02..22: under 40c lost ~36% EVERY week, 75-90c lost
        # 17.1% [-33,-1] and 90c+ 58%, while 40-75c was ~breakeven; 36.8% of live
        # stake sat at 75c+. A live entry whose price, as a probability, is
        # outside [low, high) is refused and writes nothing.
        # SYNDICATE_LIVE_PRICE_BAND="0.40,0.75"; absent = off.
        if mode == LIVE:
            band = live_price_band()
            if band is not None:
                prob = planned_probability(getattr(request, "requested_price", None))
                if prob is not None and not (band[0] - 1e-9 <= prob < band[1] - 1e-9):
                    skipped += 1
                    refused[REFUSAL_PRICE_BAND] = refused.get(REFUSAL_PRICE_BAND, 0) + 1
                    print(
                        f"[execute_portfolio] REFUSED_PRICE_BAND venue={venue}"
                        f" ticker={getattr(request, 'venue_ticker', None)!r}"
                        f" sport={getattr(request, 'sport', None)} market={getattr(request, 'market', None)}"
                        f" side={getattr(request, 'side', None)} line={getattr(request, 'line', None)}"
                        f" price={getattr(request, 'requested_price', None)} prob={prob:.3f}"
                        f" band=[{band[0]:.2f},{band[1]:.2f}) -- outside the live price band; nothing written",
                        flush=True,
                    )
                    continue

        # ONE LEG PER GAME OUTCOME, AND A DOLLAR CAP PER GAME  [2026-10-21, user
        # decision "Build it (Recommended)", lane live-event-concentration, todo
        # #711]. D1 above matches the SAME bet; a line move is a new bet to it,
        # so OKC +20.5, SAS +17.5, OKC +16.5 and OKC -3.5 went on one game from
        # three passes. Checked against the held book (any slate) plus what this
        # loop already sent; a refusal writes nothing. Off unless
        # SYNDICATE_LIVE_EVENT_CONCENTRATION=shadow|on.
        if mode == LIVE:
            from syndicate.features.shared import event_concentration as _ec

            ec_mode = _ec.mode()
            if ec_mode != "off":
                from syndicate.features.shared.execution_ledger import _load as _ledger_load

                # Pooled across live venues: the same game on Kalshi and Polymarket is one risk.
                ec_held = _ec.held_live_orders(_ledger_load().get("orders") or [], event_id=request.event_id)
                # MANUAL SPORTSBOOK BETS AS HELD LEGS [2026-12-08, lane portfolio-monitor]: Amyn's own DraftKings /
                # Fanatics bets from the decision engine's "I placed this" log, so automation does not double the
                # same game and outcome. Off unless SYNDICATE_EVENT_CONCENTRATION_MANUAL_EXPOSURE=shadow|on.
                from syndicate.features.shared import manual_exposure as _mx

                mx_mode = _mx.mode()
                mx_legs = _mx.manual_held_legs(request.event_id) if mx_mode != "off" else []
                if mx_mode == "shadow" and mx_legs:
                    mx_would = _ec.verdict_for(
                        request,
                        list(ec_held) + mx_legs,
                        cap=_ec.max_event_dollars(),
                        placed_this_pass=ec_placed.get(request.event_id, ()),
                    )
                    print(
                        f"[execute_portfolio] MANUAL_EXPOSURE_SHADOW event={request.event_id}"
                        f" manual_legs={len(mx_legs)} manual_dollars={sum(l['requested_stake_dollars'] for l in mx_legs):.2f}"
                        f" would={mx_would.action} reason={mx_would.reason} stake={mx_would.stake:.2f}"
                        f" blocking_key={mx_would.blocking_key} -- shadow, order unchanged",
                        flush=True,
                    )
                elif mx_mode == "on" and mx_legs:
                    ec_held = list(ec_held) + mx_legs
                ec = _ec.verdict_for(
                    request,
                    ec_held,
                    cap=_ec.max_event_dollars(),
                    placed_this_pass=ec_placed.get(request.event_id, ()),
                )
                ec_line = (
                    f" venue={venue} ticker={getattr(request, 'venue_ticker', None)!r}"
                    f" event={request.event_id} axis={ec.axis} sport={request.sport}"
                    f" market={request.market} player={request.player_name!r} side={request.side}"
                    f" line={request.line} price={request.requested_price}"
                    f" asked={float(request.requested_stake_dollars):.2f} held_event={ec.held_dollars:.2f}"
                    f" room={ec.room} cap={_ec.max_event_dollars():.2f} blocking_key={ec.blocking_key}"
                )
                if ec_mode == "shadow":
                    if ec.action in ("refuse", "trim"):
                        print(
                            f"[execute_portfolio] CONCENTRATION_SHADOW would={ec.action}"
                            f" reason={ec.reason} stake={ec.stake:.2f}{ec_line} -- shadow, order unchanged",
                            flush=True,
                        )
                elif ec.action == "refuse":
                    skipped += 1
                    refused[ec.reason] = refused.get(ec.reason, 0) + 1
                    name = "REFUSED_SAME_AXIS_HELD" if ec.reason == _ec.REFUSAL_AXIS_HELD else "REFUSED_EVENT_CAP"
                    print(f"[execute_portfolio] {name}{ec_line} -- nothing written", flush=True)
                    continue
                elif ec.action == "trim":
                    request = dataclasses.replace(request, requested_stake_dollars=ec.stake)
                    trimmed += 1
                    print(
                        f"[execute_portfolio] TRIMMED_TO_EVENT_CAP placed_at={ec.stake:.2f}{ec_line}",
                        flush=True,
                    )

        # THE PREGAME NEAR-EVEN HOLD IS GONE  [2026-09-11, user decision, lane
        # polymarket-e2e-review]. It held pregame Polymarket orders priced above
        # 0.35 on a one-day sample of 11, and its own stated falsifier -- "a
        # PREGAME FILL above 0.410" -- was already in the ledger more than ten
        # times (08-28..08-31). Of the 51 held bets whose games started, 36 were
        # never placed and 4 became fills, and near-even bets sent in-play went
        # 3-10 against 5.7 expected. A Polymarket order is now built pregame or
        # not at all: `polymarket_us_orders._refuse_after_commence`. Evidence:
        # `state_polymarket.md` [polymarket-pregame-hold-premise-falsified].

        # A STAKE OVER THE PER-ORDER CAP IS TRIMMED TO THE CAP, NOT REFUSED
        # [2026-10-19, user decision "Trim to the cap", lane caps-revamp].
        # Measured that day: a $28.57 NCAAF spread against a $25 cap was
        # refused `over_max_order_dollars` every pass, so the bet the plan
        # wanted most was the one never placed. The cap is a ceiling on
        # exposure, not a verdict on the bet. `check_order` still sees the
        # trimmed stake and still refuses anything over cap, so the guard is
        # unchanged. The idempotency key excludes stake, so a cap that moves
        # with capital between passes cannot make this bet look like a new
        # order. A zero cap (balance caps failed closed) is not trimmed to: the
        # guard refuses it by name.
        order_cap = float(caps.get("max_order_dollars") or 0.0)
        asked = float(request.requested_stake_dollars)
        if order_cap > 0 and asked > order_cap:
            request = dataclasses.replace(request, requested_stake_dollars=round(order_cap, 2))
            trimmed += 1
            print(
                f"[execute_portfolio] TRIMMED_TO_ORDER_CAP venue={venue} mode={mode}"
                f" ticker={getattr(request, 'venue_ticker', None)!r}"
                f" sport={getattr(request, 'sport', None)}"
                f" market={getattr(request, 'market', None)}"
                f" asked={asked:.2f} placed_at={request.requested_stake_dollars:.2f}"
                f" cap={order_cap:.2f}",
                flush=True,
            )

        # THE KALSHI MAKER PILOT [2026-10-24, user decision "C: Small live pilot",
        # lane kalshi-maker-pilot]. A live Kalshi pregame position may be POSTED
        # (post-only, at min(bid+1c, ask-1c), expiring at commence, $5) instead of
        # taken. `route` returns None -- and the order goes on as a taker exactly as
        # before -- unless SYNDICATE_KALSHI_MAKER_PILOT is on and every pilot gate
        # holds. Routed AFTER the order cap and BEFORE `check_order`, so the guard
        # sees the pilot's stake.
        order_submit = submitter
        if batch is None and str(venue).strip().lower() == "kalshi" and submitter is not None:
            from syndicate.features.shared.kalshi_maker_pilot import route as _maker_route

            routed = _maker_route(request)
            if routed is not None and routed.skip:
                # ONE POST PER POSITION: it already has a pilot row (resting,
                # filled, expired or refused). Never re-posted, never taken.
                skipped += 1
                refused[routed.skip] = refused.get(routed.skip, 0) + 1
                continue
            if routed is not None:
                request, order_submit = routed.request, routed.submitter

        # LIVE MAKER-ONLY PAUSE [2026-12-08, user decision "Pause now, then earn it", lane
        # live-paper-first-gate, LOAN of this seam from polymarket-stale-cancel e57d2f616]. With
        # SYNDICATE_LIVE_MAKER_ONLY=on, a LIVE order that the maker pilot did not route (every
        # Polymarket order, every Kalshi order the pilot declined) is refused by name. The arm
        # stays set, so the pilot and live exits keep running. The paper harness runs mode=paper
        # and never reaches this. Off = byte-identical.
        if mode == LIVE and batch is None and order_submit is submitter:
            from syndicate.features.shared import live_maker_only as _maker_only

            if _maker_only.enabled():
                skipped += 1
                refused[_maker_only.REFUSAL] = refused.get(_maker_only.REFUSAL, 0) + 1
                print(
                    f"[execute_portfolio] LIVE_TAKER_PAUSED venue={venue}"
                    f" ticker={getattr(request, 'venue_ticker', None)!r} sport={request.sport}"
                    f" market={request.market} side={request.side}"
                    f" stake={float(request.requested_stake_dollars):.2f} -- nothing written",
                    flush=True,
                )
                continue

        before = batch.status_of(request) if batch is not None else _status_of(request)
        # A REJECTED order never reached the venue, so a fresh attempt is a
        # PLACEMENT, not a duplicate. Measured 2026-08-24T12:58Z: the retry
        # unblock worked and the order really was submitted -- and this branch
        # still counted it `duplicates=1` and `continue`d PAST the LIVE_ORDER
        # log, so a real order went to Kalshi and its outcome was never
        # recorded anywhere a person could read. Invisible is the one thing an
        # order that moves money must never be.
        retryable = before is None or before == STATUS_REJECTED
        if retryable:
            # Checked for anything that would be NEWLY placed, retries
            # included -- a retry spends, so it must be charged. A duplicate
            # places nothing, and charging that would let a re-run exhaust a
            # budget it never spent.
            verdict = check_order(request, mode=mode, already=used)
            if not verdict.get("allowed"):
                reason = str(verdict.get("reason"))
                refused[reason] = refused.get(reason, 0) + 1
                skipped += 1
                # `ROUTE routed=1` prints BEFORE this guard; without a line here a refused pilot request
                # (the order cap under its stake, 12-13..12-24) looked like activity and posted nothing.
                if getattr(request, "execution_style", None) == "maker_pilot":
                    from syndicate.features.shared.kalshi_maker_pilot import refused_line as _pilot_refused

                    print(_pilot_refused(request, reason), flush=True)
                continue

        record = (
            batch.place(
                request,
                tags={
                    **_paper_row_tags(request, selection=selection, alongside_live=alongside_live),
                    **(_ladder_tags(position) if ladder else _venue_book_tags(position) if scope else {}),
                },
            )
            if batch is not None
            else place_order(request, submit=order_submit)
        )
        if record.get("recorded") is False:
            # REFUSED AT BUILD -- NOTHING WAS WRITTEN.  [2026-09-10, lane
            # write-ahead-build-refusal]
            #
            # `place_order` builds a live order before its write-ahead row, so a
            # contract that cannot be built -- a slug missing from the slate, a
            # side the body refuses, Kalshi's `no_live_price` -- is refused with
            # no row a lost update could strand. Counted by name like every
            # refusal; NOT a retry, since nothing reached the venue; and NOT a
            # `LIVE_ORDER`, because that line means a row exists.
            reason = str(record.get("refusal") or "refused_at_build")
            skipped += 1
            refused[reason] = refused.get(reason, 0) + 1
            print(
                f"[execute_portfolio] REFUSED_AT_BUILD venue={venue} reason={reason}"
                f" ticker={getattr(request, 'venue_ticker', None)!r}"
                f" sport={getattr(request, 'sport', None)}"
                f" market={getattr(request, 'market', None)}"
                f" player={getattr(request, 'player_name', None)!r}"
                f" side={getattr(request, 'side', None)}"
                f" line={getattr(request, 'line', None)}"
                f" stake={getattr(request, 'requested_stake_dollars', None)}"
                f" retry_of_rejected={before == STATUS_REJECTED}"
                f" error={record.get('error')!r}"
                f" {_ev_fields_of(position)}"
                " -- the order could not be built; no ledger row written",
                flush=True,
            )
            continue
        if not retryable:
            duplicates += 1
            continue
        if before == STATUS_REJECTED:
            retried += 1
        status = str(record.get("status") or "")
        if mode == LIVE:
            # EVERY LIVE ORDER GETS A LINE, whatever happened to it. Measured
            # 2026-08-24T00:23:47Z: the first real order this system ever sent
            # FAILED, and the only trace was `placed=0 ... spent={'dollars':
            # 4.39, 'orders': 1}` -- a pair of numbers that reads identically to
            # "nothing was attempted", because `placed` counts fills and `spent`
            # charges anything that may have reached the venue. Telling those
            # apart took reading this function's source. The venue's own reason
            # for refusing real money is the most valuable string in the system
            # and it was being written to the ledger and never printed.
            print(
                f"[execute_portfolio] LIVE_ORDER status={status}"
                f" venue={venue} ticker={record.get('venue_ticker')}"
                f" sport={record.get('sport')} market={record.get('market')}"
                f" player={record.get('player_name')!r}"
                f" side={record.get('side')} line={record.get('line')}"
                f" price={record.get('requested_price')}"
                f" stake={record.get('requested_stake_dollars')}"
                f" fill_price={record.get('fill_price')}"
                f" error={record.get('error')!r}",
                flush=True,
            )
        # PLACED MEANS THE VENUE TOOK IT. FILLED MEANS IT TRADED.
        #
        # These were one counter, and the phantom-fill fix silently broke it.
        # Before that fix a submit response defaulted to `filled`, so counting
        # fills happened to count placements too. Now a resting limit order
        # correctly records `submitted` -- and MEASURED 2026-08-24T15:38:23Z,
        # a real order went to Kalshi (Sandy Alcantara over 4.5 Ks, 3 contracts
        # at $0.50) and the run reported `placed=0 duplicates=0 retried=0
        # skipped=0 refused={}`. Every counter zero, an order at the venue.
        #
        # That is the exact reading `LIVE_ORDER` was added to prevent, arrived
        # at from the other direction: making the STATUS honest made the COUNT
        # dishonest, because the count was reading the status as a proxy for a
        # different question. A correct fix that breaks its neighbour is still
        # a break.
        #
        # So the two questions get two counters. A limit order that rests all
        # afternoon is placed and not filled, and both of those are true.
        if status in {STATUS_FILLED, STATUS_SUBMITTED}:
            placed += 1
        if status == STATUS_FILLED:
            filled += 1
        if status == STATUS_FAILED:
            failed += 1
        # Charged for anything that MAY have reached the venue, matching
        # `spent_today`'s rule. `rejected` is the one status set without a call.
        if status in {"filled", "submitted", "failed"}:
            if mode == LIVE:
                # What `event_concentration` must see from this pass even if the
                # ledger read lags the write (lane live-event-concentration).
                ec_placed.setdefault(request.event_id, []).append(
                    {
                        "position_key": request.position_key,
                        "market": request.market,
                        "segment": request.segment,
                        "player_name": request.player_name,
                        "side": request.side,
                        "requested_stake_dollars": request.requested_stake_dollars,
                    }
                )
            used = {
                "dollars": round(
                    float(used.get("dollars") or 0.0) + float(request.requested_stake_dollars), 2
                ),
                "orders": int(used.get("orders") or 0) + 1,
            }

    if batch is not None and not shared_batch:
        # Before the summary, so it counts this run's rows as it always has.
        # A build-scoped batch flushes once at `paper_build_batch`'s exit; until then
        # `_load` on this thread answers from it, so the summary still counts this run.
        batch.flush()
    summary = ledger_summary(normalized)
    print(
        f"[execute_portfolio] EXECUTED date={normalized} mode={mode} venue={venue} "
        # WHICH BOOK, beside what it did. `live` is the contracted-only plan;
        # `paper2_fallback` is the old book, and reading it here means the
        # writer on refresh-worker has not produced a live plan for this date.
        f"plan_source={plan_source} "
        f"armed={live_execution_armed()} positions={len(positions)} placed={placed} "
        f"filled={filled} failed={failed} "
        f"duplicates={duplicates} retried={retried} trimmed={trimmed} skipped={skipped} refused={refused} "
        f"spent={used} summary={summary}",
        flush=True,
    )
    return {
        "status": "ok",
        "date": normalized,
        "mode": mode,
        "venue": venue,
        # `live`, `paper2_fallback`, `paper2` or `unrestricted` -- the book
        # these positions came from, so a caller never has to infer it.
        "plan_source": plan_source,
        # True when the env is live and this inline run booked the paper book.
        "paper_alongside_live": alongside_live,
        "positions": len(positions),
        "placed": placed,
        # Reported apart from `placed` because a resting order is placed and
        # not filled, and collapsing them makes a working limit book look like
        # a run that did nothing.
        "filled": filled,
        "failed": failed,
        # A re-run places nothing new. This is the number that proves the
        # idempotency works in production rather than only in a test.
        "duplicates": duplicates,
        # Orders that had been REJECTED and were attempted again. Counted apart
        # from `placed` so a retry storm is visible rather than looking like
        # ordinary volume.
        "retried": retried,
        # Placed at the per-order cap instead of the plan's larger stake.
        "trimmed": trimmed,
        "skipped": skipped,
        "refused": refused,
        "spent": used,
        "limits": caps,
        "summary": summary,
    }


def _venue_submitter(venue: str):
    """The adapter that actually places an order at `venue`, or None.

    NAMED PER VENUE and refused when absent, rather than defaulting to
    something. A live run against a venue with no adapter must stop with a
    reason, not fall through to a paper fill wearing a live `mode` -- that would
    put a record in the ledger claiming money moved when none did, which is
    worse than either outcome on its own.
    """
    name = str(venue or "").strip().lower()
    # `paper:kalshi` and friends never reach here: `place_order` only calls a
    # submitter in LIVE mode, and those venues exist only in paper.
    if name == "kalshi":
        from syndicate.features.shared.kalshi_orders import kalshi_submitter

        return kalshi_submitter(_kalshi_price_for)
    if name == "polymarket":
        from syndicate.features.shared.polymarket_us_orders import polymarket_us_submitter

        return polymarket_us_submitter(_polymarket_resolve_market)
    return None


def _yes_leg_corroboration_required() -> bool:
    """Must the venue's `yesLegIndex` agree with our own away-team position
    before a team side is placed? YES by default, and that default is the fix.

    An env switch rather than a code edit because the answer is empirical and
    the log line beside it (`POLYMARKET_YES_LEG ... agree=`) is what will
    settle it. If disagreements turn out to be common AND the venue's index
    turns out to be the right one, this comes off in minutes rather than in a
    deploy. It does not open team betting on its own -- with it off, a market
    still needs a stated `yesLegIndex`, and one that states none is refused by
    `_resolve_outcome_side` exactly as it is today.
    """
    raw = (os.environ.get("SYNDICATE_POLYMARKET_YES_LEG_CORROBORATE") or "").strip()
    # ABSENT MEANS ON. `bool(os.environ.get(...))` would read "false" as True,
    # and an unknown value must not land on the permissive branch.
    return raw.lower() not in {"0", "false", "no", "off"}


def max_slippage_dollars() -> float:
    """How far worse than the planned price we will still pay, in dollars.

    A MARKETABLE LIMIT WITHOUT THIS IS "PAY ANYTHING". Repricing to whatever
    the venue currently shows is how the order fills; refusing to bound it is
    how it fills at a price the edge was never computed against. Three cents
    by default on a contract that settles at a dollar -- roughly a 3% band.
    """
    raw = (os.environ.get("SYNDICATE_EXECUTION_MAX_SLIPPAGE_DOLLARS") or "").strip()
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        return 0.03
    return parsed if parsed > 0 else 0.03


def _kalshi_contract_side(request) -> str:
    """`yes` / `no`: the Kalshi leg this order buys, by THE SAME mapping the body uses.

    THE PRICE AND THE BODY MUST AGREE ON THE LEG  [2026-10-20, user decision
    relayed by session b87af0fc, "Fix the price bug now"]. This read `no_ask`
    only for a literal `under`/`no` side, while `kalshi_orders.order_body_v2`
    maps the leg with `_side_to_kalshi(side, market, line)` -- so a spread taking
    points (`side=away`, line +20.5 -> NO) was priced at the YES ask. Measured
    2026-10-20 21:35:55Z: OKC +20.5 on KXNBASPREAD-26OCT20OKCSAS-SAS21 went out
    as `side=ask count=125 price=0.92` (buy NO at $0.08) instead of NO at ~$0.93
    x 10, and rested. An unmappable side keeps the old literal rule: the body
    refuses it by name anyway.
    """
    from syndicate.features.shared.kalshi_orders import OrderBuildError, _side_to_kalshi

    side = str(getattr(request, "side", "") or "").strip().lower()
    try:
        return _side_to_kalshi(side, getattr(request, "market", None), getattr(request, "line", None))
    except OrderBuildError:
        return "no" if side in {"under", "no"} else "yes"


def _kalshi_price_for(request) -> float | None:
    """The price to send: the venue's CURRENT ask, bounded by slippage.

    A MARKETABLE LIMIT. This used to read `kalshi_markets.json` and call that
    "re-read at submit time" -- but the artifact refreshes 12 series a tick
    across 155, so its ask can be ~26 minutes old. Measured 2026-08-24: we sent
    $0.54 because that was the artifact's ask; the live ask was $0.56, and the
    order rested unfilled.

    A resting order is worse than a missed one. It fills only if the market
    comes back to our stale price -- which is the market moving AGAINST the
    thesis -- so a standing limit at a price we no longer believe is a free
    option written to everyone else.

    So: read the live ask and pay it, unless it has moved further than
    `max_slippage_dollars` from what the plan priced. Beyond that the edge is
    not the edge we sized, and refusing is the honest answer.

    Falls back to the artifact ONLY when the live read fails, and says so --
    a stale price is better than no order, but the two must not be confused.
    """
    from syndicate.features.shared.kalshi_client import dollars_to_probability, fetch_market

    ticker = str(getattr(request, "venue_ticker", "") or "").strip()
    if not ticker:
        return None
    side = str(getattr(request, "side", "") or "").strip().lower()
    key = "no_ask_dollars" if _kalshi_contract_side(request) == "no" else "yes_ask_dollars"

    planned = _artifact_price(ticker, key)

    live = None
    event_ticker = ""
    try:
        result = fetch_market(ticker)
        if result.get("status") == "ok":
            market = result.get("market") or {}
            live = dollars_to_probability(market.get(key))
            event_ticker = str(market.get("event_ticker") or "")
            # KEEP THE WHOLE QUOTE, not only our leg's ask [lane fill-quote-logging,
            # user "Approve loan" 2026-11-19]. The read already carries both legs and
            # the size at the touch; see `execution_ledger.note_submit_quote`.
            _note_kalshi_submit_quote(request, market, live)
        else:
            print(
                f"[execute_portfolio] LIVE_PRICE_UNAVAILABLE ticker={ticker}"
                f" reason={result.get('reason')}",
                flush=True,
            )
    except Exception as exc:
        print(
            f"[execute_portfolio] LIVE_PRICE_ERROR ticker={ticker}"
            f" {type(exc).__name__}: {exc}",
            flush=True,
        )

    if live is None:
        # The artifact, explicitly labelled. Not silently -- an order priced off
        # a 26-minute-old quote should be visible as such in the one log a
        # person reads while money is moving.
        print(
            f"[execute_portfolio] PRICE_FROM_ARTIFACT ticker={ticker} price={planned}",
            flush=True,
        )
        return planned

    planned = planned_probability(planned)
    if planned is not None:
        drift = round(live - planned, 4)
        if drift > max_slippage_dollars():
            # WORSE than planned by more than we allow. Refused by raising, so
            # the order is recorded with a reason rather than silently skipped.
            raise _SlippageExceeded(
                f"slippage: planned={planned} live={live} drift={drift:+.4f}"
                f" max={max_slippage_dollars()}"
            )
        print(
            f"[execute_portfolio] LIVE_PRICE ticker={ticker} planned={planned}"
            f" live={live} drift={drift:+.4f} event_ticker={event_ticker or '-'}",
            flush=True,
        )
    return live


def _kalshi_submit_quote(request, market: Mapping[str, Any], price_used: float | None) -> dict[str, Any]:
    """The venue's two-sided quote at submit, from the market read `_kalshi_price_for` makes.

    Probabilities (dollars on a $1 contract) for both legs' bid and ask, the size at
    the touch, last price and flow, our leg, the price we used and when it was read.
    Recorded on the ledger row as `venue_quote_at_submit` [lane fill-quote-logging].
    """
    from datetime import datetime, timezone

    from syndicate.features.shared.kalshi_client import dollars_to_probability

    def prob(field: str) -> float | None:
        try:
            return dollars_to_probability(market.get(field))
        except Exception:  # noqa: BLE001
            return None

    def num(field: str) -> float | None:
        value = market.get(field)
        try:
            return None if value in (None, "") else float(value)
        except (TypeError, ValueError):
            return None

    return {
        "source": "kalshi_live_market",
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "contract_side": _kalshi_contract_side(request),
        "price_used": price_used,
        "yes_bid": prob("yes_bid_dollars"),
        "yes_ask": prob("yes_ask_dollars"),
        "no_bid": prob("no_bid_dollars"),
        "no_ask": prob("no_ask_dollars"),
        "yes_bid_size": num("yes_bid_size_fp"),
        "yes_ask_size": num("yes_ask_size_fp"),
        "last_price": prob("last_price_dollars"),
        "volume_24h": num("volume_24h_fp"),
        "open_interest": num("open_interest_fp"),
    }


def _note_kalshi_submit_quote(request, market: Mapping[str, Any], price_used: float | None) -> None:
    """Hand the quote to the ledger. A logging aid: it must never stop an order."""
    try:
        from syndicate.features.shared.execution_ledger import note_submit_quote

        note_submit_quote(request, _kalshi_submit_quote(request, market, price_used))
    except Exception as exc:  # noqa: BLE001
        print(f"[execute_portfolio] SUBMIT_QUOTE_NOT_KEPT {type(exc).__name__}: {exc}", flush=True)


class _SlippageExceeded(Exception):
    """The live price moved past the tolerance. Never reached the venue."""

    venue_contacted = False


def _artifact_price(ticker: str, key: str) -> float | None:
    """The last price the refresh recorded. The FALLBACK, not the source."""
    from syndicate.features.shared.kalshi_client import dollars_to_probability
    from syndicate.features.shared.refresh_state_store import read_json_file, reports_root

    try:
        payload = read_json_file(reports_root() / "intelligence" / "kalshi_markets.json") or {}
    except Exception:
        return None
    # THROUGH THE MERGE HELPER, not `payload["markets"]`. That key is no longer
    # persisted: storing the merged list beside the per-series entries wrote the
    # same payload twice and pushed the document past the store's 8MB ceiling,
    # at which point it stopped being written at all. The helper reads the
    # per-series entries and still falls back to the legacy key.
    from pipeline.kalshi_odds_refresh import markets_from_state

    for market in markets_from_state(payload):
        if str(market.get("ticker") or "") == ticker:
            return dollars_to_probability(market.get(key))
    return None


REFUSAL_PAPER_AFTER_TIP = "paper_after_tip_pregame_view"
_PAPER_AFTER_TIP_ENV = "SYNDICATE_PAPER_AFTER_TIP_GUARD"


def paper_after_tip_enabled() -> bool:
    return str(os.environ.get(_PAPER_AFTER_TIP_ENV) or "").strip().lower() == "on"


def paper_after_tip_refusal(request: Any, position: Mapping[str, Any], *, now: datetime | None = None) -> str | None:
    """REFUSAL_PAPER_AFTER_TIP when a paper NBA/WNBA player-prop entry is written at or after tip-off on a PREGAME
    `sim_view`; else None. Off (absent) = None. An in-game fair, or any `live_*` view, is the in-play lens and passes;
    an unreadable or missing commence_time passes too (this guard only stops what it can see is late)."""
    if not paper_after_tip_enabled():
        return None
    if str(getattr(request, "sport", "") or "").strip().lower() not in {"nba", "wnba"}:
        return None
    if not str(getattr(request, "market", "") or "").startswith("player_"):
        return None
    if _in_game_fair(position) or str(position.get("sim_view") or "").startswith("live_"):
        return None
    text = str(getattr(request, "commence_time", None) or "").strip()
    try:
        starts = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if starts.tzinfo is None:
        starts = starts.replace(tzinfo=timezone.utc)
    return REFUSAL_PAPER_AFTER_TIP if (now or datetime.now(timezone.utc)) >= starts else None

REFUSAL_PRICE_BAND = "outside_price_band"
_PRICE_BAND_ENV = "SYNDICATE_LIVE_PRICE_BAND"
_PRICE_BAND_WARNED = False


def live_price_band() -> tuple[float, float] | None:
    """(low, high) implied-probability band for live entries, or None when off.

    `SYNDICATE_LIVE_PRICE_BAND="0.40,0.75"`. Absent = off. A value that is set but
    unusable (not two numbers, low >= high, outside [0, 1]) is OFF and says so once
    per process: a guessed band would refuse or admit real orders on a typo.
    """
    global _PRICE_BAND_WARNED
    raw = str(os.environ.get(_PRICE_BAND_ENV) or "").strip()
    if not raw:
        return None
    try:
        low, high = (float(x) for x in raw.split(","))
    except ValueError:
        low = high = -1.0
    if not (0.0 <= low < high <= 1.0):
        if not _PRICE_BAND_WARNED:
            print(f"[execute_portfolio] PRICE_BAND_UNUSABLE raw={raw!r} -- band OFF", flush=True)
            _PRICE_BAND_WARNED = True
        return None
    return (low, high)


def planned_probability(value: Any) -> float | None:
    """`requested_price` as a PROBABILITY, whatever unit it arrived in.

    THE SLIPPAGE GUARD HAS NEVER WORKED, on either venue, because it compared
    two different units. MEASURED 2026-08-25T17:59:06Z, the first totals order
    to resolve a side:

        _SlippageExceeded: polymarket_slippage: slug=tsc-mlb-tb-det-2026-08-25-7pt5
            planned=-108.0 price=0.52 drift=+108.5200 max=0.03

    `planned` is AMERICAN ODDS off our own board; `price` is a probability from
    the venue. Subtracting them is meaningless, and the meaninglessness is
    ASYMMETRIC, which is why it went unnoticed:

      * negative American odds (-108) produce a huge POSITIVE drift and refuse
        every order;
      * positive American odds (+104) produce a huge NEGATIVE drift, which is
        never `> max`, so the order sails through unchecked.

    The one live order that reached a venue today was `planned=104.0` against
    `price=0.495` -- drift -103.5, silently passed. The single guard standing
    between us and a bad fill was decided by the SIGN of the odds.

    Kalshi's copy at `_kalshi_price_for` had the identical defect and is fixed
    through this same helper, so the two cannot drift apart again.

    UNIT IS INFERRED FROM MAGNITUDE, because both forms genuinely occur: a
    probability is strictly inside (0, 1), and American odds are conventionally
    at least 100 away from zero. Anything between is AMBIGUOUS and returns None
    rather than being guessed -- a guessed unit here is a guessed guard.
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


def _decode_polymarket_list(value: Any) -> list[Any] | None:
    """`outcomes`/`outcomePrices` arrive as either a real list or a JSON-
    encoded string, depending on which layer last touched the row. Small and
    duplicated from `kalshi_polymarket_arb._decode_list` on purpose: that is a
    private helper of another lane's module, and this file's own contract is
    that a price-and-side resolver here never reaches across a lane boundary
    for logic it can own in six lines.
    """
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            import json

            decoded = json.loads(value)
        except (TypeError, ValueError):
            return None
        return decoded if isinstance(decoded, list) else None
    return None


# Same vocabulary `kalshi_orders._side_to_kalshi` and
# `polymarket_us_orders._side_to_outcome` already use for `request.side` --
# not invented here, reused so all three venues agree on what "the home-ish
# side" means.
_HOME_LIKE_SIDES = {"yes", "over", "home"}

# Board market names whose OUTCOMES are Over/Under rather than team names.
_TOTAL_MARKETS = {"totals", "total", "totals_alt", "alternate_totals"}
# ...and whose outcomes are signed numbers, naming no team at all.
_SPREAD_MARKETS = {"spreads", "spread", "spreads_alt", "alternate_spreads", "run_line", "puck_line"}


# The ceiling is a MULTIPLE of the writer's cadence, and the multiple is named
# once. Restating the product is what let the two drift apart.
_SLATE_CEILING_MULTIPLE = 3


def _slate_ceiling_default() -> float:
    from syndicate.features.shared.polymarket_us_markets import SLATE_INTERVAL_SECONDS

    return float(SLATE_INTERVAL_SECONDS * _SLATE_CEILING_MULTIPLE)


def _polymarket_max_price_age_seconds() -> float:
    """How old the persisted slate may be and still price a real order.

    Default is THREE TIMES the writer's cadence, DERIVED from
    `polymarket_us_markets.SLATE_INTERVAL_SECONDS` rather than restated -- so a
    couple of missed writes are tolerated and a stopped writer is not.

    LOWERED WITH THE CADENCE, and that coupling is the point. This was 1800s
    against a 900s writer. When the writer dropped to 180s the old ceiling
    became TEN times the cadence, which would have let a writer that stopped
    nine cycles ago still price a real order -- the guard would still have been
    present, still logged, and no longer guarding anything. Tied to the
    cadence deliberately: a ceiling unrelated to how often the artifact is
    refreshed either refuses
    healthy slates or admits dead ones.
    """
    raw = os.environ.get("SYNDICATE_POLYMARKET_MAX_PRICE_AGE_SECONDS")
    try:
        parsed = float(str(raw).strip())
    except (TypeError, ValueError):
        return _slate_ceiling_default()
    # A non-positive ceiling is a typo, not an instruction to refuse everything
    # forever -- same reading `execution_guard._float_env` gives a bad cap.
    return parsed if parsed > 0 else _slate_ceiling_default()


def _ev_fields_of(position) -> str:
    """`ev_pct=` / `edge_pct=` for a refusal log line, or explicit unknowns.

    A refused position never reaches the execution ledger, so its EV exists
    nowhere except the log line that names the refusal. The number is stamped
    there, by the code that refused it. `None` prints as `?` and never as a
    number: a plausible figure taken from the wrong row is worse than none.
    """
    def _one(key):
        value = position.get(key) if hasattr(position, "get") else None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return "?"
        return f"{value:.2f}"

    return f"ev_pct={_one('ev_pct')} edge_pct={_one('model_edge_pct')}"


def _polymarket_cross_ticks() -> int:
    """Ticks to bid ABOVE the venue quote. `SYNDICATE_POLYMARKET_CROSS_TICKS`.

    Defaults to 1: this is a running experiment (see the block that calls it),
    and the default is the arm being tested. `0` restores bidding exactly the
    quote. Bounded at 3 -- a large cross stops being a spread-crossing test and
    becomes an unpriced market order, and the slippage guard should not be the
    only thing standing between a typo and the book.
    """
    raw = str(os.environ.get("SYNDICATE_POLYMARKET_CROSS_TICKS") or "").strip()
    if not raw:
        return 1
    try:
        return max(0, min(3, int(float(raw))))
    except (TypeError, ValueError):
        # UNREADABLE IS NOT ZERO and is not the default either -- say so, then
        # take the safe arm, which is not crossing.
        print(
            f"[execute_portfolio] POLYMARKET_CROSS_TICKS_UNREADABLE {raw!r} -- not crossing",
            flush=True,
        )
        return 0


def _polymarket_team_side(name: Any, resolution: Mapping[str, Any], sport: Any) -> str | None:
    """`'home'` / `'away'` / None for ONE outcome name on a team market.

    `kalshi_board_join._side_for_team` first, unchanged, then the BOARD JOIN's
    OWN matcher as a fallback -- because the join is what chose this slug, and
    the two disagreeing is how a market we matched became a market we cannot
    price.

    MEASURED 2026-09-23. Polymarket writes college h2h outcomes as bare SCHOOL
    NICKNAMES: `aec-cfb-col-bayl-2026-09-26` ships `['Buffaloes', 'Bears']`.
    Against that row (`Baylor Bears` / `Colorado Buffaloes`, sport ncaaf)
    `_side_for_team` returns None for 'Buffaloes', 'Bears' AND both full names,
    while `team_aliases.teams_match` returns away and home, each uniquely. So
    h2h refused `team_side_not_in_outcomes` 29 times that day with ZERO
    not-found / stale / unorderable -- the slug was in the slate and the money
    path simply held the weaker matcher. `#683` one market over.

    UNIQUE OR NOTHING, which is the whole safety property and not a detail: a
    name that resolves to BOTH board teams returns None and the order refuses.
    A team side picked by guess is what bought TEXAS at the White Sox's price
    on 2026-08-25, and the join applies this same uniqueness rule where it
    matches (`hits[0] if len(hits) == 1 else None`).
    """
    # Imported HERE, not read off the module: `_polymarket_resolve_market`
    # imports it inside itself, so a module-level read is a NameError -- which
    # is what this helper did on its first run.
    from syndicate.features.shared.kalshi_board_join import _side_for_team

    side = _side_for_team(name, resolution, sport=sport)
    if side is not None:
        return side
    try:
        from syndicate.features.shared.team_aliases import teams_match
    except Exception as exc:  # noqa: BLE001 -- loud, never silently inert
        print(
            f"[execute_portfolio] TEAM_ALIAS_MATCHER_UNAVAILABLE {exc!r}"
            " -- nickname-only h2h outcomes will keep refusing",
            flush=True,
        )
        return None
    text = str(name or "").strip()
    if not text:
        return None
    hits: list[str] = []
    for candidate_side, field in (("home", "home_team"), ("away", "away_team")):
        team = str(resolution.get(field) or "").strip()
        if not team:
            continue
        try:
            if teams_match(sport, text, team):
                hits.append(candidate_side)
        except Exception:  # noqa: BLE001 -- a matcher failure is "no match"
            continue
    return hits[0] if len(hits) == 1 else None


def _polymarket_gte_prop(slug: str, market: str) -> dict[str, Any] | None:
    """`{market, token, line}` when `slug` is an admitted `gte<N>` player prop.

    The BOARD JOIN's decoder, imported rather than re-implemented: a second
    decoder here could disagree with the one that chose the slug. Game-line
    markets never ask. A failed import is LOUD -- the soccer branch in the
    resolver records why a swallowed ImportError is how a branch goes inert.
    """
    if market in _TOTAL_MARKETS or market in _SPREAD_MARKETS:
        return None
    try:
        from syndicate.features.shared.polymarket_board_join import (
            _PROP_FAMILIES_BY_LEAGUE,
            _parse_player_prop,
            parse_slug,
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[execute_portfolio] PROP_DECODER_UNAVAILABLE {exc!r}"
            " -- every Polymarket player prop will refuse",
            flush=True,
        )
        return None
    # EVERY MEASURED LEAGUE, NOT THIS ROLE'S ENV  [2026-12-05, lane portfolio-monitor]. Which leagues' props
    # are admitted is decided by the JOIN, on refresh-worker (`SYNDICATE_POLYMARKET_PROP_LEAGUES`); this
    # decoder only reads what a slug the join already chose says. It used to read the env too, and the env
    # lived on refresh-worker alone, so on live-odds-worker every NBA prop decoded to None, fell to the Yes/No
    # total branch and refused `yes_no_total_states_no_direction` -- measured 12-05 00:04-00:21Z, 8 of 8
    # passes, `astatc-nba-sa-dal-2026-12-04-3pm-julcha-gte2` (Julian Champagnie threes over 1.5). Absent the
    # join's admission no NBA/NHL slug reaches here, so the gate is unchanged.
    return _parse_player_prop(parse_slug(slug) or {}, frozenset(_PROP_FAMILIES_BY_LEAGUE))


def _polymarket_gt_total(slug: str) -> float | None:
    """The `gt<N>` threshold a Yes/No TOTAL slug states, or None.

    `astatc-mls-sea-rsl-2026-09-23-cor-all-gt10pt5` is "more than 10.5
    corners". THE BOARD JOIN'S DECODER, imported rather than re-implemented,
    for exactly the reason `_polymarket_gte_prop` gives one function up: a
    second decoder here could disagree with the one that CHOSE the slug -- and
    this one decides which side of a real order we buy.

    `_line_from_modifiers` cannot stand in for it. Measured 2026-09-23,
    `_slug_number('gt10pt5')` is None, so the plain line reader returns None
    for precisely these slugs; `_greater_than_line` is the one that reads them.

    A failed import is LOUD and REFUSES -- the soccer branch in the resolver
    records why a swallowed ImportError is how a branch goes inert.
    """
    try:
        from syndicate.features.shared.polymarket_board_join import (
            _greater_than_line,
            parse_slug,
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"[execute_portfolio] GT_TOTAL_DECODER_UNAVAILABLE {exc!r}"
            " -- every Polymarket Yes/No total will refuse",
            flush=True,
        )
        return None
    return _greater_than_line(parse_slug(slug) or {})


def _polymarket_yes_no_outcomes(outcomes: Sequence[Any]) -> bool:
    """`outcomes` is exactly `Yes`/`No`, in either order."""
    return {str(name or "").strip().lower() for name in outcomes or ()} == {"yes", "no"}


def _as_line(value: Any) -> float | None:
    try:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _team_outcome_markets() -> frozenset[str]:
    """Board markets whose OUTCOMES NAME TEAMS -- the only ones the team
    matcher below can read.

    DERIVED from the board join's own map rather than restated, because the
    two must agree and that file's header already says what happens when they
    do not: "the board-side gate used to read `MARKET_TYPE_TO_BOARD.values()`
    directly, so admitting BTTS on the venue side left the board side still
    refusing it -- one half of the join fixed and the other silently not".
    The order builder never joined that discipline and kept its own literals
    one layer down, which is how `alternate_totals_corners` reached the team
    matcher at all.

    The literal fallback is what has shipped all along and is correct today.
    It exists so an import failure degrades to the PREVIOUS behaviour, loudly,
    rather than refusing every moneyline on this venue.
    """
    try:
        from syndicate.features.shared.polymarket_board_join import MARKET_TYPE_TO_BOARD
    except Exception as exc:  # noqa: BLE001
        print(
            f"[execute_portfolio] BOARD_VOCABULARY_UNAVAILABLE {exc!r}"
            " -- falling back to the shipped team-outcome literal",
            flush=True,
        )
        return frozenset({"h2h"})
    return frozenset(MARKET_TYPE_TO_BOARD.values()) - _TOTAL_MARKETS - _SPREAD_MARKETS


def _gte_prop_disagreement(prop: Mapping[str, Any], request: Any, market: str) -> str | None:
    """The refusal when a prop slug does not describe the position, else None.

    Market, line and player, each against the request. The player check uses
    the board join's own name encoders (3+3, and the 4+3 collision form), so a
    slug the join matched passes and a different player's never does.
    """
    from syndicate.features.shared.market_keys import canonical_market_key
    from syndicate.features.shared.polymarket_board_join import (
        _polymarket_player_token,
        _polymarket_token_alt43,
        prop_row_line,
    )

    # CANONICAL, like the join: the slug decodes to `player_assists` while a board LABEL row asks for
    # `assists` (NHL) or `receiving yards` (NFL). The join already matched them as one market. Behind
    # `SYNDICATE_POLYMARKET_PROP_CANONICAL_MARKET` on THIS role (live-odds-worker), default OFF: absent,
    # a label row refuses `prop_slug_market_disagrees` exactly as before.
    if str(os.environ.get("SYNDICATE_POLYMARKET_PROP_CANONICAL_MARKET") or "").strip().lower() in {
        "1", "on", "true", "yes"
    }:
        market = canonical_market_key(getattr(request, "sport", None), market) or market
    if prop.get("market") != market:
        return "prop_slug_market_disagrees"

    # A line-less YES/NO prop row (NFL anytime TD) reads as over 0.5 -- the join's own rule.
    line = prop_row_line(market, getattr(request, "line", None))
    if line is None:
        return "prop_line_unreadable"
    if abs(line - float(prop.get("line"))) > 1e-9:
        return "prop_slug_line_disagrees"

    player = getattr(request, "player_name", None)
    tokens = {_polymarket_player_token(player), _polymarket_token_alt43(player)} - {None}
    if str(prop.get("token") or "") not in tokens:
        return "prop_slug_player_disagrees"
    return None


def _readable_leg_index(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _polymarket_spread_orders_enabled() -> bool:
    """Place Polymarket signed spreads? OFF unless `SYNDICATE_POLYMARKET_SPREAD_ORDERS`
    is on -- absent keeps `spread_side_needs_verified_team_mapping`, today's
    refusal. Built 2026-10-24 on the user's "Build and turn on" (relayed by
    coordinator 332cb014); a switch so the rule comes off in minutes, not a deploy."""
    raw = (os.environ.get("SYNDICATE_POLYMARKET_SPREAD_ORDERS") or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def _polymarket_segment_spread_orders_enabled() -> bool:
    """Place a Polymarket HALF / QUARTER / PERIOD spread (NBA h1/h2/q1-q4, NHL p1-p3)? OFF unless
    `SYNDICATE_POLYMARKET_SEGMENT_SPREAD_ORDERS` is on -- absent keeps `spread_slug_is_a_segment`, today's refusal.
    Built 2026-12-07 (lane portfolio-monitor) for the join's NBA segment and NHL period admissions, which otherwise
    price segment spreads the executor can never place. A betting change when on."""
    raw = (os.environ.get("SYNDICATE_POLYMARKET_SEGMENT_SPREAD_ORDERS") or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def _polymarket_signed_spread_index(request, slug: str, outcomes: list) -> tuple[int | None, str | None]:
    """`(outcome_index, None)` for our club's handicap on a signed spread, or
    `(None, refusal)`.

    THE JOIN'S RULE, read from the venue's own catalogue (`polymarket_board_join`
    `_SIGNED_SPREAD_LEAGUES`: 1,442 of 1,442 sides): `outcomes[0]` is the slug's
    FIRST club at the slug's signed line, `outcomes[1]` the second club at the
    opposite sign. Every part of that is CHECKED against this order rather than
    assumed, and any disagreement refuses -- never flips to the other leg:

      * the slug's league is a measured one and both outcomes are handicaps;
      * the slug's clubs ARE our away/home clubs, in that order;
      * the slug's line is the one our slot implies (our line, or its negative
        for the second club) -- so a +12.5 order can never take the market
        whose +12.5 belongs to the other club;
      * the outcome in our slot carries OUR line.

    The venue's `yesLegIndex` is checked by the caller as a separate witness.
    """
    from syndicate.features.shared.polymarket_board_join import (
        ALL_MEASURED_SIGNED_SPREAD_LEAGUES,
        _has_segment,
        _line_from_modifiers,
        _signed_spread_applies,
        _signed_spread_slot,
        _signed_spread_slug_line,
        parse_slug,
    )
    from syndicate.features.shared.team_aliases import teams_match

    parsed = parse_slug(slug)
    if parsed is None:
        return None, "spread_slug_unparseable"
    if _has_segment(parsed.get("modifiers") or []):
        if not _polymarket_segment_spread_orders_enabled():
            return None, "spread_slug_is_a_segment"
        # ON: the slug's ONE segment must be a measured league's half/quarter/period AND exactly this order's own
        # segment. A full-game order can never take a segment slug, nor a first-half order a quarter's.
        from syndicate.features.shared.polymarket_board_join import venue_spread_segment

        slug_segment = venue_spread_segment(parsed.get("league"), parsed.get("modifiers") or [])
        if slug_segment is None:
            return None, "spread_slug_segment_not_measured"
        if str(getattr(request, "segment", None) or "full").strip().lower() != slug_segment:
            return None, "spread_slug_segment_is_not_ours"
    league = {"cfb": "ncaaf", "cbb": "ncaab", "wcbb": "wncaab"}.get(
        str(parsed.get("league") or ""), parsed.get("league"))
    sport = getattr(request, "sport", None) or league
    # Every MEASURED league, not this role's env: the join (refresh-worker) decides admission
    # (`SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES`); absent it no college slug reaches here.
    if not _signed_spread_applies(
        league, [(name, None) for name in outcomes], ALL_MEASURED_SIGNED_SPREAD_LEAGUES
    ):
        return None, "spread_side_needs_verified_team_mapping"
    away = getattr(request, "away_team", None)
    home = getattr(request, "home_team", None)
    if not (
        away and home
        and teams_match(sport, parsed.get("away"), away)
        and teams_match(sport, parsed.get("home"), home)
    ):
        return None, "spread_slug_clubs_are_not_our_away_home"
    slot = _signed_spread_slot(getattr(request, "side", None), {"home_team": home, "away_team": away})
    if slot is None:
        return None, "spread_side_not_home_or_away"
    our_line = _as_line(getattr(request, "line", None))
    slug_line = _line_from_modifiers(parsed.get("modifiers") or [])
    if our_line is None or slug_line is None:
        return None, "spread_line_unreadable"
    if abs(slug_line - _signed_spread_slug_line(our_line, slot)) > 1e-9:
        return None, "spread_slug_line_is_not_our_clubs_line"
    try:
        slot_line = float(str(outcomes[slot]).strip())
    except (TypeError, ValueError, IndexError):
        return None, "spread_outcome_unreadable"
    if abs(slot_line - our_line) > 1e-9:
        return None, "spread_outcome_in_our_slot_is_not_our_line"
    return slot, None


def _polymarket_resolve_market(request) -> tuple | None:
    """`(slug, price, tick_size, min_qty)` for one Polymarket US position, or
    `None` to refuse cleanly -- which `polymarket_us_submitter` turns into an
    `OrderBuildError` at BUILD, before any ledger row is written (see
    `place_order`), and never sent at a price nobody chose -- the same
    discipline `_kalshi_price_for` returning `None` uses.

    --------------------------------------------------------------------------
    READS THE PERSISTED ARTIFACT, NEVER CALLS THE VENUE DIRECTLY
    --------------------------------------------------------------------------

    An earlier version of this function called
    `polymarket_us_markets.fetch_game_markets()` live, on the reasoning that no
    single-market-by-id fetch exists on this venue. MEASURED 2026-08-24 (same
    day, `.syndicate/deploys.md`, the owning lane's own finding):
    `venue_quote_adapters.py`'s own header states outright that "a second
    independent caller for one venue is a documented incident class here"
    (`#139/#144` for MLB, `#148` for soccer) -- and that module already reads
    `polymarket_us_markets.GAME_SLATE_ARTIFACT`
    (`reports/intelligence/polymarket_us_games.json`, refreshed on a 900s
    cadence by `persist_game_slate`) instead of calling the venue, for exactly
    this reason. This function now does the same rather than being the second
    independent caller.

    --------------------------------------------------------------------------
    KEYED BY `slug`, NOT `id` -- THE ARTIFACT DOES NOT CARRY `id`
    --------------------------------------------------------------------------

    `polymarket_us_markets._SLATE_STORAGE_FIELDS` (what actually gets
    persisted) is `slug, sportsMarketTypeV2, outcomes, outcomePrices, line,
    gameStartTime, orderPriceMinTickSize, minimumTradeQty, orderable` -- no
    `id`. So `request.venue_ticker` is read here as the Polymarket market's
    `slug` (`OrderRequest.venue_ticker`: "the venue's contract id" -- the
    field Kalshi's own ticker resolver fills with a Kalshi ticker; here it
    holds a different venue's identifier, same as that field already does for
    Kalshi). This also means `order_body`'s own `market_slug` argument needs
    no separate lookup: what identifies the row IS what gets sent.

    Nothing populates `request.venue_ticker` with a Polymarket slug yet --
    `portfolio_commit.py::_venue_price_resolver`'s polymarket branch is what
    would do that, and it does not exist (see this lane's own note in
    `.syndicate/lanes.md`: that is a full board-join resolver across every
    market type, materially bigger scope than wiring this submitter). Until it
    lands, a polymarket position reaching here has an empty `venue_ticker` and
    this refuses immediately -- wiring the submitter is necessary but not
    sufficient on its own.

    --------------------------------------------------------------------------
    STALENESS: UP TO 900s OLD, LOGGED, NEVER HARD-REFUSED HERE
    --------------------------------------------------------------------------

    The artifact's own `fetched_at` is logged on every resolution so a reader
    can see how old the price actually was when the order used it. This does
    NOT bound it the way `_kalshi_price_for`'s slippage check bounds a live
    read against a stale artifact -- there is no live comparison available
    without becoming the second caller this function exists to avoid. The
    `requested_price` slippage check below is the only freshness guard.

    --------------------------------------------------------------------------
    WHICH PRICE, NOT WHICH `outcomeSide`
    --------------------------------------------------------------------------

    This function only selects the persisted price for OUR named team --
    `request.home_team`/`away_team` matched against the market's `outcomes`
    via `kalshi_board_join._side_for_team`, the SAME resolver
    `kalshi_polymarket_arb.py` already uses and tests for the identical
    problem (Polymarket's `outcomes` carry bare team names, never "yes"/"no",
    and never a guaranteed array order).

    IT ALSO SELECTS THE SIDE, and that is a correction. This docstring used to
    end by naming the risk and leaving it: the `outcomeSide` was decided
    separately by `_side_to_outcome` from `request.side`, the YES/NO convention
    was "UNVERIFIED against a real venue response", and getting the price right
    for the wrong side "would still buy the wrong side at a price never quoted
    for it". A live order then did precisely that -- `side=home` on Texas @
    Chicago White Sox bought TEXAS at the White Sox's price, and did not fill,
    because the limit was priced for the outcome it was not buying.

    A named risk is not a mitigation. The index this function resolves is now
    returned and carried into `order_body`, so the price and the side are two
    readings of one match instead of two independent guesses that happened to
    be compared by nobody.
    """
    from syndicate.features.shared.kalshi_board_join import _side_for_team
    from syndicate.features.shared.polymarket_us_markets import GAME_SLATE_ARTIFACT
    from syndicate.features.shared.refresh_state_store import read_json_file, reports_root

    # `venue_ticker` CARRIES A DICT FOR THIS VENUE, NOT A STRING.
    #
    # MEASURED 2026-08-25 14:57:34Z, on what would have been the first two
    # Polymarket orders ever placed:
    #
    #   LIVE_ORDER status=failed venue=polymarket
    #     ticker={'slug': 'tsc-mlb-bal-stl-2026-08-25-8pt5', 'tick_size': 0.005,
    #             'minimum_trade_qty': 0.01}
    #     error='OrderBuildError: market_unresolved_for_position'
    #
    # `venue_scope.py:190` stamps `scoped_row["venue_ticker"] =
    # ticker_resolver(row)` VERBATIM. Kalshi's resolver returns a string ticker;
    # `polymarket_ticker_resolver` returns a dict, because `order_body` REFUSES
    # to infer `tick_size` and `minimum_trade_qty` and the resolver is the only
    # thing holding them. So this field legitimately holds two shapes.
    #
    # `str(a_dict)` is TRUTHY, so the `POLYMARKET_NO_SLUG` guard below never
    # fired -- the stringified dict was carried forward and looked up in the
    # slate as if it were a slug, matched nothing, and returned None. Every
    # Polymarket order has failed this way; none has ever been placeable.
    #
    # Read as a dict FIRST, falling back to the string form: a caller that
    # stamps a bare slug (a hand-built request, an older plan) still works, and
    # nothing about that path changes.
    raw_ticker = getattr(request, "venue_ticker", None)
    ticker_tick = ticker_min_qty = None
    if isinstance(raw_ticker, Mapping):
        slug = str(raw_ticker.get("slug") or "").strip()
        ticker_tick = raw_ticker.get("tick_size")
        ticker_min_qty = raw_ticker.get("minimum_trade_qty")
    else:
        slug = str(raw_ticker or "").strip()
    if not slug:
        print(
            "[execute_portfolio] POLYMARKET_NO_SLUG -- venue_ticker unset or"
            f" carries no slug (type={type(raw_ticker).__name__})",
            flush=True,
        )
        return None

    try:
        payload = read_json_file(reports_root().joinpath(*GAME_SLATE_ARTIFACT))
    except Exception as exc:
        print(
            f"[execute_portfolio] POLYMARKET_ARTIFACT_READ_ERROR slug={slug}"
            f" {type(exc).__name__}: {exc}",
            flush=True,
        )
        return None
    rows = (payload or {}).get("markets")
    if not isinstance(rows, list):
        print(f"[execute_portfolio] POLYMARKET_ARTIFACT_EMPTY slug={slug}", flush=True)
        return None

    # BOUND THE AGE OF A PRICE THAT IS ABOUT TO BUY SOMETHING.
    #
    # This function's docstring said staleness here is "logged, never
    # hard-refused" -- reasonable when the only alternative was becoming a
    # second independent caller. It stopped being reasonable on 2026-08-25,
    # when two facts met: Polymarket went live with real money, and the slate
    # writer turned out to be BOOT-ONLY (called once before the loop, so the
    # artifact aged with the worker's uptime -- 99 minutes between writes on a
    # 900s cadence). The writer is fixed in the same change; this is the guard
    # that means a writer which stops for any OTHER reason cannot quietly
    # price an order off an hours-old book.
    #
    # Fails CLOSED and BY NAME. A missing timestamp refuses too: "we cannot
    # tell how old this is" and "this is fresh" must never share an outcome,
    # which is the same fail-closed reading `kill_switch_engaged` uses for an
    # unreadable flag.
    max_age = _polymarket_max_price_age_seconds()
    fetched_at = (payload or {}).get("fetched_at")
    try:
        age = time.time() - float(fetched_at)
    except (TypeError, ValueError):
        print(
            f"[execute_portfolio] POLYMARKET_ARTIFACT_NO_FETCHED_AT slug={slug}"
            " -- refusing rather than pricing an order off a book of unknown age",
            flush=True,
        )
        return None
    if age > max_age:
        print(
            f"[execute_portfolio] POLYMARKET_ARTIFACT_STALE slug={slug}"
            f" age_s={age:.0f} max_s={max_age:.0f}"
            " -- refusing rather than buying at a price this old",
            flush=True,
        )
        return None

    row = next((m for m in rows if isinstance(m, Mapping) and str(m.get("slug") or "") == slug), None)
    if row is None:
        print(f"[execute_portfolio] POLYMARKET_MARKET_NOT_FOUND slug={slug}", flush=True)
        return None
    if not row.get("orderable"):
        # `orderable` is `trimmed_row`'s own check that tick size and minimum
        # quantity are BOTH present -- see `polymarket_us_markets.trimmed_row`.
        print(f"[execute_portfolio] POLYMARKET_MARKET_NOT_ORDERABLE slug={slug}", flush=True)
        return None

    outcomes = _decode_polymarket_list(row.get("outcomes"))
    prices = _decode_polymarket_list(row.get("outcomePrices"))
    if not (isinstance(outcomes, list) and isinstance(prices, list)) or len(outcomes) != 2 or len(prices) != 2:
        print(f"[execute_portfolio] POLYMARKET_OUTCOMES_UNREADABLE slug={slug}", flush=True)
        return None

    resolution = {
        "home_team": getattr(request, "home_team", None),
        "away_team": getattr(request, "away_team", None),
    }
    sport = getattr(request, "sport", None)
    wants_home = str(getattr(request, "side", "") or "").strip().lower() in _HOME_LIKE_SIDES

    # KEEP THE INDEX. This loop already establishes exactly which entry of
    # `outcomes` is our team -- and it used to throw that away and return only
    # the price, leaving `order_body` to pick the side positionally from
    # `home`/`away`. The two disagreed, and on 2026-08-25T16:08:10Z that bought
    # TEXAS on a `side=home` row whose home team is the White Sox, at the price
    # resolved for the White Sox. One reading now feeds both.
    market = str(getattr(request, "market", "") or "").strip().lower()
    our_side = str(getattr(request, "side", "") or "").strip().lower()

    # WHICH OUTCOME IS OURS DEPENDS ON WHAT KIND OF MARKET THIS IS.
    #
    # MEASURED 2026-08-25T17:45:13Z. The slug was RIGHT -- the right game and
    # the right number -- and the order still failed:
    #
    #   totals over 7.5 Tampa Bay Rays @ Detroit Tigers
    #   slug=tsc-mlb-tb-det-2026-08-25-7pt5
    #   OrderBuildError: market_unresolved_for_position
    #
    # This loop matched every outcome with `_side_for_team`, which resolves
    # TEAM NAMES. A totals market's outcomes are `["Over","Under"]` and a
    # spread's are `["+2.50","-2.50"]` -- neither is a team, so both outcomes
    # were skipped, the price stayed None, and every totals and spreads order
    # on this venue has failed this way since the venue went live. Only
    # moneylines ever resolved, because only moneyline outcomes are teams.
    price = None
    outcome_index = None
    away_index = None
    refusal = None
    # Set when a soccer Yes/No h2h is resolved by its SLUG SUBJECT. The
    # away-index corroboration below cannot apply to a market whose outcomes
    # are literally `Yes`/`No` -- no outcome names a team -- and its
    # corroborator is the subject match itself.
    yes_no_subject_index = None
    # Set when a `gte<N>` PLAYER PROP resolves: the index of the outcome named
    # `Yes`. See the prop branch below.
    prop_yes_index = None
    # The REASON that goes on the receipt beside `prop_yes_index`. Three
    # branches now resolve a Yes/No market by name and they are not the same
    # evidence: a `gte` prop, a `gt` total, and BTTS naming its own outcome.
    # One shared index with one hardcoded reason would have logged all three
    # as the prop rule.
    yes_by_name_reason = "gte_prop_yes_by_name"
    # Set when a signed SPREAD resolves: our slot in `outcomes`. Its YES leg is
    # checked against the venue's `yesLegIndex` below.
    signed_spread_index = None
    prop = _polymarket_gte_prop(slug, market)
    # AN NBA SEGMENT WINNER (`polymarket_board_join.NBA_SEGMENT_WINNERS_ENV`, absent = off): a three-way leg priced as
    # one Yes/No binary per club or draw, so it takes the soccer three-way branch below -- but only while the switch
    # is on, and only when the slug's ONE segment is this order's own (a first-half order never takes a quarter).
    three_way_refusal = None
    if market == "h2h_3_way":
        from syndicate.features.shared.polymarket_board_join import (
            parse_slug,
            three_way_on,
            venue_three_way_segment,
        )

        # The slug's league picks the switch: NBA `SYNDICATE_POLYMARKET_NBA_SEGMENT_WINNERS`, NHL (regulation `reg`
        # and periods p1-p3) `SYNDICATE_POLYMARKET_NHL_THREE_WAY`. Either absent = this refusal, as before.
        _tw_parsed = parse_slug(slug) or {}
        _tw_segment = venue_three_way_segment(_tw_parsed.get("league"), _tw_parsed.get("modifiers") or [])
        if not three_way_on(_tw_parsed.get("league")):
            three_way_refusal = "three_way_segment_orders_off"
        elif _tw_segment is None:
            three_way_refusal = "three_way_slug_segment_not_admitted"
        elif str(getattr(request, "segment", None) or "full").strip().lower() != _tw_segment:
            three_way_refusal = "three_way_slug_segment_is_not_ours"

    if market == "winning_margin":
        # A WINNING-MARGIN leg (`polymarket_board_join.NBA_WINNING_MARGIN_ENV`) is a Yes/No contract on ONE club's
        # margin bucket, and an `OrderRequest` carries neither the club nor the bucket, so nothing here can check the
        # slug describes the position. Refused by name, before the Yes/No branches below could buy it unchecked.
        # The owner's rows withhold edge, so no order arises today.
        refusal = "winning_margin_order_cannot_check_club_or_bucket"
    elif market in _TOTAL_MARKETS:
        # UNAMBIGUOUS. `Over` and `Under` name the side directly, and our own
        # side is already `over`/`under`.
        for position, (name, raw_price) in enumerate(zip(outcomes, prices)):
            if str(name or "").strip().lower() != our_side:
                continue
            try:
                price = float(raw_price)
            except (TypeError, ValueError):
                price = None
            else:
                outcome_index = position
            break
        if outcome_index is None:
            refusal = "total_side_not_in_outcomes"
    elif market in _SPREAD_MARKETS:
        # REFUSED BY NAME, and this is a deliberate stop rather than an
        # omission. A spread's outcomes are SIGNED NUMBERS -- `["+2.50",
        # "-2.50"]` -- and nothing in them says which TEAM is getting the
        # points. Our side is `home`/`away`, so pairing them means assuming an
        # ordering, and an assumed ordering on this venue has already bought
        # the wrong team once today at a real cost. The slug's `pos`/`neg`
        # token is a candidate answer and it is UNVERIFIED against the
        # outcomes array, so it stays a candidate.
        #
        # VERIFIED 2026-10-24 for the measured leagues, and placed only behind
        # `SYNDICATE_POLYMARKET_SPREAD_ORDERS`: the venue catalogue's own
        # `marketSides` put `outcomes[0]` on the slug-first club at the slug's
        # signed line, 1,442 of 1,442 sides. `_polymarket_signed_spread_index`
        # checks that against THIS order, and the venue's `yesLegIndex` must
        # then name the slug-first leg (below) or the order refuses.
        refusal = "spread_side_needs_verified_team_mapping"
        if _polymarket_spread_orders_enabled():
            spread_index, refusal = _polymarket_signed_spread_index(request, slug, outcomes)
            if spread_index is not None:
                try:
                    price = float(prices[spread_index])
                except (TypeError, ValueError, IndexError):
                    price = None
                    refusal = "spread_side_unpriced"
                else:
                    outcome_index = spread_index
                    signed_spread_index = spread_index
    elif prop is not None:
        # A `gte<N>` PLAYER PROP -- "will Michael Soroka record at least 5
        # strikeouts?" -- with outcomes literally `Yes`/`No`. There was NO
        # branch for these: a prop fell through to the team matcher below, which
        # cannot match a player against `Yes`/`No`, and then to the soccer
        # subject rule, which asks whether the slug's subject is our TEAM. Every
        # Polymarket player prop refused `yes_no_market_subject_is_not_our_side`.
        # Measured 2026-09-22 15:57:22Z, the first pass after `commence_time`
        # stopped masking it: `astatc-mlb-az-col-2026-09-22-k-micsor-gte5`,
        # Soroka over 4.5, plan EV 4.39%.
        #
        # THE SIDE IS FIXED BY THE SLUG'S GRAMMAR, like a total's `Over`: "at
        # least N" is the board's OVER of N-0.5, so over buys `Yes` and under
        # buys `No`. `No` IS the under here -- a count has no draw leg, unlike
        # the soccer 3-way where `No` would be buying an outcome nobody chose.
        # `_resolve_outcome_side` maps `over`/`under` to YES/NO by name, the rule
        # measured 9 of 9 correct on settled totals.
        #
        # THE SLUG MUST AGREE WITH THE POSITION -- market, line AND player --
        # before anything is priced. The board join chose this slug for this
        # row, so a disagreement is a join defect, and it refuses by name.
        refusal = _gte_prop_disagreement(prop, request, market)
        if refusal is None:
            from syndicate.features.shared.polymarket_board_join import prop_side_outcome

            # over/under, or yes/no on a YES/NO prop row (NFL anytime TD).
            wanted = prop_side_outcome(our_side)
            names = [str(name or "").strip().lower() for name in outcomes]
            if wanted is None:
                refusal = "prop_side_not_over_under"
            elif sorted(names) != ["no", "yes"]:
                refusal = "prop_outcomes_not_yes_no"
            else:
                # BY NAME, never by position: Yes/No arrays ship in both orders.
                position = names.index(wanted)
                try:
                    price = float(prices[position])
                except (TypeError, ValueError, IndexError):
                    price = None
                    refusal = "prop_side_unpriced"
                else:
                    outcome_index = position
                    prop_yes_index = names.index("yes")
    elif _polymarket_yes_no_outcomes(outcomes) and our_side in {"over", "under"}:
        # A YES/NO TOTAL. Corners today (`cor-all-gt10pt5`); any future family
        # the venue states a direction for, without another branch.
        #
        # WHY IT EXISTS. Measured over the 24 h to 2026-09-23 09:48 CT
        # (14:48:35Z): `alternate_totals_corners` was planned on 8 passes and
        # built 0, every one refusing `yes_no_market_subject_is_not_our_side`.
        # It is in neither `_TOTAL_MARKETS` (its outcomes are Yes/No, not
        # Over/Under) nor the prop grammar (`gt`, not `gte`), so it fell to the
        # team matcher below and then to the soccer subject rule. That is the
        # THIRD instance of one mode, after the 2026-08-25 totals incident and
        # `#682`'s player props, both narrated in this function's own docstring.
        #
        # THE SAME RULE THE PRICING SIDE ALREADY USES, not a second one:
        # `polymarket_board_join._probability_for_side` maps over -> `Yes` and
        # under -> `No` on a Yes/No market, gated on the slug's `gt<N>` token.
        # Its polarity carries two independent confirmations, recorded there:
        # the token itself (`gt10pt5` IS "greater than 10.5", so nothing is
        # inferred from word order) and the venue's prices (`Yes` at 0.76 on a
        # 7.5 corners line tracks OVER at a magnitude the reverse reading
        # cannot explain).
        #
        # GATED ON THE `gt` TOKEN, NEVER ON "Yes/No plus a line". The gate IS
        # the evidence, so a family that never declared a direction can never
        # be silently assigned one -- it keeps refusing, by name.
        #
        # AND THE THRESHOLD MUST EQUAL OUR LINE. `gt10pt5` against a position
        # on 9.5 is a DIFFERENT CONTRACT, and pricing one as the other is the
        # rung mismatch this path refuses everywhere else.
        threshold = _polymarket_gt_total(slug)
        our_line = _as_line(getattr(request, "line", None))
        if threshold is None:
            refusal = "yes_no_total_states_no_direction"
        elif our_line is None:
            refusal = "yes_no_total_position_has_no_line"
        elif abs(threshold - our_line) > 1e-9:
            refusal = "yes_no_total_line_disagrees_with_slug"
        else:
            wanted = "yes" if our_side == "over" else "no"
            names = [str(name or "").strip().lower() for name in outcomes]
            for position, raw_price in enumerate(prices):
                if names[position] != wanted:
                    continue
                try:
                    price = float(raw_price)
                except (TypeError, ValueError):
                    price = None
                else:
                    outcome_index = position
                    # Rides the prop branch's yes-leg channel, so the venue's
                    # own `yesLegIndex` still gets to contradict us.
                    prop_yes_index = names.index("yes")
                    yes_by_name_reason = "gt_total_yes_by_name"
                break
            if outcome_index is None:
                refusal = "yes_no_total_side_unpriced"
    elif _polymarket_yes_no_outcomes(outcomes) and our_side in {"yes", "no"}:
        # BTTS AND ANY OTHER MARKET THAT NAMES ITS OWN OUTCOME. The board side
        # is literally `yes`/`no` and so are the venue's outcomes, so this is a
        # name compare with nothing to infer -- the same literal compare
        # `_probability_for_side` already uses on the pricing side, whose own
        # comment says `btts` and `totals` "name their own outcome".
        #
        # UNMEASURED, AND SAID SO. No BTTS position reached the order path in
        # the censused 24 h, so this branch is the SAME defect as corners
        # caught before it could be observed: `btts` is one of the five names
        # in `_JOINABLE_BOARD_MARKETS` and had no branch here either. It is
        # reachability-tested below, not production-proven.
        names = [str(name or "").strip().lower() for name in outcomes]
        for position, raw_price in enumerate(prices):
            if names[position] != our_side:
                continue
            try:
                price = float(raw_price)
            except (TypeError, ValueError):
                price = None
            else:
                outcome_index = position
                prop_yes_index = names.index("yes")
                yes_by_name_reason = "yes_no_side_by_name"
            break
        if outcome_index is None:
            refusal = "yes_no_side_unpriced"
    elif three_way_refusal is not None:
        refusal = three_way_refusal
    elif market not in _team_outcome_markets() and market != "h2h_3_way":
        # THE SAFETY NET, and the whole reason corners was silent for as long
        # as the join has produced corners matches.
        #
        # The team matcher below can only read outcomes that NAME TEAMS, which
        # is `h2h` and nothing else. Every other market reaching it is a
        # category error -- and it does not fail loudly, it fails as
        # `team_side_not_in_outcomes` or, on a Yes/No market, as
        # `yes_no_market_subject_is_not_our_side`: tokens that describe a
        # venue data problem and read like one at every level except the code.
        # `#682` and this lane are both that sentence.
        #
        # An unhandled market now refuses under its OWN name, so the next
        # family the join admits cannot be silently inert -- it says so on the
        # first pass, in the line `venue_order_family_census.py` already reads.
        refusal = "no_order_branch_for_market"
    else:
        for position, (name, raw_price) in enumerate(zip(outcomes, prices)):
            # `_polymarket_team_side`, not `_side_for_team` directly: the venue
            # writes college outcomes as nicknames the latter cannot resolve.
            # It also feeds `away_index` below, so the corroborator now has a
            # witness on the markets that used to refuse before reaching it.
            side = _polymarket_team_side(name, resolution, sport)
            if side == "away":
                # THE CORROBORATING WITNESS, collected in the pass that is
                # already running. Independent of `marketSides`: this comes
                # from OUR board's home/away designation matched against the
                # outcome NAMES, while `yesLegIndex` comes from the venue's own
                # `long` flag. Two sources that can disagree are the only thing
                # standing in for the 8 settled markets that no longer exist.
                away_index = position
            if (
                outcome_index is None
                and price is None
                and side is not None
                and (side == "home") == wants_home
            ):
                # FIRST MATCH WINS, pinned explicitly. The `break` that used to
                # enforce that is gone -- it stopped the scan at our own team
                # and left `away_index` unset whenever ours came first, so the
                # gate below would read "not corroborated" on half the markets
                # for a reason that is an artifact of loop order. Dropping the
                # break without this guard would have let a SECOND matching
                # outcome overwrite the first, which is a different bug and a
                # silent one.
                try:
                    price = float(raw_price)
                except (TypeError, ValueError):
                    price = None
                else:
                    outcome_index = position
        if outcome_index is None:
            refusal = "team_side_not_in_outcomes"
            # ------------------------------------------------------------------
            # SOCCER h2h IS THREE MARKETS, AND ITS OUTCOMES ARE `Yes`/`No`.
            # ------------------------------------------------------------------
            #
            # Polymarket splits a 3-way into one binary per outcome with the
            # SUBJECT in the slug: `atc-epl-liv-not-2026-08-29-liv` is
            # "Liverpool win?", `-draw` is "draw?". So `_side_for_team` above is
            # matching "home"/"away" against `["Yes","No"]` and can never
            # succeed -- every soccer moneyline refused as
            # `team_side_not_in_outcomes` and never reached the yes-leg gate at
            # all. Measured 2026-08-31: 9 markets resolved, 0 gate lines.
            #
            # `polymarket_board_join` ALREADY solved this on the read side and
            # its helpers are imported rather than re-implemented -- a second
            # decoder here could disagree with the one that actually refuses,
            # which is the rule this file already applies to `_outcome_reason_of`.
            #
            # BUYING `No` IS NOT BETTING THE OTHER TEAM. A soccer 3-way has a
            # DRAW leg, so `No` on "will SHA win?" pays on SHE **or** a draw.
            # Only the market whose subject IS our side is takeable, and it is
            # taken as `Yes`. Anything else refuses by name.
            #
            # The `Yes` index is found BY NAME, never by position: the same
            # fixture ships `["Yes","No"]` for one leg and `["No","Yes"]` for
            # the other (measured, `atc-irlp-sha-she-2026-08-21`).
            try:
                from syndicate.features.shared.polymarket_board_join import (
                    _is_yes_no_market,
                    _subject_is_side,
                    parse_slug,
                )
            except Exception as exc:  # noqa: BLE001
                # LOUD, not silent. The first version of this import named the
                # wrong module for `parse_slug`; the bare `except` swallowed the
                # ImportError and the whole branch became inert while three of
                # its own tests still "passed" -- because they assert a REFUSAL,
                # and everything refuses when the decoder is missing. A wiring
                # failure that disables a feature must say so.
                _is_yes_no_market = None
                print(
                    f"[execute_portfolio] YES_NO_DECODER_UNAVAILABLE {exc!r}"
                    " -- every soccer moneyline will refuse",
                    flush=True,
                )
            if _is_yes_no_market is not None and _is_yes_no_market(
                [(str(n), None) for n in outcomes]
            ):
                candidate = {"parsed": parse_slug(slug) or {}}
                # THE REQUEST'S TEAMS, NOT THE SLATE ROW. `_subject_is_side`
                # decides the leg from `home_team`/`away_team` since
                # 2026-08-31 -- the positional parse it used before bought
                # Getafe on a bet for CA Osasuna. `_SLATE_STORAGE_FIELDS`
                # carries no team names at all (slug, outcomes, prices, line,
                # gameStartTime, tick, min qty, orderable), so passing `row`
                # here means the resolver can never confirm ANY leg and every
                # soccer moneyline refuses -- fail-safe, and silently dead.
                # `resolution` is built from the request a few lines above and
                # is the same pair the price lookup already matched on.
                if _subject_is_side(candidate, resolution, our_side, sport):
                    for position, name in enumerate(outcomes):
                        if str(name or "").strip().lower() != "yes":
                            continue
                        try:
                            price = float(prices[position])
                        except (TypeError, ValueError, IndexError):
                            price = None
                        else:
                            outcome_index = position
                            # THE YES LEG, BY NAME. On a literal Yes/No market
                            # the YES leg IS the index of the string "Yes", so
                            # this rides the same channel as a team market's
                            # `yesLegIndex` and `_resolve_outcome_side` returns
                            # OUTCOME_SIDE_YES for our home/away side without a
                            # second code path.
                            yes_no_subject_index = position
                            refusal = None
                        break
                    if outcome_index is None and refusal is not None:
                        refusal = "yes_leg_unpriced_on_yes_no_market"
                else:
                    # NAMED, and deliberately not a fallback to `No`. The
                    # subject is the other team or the draw; taking the
                    # complement would buy an outcome nobody chose.
                    refusal = "yes_no_market_subject_is_not_our_side"

    if price is None or outcome_index is None:
        print(
            f"[execute_portfolio] POLYMARKET_SIDE_REFUSED slug={slug}"
            f" market={market!r} side={our_side!r} reason={refusal}"
            f" outcomes={outcomes!r}",
            flush=True,
        )
        return None

    fetched_at = (payload or {}).get("fetched_at")

    # SNAP FIRST, THEN GUARD -- the guard has to judge the price we will
    # ACTUALLY SEND. `order_body` snaps the limit up to the market's tick, so
    # checking slippage against the raw quote measured a number that never
    # reaches the venue and let up to one tick of drift past a tolerance whose
    # default is only three. Snapping here makes the two agree: `order_body`
    # re-snaps an already-legal price to itself.
    tick = row.get("orderPriceMinTickSize")
    min_qty = row.get("minimumTradeQty")
    tick_value = tick if tick is not None else ticker_tick
    min_qty_value = min_qty if min_qty is not None else ticker_min_qty

    quoted = price
    if tick_value is not None:
        from syndicate.features.shared.polymarket_us_orders import round_price_to_tick

        try:
            price = round_price_to_tick(price, tick_value, direction="up")
        except Exception as exc:
            # UNREADABLE TICK IS NOT A ZERO TICK. Leave the quote untouched and
            # say so; `order_body` refuses on the same value a moment later,
            # which is the right place for that refusal to be raised.
            print(
                f"[execute_portfolio] POLYMARKET_TICK_UNREADABLE slug={slug}"
                f" tick={tick_value!r} {type(exc).__name__}: {exc}",
                flush=True,
            )
            price = quoted
        else:
            # ------------------------------------------------------------
            # THE CROSSING EXPERIMENT  [2026-08-31, user decision]
            # ------------------------------------------------------------
            #
            # WHAT IT TESTS. Every Polymarket order observed splits the same
            # way: PREGAME markets rest untouched (3 of 3 pending, cum=0),
            # LIVE-or-PAST markets fill (8 of 8 settled). And we bid EXACTLY
            # the venue's quote, never under it -- measured on both live
            # orders, `lec-rom` quote 0.48 sent 0.48 and `scp-scf` quote 0.44
            # sent 0.44, both `snapped=False`.
            #
            # Nine explanations are already dead by measurement: the tick
            # floor, a stale ask, bidding a mid, our own cancel loop, market
            # close, a venue expiry (`goodTillTime=None`), insufficient
            # collateral, restart/OOM, and deploy. What survives is that the
            # quote is DISPLAYED with no size behind it pregame -- and that is
            # INFERENCE, because nothing we have reads book DEPTH.
            #
            # This is the cheapest test of it. Bid one tick ABOVE the quote:
            #   fills                      -> size sits just above; price was it
            #   never fills at any price   -> no book yet; the fix is TIMING
            #
            # WHY IT IS CHEAP. A marketable limit fills at the BOOK, not at the
            # limit: `C4N3GPYA4GNQ` was submitted at 0.51 and filled at
            # avgPx=0.4900. A tick of headroom costs nothing when the book is
            # better, and at most one tick when it sits exactly at our price.
            #
            # AND IT STAYS GUARDED. This runs BEFORE the slippage check below,
            # so a cross that pushes past tolerance is REFUSED rather than
            # silently paid -- the reason the snap was moved above that check.
            #
            # `SYNDICATE_POLYMARKET_CROSS_TICKS=0` turns it off. It defaults to
            # 1 because this is a RUNNING experiment, not a shipped policy.
            cross = _polymarket_cross_ticks()
            if cross:
                try:
                    crossed = round(price + cross * float(tick_value), 9)
                except (TypeError, ValueError):
                    crossed = price
                if crossed < 1.0:
                    print(
                        f"[execute_portfolio] POLYMARKET_CROSS slug={slug}"
                        f" quote={quoted} snapped={price} crossed={crossed}"
                        f" ticks={cross} tick={tick_value!r}",
                        flush=True,
                    )
                    price = crossed
                else:
                    # A cross that leaves (0,1) is not a price. Declining to
                    # cross is NOT declining the order -- the snapped price
                    # stands and the order still goes.
                    print(
                        f"[execute_portfolio] POLYMARKET_CROSS_SKIPPED slug={slug}"
                        f" snapped={price} would_be={crossed} -- not a probability",
                        flush=True,
                    )

    planned_raw = getattr(request, "requested_price", None)
    planned = planned_probability(planned_raw)
    if planned_raw is not None and planned is None:
        # AMBIGUOUS UNIT -- named, never guessed, and never silently skipped.
        print(
            f"[execute_portfolio] SLIPPAGE_UNCHECKED slug={slug}"
            f" planned={planned_raw!r} -- not readable as odds or a probability",
            flush=True,
        )
    if planned is not None:
        drift = round(price - planned, 4)
        if drift > max_slippage_dollars():
            raise _SlippageExceeded(
                f"polymarket_slippage: slug={slug} planned={planned_raw}"
                f" planned_prob={planned:.4f} price={price} quoted={quoted}"
                f" drift={drift:+.4f} max={max_slippage_dollars()} fetched_at={fetched_at}"
            )
    # THE NAME WE RESOLVED, not just the number. A price alone cannot be
    # checked against the venue's own order screen; the outcome name can, and
    # that screen is what caught the inverted order.
    # `quoted` AND `price`, not just one. The tick snap silently moved the
    # limit for every order this venue placed and appeared in no log line: the
    # 0.515 that was sent as 0.51 on 2026-08-30 could only be found by pairing
    # this line against FILL_ABOVE_LIMIT. A transform that decides whether an
    # order fills belongs in the log a person reads while money is moving.
    print(
        f"[execute_portfolio] POLYMARKET_ARTIFACT_PRICE slug={slug} price={price}"
        f" quoted={quoted} tick={tick_value!r} snapped={price != quoted}"
        f" planned={planned} fetched_at={fetched_at}"
        f" our_side={getattr(request, 'side', None)}"
        f" outcome_index={outcome_index} outcome={outcomes[outcome_index]!r}"
        f" outcomes={outcomes!r}",
        flush=True,
    )

    # ARTIFACT FIRST, ticker dict as the fallback. The slate row is the venue's
    # own current answer; the values carried on `venue_ticker` were captured at
    # commit time by `polymarket_ticker_resolver` and are the same fields one
    # refresh earlier. `order_body` refuses to INFER either, so having a second
    # source for them is the difference between an order and a refusal when the
    # artifact row is thin.
    # ----------------------------------------------------------------------
    # WHICH LEG DOES THE YES TOKEN PAY -- AND DOES A SECOND SOURCE AGREE?
    # ----------------------------------------------------------------------
    #
    # `yesLegIndex` is derived by `polymarket_us_markets._slate_row_for_storage`
    # from the venue's own `marketSides[].long` and persisted on EVERY row. It
    # has been sitting on the row unread while `_resolve_outcome_side` refused
    # every moneyline for want of exactly this field.
    #
    # WHY A GATE AND NOT A STRAIGHT READ. `yes_leg_index_from_market` says the
    # rule must be "scored against all 8 venue-settled moneylines" first. That
    # cannot be done: `marketSides` is deliberately never persisted, so the rule
    # cannot be re-run against a market that has already settled. The sentence
    # blocks the fix permanently rather than gating it. What replaces it is a
    # SECOND, INDEPENDENT WITNESS -- our own board's away-team designation --
    # and a refusal whenever the two disagree.
    #
    # THE ASYMMETRY THAT MAKES THIS SAFE: today EVERY team side is refused. A
    # market where the two sources disagree is refused exactly as it is now, so
    # the gate cannot be worse than the status quo. It can only add the markets
    # where two independent encodings already agree.
    #
    # EVIDENCE, 2026-08-30 (`findings_2026-08-30_polymarket_yes_leg_evidence.md`):
    # `long_index` VARIES (wnba 1, boxing 1; mlb/nfl/cfb 0), killing the all-NFL
    # constant-0 null result. On 9 real markets `outcomes` order runs 5 matching
    # the slug and 4 REVERSED, so `outcomes[0]` is a coin flip. And on
    # `aec-mlb-az-sf-2026-08-27` -- outcome_index=0 (SF), submitted YES, SF won
    # 6-1, venue graded LOST, held_side=SHORT -- the YES leg is provably the
    # AWAY team. This code sends NO there, which is the token that pays SF.
    #
    # NOT CLAIMED: that "YES == away" is a venue contract. It is an observed
    # regularity over five team-sport markets, and `outcome_side_for_index`
    # already records a market whose outcomes are reversed against its own slug.
    # That is why it is a corroborator that can only REFUSE, never a resolver.
    from syndicate.features.shared.polymarket_us_markets import (
        YES_LEG_INDEX_FIELD,
        YES_LEG_REASON_FIELD,
    )

    yes_leg_index = row.get(YES_LEG_INDEX_FIELD)
    yes_leg_reason = row.get(YES_LEG_REASON_FIELD)
    if yes_no_subject_index is not None:
        # RESOLVED BY SUBJECT, so the away-index gate is skipped -- but SAID,
        # not silently. A gate that quietly stops applying is indistinguishable
        # from one that is passing.
        print(
            f"[execute_portfolio] POLYMARKET_YES_LEG slug={slug}"
            f" yes_leg_index={yes_no_subject_index} away_index=None"
            f" our_index={outcome_index} agree=subject reason='yes_no_market'"
            f" outcomes={outcomes!r}",
            flush=True,
        )
        yes_leg_index = yes_no_subject_index
        yes_leg_reason = "yes_no_market_subject"
    elif prop_yes_index is not None:
        # THE YES LEG IS THE OUTCOME NAMED `Yes`. The venue's own `yesLegIndex`
        # (from `marketSides[].long`) is the second witness: when it is stated
        # and points anywhere else, `Yes` is not the long token on this market
        # and buying YES would buy the other outcome -- refused, never guessed.
        # When it is not stated, the name stands, as it does for a total. The
        # team gate below does not apply: it corroborates against the AWAY
        # team's position, and a prop's outcomes name no team.
        venue_yes = _readable_leg_index(yes_leg_index)
        agree = yes_leg_index is None or venue_yes == prop_yes_index
        print(
            f"[execute_portfolio] POLYMARKET_YES_LEG slug={slug}"
            f" yes_leg_index={prop_yes_index} venue_yes_leg_index={yes_leg_index!r}"
            f" venue_reason={yes_leg_reason!r} our_index={outcome_index}"
            f" agree={agree} reason={yes_by_name_reason!r} outcomes={outcomes!r}",
            flush=True,
        )
        if not agree:
            print(
                f"[execute_portfolio] POLYMARKET_SIDE_REFUSED slug={slug}"
                f" market={market!r} side={our_side!r}"
                " reason=prop_yes_leg_disagrees_with_venue"
                f" yes_by_name={prop_yes_index} venue_yes_leg_index={yes_leg_index!r}",
                flush=True,
            )
            return None
        yes_leg_index = prop_yes_index
        yes_leg_reason = yes_by_name_reason
    elif signed_spread_index is not None:
        # THE SECOND WITNESS. The catalogue put the YES (`long`) side on the
        # slug-first club in every sampled spread, so the venue's own
        # `yesLegIndex` for THIS market must be 0. Anything else -- absent,
        # unreadable, or 1 -- means the slot rule and the venue disagree about
        # which leg is which, and the order REFUSES. Never flipped: taking the
        # other leg on a disagreement is a guess at which witness is wrong.
        venue_yes = _readable_leg_index(yes_leg_index)
        agree = venue_yes == 0
        print(
            f"[execute_portfolio] POLYMARKET_YES_LEG slug={slug}"
            f" yes_leg_index={yes_leg_index!r} slug_first_leg=0"
            f" our_index={outcome_index} agree={agree}"
            f" reason='signed_spread_slot' outcomes={outcomes!r}",
            flush=True,
        )
        if not agree:
            print(
                f"[execute_portfolio] POLYMARKET_SIDE_REFUSED slug={slug}"
                f" market={market!r} side={our_side!r}"
                " reason=spread_yes_leg_is_not_the_slug_first_leg"
                f" venue_yes_leg_index={yes_leg_index!r} venue_reason={yes_leg_reason!r}",
                flush=True,
            )
            return None
        yes_leg_index = 0
        yes_leg_reason = "signed_spread_slot"
    elif market not in _TOTAL_MARKETS and market not in _SPREAD_MARKETS:
        agree = (
            yes_leg_index is not None
            and away_index is not None
            and int(yes_leg_index) == int(away_index)
        )
        print(
            f"[execute_portfolio] POLYMARKET_YES_LEG slug={slug}"
            f" yes_leg_index={yes_leg_index!r} away_index={away_index!r}"
            f" our_index={outcome_index} agree={agree}"
            f" reason={yes_leg_reason!r} outcomes={outcomes!r}",
            flush=True,
        )
        if yes_leg_index is not None and not agree:
            # NAMED, and it returns None like every other refusal here rather
            # than raising: a disagreement is a market we decline, not a broken
            # run. `unknown` must not land on the permissive branch, so an
            # UNSET `away_index` counts as disagreement and refuses too.
            print(
                f"[execute_portfolio] POLYMARKET_SIDE_REFUSED slug={slug}"
                f" market={market!r} side={our_side!r}"
                " reason=yes_leg_disagrees_with_away_index"
                f" yes_leg_index={yes_leg_index!r} away_index={away_index!r}",
                flush=True,
            )
            if _yes_leg_corroboration_required():
                return None

    # THE QUOTE THIS ORDER WAS PRICED FROM, kept on the ledger row [lane
    # fill-quote-logging, user "Approve loan" 2026-11-19]. Polymarket's is the slate
    # artifact's `outcomePrices` (sizeless, no bid or ask; see the docstring) with
    # its age, labelled as such. A logging aid: it must never stop an order.
    try:
        from syndicate.features.shared.execution_ledger import note_submit_quote

        note_submit_quote(request, {
            "source": "polymarket_slate_artifact",
            "fetched_at": fetched_at,
            "slate_age_s": round(time.time() - float(fetched_at), 1) if fetched_at is not None else None,
            "outcomes": list(outcomes) if isinstance(outcomes, (list, tuple)) else outcomes,
            "outcome_prices": list(prices) if isinstance(prices, (list, tuple)) else prices,
            "outcome_index": outcome_index,
            "quoted": quoted,
            "price_used": price,
        })
    except Exception as exc:  # noqa: BLE001
        print(f"[execute_portfolio] SUBMIT_QUOTE_NOT_KEPT venue=polymarket {type(exc).__name__}: {exc}", flush=True)

    return (
        slug,
        price,
        tick_value,
        min_qty_value,
        outcome_index,
        (yes_leg_index, yes_leg_reason),
    )


def verify_order_paths(
    selected_date: str, *, venues: Sequence[str] = ("kalshi", "polymarket")
) -> dict[str, Any]:
    """Would today's plan actually BUILD an order at each venue? Never submits.

    WHY THIS EXISTS. Until now the only way to learn whether the order chain
    works was to wait for the portfolio to produce a position, let it reach a
    real venue, and read the failure. That is how every defect on
    2026-08-25 was found -- wrong game, dict-as-slug, wrong side, unreadable
    venue, totals unresolvable, an inert slippage guard -- each one hidden
    behind the one before it, each costing a slate to discover, and every one
    of those positions was a bet we intended to hold and did not.

    A chain of six sequential single-shot discoveries is not a testing
    strategy. This runs the SAME resolve and body-build path the placer uses,
    against the SAME production artifacts, for every position in the plan, and
    reports what would happen -- so the next defect is found in one reading
    rather than one slate.

    IT CANNOT PLACE AN ORDER. There is no submit function anywhere in this
    function and no adapter is constructed; the venue is contacted only by the
    reads the resolvers already do. That is what makes it safe to run on every
    cycle rather than only when someone is watching.

    Grouped by (venue, market, verdict) because the interesting question is
    never "did one order fail" but "which whole market family cannot transact".
    `totals` failing on every row and `h2h` succeeding on every row is a
    different fact from a scattering of misses, and a per-order log cannot show
    it.
    """
    from pipeline.portfolio_commit import read_portfolio_plan

    from pipeline import portfolio_commit

    normalized = str(selected_date or "").strip()[:10]
    out: dict[str, Any] = {"date": normalized, "venues": {}}

    for venue in venues:
        summary: dict[str, dict[str, int]] = {}
        examples: dict[str, str] = {}

        def note(market: str, verdict: str, detail: str = "") -> None:
            bucket = summary.setdefault(market or "unknown", {})
            bucket[verdict] = bucket.get(verdict, 0) + 1
            if detail and verdict not in examples:
                examples[f"{market}|{verdict}"] = detail[:160]

        try:
            # WHAT LIVE WOULD PLACE, so the live plan first -- the same read
            # `run_execution` makes. Reading paper2's comparison book here kept
            # reporting `no_venue_ticker` for rows the placer never sees.
            plan, plan_source = portfolio_commit.read_placeable_plan_for_venue(normalized, venue)
            plan = plan or {}
            out.setdefault("plan_source", {})[venue] = plan_source
        except Exception as exc:
            out["venues"][venue] = {"status": "plan_unreadable", "reason": f"{type(exc).__name__}: {exc}"}
            continue

        positions = plan.get("positions")
        if not isinstance(positions, list) or not positions:
            out["venues"][venue] = {"status": "no_positions", "markets": {}}
            continue

        for position in positions:
            if not isinstance(position, Mapping):
                continue
            request = _order_from_position(position, normalized, venue)
            if request is None:
                note(str(position.get("market") or ""), "incomplete_position")
                continue
            market = str(getattr(request, "market", "") or "")
            try:
                if venue == "polymarket":
                    # NO TICKER AND UNRESOLVABLE ARE DIFFERENT FAILURES, and
                    # folding them together cost a real order's diagnosis.
                    #
                    # Kalshi has had a distinct `no_venue_ticker` verdict all
                    # along; Polymarket's was counted as `market_unresolved`,
                    # which says "we found the market and could not price it"
                    # about a position that never had a market identified at
                    # all. Measured 2026-08-25 4:36:05 PM Central, an h2h on
                    # Cleveland @ LA Angels rejected with
                    # `market_unresolved_for_position` while the resolver's own
                    # log line said `POLYMARKET_NO_SLUG ... (type=NoneType)`.
                    # The two point at different fixes: one is the board join
                    # not stamping a slug, the other is the slate or the price.
                    #
                    # AND IT CARRIED NO DETAIL. `note()` takes one and this
                    # passed none, so `examples` held nothing for the single
                    # most common Polymarket failure -- a counter naming a
                    # problem while withholding its data, which is the shape
                    # this verifier exists to eliminate.
                    ticker = _venue_ticker_of(position)
                    if not ticker:
                        note(
                            market,
                            "no_venue_ticker",
                            f"{position.get('event_id') or '?'}"
                            f" {position.get('side') or '?'} {position.get('line')}",
                        )
                        continue
                    resolved = _polymarket_resolve_market(request)
                    if not resolved:
                        note(market, "market_unresolved", str(ticker))
                        continue
                    slug, price, tick, min_qty, index = resolved[:5]
                    yes_leg = resolved[5] if len(resolved) > 5 else (None, None)
                    from syndicate.features.shared.polymarket_us_orders import order_body

                    # THE DRY RUN MUST BUILD THE SAME BODY THE LIVE PATH DOES.
                    # Dropping the yes-leg here would make `verify_order_paths`
                    # report `would_build` for a moneyline the real submit
                    # refuses -- a green check for a path that does not run.
                    order_body(
                        request, market_slug=slug, price_dollars=price,
                        tick_size=tick, minimum_trade_qty=min_qty, outcome_index=index,
                        yes_leg_index=yes_leg[0], yes_leg_reason=yes_leg[1],
                    )
                    note(market, "would_build", f"{slug} @ {price}")
                else:
                    ticker = _venue_ticker_of(position)
                    if not ticker:
                        # `price_source` IS THE WHOLE VERDICT HERE, and without
                        # it this line cannot be acted on.
                        #
                        # A row priced from the AGGREGATOR has no Kalshi match
                        # by definition, so it has no contract id and is
                        # correctly unplaceable -- the paper book still records
                        # what the strategy would have done. A row priced from
                        # the VENUE and still missing a ticker is a real defect:
                        # we matched it, priced it, and lost the id.
                        #
                        # Identical outcomes, opposite fixes. Measured
                        # 2026-08-25 5:01:58 PM Central, the first Kalshi
                        # position ever committed reached here as
                        # `{'totals_alt': {'no_venue_ticker': 1}} examples={}`
                        # and nothing on the line said which of the two it was.
                        note(
                            market,
                            "no_venue_ticker",
                            f"price_source={position.get('price_source') or '?'}"
                            f" event={position.get('event_id') or '?'}"
                            f" side={position.get('side') or '?'}"
                            f" line={position.get('line')}",
                        )
                        continue
                    price = _kalshi_price_for(request)
                    if price is None:
                        note(market, "no_live_price", str(ticker))
                        continue
                    # THE LIVE ENTRY POINT, not `order_body` -- the same rule
                    # the Polymarket branch above states ("THE DRY RUN MUST
                    # BUILD THE SAME BODY THE LIVE PATH DOES"), and it was
                    # broken here for Kalshi. `build_order_body` is what
                    # `kalshi_submitter._build` calls, and it selects v1/v2 off
                    # `KALSHI_ORDER_CONTRACT`; this imported v1 `order_body`
                    # DIRECTLY, and v1 does not pass the board line to
                    # `_side_to_kalshi`. So every spread reported
                    # `spread_line_missing: None` for a position the live path
                    # builds: measured 2026-09-22, kalshi `spreads` 117
                    # position-passes over 55 passes with 0 `would_build`,
                    # while the same row built `side='bid'` through
                    # `build_order_body` (`#683`).
                    from syndicate.features.shared.kalshi_orders import build_order_body

                    build_order_body(request, price_dollars=price)
                    note(market, "would_build", f"{ticker} @ {price}")
            except Exception as exc:
                # The venue's own reason, by TYPE and message. A verifier that
                # reported "failed" would reproduce the counter this whole
                # session has been prying data out of.
                #
                # AND FOR AN `OrderBuildError`, BY ITS REASON TOKEN RATHER THAN
                # BY THE EXCEPTION CLASS `[2026-08-28]`. Every refusal that
                # module raises is an `OrderBuildError`, so one bucket held
                # `team_side_needs_verified_yes_leg` beside `price_out_of_range`
                # and `stake_below_minimum_quantity` -- the count told you a
                # family could not transact and not WHY, which is the thing this
                # report exists to say.
                #
                # It matters now because two Polymarket populations are refused
                # for two different unverified mappings:
                # `spread_side_needs_verified_team_mapping` (the slug's
                # `pos`/`neg` token vs the outcomes array) and
                # `team_side_needs_verified_yes_leg` (which outcome the YES
                # token pays). They will be lifted at different times by
                # different evidence, and on the day one is, nobody can tell
                # which population just became placeable from a count of
                # `OrderBuildError`.
                #
                # `str(exc)` still carries the whole message into `examples`;
                # this only changes the KEY. The token is the text before the
                # first colon, which is the convention every refusal in
                # `polymarket_us_orders` and `kalshi_orders` already writes.
                # MATCHED BY CLASS NAME, NOT BY `isinstance`. There are THREE
                # `OrderBuildError` classes -- `kalshi_orders`, `novig_orders`
                # and `polymarket_us_orders` each define their own -- so an
                # `isinstance` check would need all three imported here and
                # would silently stop covering the fourth venue somebody adds.
                # They all subclass `ValueError`, which is too broad to key on.
                reason = str(exc)
                if type(exc).__name__ == "OrderBuildError":
                    token = reason.split(":", 1)[0].strip()
                    # A refusal that carried no token would key on the whole
                    # message -- unbounded cardinality in a counter. Fall back
                    # to the class rather than let that happen.
                    key = token if token and " " not in token else type(exc).__name__
                else:
                    key = type(exc).__name__
                note(market, key, reason)

        out["venues"][venue] = {
            "status": "ok",
            "positions": len(positions),
            "markets": summary,
            "examples": examples,
        }
    return out


def _status_of(request: OrderRequest) -> str | None:
    from syndicate.features.shared.execution_ledger import find_order, idempotency_key

    existing = find_order(idempotency_key(request))
    return None if existing is None else str(existing.get("status") or "")


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Place a committed portfolio plan.")
    parser.add_argument("--date", required=True, help="slate date, YYYY-MM-DD")
    parser.add_argument("--force", action="store_true", help="ignore the enablement flag only")
    args = parser.parse_args()
    result = run_execution(args.date, force=args.force)
    print(result.get("status"), result.get("reason") or "")
    return 0 if result.get("status") in {"ok", "skipped", "blocked"} else 1


if __name__ == "__main__":
    raise SystemExit(main())

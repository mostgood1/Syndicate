"""Persist live game-line edges at the moment they are computed.

Lane `live-game-line-projection`, built for `clv-without-settlement`.

WHY THIS EXISTS. `live_gamelines` is recomputed from scratch on every board
build, for whatever games are live at that instant. Measured 2026-08-16 on ONE
slate: `rows_live_gameline_edged` read **25 -> 4 -> 1** across three consecutive
builds. CLV needs `(edge at time T)` paired with `(price at settlement)`, and
the first half was never written down — by the time a game settles, the row that
carried its edge has been overwritten many times over. **Nothing here computes
CLV; it makes CLV computable later.**

Mirrors the precedent this repo already set for recommendations
(`2b14fbeb`, the opening-price recorder, 584 bytes/record) rather than inventing
a second shape.

THREE DESIGN CONSTRAINTS, each from a measured cost in this repo.

1. **Disk, not keyvalue.** `reports/**` is keyvalue-backed with an 8 MB payload
   ceiling on a 256 MB shared store; an append-only ledger there would blow it.
   This writes JSONL under `data/<sport>_source/`, which is disk-backed.
2. **Deduplicated against the LAST record for the same market**, not written
   once per build. The board rebuilds every few minutes and most rows do not
   move between builds; recording unconditionally would multiply the file by the
   build rate for no information. A record is written only when the model or
   market number actually changes — so the file is a movement history, which is
   what CLV wants, at a fraction of the size.
3. **Bounded per build and per file**, and it says so in its own counters when
   it truncates. A silent cap reads as "that is all that happened", which is the
   failure mode `book_grid_artifact` already documents at length.

WHAT IS DELIBERATELY NOT HERE. No close, no settlement, no CLV arithmetic, no
opinion about which side is right. `closing_price` is owned by
`closing-stamp-is-detection-time` and currently records the HOME price on every
row (18/18), so pairing here would inherit a known defect. This records the
OPEN half and stops.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from syndicate.features.shared.sharp_books import SHARP_BOOKS

# v1 recorded PRICEABLE rows only. v2 records every PROJECTED row and carries
# `priceable` / `withheld_reason` per record. **The version is load-bearing for
# any reader**: a rate computed across both populations is a rate over two
# different denominators. Filter on `v` before aggregating, never on date.
#
# v3 (2026-08-30) carries `line`, and `record_key` keys on it. This IS a
# population change, not just a new field: three totals lines on one game used
# to collapse to ONE key and deduplicate against each other, so v2 holds roughly
# one totals record per game per book-set where v3 holds one per LINE. Counting
# records across the boundary counts two different things. v2 records cannot be
# repaired -- the line is not recoverable from the stored probability -- so a
# reader that needs `line` (scoring totals/spreads against their own outcomes)
# must filter to `v >= 3` and will find no history before this date.
#
# v4 (2026-09-01) carries the GAME CLOCK (`inning`, `half`, `outs`,
# `outs_recorded`, `progress_fraction`) and `pregame_home_win_prob`. This is
# ADDITIVE and NOT a population change -- `record_key` is untouched, so v3 and
# v4 records count the same things and may be pooled for any question that does
# not read the new fields. A reader that needs them must filter to `v >= 4`;
# earlier records cannot be repaired, because neither the clock nor the pregame
# baseline is recoverable from what was stored.
# v5 (2026-09-07) carries `model_total_mean` and `model_margin_mean` -- the
# model's point forecasts, beside the `line` v3 already stores. ADDITIVE and NOT
# a population change: `record_key` is untouched, so v4 and v5 count the same
# things and pool freely for any question that does not read the new fields.
#
# It exists because SPREADS AND TOTALS WERE UNEVALUABLE. Their market leg is the
# LINE, not a probability -- both sides quote near -110, so the de-vigged price
# is ~0.50 whatever the line is (measured sd: h2h 0.251, spreads 0.132, totals
# 0.058). A probability-vs-probability comparison there measures an informative
# estimator against a constant and reports a fake edge; `subset_edge_scan` first
# produced a ~90% ATS hit rate that way. With the means stored, the comparison
# becomes a POINT FORECAST against the line, which needs no assumption.
#
# Earlier records cannot be repaired: neither mean is recoverable from what was
# stored. A reader that needs them must filter to `v >= 5`.
#
# v6 (2026-11-11, lane nhl-live-puckline-grade) carries `display_prob`,
# `display_basis` and `market_fair_prob_over`: the DISPLAY-ONLY live number the
# board showed beside the row (`live_display.prob_over` -- P(over) on totals,
# P(home covers) at the row's away-frame line on spreads, P(home) on h2h) and the
# market's de-vigged price for THAT SAME EVENT on a totals or spreads row. ADDITIVE
# for every row but one kind (see `_moved`): `record_key` is untouched.
#
# It exists because a display-only number cannot be GRADED from this file. `#773`
# made live NHL puck-line rows show P(home covers) off the re-sim's own histogram,
# refused `live_margin_published_for_display_only`, and the v5 record of such a
# row carried `model_home_win_prob: None, market_fair_prob: None` -- by design,
# since nothing was priced -- so production's own number and the market beside it
# were thrown away every build. Pricing it needs exactly that pair, graded against
# finals. A reader that needs them must filter to `v >= 6`.
#
# v7 (2026-11-13, lane live-totals-prob-scale, todo #780) carries `prob_scale` and
# `model_home_win_prob_unscaled`: a full-game totals P(over) is now tempered per
# sport by its measured over-confidence (`live_gameline_join.totals_prob_scale`),
# so `model_home_win_prob` is the TEMPERED number where `prob_scale` != 1 and the
# engine's own is beside it. ADDITIVE; `record_key` is untouched. A v<=6 record
# was never tempered.
LEDGER_VERSION = 7

# THE ROW KEY THE JOIN WRITES ITS DISPLAY NUMBER UNDER, and the one refusal whose
# display rows are recorded on movement. Imported by NAME for the reason the
# `REFUSAL_KEY` import below gives.
from syndicate.features.shared.live_gameline_join import LIVE_DISPLAY_KEY as _LIVE_DISPLAY_KEY
from syndicate.features.shared.live_gameline_join import (
    REASON_MARGIN_DISPLAY_ONLY as _REASON_MARGIN_DISPLAY_ONLY,
)

# MOVEMENT RESOLUTION for the display branch of `_moved`: 2 dp, the resolution the
# join's own refusal observations are rounded to (`REFUSAL_KEY`). A 200-sim
# Agresti-Coull number steps by ~0.005, so every re-sim would otherwise be a write.
_DISPLAY_MOVE_DP = 2

# THE KEY THE JOIN STAMPS ON A ROW IT REFUSED ABOVE THE ATTACH SITE. Imported by
# NAME rather than re-spelled here, so the two files cannot drift into
# disagreeing about which key means "counted, not priced" -- the same failure the
# v4 comment on the `live_gameline` copy list records, where a key added in one
# file and not the other shipped inert with every test green.
from syndicate.features.shared.live_gameline_join import REFUSAL_KEY as _REFUSAL_KEY

def _int_env(name: str, default: int) -> int:
    """A positive int from the environment, or the default.

    Both caps are env-overridable so a bad default can be corrected WITHOUT a
    deploy -- this one went unnoticed for as long as it did because changing it
    meant shipping code.
    """
    raw = str(os.environ.get(name) or "").strip()
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if value > 0 else default


# THE OLD COMMENT HERE WAS THE BUG, and it is kept so the shape is legible:
# "A live slate tops out around 15 games x a handful of priceable markets. 500
# is far above that and still bounds a pathological build."
#
# That is true of MLB and false of college football. An NCAAF Saturday is ~65
# games, and every game carries SEVEN segments (full, h1, h2, q1-q4), so
# candidates scale with games x segments x markets rather than with games.
#
# MEASURED ON PRODUCTION, refresh-worker 2026-09-26 15:00-18:55Z, before any
# edit, while the slate was still running:
#
#     ncaaf   121 builds   max 937 candidates   61 builds truncated (50%)
#             max 437 dropped in ONE build      13,383 records dropped in total
#     mlb      69 builds   max 137 candidates    0 truncated
#     nhl / nfl / soccer                         0 truncated
#
# So half of every NCAAF build on the biggest slate of the season was silently
# losing records -- and `records[:N]` keeps the FIRST N, so the loss was not
# even random: it fell on whatever sorted last, consistently.
#
# 5000 restores the comment's original INTENT (far above a real slate, still
# bounding a pathological build) against the real slate size rather than MLB's.
_MAX_RECORDS_PER_BUILD = _int_env("SYNDICATE_LIVE_GAMELINE_MAX_RECORDS_PER_BUILD", 5_000)
# RAISED IN STEP WITH THE BUILD CAP, because raising one into the other is how a
# fix becomes a worse bug: this cap does not truncate, it STOPS WRITING FOR THE
# REST OF THE DAY. With the build cap lifted, ncaaf writes ~140 records/build
# instead of 75, and ~360 builds/day would reach ~50k -- past the old 20k.
# `truncated_file` is 0 for every sport today, so this is headroom being added
# BEFORE it binds, not after. ~600 bytes/record x 120k = ~72 MB/day worst case,
# on a disk with 50 GB.
_MAX_RECORDS_PER_FILE = _int_env("SYNDICATE_LIVE_GAMELINE_MAX_RECORDS_PER_FILE", 120_000)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ledger_path(sport: str, date_str: str) -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    slug = str(sport or "").strip().lower()
    return (
        data_root()
        / f"{slug}_source"
        / "data"
        / "live_gameline_ledger"
        / f"live_gameline_ledger_{str(date_str).strip()}.jsonl"
    )


def _enabled() -> bool:
    """Default ON with an env kill switch.

    `learnings.md`: worker periodic work is never free (`#241` caused a
    production restart loop). This is an append of a few hundred bytes per
    changed market per build, not a computation — but it still gets a switch
    that needs no deploy to throw.
    """
    raw = str(os.environ.get("MLB_LIVE_GAMELINE_LEDGER_ENABLED") or "").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def record_key(row: Mapping[str, Any]) -> tuple:
    """Identity of a market across builds: game, segment, market, LINE, book set.

    The book set is part of the key because the same market appears once per
    book-consensus row and their prices genuinely differ; collapsing them would
    silently keep whichever was written last.

    **`line` JOINED THE KEY 2026-08-30. IT IS A LATENT HAZARD CLOSED, NOT AN
    OBSERVED COLLISION — the first draft of this comment claimed the collision as
    measured fact and that was WRONG.** A totals market is not one market, it is
    one per line, and the lines carry genuinely different probabilities (the
    served MLB board that day quoted one game at 9.5 / 9.0 / 8.5 with model probs
    0.3167 / 0.3167 / 0.45). But the old four-part key did NOT collide them in
    practice, and the reason is worth keeping: `books_key` is built from the books
    quoting THAT LINE, so it varies with the line and was acting as an accidental
    proxy for it. Checked against production the same day — 6 live records, every
    line on a distinct book set, **0 groups holding more than one line.**

    So this closes a real gap rather than a bleeding wound: nothing guarantees two
    lines cannot draw the same book set, and when they do the old key would have
    had `_moved` compare a 9.5 row against an 8.5 row and dedupe on the answer,
    silently keeping whichever landed last. `str()` rather than the raw value so
    `9.5` and `"9.5"` cannot split one market into two.

    THE GAME IS IN THE KEY BY `event_id`, NOT ONLY BY `game_pk`, AND THE
    DIFFERENCE IS MEASURED. `game_pk` comes from the live-gameline projection
    and is absent on the segment-refusal path (`game_pk: None` below), so on a
    normal slate most records carry no game identity at all -- production
    2026-09-22: 25 of 132 records had one. Two DIFFERENT games then collide
    whenever segment, market, line and `books_key` agree, and `_moved` dedupes
    on the answer, keeping whichever landed last.

    Counted over production ledgers (read 2026-09-22):

        date        records  old keys  keys spanning >1 game  worst
        2026-09-20    1,250       653                     13  ONE key over 14 games
        2026-09-21      746       407                      2  3 games
        2026-09-04    3,041       639                      1  a doubleheader's two halves
        2026-08-29    5,554       383                      2  same

    The 09-04 and 08-29 collisions are the doubleheader shape twice over: both
    halves carried the SAME `game_pk` (824424, 823177) because the live index
    was keyed on the team pair, so even a present `game_pk` did not separate
    them. `event_id` is on every record already (132 of 132 that day), so
    re-keying an existing file is consistent and needs no migration -- the
    previous-observation map is rebuilt from the file on every run.
    """
    return (
        row.get("game_pk"),
        str(row.get("segment") or ""),
        str(row.get("market") or ""),
        str(row.get("line") if row.get("line") is not None else ""),
        str(row.get("books_key") or ""),
        # Last so the tuple's existing prefix is unchanged for a reader
        # comparing old and new keys side by side.
        str(row.get("event_id") or ""),
    )


def _moved(previous: Mapping[str, Any] | None, current: Mapping[str, Any]) -> bool:
    """Has anything CLV would care about changed since the last record?

    Compares the two numbers that define the observation. Timestamps and row
    ordering are excluded on purpose — including them would make every build
    look like movement and defeat the deduplication entirely.
    """
    if previous is None:
        return True
    # `priceable` is compared even though it is derived: it depends on `sims_run`
    # through the standard error, and `sims_run` is NOT one of the compared
    # numbers. A row can therefore cross the noise bar with identical model and
    # market probabilities, and that crossing is exactly the event this file
    # exists to timestamp.
    for field in ("model_home_win_prob", "market_fair_prob", "edge_pp", "priceable"):
        if previous.get(field) != current.get(field):
            return True
    # A DISPLAY-ONLY PUCK-LINE ROW (v6) MOVES WHEN ITS SHOWN NUMBER OR ITS MARKET DOES.
    # Its four fields above are constant (None, None, None, False), so without this it
    # is written ONCE per key per day -- at first sighting -- and the series a grade
    # needs (every state the board showed, beside the market at that instant) never
    # exists. SCOPED TO THIS ONE REFUSAL ON PURPOSE: the display fields ride on every
    # record, but triggering on them for every stale-quote and segment display row in
    # every sport would rewrite most of the board each build against
    # `_MAX_RECORDS_PER_FILE`, the hazard the refusal-record comment below records.
    # NHL puck lines are ~1 row per live game per build.
    if current.get("withheld_reason") == _REASON_MARGIN_DISPLAY_ONLY:
        for field in ("display_prob", "market_fair_prob_over"):
            if _rounded(previous.get(field)) != _rounded(current.get(field)):
                return True
    return False


def _rounded(value: Any) -> float | None:
    try:
        return round(float(value), _DISPLAY_MOVE_DP) if value is not None else None
    except (TypeError, ValueError):
        return None


def _display_fields(row: Mapping[str, Any]) -> dict[str, Any]:
    """v6: the board's display-only live number for this row, and the market's price for the same event.

    `market_fair_prob_over` is the de-vig of the grid's FIRST side -- `over` on totals, `home` on spreads
    (`attach_live_gamelines`' side-token comment) -- so on those markets it describes the event
    `display_prob` does. On h2h it is P(home), which `market_fair_prob` already carries, so it is left
    None there rather than stored twice under a second name.
    """
    display = row.get(_LIVE_DISPLAY_KEY) if isinstance(row.get(_LIVE_DISPLAY_KEY), Mapping) else {}
    projection = row.get("projection") if isinstance(row.get("projection"), Mapping) else {}
    market = str(row.get("market") or "").strip().lower()
    return {
        "display_prob": display.get("prob_over"),
        "display_basis": display.get("basis"),
        "market_fair_prob_over": projection.get("market_fair_prob_over") if market != "h2h" else None,
    }


#: The (d) stamp's fields this file keeps: which cell's k moved the probability, the k, the fit's own sd on it, and
#: the calibration's version.
_CELL_CAL_STAMP_FIELDS = ("cell", "k", "k_sd", "version")


def _cell_cal_fields(lg: Mapping[str, Any]) -> dict[str, Any]:
    """todo #847 (d) (fix 3, lane cell-calibration-847d-fixes, user "Yes, fix (d) first" 2026-11-27): `cell_cal` and
    `model_home_win_prob_cell_uncalibrated` when (d) moved this row's live probability, else NOTHING.

    THIS FILE IS THE SERIES THE LIVE MODEL IS JUDGED ON. With `SYNDICATE_CELL_CALIBRATION_LIVE_PROB` on,
    `model_home_win_prob` is the per-cell CALIBRATED number on every row of a served cell, and the step from the
    engine's number to it is not self-identifying (the `point_estimator` argument above). So the record says so --
    the stamp (cell, k) -- and keeps the engine's number beside it, the way #816's `total_cal` and
    `model_home_win_prob_uncalibrated` do, so a grader or a refit can read the number BEFORE (d) and a reader can
    split the series where its estimator changed.

    ABSENT, NOT NULL, WHEN (d) DID NOT ACT -- every row while its switch is off. So an off build writes records
    byte-identical to before, `LEDGER_VERSION` stays 7 and `record_key` / `_moved` are untouched: the KEY's presence
    is the marker (filter on `"cell_cal" in record`, never on `v`). Refusal records never carry it -- their observed
    numbers are the raw segment probability, which (d) never touches.
    """
    stamp = lg.get("live_cell_calibration")
    if not isinstance(stamp, Mapping) or not stamp:
        return {}
    return {
        "cell_cal": {key: stamp.get(key) for key in _CELL_CAL_STAMP_FIELDS},
        "model_home_win_prob_cell_uncalibrated": lg.get("model_prob_cell_uncalibrated"),
    }


def build_records(
    grid: Any,
    *,
    sport: str,
    date_str: str,
    generated_at: str | None = None,
) -> list[dict[str, Any]]:
    """One record per PROJECTED live game-line row on this grid.

    **CHANGED IN v2, ON A MEASUREMENT THAT REFUTED v1's PREMISE.** v1 recorded
    priceable rows only, justified by "recording thousands of refusals per build
    would bury the handful of rows CLV can actually score." Measured 2026-08-16
    03:00Z on a live slate: the ENTIRE live game-line population is **8 rows per
    build, 2 of them projected, 0 priceable** — so `candidates` was 0 and the
    ledger was never asked to write anything. There are no thousands. The
    projected population costs ~2 records per build against a 20,000-record cap.

    **Why this is not a widening for its own sake.** Priceable is a decision
    about the ESTIMATOR'S noise at 120 sims, not about the model. Recording only
    the rows that clear it means the file can only ever answer "did the tail that
    cleared a 2σ bar beat the close" — a self-selected sample, with an n small
    enough that the answer is unfalsifiable. Recording every projected row keeps
    `priceable` as a FIELD, so that question is still askable, and adds the
    denominator that makes it a rate.

    The gate is presence of the join's own `live_gameline` block, which
    `attach_live_gamelines` attaches on exactly the `projected=True` path.

    **THAT GATE ALONE MADE THE DENOMINATOR WRONG, AND THIS ADDS THE OTHER HALF.**
    The sentence that used to end this docstring — "rows refused earlier (wrong
    segment, no live projection) never get one, so they stay out without a
    second rule here deciding it" — was true, and was the defect. Refusals BELOW
    the attach site (`prob_interval_swamps_edge`, `no_two_sided_market_price`)
    land here as `priceable: false` rows; refusals ABOVE it vanished entirely.
    So the file recorded a rate over the post-attach population while reading as
    a rate over the live one.

    Measured 2026-09-07 on production, seven MLB days / 28,763 records: **every
    row `segment=full`**, and the only withheld reasons present were the three
    post-attach ones. Meanwhile the join's own counters on the two most recent
    builds refused **25 of 29** and **34 of 41** rows `segment_is_not_full_game`
    — 83-86% of everything considered, invisible here. This is the argument v2
    already made for recording non-priceable rows ("a self-selected sample, with
    an n small enough that the answer is unfalsifiable"), applied to the gate v2
    did not reach. And it matters in money, not only in accounting: the segment
    mis-grade confirmed this session covered 49 orders and every one of them was
    **first5** — the ledger is blindest on exactly the segment being bet.

    A refusal record carries identity, `segment`, `market`, `line`, the book set
    and the reason, and NOTHING ELSE. No model probability, no market price, no
    edge. They are emitted AFTER every `live_gameline` record so that
    `append_records`' `records[:_MAX_RECORDS_PER_BUILD]` truncation drops a
    refusal before it can ever drop a priceable row.
    """
    out: list[dict[str, Any]] = []
    if not isinstance(grid, (list, tuple)):
        return out
    stamp = str(generated_at or _now_iso())
    for row in grid:
        if not isinstance(row, Mapping):
            continue
        lg = row.get("live_gameline")
        if not isinstance(lg, Mapping):
            continue
        books = sorted({str(b).strip().lower() for b in (row.get("books") or []) if str(b).strip()})
        game = row.get("game") if isinstance(row.get("game"), Mapping) else {}
        out.append(
            {
                "v": LEDGER_VERSION,
                "recorded_at": stamp,
                "sport": str(sport or "").strip().lower(),
                "date": str(date_str or "").strip(),
                # --- identity, so a close can be joined to this later ---
                "game_pk": lg.get("game_pk"),
                "event_id": row.get("event_id"),
                "home_team": row.get("home_team"),
                "away_team": row.get("away_team"),
                "segment": row.get("segment"),
                "market": row.get("market"),
                # THE LINE THE PROBABILITY IS ABOUT. Absent until 2026-08-30,
                # and its absence had two costs. (1) It is half of this row's
                # IDENTITY -- see `record_key`, where three totals lines on one
                # game collapsed to a single key and deduplicated against each
                # other. (2) It is the only thing that makes a totals or spreads
                # probability SCOREABLE: `live_gameline_score` can compare a
                # home-win probability to a final, but P(over) means nothing
                # without the number it is over. Historical records cannot be
                # repaired -- the line is not recoverable from the stored
                # probability -- so this is what makes that scoring possible
                # from new records onward, and nothing more.
                "line": row.get("line"),
                "books_key": ",".join(books),
                # --- the OPEN half of CLV ---
                "model_home_win_prob": lg.get("model_prob"),
                "market_fair_prob": _market_fair_prob(lg, row),
                "edge_pp": lg.get("edge_pp"),
                # WHETHER THE BOARD WOULD HAVE SHOWN THIS EDGE, kept as a field
                # rather than as a filter. A CLV pass restricted to
                # `priceable: true` reproduces v1's population exactly; one that
                # ignores it measures the model instead of the publish gate.
                # Absent must never read as false, so both are written always.
                "priceable": bool(lg.get("priceable")),
                "withheld_reason": lg.get("withheld_reason"),
                "sigma": lg.get("sigma"),
                # --- what makes the number interpretable later ---
                #
                # WHICH ESTIMATOR PRODUCED `model_home_win_prob`, and what the
                # sim actually returned before it. Both `None` on every record
                # written before 2026-09-06.
                #
                # THIS FILE IS THE SERIES THE MODEL IS JUDGED ON, and it is
                # about to contain two different estimators with no way to tell
                # them apart. Until 2026-09-06 the published point estimate was
                # the raw Wald `k/n` while the INTERVAL beside it was
                # Agresti-Coull -- `prob_std_err` computed `(k+2)/(n+4)` and
                # discarded it. Records after the fix carry the smoothed centre.
                # A CLV or calibration pass spanning that boundary would be
                # averaging two estimators and would read the step as model
                # drift. `point_estimator` is what lets it split instead.
                #
                # AND IT IS THE KEY THE DEPLOY IS VERIFIED BY. A smoothed value
                # is not self-identifying: 0.983871 is indistinguishable from a
                # sim that happened to return it. Checking the VALUE would be
                # the mistake this session already made once -- the reading
                # survived only because the discriminator was a KEY that did not
                # exist before the commit. This is that key.
                # THE MODEL'S POINT FORECASTS (v5). `line` is already stored
                # above, so these two make SPREADS and TOTALS evaluable for the
                # first time: score |line - actual| against
                # |model_margin_mean - actual| (spreads) or
                # |model_total_mean - actual| (totals).
                #
                # A PROBABILITY COMPARISON IS NOT AVAILABLE FOR THESE MARKETS and
                # storing one would be inventing it. Both sides quote near -110,
                # so the de-vigged price is ~0.50 regardless of the line -- any
                # "edge" measured against that is an artifact of comparing an
                # informative estimator to a constant, which is exactly the fake
                # ~90% ATS result `subset_edge_scan` produced before it learned
                # to refuse these markets.
                "model_total_mean": lg.get("total_mean"),
                "model_margin_mean": lg.get("home_margin"),
                "point_estimator": lg.get("point_estimator"),
                "model_home_win_prob_raw": lg.get("model_prob_raw"),
                "prob_std_err": lg.get("prob_std_err"),
                # v7 (#780): the over-confidence scale a full-game totals probability was tempered by, and the
                # engine's own number before it. `prob_scale` 1.0 = untempered; None = not a distribution totals row.
                # Spreads rows carry it too from lane live-margin-prob-scale on (2026-11-13; still v7: a spreads row
                # with `prob_scale` None was written before that, one with a value after it). h2h stays None.
                "prob_scale": lg.get("prob_scale"),
                "model_home_win_prob_unscaled": lg.get("model_prob_unscaled"),
                # #816 (lane ncaab-total-overprojection, still v7: a row carries `total_cal` only when one was applied):
                # the college totals calibration's stamp and the engine's number before it, so `model_home_win_prob`
                # is the CALIBRATED probability on such a row and the daily refit reads the engine's, never its own.
                "model_home_win_prob_uncalibrated": lg.get("model_prob_uncalibrated"),
                "total_cal": lg.get("total_calibration"),
                # #824 (same lane, still v7): the score / period / clock the live re-sim started from, beside the board
                # score below, so a model BEHIND the board is gradable by how far behind; None on lanes without them.
                "state_home_score": lg.get("state_home_score"),
                "state_away_score": lg.get("state_away_score"),
                "state_period": lg.get("state_period"),
                "state_clock_seconds": lg.get("state_clock_seconds"),
                # Logged only (12-25, still v7): period and game clock from the same state read as the score, every lane that has
                # them (NFL's `live_state` included). Nothing reads these in a hold, price or tier.
                "game_period": lg.get("game_period"),
                "game_clock_seconds": lg.get("game_clock_seconds"),
                "sims_run": lg.get("sims_run"),
                "live_state_as_of": lg.get("as_of"),
                "carried_forward": bool(lg.get("carried_forward")),
                # --- WHERE IN THE GAME THIS PROBABILITY WAS FORMED (v4) ---
                #
                # The 2026-09-01 skill audit could only split by WALL-CLOCK
                # minutes since a game's first ledger row, because nothing here
                # recorded the game clock. That proxy cannot tell a rain delay
                # from a long inning, and cannot separate "bottom 9, tied, two
                # outs" from "top 5 of a blowout" -- which is precisely the axis
                # the model's skill turned out to vary along.
                #
                # `progress` comes from the lens verbatim; the fields are
                # unpacked here rather than stored whole so a reader does not
                # have to know the producer's camelCase.
                "inning": (lg.get("progress") or {}).get("inning"),
                "half": (lg.get("progress") or {}).get("half"),
                "outs": (lg.get("progress") or {}).get("outs"),
                "outs_recorded": (lg.get("progress") or {}).get("outsRecorded"),
                "progress_fraction": (lg.get("progress") or {}).get("fraction"),
                # THE PREGAME NUMBER THE LIVE ONE REPLACED. Without it, "should
                # the live estimate have stayed closer to its prior" is not a
                # question this file can answer -- and the audit's encompassing
                # regression says that is the question. Present from v4 only.
                "pregame_home_win_prob": lg.get("pregame_home_win_prob"),
                "game_state": game.get("state"),
                "home_score": game.get("home_score"),
                "away_score": game.get("away_score"),
                # Quote age at record time. `state.md` (program Tier 1) requires
                # cadence/quote age on every CLV record: an "opening" price can
                # be up to two hours off the real open in the pregame regime.
                "quote_age_seconds": row.get("age_seconds"),
                "quote_updated_at": row.get("updated_at"),
                # Which sharp books were quoting THIS market at THIS moment.
                # `state.md`'s "100% sharp coverage" is the sharp SET; Pinnacle
                # specifically was 15/30 in production, so a Pinnacle-referenced
                # close covers about half the population and the join must know.
                "sharp_books": [b for b in books if b in _SHARP_BOOKS],
                "has_pinnacle": "pinnacle" in books,
                # v6: the display-only number and its market (`_display_fields`).
                **_display_fields(row),
                # #847 (d): its stamp and the engine's number, only where it acted (`_cell_cal_fields`).
                **_cell_cal_fields(lg),
            }
        )

    # --- the REFUSED half of the denominator, emitted last on purpose ---
    #
    # ORDERING IS LOAD-BEARING, NOT COSMETIC. `append_records` truncates with
    # `records[:_MAX_RECORDS_PER_BUILD]`, keeping the FIRST 500, so anything
    # appended below is dropped before a priceable full-game row is. Segment
    # rows outnumber full-game rows roughly five to one in the considered
    # population (25/29 and 34/41 on the 2026-09-05/06 builds), which is exactly
    # the ratio that would have let an interleaved widening push real edges out
    # of the file.
    for row in grid:
        if not isinstance(row, Mapping):
            continue
        refusal = row.get(_REFUSAL_KEY)
        if not isinstance(refusal, Mapping):
            continue
        books = sorted({str(b).strip().lower() for b in (row.get("books") or []) if str(b).strip()})
        game = row.get("game") if isinstance(row.get("game"), Mapping) else {}
        out.append(
            {
                "v": LEDGER_VERSION,
                "recorded_at": stamp,
                "sport": str(sport or "").strip().lower(),
                "date": str(date_str or "").strip(),
                # NO `game_pk`. The segment refusal fires ABOVE the index
                # lookup, so there is no lens hit to lift one from, and moving
                # the check below the lookup would relabel an unmatched segment
                # row `no_live_projection` -- a less specific answer to the more
                # specific question. Identity for these rows is (teams, segment,
                # market, line, book set), which `record_key` already keys on.
                "game_pk": None,
                "event_id": row.get("event_id"),
                "home_team": row.get("home_team"),
                "away_team": row.get("away_team"),
                "segment": row.get("segment"),
                "market": row.get("market"),
                "line": row.get("line"),
                "books_key": ",".join(books),
                # ALL FOUR CONSTANT, AND THAT IS WHAT BOUNDS THIS. `_moved`
                # compares exactly (`model_home_win_prob`, `market_fair_prob`,
                # `edge_pp`, `priceable`), so a refusal record is written ONCE
                # per (game, segment, market, line, book set) per day and
                # skipped on every later build. Carrying the segment market's
                # own de-vig would be genuinely useful -- it is the half of a
                # segment edge that needs no model -- but it MOVES, so every
                # build would rewrite every segment row. `append_records` stops
                # writing for the REST OF THE DAY at `_MAX_RECORDS_PER_FILE`,
                # and MLB already wrote 8,070 rows on 2026-08-21 against that
                # 20,000 cap. An unbounded widening would fill the file
                # mid-slate and blind the ledger to LATE full-game rows -- which
                # the bucket harness measured as baseball's strongest surface
                # (spreads q4_late, n=2471, 20.49pp, edge/se 6.35). A segment
                # PRICE series is a real thing to want, and it needs its own
                # file rather than this one's remaining headroom.
                # THE OBSERVATION, when the join computed one. These are the
                # SAME four fields `_moved` dedupes on, so a first5 row is
                # rewritten only when its (2dp) probability actually moves --
                # see `REFUSAL_KEY` in `live_gameline_join` for why that bound
                # matters against `_MAX_RECORDS_PER_FILE`.
                #
                # `priceable` STAYS FALSE. These rows were never on the board
                # and no order could reach them; the numbers exist so the live
                # first-five probability can be SCORED against outcomes, which
                # is the precondition for ever turning pricing on.
                "model_home_win_prob": refusal.get("observed_model_prob"),
                "market_fair_prob": refusal.get("observed_market_prob"),
                "edge_pp": refusal.get("observed_edge_pp"),
                "priceable": False,
                "withheld_reason": refusal.get("withheld_reason"),
                "sigma": None,
                "point_estimator": None,
                "model_prob_raw": None,
                "prob_std_err": None,
                "sims_run": None,
                "total_mean": None,
                "home_margin": None,
                "as_of": None,
                "carried_forward": None,
                # THE FINE-GRAINED GAME-STATE FIELDS STAY NULL, DELIBERATELY.
                # Dedup means a refusal row is written at FIRST SIGHTING and
                # never refreshed, so an inning or a score stamped here would
                # describe the first build that saw the market and then sit
                # frozen for the rest of the game while reading as current.
                # That is the "degraded looks legitimate" failure this repo
                # keeps paying for, and a null is the honest form of it.
                # `game_state` is the exception and is safe: the join only ever
                # considers rows whose state is live/in_progress, so the value
                # is true for the whole window it describes.
                "inning": None,
                "half": None,
                "outs": None,
                "outs_recorded": None,
                "progress_fraction": None,
                "pregame_home_win_prob": None,
                "game_state": game.get("state"),
                "home_score": None,
                "away_score": None,
                "quote_age_seconds": None,
                "quote_updated_at": None,
                "sharp_books": [b for b in books if b in _SHARP_BOOKS],
                "has_pinnacle": "pinnacle" in books,
                # v6 keys, null for the same reason the game-state fields are: written once, never refreshed.
                "display_prob": None,
                "display_basis": None,
                "market_fair_prob_over": None,
            }
        )

    return out


# ONE definition, owned by `sharp_books`. This used to be a private frozenset
# here; the pricing plane now anchors on the same set, and a second copy would
# drift from it. The local name is kept so existing readers do not change.
_SHARP_BOOKS = SHARP_BOOKS


def read_records(path: Path) -> list[dict[str, Any]]:
    """EVERY record, in file order. Missing file -> empty list.

    Distinct from `read_last_by_key` on purpose. That one collapses to the last
    record per market because it exists to DEDUPLICATE writes. Scoring wants the
    opposite: every forecast the model made, including the superseded ones,
    because calibration over a slate is exactly the question "were the
    intermediate numbers right too".

    Same tolerance for a truncated final line as the dedup reader, and for the
    same reason -- a SIGKILL mid-append is expected on this worker and must not
    discard the day's history.
    """
    out: list[dict[str, Any]] = []
    try:
        if not path.is_file():
            return out
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if isinstance(rec, dict):
                    out.append(rec)
    except Exception:
        return out
    return out


def read_last_by_key(path: Path) -> dict[tuple, dict[str, Any]]:
    """Last record per market key, for deduplication. Missing file -> empty."""
    out: dict[tuple, dict[str, Any]] = {}
    try:
        if not path.is_file():
            return out
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    # A truncated final line is expected after a SIGKILL mid-append
                    # and must not discard the whole history.
                    continue
                if isinstance(rec, dict):
                    out[record_key(rec)] = rec
    except Exception:
        return out
    return out


def segment_label(row: Mapping[str, Any]) -> str:
    """A record's or grid row's segment, `full` when absent or blank.

    Same reading `live_gameline_score` gives a blank segment, so a counter keyed
    on this cannot disagree with the scorer about which rows are the full game.
    """
    return str(row.get("segment") or "full").strip().lower() or "full"


def _bump_segment(counts: dict[str, int], rec: Mapping[str, Any]) -> None:
    seg = segment_label(rec)
    counts[seg] = counts.get(seg, 0) + 1


def append_records(path: Path, records: list[dict[str, Any]]) -> dict[str, Any]:
    """Append the records that MOVED. Returns counters, never raises."""
    coverage: dict[str, Any] = {
        "candidates": len(records),
        "written": 0,
        "skipped_unchanged": 0,
        # SPLIT BY SEGMENT, because the totals above cannot answer the question
        # that made this necessary. Measured on MLB 2026-09-12: first5 records
        # outnumbered full-game records about 170 to 1, and the scorer capped at
        # 5 of 15 games because full-game rows came from only 4 of 139 builds.
        # A `written` total dominated by first5 reads healthy on every one of
        # those builds. Lane `book-grid-gameline-ledger-log`.
        "written_by_segment": {},
        "skipped_unchanged_by_segment": {},
        "truncated_build_cap": 0,
        # SPLIT, for the same reason `written_by_segment` is: a total cannot say
        # WHICH bet was lost. `records[:N]` keeps the FIRST N, so truncation is
        # systematic rather than random -- it falls on whatever sorts last, the
        # same shape as the MLB first5-vs-full skew that made a capped scorer
        # read healthy. If this cap ever binds again, this says on what.
        "truncated_build_cap_by_segment": {},
        "truncated_file_cap": 0,
        "enabled": True,
    }
    if not _enabled():
        coverage["enabled"] = False
        return coverage
    if not records:
        return coverage

    if len(records) > _MAX_RECORDS_PER_BUILD:
        dropped = records[_MAX_RECORDS_PER_BUILD:]
        coverage["truncated_build_cap"] = len(dropped)
        for rec in dropped:
            _bump_segment(coverage["truncated_build_cap_by_segment"], rec)
        records = records[:_MAX_RECORDS_PER_BUILD]

    try:
        previous = read_last_by_key(path)
        existing_lines = len(previous)
        to_write = []
        for rec in records:
            if _moved(previous.get(record_key(rec)), rec):
                to_write.append(rec)
            else:
                coverage["skipped_unchanged"] += 1
                _bump_segment(coverage["skipped_unchanged_by_segment"], rec)
        if existing_lines >= _MAX_RECORDS_PER_FILE:
            coverage["truncated_file_cap"] = len(to_write)
            return coverage
        path.parent.mkdir(parents=True, exist_ok=True)
        # BUILD STAMP (`SYNDICATE_BUILD_STAMP`, default off): which code + env wrote the row, so a grade can be
        # split at a load. Added to a COPY at write time; `_moved` never reads it. Lane fleet-ops-owner, 12-08.
        from syndicate.features.shared import build_stamp

        with path.open("a", encoding="utf-8") as handle:
            for rec in to_write:
                handle.write(json.dumps(build_stamp.apply(dict(rec)), separators=(",", ":"), default=str) + "\n")
        coverage["written"] = len(to_write)
        # Counted only AFTER the write returned, same as `written`, so the split
        # can never claim a row the file does not hold.
        for rec in to_write:
            _bump_segment(coverage["written_by_segment"], rec)
    except Exception as exc:
        # A ledger failure must never take down the board build. The board is
        # the product; this is instrumentation for a measurement that does not
        # exist yet.
        coverage["error"] = f"{type(exc).__name__}: {exc}"
    return coverage


def _implied_prob_from_american(american: Any) -> float | None:
    """American price -> implied probability. None for anything that is not one.

    LIFTED to module level 2026-09-09; it used to be nested inside
    `_devig_home_prob`. It closed over nothing, so the lift is behaviour-neutral
    -- and nested it was invisible to `scripts/probability_differential.py`,
    which is the point: an unregistered implementation of a concept that has 41
    of them cannot sit one indent below the tripwire's sweep. It is registered
    now, and differentially tested against all of the others.
    """
    try:
        odds = float(american)
    except (TypeError, ValueError):
        return None
    if odds == 0:
        return None
    return abs(odds) / (abs(odds) + 100.0) if odds < 0 else 100.0 / (odds + 100.0)


def _devig_home_prob(consensus: Any) -> float | None:
    """De-vig a two-sided American moneyline into P(home). None if it is not one.

    Deliberately the SAME arithmetic the pricer uses -- implied probabilities
    normalised by the overround -- so the measurement baseline and any future
    priced baseline cannot disagree about what "the market said".
    """
    if not isinstance(consensus, Mapping):
        return None

    implied = _implied_prob_from_american
    home, away = implied(consensus.get("home")), implied(consensus.get("away"))
    if home is None or away is None:
        return None
    total = home + away
    if total <= 0:
        return None
    fair = home / total
    # A de-vig that lands on a certainty is not a price, it is a settled market.
    return fair if 0.0 < fair < 1.0 else None


def _market_fair_prob(lg: Mapping[str, Any], row: Mapping[str, Any]) -> float | None:
    """The market's P(home) for this record -- priced value first, de-vig second.

    WHY THIS FALLBACK EXISTS, and why it is HERE and not in the projection.
    Measured 2026-09-06 on the NCAAF accuracy artifact, n=5 finalised games:

        model  brier 0.17494  mae 0.20333  n=5
        market brier null     mae null     n=0     <- NO BASELINE

    A model Brier with no market Brier beside it cannot answer the only question
    that matters -- does this beat the close -- so NCAAF's live probability was
    unmeasurable, not merely unmeasured. The cause: `price_moneyline` reads
    `projection.market_fair_prob_over`, which `ncaaf/game_projections.py` writes
    in its TOTALS branch and not its H2H branch, so `market_prob` came back None
    and the null propagated into every ledger record.

    THE OBVIOUS FIX IS THE WRONG ONE. Adding that field to the projection would
    also hand `price_moneyline` a market price, and NCAAF places zero orders
    today precisely because `portfolio_commit` refuses every row for
    `no_model_edge_pct`. Supplying it would let an UNGRADED model produce
    edges that clear that gate -- shipping money exposure to unblock a
    measurement.

    So the baseline is reconstructed HERE, on the ledger path, from the row's
    own `consensus`. Nothing in the pricing or ordering path reads this file:
    `build_records` feeds `live_gameline_score`, which computes Brier and MAE.
    Measurement gets the market number; the pricer does not.

    The priced value still WINS when present, so MLB/WNBA/soccer records are
    byte-identical and this cannot quietly re-baseline a sport that already had
    one.
    """
    priced = lg.get("market_prob")
    if priced is not None:
        return priced
    # h2h ONLY. `consensus` on a totals or spreads row is over/under or
    # home-cover pricing, and calling either P(home) would be scoring a
    # probability against an event it does not describe -- the exact defect
    # `_SCOREABLE_MARKETS` was added to stop.
    if str(row.get("market") or "").strip().lower() != "h2h":
        return None
    if str(row.get("segment") or "full").strip().lower() not in ("", "full"):
        return None
    return _devig_home_prob(row.get("consensus"))


def record_live_gamelines(grid: Any, *, sport: str, date_str: str,
                          generated_at: str | None = None) -> dict[str, Any]:
    """Entry point for the artifact builder. Never raises."""
    try:
        records = build_records(grid, sport=sport, date_str=date_str, generated_at=generated_at)
        return append_records(ledger_path(sport, date_str), records)
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}", "written": 0}

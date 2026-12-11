"""Every projection declares whether its model has ever been evaluated.

`#425` gap 1. `skill_note` was called in **exactly one of seven** projection
builders -- only `nfl_game_projections`. `soccer_projections`,
`wnba_game_projections`, `wnba_projections`, `prop_projections`,
`live_projection_join` and `game_board_contract` had none, so a board row from
those six carried a number with no statement of whether the model behind it
predicts anything at all. A consumer could not distinguish "measured and good"
from "never measured", because both looked like a bare number.

WHAT THIS DOES AND DOES NOT DO -- read this before assuming the models are fine.

It does NOT measure the six models. It converts SILENT absence into DECLARED
absence: `status: "unmeasured"` is now a first-class value that says, on the
row, that nothing is known about this model's accuracy.

It does not measure them because the data is not available. Measured on the
repo checkout 2026-08-14: soccer results **0 files**, MLB `feed_live` **1
date**, WNBA processed game-cards **4 files**. CLAUDE.md's standing warning
covers exactly this -- a backtest built on those "will look like it ran on
months of data and actually be running on whatever the narrowest family
happens to cover". Emitting `correlation: 0.31` from n=4 would be `#377`'s own
failure (an authoritative-looking number that means nothing) committed by the
work written to prevent it. An honest `unmeasured` beats a dishonest number.

HOW TO ACTUALLY MEASURE ONE, when someone has the data. NFL's numbers came from
`scripts/backtest_nfl_preseason_projection.py`: regenerate historical
projections in memory from the era's own inputs, join to real final scores, and
report correlation and MAE **against a constant baseline** -- the baseline is
what makes the number meaningful, since NFL's totals model at r=0.269 is
"barely better than predicting the historical mean". That harness is
NFL-specific by construction (it imports `shrunk_rating`, `team_rating`,
`load_pbp_plays`), so each sport needs its own. Write the result into a
constant like `nfl_preseason_calibration.MEASURED_SKILL` and have the producer
attach it itself; this module then stands aside automatically.

PAYLOAD DISCIPLINE. This block lands on EVERY projection row on EVERY sport.
`#374` records `gameMarkets.extraHitterProps` reaching 68% of the MLB live-lens
payload at 117 keys per record. So the unmeasured note is four small keys and
no prose -- the explanation lives in this docstring, not in two thousand rows.
"""

from __future__ import annotations

from typing import Any

from syndicate.features.shared import measured_market_skill

STATUS_MEASURED = "measured"
STATUS_UNMEASURED = "unmeasured"

# Deliberately terse. See PAYLOAD DISCIPLINE above -- this repeats per row.
_UNMEASURED_VERDICT = "model never backtested -- projection is unvalidated"


def unmeasured_note() -> dict[str, Any]:
    """The declared-absence block.

    `correlation: None` and `sample_games: 0` rather than omitting the keys, so
    a consumer reading `model_skill["correlation"]` gets an explicit null
    instead of a KeyError, and so measured and unmeasured blocks share one
    shape. A caller must never have to branch on which producer wrote it.
    """
    return {
        "status": STATUS_UNMEASURED,
        "correlation": None,
        "sample_games": 0,
        "verdict": _UNMEASURED_VERDICT,
    }


def normalize_existing_note(note: dict[str, Any]) -> dict[str, Any]:
    """Stamp `status: "measured"` onto a producer's own skill note.

    NFL's `skill_note` predates this module and carries richer, profile-aware
    content (`sample_games`, `seasons`, `correlation`, `verdict`). It is NOT
    rewritten -- only the discriminating key is added, so both shapes answer
    `model_skill["status"]` and nothing that was measured gets reworded by code
    that did not measure it.
    """
    if note.get("status"):
        return note
    note["status"] = STATUS_MEASURED
    return note


def live_skill_note(*, sport: Any, market: Any, segment: Any) -> dict[str, Any]:
    """The `model_skill` a projection carries once a LIVE model has priced it.

    `live_gameline_join._apply_verdict` copies the pregame projection and marks
    it `live_aware`. Before this, the copy kept the PREGAME note, so a live row
    described a different model's record (measured 2026-09-14, lane
    `accuracy-assessment-0914`: every MLB live game-line row inherited "model
    never backtested" while the live model had its own 176-game measurement).
    A pregame note is never correct on a live row, even a producer's own, so
    this REPLACES rather than fills: the live measurement if one exists, else
    the declared absence.
    """
    note = measured_market_skill.skill_note(
        sport=sport, market=market, segment=segment, phase=measured_market_skill.PHASE_LIVE
    )
    if note:
        return normalize_existing_note(note)
    return unmeasured_note()


def attach_projection_skill(grid: list, *, sport: str) -> dict[str, Any]:
    """Ensure every projection on the grid carries a `model_skill` block.

    Applied at the `attach_projections` wrapper -- the same choke point the
    degeneracy detector uses -- so it covers all seven sports, all 13 per-sport
    return sites, and any producer wired later, touching zero call sites
    (`#334`'s lesson).

    A producer that measured its own model keeps its note; this only fills the
    gap. Returns coverage counts so "every model on this board is unmeasured"
    is a number someone can read, rather than something they would have to
    notice.

    Between the two sits `measured_market_skill`: a market measured OUTSIDE its
    producer (2026-09-14 census: MLB and soccer game markets that had been
    measured still read "never backtested") gets that measurement instead of
    the declared absence. Keyed on the projection's own phase, so a pregame
    number never labels a live re-sim. `rows_with_measured_skill_from_registry`
    appears only when non-zero; it is how a census tells a producer's note from
    the table's.
    """
    measured = 0
    unmeasured = 0
    from_registry = 0
    for row in grid:
        if not isinstance(row, dict):
            continue
        projection = row.get("projection")
        if not isinstance(projection, dict):
            continue
        existing = projection.get("model_skill")
        if isinstance(existing, dict) and existing:
            projection["model_skill"] = normalize_existing_note(existing)
            measured += 1
            continue
        registry_note = measured_market_skill.skill_note(
            sport=sport,
            market=row.get("market"),
            segment=row.get("segment"),
            phase=measured_market_skill.projection_phase(projection),
        )
        if registry_note:
            projection["model_skill"] = normalize_existing_note(registry_note)
            measured += 1
            from_registry += 1
            continue
        projection["model_skill"] = unmeasured_note()
        unmeasured += 1

    if not (measured or unmeasured):
        return {}
    coverage = {
        "rows_with_measured_skill": measured,
        "rows_with_unmeasured_skill": unmeasured,
    }
    if from_registry:
        coverage["rows_with_measured_skill_from_registry"] = from_registry
    try:
        graded = attach_cell_grades(grid, sport=sport)
    except Exception:  # noqa: BLE001 -- a label read must never break the projection join
        graded = {"cell_grade_read": "failed"}
    coverage.update(graded)
    return coverage


# THE SHARED CELL GRADE ON THE SKILL LABEL (lane board-memory-owner, 2026-12-11). The registry above is hand-kept, so
# a cell the nightly scorecard has graded since (NHL SOG/assists/points; NFL yards) still read "never backtested".
# `cell_grades.grade_for` is the one per-cell grade every surface reads (evaluation; cautious merge, PROVEN_LOSES
# wins; None when there is no current grade). Gated like the slip, rail and sheets, on
# `SYNDICATE_CELL_GRADE_READERS` with `board=`:
#   off (absent)  nothing changes.
#   shadow        each graded row's note carries `grade` {cell, status, line}; status, verdict and verdict_class are
#                 untouched, so scoring and admission cannot move. Display/readback only.
#   on            additionally, a row whose note is still `unmeasured` takes the grade as its measurement: status
#                 `measured`, verdict = the grade's reason line, verdict_class from the grade. That feeds Layer 2's
#                 admission and the decision record, so `on` is a BETTING change and needs the user's yes.
# A producer's or the registry's own measurement is never overwritten; it only gains the `grade` block.
_GRADE_TO_VERDICT_CLASS = {
    "PROVEN_BEATS": measured_market_skill.VERDICT_BEATS,
    "PARITY": measured_market_skill.VERDICT_PARITY,
    "PROVEN_LOSES": measured_market_skill.VERDICT_LOSES,
}


def _cell_key_candidates(sport: str, row: dict, phase: str) -> list[str]:
    """Scorecard cell keys are sport|market|segment|phase with the SCORECARD's market names, which differ by sport
    (nfl "passing yards", nhl "sog", nba "player_assists"). Lowercased market, with `_alternate` stripped, covers all
    three forms the board carries."""
    market = str(row.get("market") or "").strip().lower()
    if market.endswith("_alternate"):
        market = market[: -len("_alternate")]
    segment = str(row.get("segment") or "full").strip().lower() or "full"
    if segment in {"full_game", "game"}:
        segment = "full"
    keys = [f"{sport}|{market}|{segment}|{phase}"]
    if sport == "nhl":
        try:
            from syndicate.features.nhl.prop_projections import market_code

            code = market_code(row.get("market"))
        except Exception:  # pragma: no cover
            code = None
        if code and code.lower() != market:
            keys.append(f"{sport}|{code.lower()}|{segment}|{phase}")
    return keys


def attach_cell_grades(grid: list, *, sport: str) -> dict[str, Any]:
    from syndicate.features.shared import cell_grades

    mode = cell_grades.reader_mode("board")
    if mode == "off":
        return {}
    doc = cell_grades.load_latest()
    if not doc:
        return {"cell_grade_mode": mode, "cell_grade_rows": 0, "cell_grade_doc": "absent_or_expired"}
    sport_k = str(sport or "").strip().lower()
    memo: dict[str, Any] = {}
    graded = relabelled = 0
    for row in grid:
        if not isinstance(row, dict):
            continue
        projection = row.get("projection")
        note = projection.get("model_skill") if isinstance(projection, dict) else None
        if not isinstance(note, dict):
            continue
        phase = measured_market_skill.projection_phase(projection)
        grade = None
        for key in _cell_key_candidates(sport_k, row, phase):
            if key not in memo:
                memo[key] = cell_grades.grade_for(key, doc=doc)
            if memo[key]:
                grade = memo[key]
                break
        if not grade:
            continue
        note = dict(note)
        note["grade"] = {"cell": grade.get("cell_key"), "status": grade.get("status"), "line": grade.get("line")}
        graded += 1
        verdict_class = _GRADE_TO_VERDICT_CLASS.get(str(grade.get("status")))
        if mode == "on" and note.get("status") == STATUS_UNMEASURED and verdict_class:
            note["status"] = STATUS_MEASURED
            note["verdict"] = grade.get("line")
            note["verdict_class"] = verdict_class
            note["basis"] = "cell_grades"
            relabelled += 1
        projection["model_skill"] = note
    return {"cell_grade_mode": mode, "cell_grade_rows": graded, "cell_grade_relabelled_rows": relabelled}

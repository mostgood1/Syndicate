"""One verdict per bet across surfaces: the cheat sheet's "Not a bet" / "Not proven yet" label, read by the board and Ask.

WHY (rule audit 2026-12-31, finding 2 / stage_surfaces C-4, C-11): the sheet labels a row "Not a bet" and gates nothing,
and the board and Ask showed the same row with no such words. This module does NOT hold a rule of its own. It calls the
sheet's own label functions (`cheat_sheets.*_trust_note`, `*_game_line_label`) on a row and returns the first note they
add, so the sheet stays the single source and the board and Ask show the same words for the same bet. Pregame game
lines only (the sheet labels those); props at any time (the sheet labels props by sport and market).

DISPLAY ONLY. Default OFF: `SYNDICATE_SURFACE_SHEET_VERDICT` must be on/1/true/yes. No row is added, dropped, re-ordered or
re-priced, and nothing that places a bet reads the field. Off = rows come back untouched (the same list object).
Not a betting change.
"""

from __future__ import annotations

import os
from typing import Any, Iterable, Mapping

SWITCH = "SYNDICATE_SURFACE_SHEET_VERDICT"
FIELD = "sheet_verdict"
NOT_A_BET = "not_a_bet"
NOT_PROVEN = "not_proven"


def enabled() -> bool:
    return str(os.environ.get(SWITCH) or "").strip().lower() in {"1", "true", "yes", "on"}


def _kind(text: str) -> str | None:
    head = text.strip().lower()
    if head.startswith("not a bet"):
        return NOT_A_BET
    if head.startswith("not proven"):
        return NOT_PROVEN
    return None


def _is_live(row: Mapping[str, Any]) -> bool:
    return bool(row.get("is_live")) or str(row.get("game_state") or "").strip().lower() == "live"


def verdict_for_row(row: Mapping[str, Any]) -> dict[str, str] | None:
    """`{"kind", "text"}` for a row the sheet labels, else None. Independent of the switch (the stamp checks it)."""
    from syndicate.features.shared import cheat_sheets as cs

    note = cs.ncaaf_prop_trust_note(row) or cs.nhl_prop_trust_note(row) or cs.nba_prop_trust_note(row)
    if not note and not _is_live(row):
        sport, market = row.get("sport"), row.get("market")
        check: dict[str, Any] = {"reasons": []}
        for label in (cs.nfl_total_label, cs.ncaaf_game_line_label, cs.nba_game_line_label, cs.nhl_game_line_label):
            reasons = list(label(sport, market, dict(check)).get("reasons") or [])
            if reasons:
                note = str(reasons[0])
                break
    kind = _kind(note) if note else None
    return {"kind": kind, "text": note} if kind and note else None


def stamp_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]] | Iterable[Mapping[str, Any]]:
    """Rows with a `sheet_verdict` field where the sheet has a verdict. Switch off = the input, untouched."""
    if not enabled():
        return rows
    out: list[dict[str, Any]] = []
    for row in rows:
        if isinstance(row, Mapping) and (v := verdict_for_row(row)):
            out.append({**row, FIELD: v})
        else:
            out.append(row)  # type: ignore[arg-type]
    return out

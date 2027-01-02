"""Where a "model" number really came from, and the one word to print for it (the "one brain" audit, display only; changes nothing that is served or bet).

WHY (audit `onebrain/08_market_number_shown_as_ours.md`, 2026-12-31): a number labelled Sim/Model/Proj can be the book's own line or its de-vigged price. Today
the NCAAB/WNCAAB board serves the consensus as the "model probability" (`college_game_projections._served`, margin weight defaults to 0.0), the NBA board
h2h equals the consensus to four decimals, and the /nba card's "Sim score" is the line when the sim payload is empty. The payloads mostly carry the facts
(`book_blend`, `book_blend_w`, `market_anchor`, `synthetic`), but no page reads them. This module reads them once.

ONE RULE: every number labelled ours carries a source, one of
    sim              our simulation, served as it is        -> "Ours"
    anchored         our simulation pulled toward the line   -> "Ours, leaning on the market"
    market_fallback  the book's number standing in for ours  -> "Market"        (never "Sim"/"Model"; no edge, cover% or Sim EV from it)
    none             nothing to show                         -> "No projection"
Nothing here chooses what is served, staked or ordered.
"""
from __future__ import annotations

from typing import Any, Mapping

SIM, ANCHORED, MARKET, NONE = "sim", "anchored", "market_fallback", "none"
SOURCES = (SIM, ANCHORED, MARKET, NONE)
LABELS = {SIM: "Ours", ANCHORED: "Ours, leaning on the market", MARKET: "Market", NONE: "No projection"}
ANCHOR_NOTE = "Ours, leaning on the market"


def _num(value: Any) -> float | None:
    try:
        return None if value is None or value == "" else float(value)
    except (TypeError, ValueError):
        return None


def classify(meta: Mapping[str, Any] | None, *, has_sim: bool | None = None) -> str:
    """The source of a model-labelled number from the stamp the producer already wrote. `has_sim` says whether the sim payload had a real score/probability."""
    if not isinstance(meta, Mapping):
        return NONE if not has_sim else SIM
    if has_sim is False and not meta.get("p_model_raw"):
        return NONE
    if meta.get("synthetic") is True or str(meta.get("source") or "").lower() in {"market_fallback", "market_implied", "market"}:
        return MARKET
    blend = str(meta.get("book_blend") or "")
    if blend == "period_totals_market":
        return MARKET
    if blend == "applied":
        weight = _num(meta.get("book_blend_w"))
        if weight is None:
            return ANCHORED
        if weight <= 0.0:
            return MARKET
        if weight >= 1.0:
            return SIM
        return ANCHORED
    if isinstance(meta.get("market_anchor"), Mapping) and meta["market_anchor"]:
        return ANCHORED
    return SIM if has_sim is not False else NONE


def label(source: str) -> str:
    return LABELS.get(source, LABELS[NONE])


def model_text(kind: str, source: str, value: Any) -> str | None:
    """The text to print for a number a page would call `kind` ("Sim score", "Model total", "Win %", ...). Returns None when it must not print as ours:
    a market_fallback or missing number is shown under its own label by the caller, never under `kind`."""
    if source in (SIM, ANCHORED) and value not in (None, ""):
        return f"{kind}: {value}" if source == SIM else f"{kind} ({ANCHOR_NOTE.lower()}): {value}"
    return None


def edge_allowed(source: str) -> bool:
    """A cover %, win-% edge or Sim EV may be computed only from a number that is ours."""
    return source in (SIM, ANCHORED)

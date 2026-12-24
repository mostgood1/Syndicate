"""One switch, read by every path that lets a model edge size, rank or select a bet.

`SYNDICATE_PORTFOLIO_MODEL_EDGE_OFF_CELLS=<sport:family,...>` (families prop/totals/spreads/h2h/other_game).
DEFAULT EMPTY: absent means OFF and every caller is byte-identical to before.
Lane decision-engine, 2026-12-24: graded reads found our pregame number adds nothing beyond the close for NFL, NHL,
NBA and NCAAF game lines (PRs 389, 393, 397, 402). A listed cell keeps its PRICE-DIFFERENCE picks (best book vs the
no-vig consensus) and loses only the model part:
  * sizing   (`portfolio_commit._sizing_model_edge`): the stake is sized on market fair, refused in play;
  * ranking  (`layer2_board` + `quote_enrichment._attach_board_score`): the score ranks on price EV, no sim term;
  * the Bet slip's model-based PREGAME rules (`bet_slip.evaluate`): the rule shows nothing for the cell.
Never a whole sport: cell by cell. An entry that does not parse is ignored.
"""
from __future__ import annotations

import os
from typing import Any, Mapping

ENV = "SYNDICATE_PORTFOLIO_MODEL_EDGE_OFF_CELLS"
FAMILIES = frozenset({"prop", "totals", "spreads", "h2h", "other_game"})


def off_cells() -> frozenset[tuple[str, str]]:
    raw = str(os.environ.get(ENV) or "").strip().lower()
    cells = set()
    for part in raw.split(","):
        sport, _, family = part.strip().partition(":")
        if sport and family in FAMILIES:
            cells.add((sport, family))
    return frozenset(cells)


def family_of(row: Mapping[str, Any]) -> str:
    if str(row.get("player_name") or row.get("player") or "").strip() or str(row.get("kind") or "").strip().lower() == "prop":
        return "prop"
    market = str(row.get("market") or "").strip().lower()
    if market.startswith("totals") or (market.startswith("alternate_totals") and "corner" not in market) or market == "total":
        return "totals"
    if market.startswith("spreads") or market.startswith("alternate_spreads") or market == "spread":
        return "spreads"
    if market.startswith("h2h"):
        return "h2h"
    return "other_game"


def is_off(row: Mapping[str, Any]) -> bool:
    cells = off_cells()
    return bool(cells) and (str(row.get("sport") or "").strip().lower(), family_of(row)) in cells

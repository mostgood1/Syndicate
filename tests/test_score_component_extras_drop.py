"""`board_score_components` extras dropped from the page payload, default off.

Lane board-memory-owner, 2026-12-09. Measured on the fleet's served board: the dict
is 1.93 MB over 5,106 ranked_all rows; the page reads six of its 14 keys.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from syndicate.blueprints import intelligence as intel

ENV = intel.SCORE_EXTRAS_DROP_ENV
READ_BY_PAGE = ("value_pct", "ev_component", "market_move_component", "sim_component",
                "book_confidence", "freshness_factor")


def _parts():
    return {
        "score": 1.2, "value_pct": 3.1, "ev_component": 2.0, "sim_component": 0.4, "sim_capped": False,
        "movement_component": 0.0, "movement_kind": None, "movement_term_enabled": False,
        "market_move_component": 0.1, "movement_capped": False, "book_confidence": 0.9,
        "freshness_factor": 1.0, "price_reliability": 1.0, "reliability_applied": True,
    }


def _board():
    parts = _parts()
    rows = [{"pick_id": f"p{i}", "board_score": 1.2, "board_score_components": parts} for i in range(3)]
    return {
        "ranked_all": rows,
        "top_opportunities": [dict(r) for r in rows],
        "board_contract": {"cards": [dict(r) for r in rows]},
    }


def _wire(v):
    return json.dumps(v, sort_keys=True)


def test_off_keeps_every_component(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    out = intel._drop_unconsumed_row_diagnostics(_board())
    assert out["ranked_all"][0]["board_score_components"] == _parts()
    assert "_dropped_score_component_fields" not in out


def test_on_keeps_exactly_what_the_page_reads(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    out = intel._drop_unconsumed_row_diagnostics(_board())
    for key in ("ranked_all", "top_opportunities"):
        assert set(out[key][0]["board_score_components"]) == set(READ_BY_PAGE)
    assert set(out["board_contract"]["cards"][0]["board_score_components"]) == set(READ_BY_PAGE)
    assert out["_dropped_score_component_fields"] == list(intel._UNCONSUMED_SCORE_COMPONENT_FIELDS)
    assert out["ranked_all"][0]["board_score"] == 1.2


def test_reachability_off_differs_from_on(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    off = _wire(intel._drop_unconsumed_row_diagnostics(_board()))
    monkeypatch.setenv(ENV, "1")
    on = _wire(intel._drop_unconsumed_row_diagnostics(_board()))
    assert off != on


def test_on_shares_one_stripped_dict_and_does_not_mutate_input(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    board = _board()
    before = copy.deepcopy(board)
    out = intel._drop_unconsumed_row_diagnostics(board)
    assert out["ranked_all"][0]["board_score_components"] is out["top_opportunities"][0]["board_score_components"]
    assert _wire(board) == _wire(before)


def test_the_page_reads_none_of_the_dropped_keys_and_all_of_the_kept_ones():
    root = Path(__file__).resolve().parents[1] / "syndicate"
    page = (root / "templates" / "intelligence.html").read_text(encoding="utf-8")
    static = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (root / "static").rglob("*.js"))
    for name in intel._UNCONSUMED_SCORE_COMPONENT_FIELDS:
        if name == "score":
            continue  # a common word; the page ranks by `board_score`, checked below
        assert name not in page and name not in static, f"{name} is dropped but the page reads it"
    assert "board_score_components).score" not in page and "parts.score" not in page and "scoreParts.score" not in page
    for name in READ_BY_PAGE:
        assert name in page

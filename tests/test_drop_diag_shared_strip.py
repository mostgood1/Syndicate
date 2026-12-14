"""`_drop_unconsumed_row_diagnostics` strips each shared object ONCE (lane board-memory-owner).

The lists share `quote` / `movement` dicts, and sometimes whole rows. The strip now
reuses one stripped copy per source object, which saves work and keeps the lists
sharing it for `encode_row_refs`. The bytes must not change: the same board with
nothing shared (a deep copy, so every memo misses) must serialise identically.
"""

from __future__ import annotations

import copy
import json

from syndicate.blueprints import intelligence as bi


def _row(i):
    return {
        "pick_id": f"p{i}",
        "market": "total",
        "market_key": "total" if i % 2 else "spread",
        "event_id": f"e{i}",
        "game_pk": f"e{i}",
        "display_name": "Over",
        "selection": "Over",
        "trace": {"a": [1, 2]},
        "rationale": "r",
        "quote": {"price": -110, "book_prices": {"dk": -110}, "fair_method": "m", "fair": 0.5},
        "movement": {"open": 1.0, "delta": None, "history": None, "previous_line": 2.0},
        "v": float(i),
    }


def _board():
    base = [_row(i) for i in range(30)]
    shared_row = base[0]
    return {
        "ranked_all": [dict(r) for r in base],
        "top_opportunities": [dict(r, pick="o") for r in base[:20]] + [shared_row],
        "recommendations": [shared_row],
        "top_live_opportunities": [dict(r) for r in base[:10]] + [{"pick_id": "plain", "v": 1}],
        "board_contract": {"cards": [dict(r) for r in base], "meta": 1},
    }


def _wire(value):
    return json.dumps(value, sort_keys=True)


def test_shared_objects_give_the_same_bytes_as_unshared():
    board = _board()
    assert _wire(bi._drop_unconsumed_row_diagnostics(board)) == _wire(
        bi._drop_unconsumed_row_diagnostics(copy.deepcopy(board))
    )


def test_a_shared_quote_is_stripped_once_and_stays_shared():
    out = bi._drop_unconsumed_row_diagnostics(_board())
    ranked, top, cards = out["ranked_all"], out["top_opportunities"], out["board_contract"]["cards"]
    assert ranked[3]["quote"] is top[3]["quote"] is cards[3]["quote"]
    assert ranked[3]["movement"] is cards[3]["movement"]
    assert "book_prices" not in ranked[3]["quote"] and "delta" not in ranked[3]["movement"]
    assert out["recommendations"][0] is out["top_opportunities"][-1]
    assert "trace" not in out["recommendations"][0]


def test_input_is_not_mutated():
    board = _board()
    before = _wire(board)
    bi._drop_unconsumed_row_diagnostics(board)
    assert _wire(board) == before

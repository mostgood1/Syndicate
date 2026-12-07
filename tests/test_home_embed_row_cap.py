"""`SYNDICATE_HOME_EMBED_ROW_CAP`: the HTML embed carries the head of the ranking only; default off."""
from __future__ import annotations

import json

from syndicate.blueprints import intelligence as intel


def _board(n: int) -> dict:
    rows = [{"pick_id": f"p{i}", "market": "totals", "line": 1.5 + i} for i in range(n)]
    return {"ranked_all": rows, "top_opportunities": rows[:4], "recommendations": rows[:4],
            "response_hash": "abc123", "version": 7}


def test_off_by_default_and_on_caps(monkeypatch):
    monkeypatch.delenv("SYNDICATE_HOME_EMBED_ROW_CAP", raising=False)
    off = intel._slim_embedded_board_payload(_board(10))
    assert len(off["ranked_all"]) == 10 and off["response_hash"] == "abc123" and "_embed_row_cap" not in off

    monkeypatch.setenv("SYNDICATE_HOME_EMBED_ROW_CAP", "3")
    on = intel._slim_embedded_board_payload(_board(10))
    assert off != on
    assert [r["pick_id"] for r in on["ranked_all"]] == ["p0", "p1", "p2"]
    assert on["_embed_row_cap"] == {"kept": 3, "of": 10}
    # the page's first query must never come back "unchanged" against a partial board
    assert on["response_hash"] == ""
    refs = on.get("_embed_row_refs", {}).get("top_opportunities")
    if refs is not None:
        assert refs["ids"] == ["p0", "p1", "p2"]
    json.dumps(on)


def test_junk_or_small_board_is_untouched(monkeypatch):
    for value in ("", "0", "junk", "-5"):
        monkeypatch.setenv("SYNDICATE_HOME_EMBED_ROW_CAP", value)
        assert len(intel._slim_embedded_board_payload(_board(10))["ranked_all"]) == 10
    monkeypatch.setenv("SYNDICATE_HOME_EMBED_ROW_CAP", "50")
    out = intel._slim_embedded_board_payload(_board(10))
    assert len(out["ranked_all"]) == 10 and out["response_hash"] == "abc123"

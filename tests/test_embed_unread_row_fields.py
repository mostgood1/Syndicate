"""The board page's HTML embed drops row fields no page reads (lane surface-consistency-oversight, 2026-12-02).

The proof is re-run here on every test run: if any template or `syndicate/static` script starts naming one of
these fields, in any form (`.x`, `["x"]`, a string literal, a bare word), this fails before a card goes blank.
"""
from __future__ import annotations

import re
from pathlib import Path

from syndicate.blueprints import intelligence as intel

ROOT = Path(__file__).resolve().parents[1]


def _page_sources() -> str:
    paths = list((ROOT / "syndicate" / "templates").rglob("*.html"))
    paths += list((ROOT / "syndicate" / "static").rglob("*.js"))
    assert any(p.name == "intelligence.html" for p in paths)
    return "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in paths)


def test_no_page_reads_any_dropped_field():
    src = _page_sources()
    named = [f for f in intel._EMBED_UNREAD_ROW_FIELDS if re.search(r"\b" + re.escape(f) + r"\b", src)]
    assert named == [], f"a page now reads {named}: take them off _EMBED_UNREAD_ROW_FIELDS"


def test_the_page_does_not_walk_rows_generically():
    """A field can be used without being named: Object.keys/entries, JSON.stringify or a spread of a row."""
    html = (ROOT / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")
    generic = re.findall(r"(?:Object\.(?:keys|entries|values)|JSON\.stringify)\(\s*(?:item|row|card|pick|opp|r)\s*\)"
                         r"|\{\s*\.\.\.(?:item|row|card|pick|opp)\s*[,}]", html)
    assert generic == []


def _rows():
    return [{"pick_id": "a", "sport": "nba", "suggested_reasons": ["x"], "movement_summary": "s", "quote": {"p": 1}},
            {"pick_id": "b", "sport": "nhl", "market": "h2h"}]


def test_off_vs_on_the_embed_drops_them_and_says_so():
    shared = _rows()
    payload = {"ranked_all": shared, "top_live_opportunities": [dict(shared[0])], "other": [dict(shared[0])]}
    out = intel._drop_embed_unread_row_fields(payload)

    assert "suggested_reasons" not in out["ranked_all"][0] and "movement_summary" not in out["ranked_all"][0]
    assert out["ranked_all"][0]["quote"] == {"p": 1} and out["ranked_all"][1] == shared[1]
    assert "suggested_reasons" not in out["top_live_opportunities"][0]
    assert "suggested_reasons" in out["other"][0], "only the named lists are touched"
    assert out["_embed_dropped_row_fields"] == list(intel._EMBED_UNREAD_ROW_FIELDS)
    # Never mutates the caller's rows (they can be shared with cached state).
    assert shared[0]["suggested_reasons"] == ["x"] and "suggested_reasons" in payload["ranked_all"][0]


def test_nothing_to_drop_declares_nothing():
    out = intel._drop_embed_unread_row_fields({"ranked_all": [{"pick_id": "b"}]})
    assert "_embed_dropped_row_fields" not in out


def test_the_embed_slimmer_applies_it_and_the_api_path_does_not():
    rows = _rows()
    embed = intel._slim_embedded_board_payload({"ranked_all": rows})
    assert all("suggested_reasons" not in r for r in embed["ranked_all"])
    api = intel._drop_unconsumed_row_diagnostics({"ranked_all": _rows()})
    assert api["ranked_all"][0]["suggested_reasons"] == ["x"]

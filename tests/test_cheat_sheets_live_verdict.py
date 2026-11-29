"""#861 step 3b on the cheat sheets: each Syndicate pick carries the live buyer's verdict (`live_verdict`), and the
page draws it as a chip that never reaches a graphic."""
from __future__ import annotations

from pathlib import Path

import pytest

from syndicate.features.shared import cheat_sheets as cs
from syndicate.features.shared import live_verdict

DAY = "2026-11-29"


def _doc(lines, generated_at="2026-11-29T19:07:42Z"):
    return {"schema": live_verdict.SCHEMA, "selected_date": DAY, "generated_at": generated_at,
            "venue_order": ["kalshi", "polymarket"], "lines": lines}


_BOUGHT = {"state": "bought", "suggested": True,
           "venues": {"kalshi": {"state": "bought", "price": -117}, "polymarket": {"state": "not_bought",
                                                                                   "stage": "not_suggested",
                                                                                   "reason": "not_a_suggested_pick"}}}


def _sheet(picks):
    return {"sport": "nfl", "date": DAY, "rows": [], "games": [], "section_rules": 5, "picks": picks}


def _pick(pick_id, on_board=True):
    return {"pick_id": pick_id, "kind": "prop", "event_id": "e1", "display_name": "Tre Tucker", "market": "player_receptions",
            "side": "under", "line": 2.5, "price": -117, "on_board": on_board}


@pytest.fixture
def docs(monkeypatch):
    """The verdict documents by date, read through `live_verdict.read_live_verdict` (the store in production)."""
    by_day: dict[str, dict] = {}
    monkeypatch.setattr(live_verdict, "read_live_verdict", lambda day, reader=None: by_day.get(str(day)[:10]))
    return by_day


def test_each_pick_carries_the_buyers_tag_from_its_own_day(docs):
    docs[DAY] = _doc({"l2_bought": _BOUGHT})
    out = cs.page_payload([_sheet([_pick("l2_bought"), _pick("l2_new")])])["nfl"]["picks"]
    bought, new = out
    assert bought["live_verdict"]["state"] == "bought"
    assert bought["live_verdict"]["label"] == "Live buyer: bought"
    # a Suggested pick the buyer has not judged yet: pending, never silently untagged
    assert new["live_verdict"]["state"] == "pending"


def test_a_neighbouring_days_document_holds_a_pick_from_that_shortlist(docs):
    docs["2026-11-28"] = _doc({"l2_late": _BOUGHT}, generated_at="2026-11-29T05:00:00Z")
    out = cs.page_payload([_sheet([_pick("l2_late")])])["nfl"]["picks"]
    assert out[0]["live_verdict"]["state"] == "bought"


def test_a_pick_the_board_dropped_is_not_shown_as_pending(docs):
    docs[DAY] = _doc({})
    out = cs.page_payload([_sheet([_pick("l2_gone", on_board=False)])])["nfl"]["picks"]
    assert "live_verdict" not in out[0]


def test_no_document_means_no_tag_and_a_failing_read_never_breaks_the_page(docs, monkeypatch):
    out = cs.page_payload([_sheet([_pick("l2_x")])])["nfl"]["picks"]
    assert "live_verdict" not in out[0]

    def boom(day, reader=None):
        raise RuntimeError("store down")

    monkeypatch.setattr(live_verdict, "read_live_verdict", boom)
    out = cs.page_payload([_sheet([_pick("l2_x")])])["nfl"]["picks"]
    assert out[0]["pick_id"] == "l2_x" and "live_verdict" not in out[0]


def test_the_stamp_does_not_touch_the_stored_sheet(docs):
    docs[DAY] = _doc({"l2_bought": _BOUGHT})
    sheet = _sheet([_pick("l2_bought")])
    cs.page_payload([sheet])
    assert "live_verdict" not in sheet["picks"][0]


def test_pick_row_draws_the_chip_and_keeps_it_off_graphics():
    html = (Path(cs.__file__).resolve().parents[2] / "templates" / "cheat_sheets.html").read_text(encoding="utf-8")
    body = html[html.index("function pickRow(p, i) {"):]
    body = body[:body.index("\n}")]
    assert "p.live_verdict" in body
    assert "no-export" in body.split("const buyer")[1].split(";")[0]
    assert "${buyer}" in body

"""One bet, one verdict: the board and Ask show the cheat sheet's own "Not a bet" / "Not proven yet" words (display only)."""
from __future__ import annotations

import pytest

from syndicate.features.shared import cheat_sheets as cs
from syndicate.features.shared import surface_verdict as sv

# (row, expected kind, the sheet's own text for it)
CASES = [
    ({"sport": "nhl", "market": "sog"}, sv.NOT_A_BET, cs.NHL_PROP_TRUST_NOTE),
    ({"sport": "nhl", "market": "assists"}, sv.NOT_PROVEN, cs.NHL_PROP_UNPROVEN_NOTE),
    ({"sport": "ncaaf", "market": "rushing yards"}, sv.NOT_A_BET, cs.NCAAF_PROP_TRUST_NOTE),
    ({"sport": "nfl", "market": "totals"}, sv.NOT_A_BET, cs.NFL_TOTAL_TRUST_NOTE),
    ({"sport": "nfl", "market": "spreads"}, sv.NOT_PROVEN, cs.NFL_LINE_UNPROVEN_NOTE),
    ({"sport": "ncaaf", "market": "h2h"}, sv.NOT_A_BET, cs.NCAAF_GAME_LINE_TRUST_NOTE),
    ({"sport": "nba", "market": "totals"}, sv.NOT_PROVEN, cs.NBA_GAME_LINE_UNPROVEN_NOTE),
    ({"sport": "nhl", "market": "h2h"}, sv.NOT_PROVEN, cs.NHL_GAME_LINE_UNPROVEN_NOTE),
]


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    for k in (sv.SWITCH, cs.NHL_PROP_LABEL_ENV, cs.NCAAF_PROP_LABEL_ENV, cs.NBA_PROP_LABEL_ENV,
              cs.NFL_TOTAL_LABEL_ENV, cs.NCAAF_GAME_LINE_LABEL_ENV, cs.NBA_GAME_LINE_LABEL_ENV,
              cs.NHL_GAME_LINE_LABEL_ENV):
        monkeypatch.delenv(k, raising=False)


def test_off_is_inert_same_object():
    rows = [dict(r) for r, _, _ in CASES]
    assert sv.stamp_rows(rows) is rows
    assert all(sv.FIELD not in r for r in rows)


@pytest.mark.parametrize("row,kind,text", CASES)
def test_verdict_is_the_sheets_own_words(row, kind, text):
    got = sv.verdict_for_row(row)
    assert got == {"kind": kind, "text": text}


@pytest.mark.parametrize("row,kind,text", CASES)
def test_reachability_off_differs_from_on(monkeypatch, row, kind, text):
    rows = [dict(row)]
    assert sv.FIELD not in sv.stamp_rows(rows)[0]
    monkeypatch.setenv(sv.SWITCH, "on")
    out = sv.stamp_rows(rows)
    assert out[0][sv.FIELD]["text"] == text
    assert sv.FIELD not in rows[0]  # input rows are never mutated


def test_on_adds_only_the_field(monkeypatch):
    monkeypatch.setenv(sv.SWITCH, "on")
    rows = [{"sport": "nhl", "market": "sog", "ev_pct": 3.1, "suggested": True}, {"sport": "mlb", "market": "totals"}]
    out = sv.stamp_rows(rows)
    assert len(out) == 2
    assert {k: v for k, v in out[0].items() if k != sv.FIELD} == rows[0]
    assert out[1] == rows[1]


def test_live_game_line_not_labelled_like_the_sheet(monkeypatch):
    # the sheet labels pregame game lines only
    assert sv.verdict_for_row({"sport": "nfl", "market": "totals", "is_live": True}) is None
    assert sv.verdict_for_row({"sport": "nhl", "market": "sog", "is_live": True}) is not None  # props labelled by market


def test_sheet_off_switch_removes_the_verdict_everywhere(monkeypatch):
    monkeypatch.setenv(cs.NHL_PROP_LABEL_ENV, "off")
    assert sv.verdict_for_row({"sport": "nhl", "market": "sog"}) is None


@pytest.mark.parametrize("row,kind,text", CASES)
def test_every_surface_reads_the_same_verdict(monkeypatch, row, kind, text):
    """Sheet check, board shortlist stamp and Ask recommendation carry the same words for the same bet."""
    from syndicate.blueprints import ask_the_syndicate_adapter as ask

    monkeypatch.setenv(sv.SWITCH, "on")
    board_row = sv.stamp_rows([dict(row)])[0]
    assert board_row[sv.FIELD]["text"] == text
    sheet_check = cs.ncaaf_game_line_label(row["sport"], row["market"], cs.nba_game_line_label(
        row["sport"], row["market"], cs.nhl_game_line_label(
            row["sport"], row["market"], cs.nfl_total_label(row["sport"], row["market"], {"reasons": []}))))
    sheet_text = (sheet_check.get("reasons") or [cs.nhl_prop_trust_note(row) or cs.ncaaf_prop_trust_note(row)])[0]
    assert sheet_text == text
    prose = ask._reason_sentences(board_row, {}, {}, model_pct=None, market_pct=None, edge_pct=None)
    assert prose and prose.startswith(text)

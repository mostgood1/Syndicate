"""Ask cites today's cheat-sheet bets and each section's record (`SYNDICATE_ASK_CHEAT_SHEET_EVIDENCE`, absent = off).

User 2026-12-08: "we need to do a better job of unifying the app instead of siloing". Ask answered "best bets today"
from the board alone while the sheets' own picks and their graded record sat one directory over. These tests run on a
SYNTHETIC data root so that a deleted reader cannot pass by standing down on an empty checkout.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from syndicate.blueprints import ask_the_syndicate_data as asd

DAY = "2026-12-08"


def _write(root: Path) -> None:
    sheets = root / "cheatsheets"
    (sheets / "nba").mkdir(parents=True)
    (sheets / "scorecard").mkdir()
    rows = [
        {"player": "Jrue Holiday", "market": "player_assists", "side": "under", "line": 5.5,
         "check": {"price": -110, "book": "betmgm", "ev_market": 3.2}},
        {"player": "Nobody", "market": "player_points", "side": "over", "line": 10.5, "check": {"price": -110}},
    ]
    sheet = {
        "sport": "nba", "date": DAY, "generated_at": "2026-12-08T15:00:00+00:00",
        "picks_refreshed_at": "2026-12-08T16:00:00+00:00",
        "rows": rows, "sections": {"value": [0], "every_prop": [0, 1]},
        "picks": [
            {"display_name": "Onyeka Okongwu", "market": "player_rebounds_assists", "side": "over", "line": 9.5,
             "price": -112, "book": "betrivers", "ev_pct": 4.99, "label": "SYNDICATE PICK"},
            {"display_name": "Low Edge", "market": "player_points", "side": "under", "line": 20.5,
             "price": 105, "book": "draftkings", "ev_pct": 2.1, "label": "PRICE PLAY"},
        ],
        "section_records": {
            "value": {"n": 798, "w": 381, "l": 417, "units": -11.23, "roi_pct": -1.4,
                      "recent": {"n": 156, "roi_pct": 6.3, "days": 14}},
            "consistency": {"n": 922, "w": 470, "l": 452, "roi_pct": -2.9},
        },
    }
    (sheets / "nba" / f"{DAY}.json").write_text(json.dumps(sheet), encoding="utf-8")
    scorecard = {"close_by_sport": [
        {"section": "value", "sport": "nba", "rules": 1, "ev_close_pct": 3.45, "verdict": "old rules"},
        {"section": "value", "sport": "nba", "rules": 9, "ev_close_pct": 3.42, "verdict": "reading (36 bets)"},
        {"section": "value", "sport": "nhl", "rules": 9, "ev_close_pct": 2.0, "verdict": "other sport"},
    ]}
    (sheets / "scorecard" / "latest.json").write_text(json.dumps(scorecard), encoding="utf-8")


@pytest.fixture
def root(tmp_path, monkeypatch):
    _write(tmp_path)
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    return tmp_path


CTX = {"sport": "nba", "selected_date": DAY}


def test_off_by_default_returns_nothing(root, monkeypatch):
    monkeypatch.delenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, raising=False)
    assert asd._cheat_sheet_evidence("best bets today", dict(CTX)) is None


def test_on_differs_from_off_and_cites_picks_value_and_records(root, monkeypatch):
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "on")
    out = asd._cheat_sheet_evidence("best bets today", dict(CTX))
    assert out is not None
    bets, records = out["tables"]
    bet_text = [r[2] for r in bets["rows"]]
    # picks in EV order, then the value section's rows
    assert bet_text[0].startswith("Onyeka Okongwu Over 9.5")
    assert [r[1] for r in bets["rows"]] == ["Syndicate pick", "Price play", "Value at the best price"]
    assert bets["rows"][2][3] == "-110 (BetMGM)"
    # only the sections the record or scorecard holds; the close comes from the NEWEST rules for THIS sport
    value = [r for r in records["rows"] if r[1] == "Value at the best price"]
    assert value == [["NBA", "Value at the best price", "381-417", "-1.4", "6.3", "3.42", "reading (36 bets)"]]
    assert out["evidence"]["sports"]["nba"]["picks"] == 2
    assert out["as_of"] == "2026-12-08T16:00:00+00:00"


def test_not_a_picks_question_stands_down(root, monkeypatch):
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "on")
    assert asd._cheat_sheet_evidence("how many rebounds does jokic average", dict(CTX)) is None


def test_a_board_row_question_stands_down(root, monkeypatch):
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "on")
    assert asd._cheat_sheet_evidence("best bets today", {**CTX, "board_row": {"sport": "nba"}}) is None


def test_no_sport_reads_every_sport_with_a_sheet_today(root, monkeypatch):
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "on")
    out = asd._cheat_sheet_evidence("cheat sheet picks", {"selected_date": DAY})
    assert out is not None and set(out["evidence"]["sports"]) == {"nba"}


def test_no_sheet_for_the_day_stands_down(root, monkeypatch):
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "on")
    assert asd._cheat_sheet_evidence("best bets", {"sport": "nba", "selected_date": "2026-12-09"}) is None


def test_listed_for_every_sport_only_when_on(root, monkeypatch):
    monkeypatch.delenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, raising=False)
    for sport in ("nba", "nhl", "nfl", "soccer", "ncaab", ""):
        assert asd._cheat_sheet_evidence not in asd._fetchers_for_sport(sport, "best bets today")
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "on")
    for sport in ("nba", "nhl", "nfl", "soccer", "ncaab", ""):
        assert asd._cheat_sheet_evidence in asd._fetchers_for_sport(sport, "best bets today")


def test_reaches_collect_focused_evidence(root, monkeypatch):
    """off != on through the entry point, not only the fetcher."""
    monkeypatch.delenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, raising=False)
    off = asd.collect_focused_evidence("best bets today", dict(CTX)) or {"tables": []}
    monkeypatch.setenv(asd._ASK_CHEAT_SHEET_EVIDENCE_ENV, "1")
    on = asd.collect_focused_evidence("best bets today", dict(CTX)) or {"tables": []}
    titles = lambda o: [t.get("title", "") for t in o["tables"]]
    assert not any(t.startswith("Cheat sheet") for t in titles(off))
    assert any(t.startswith("Cheat sheet — featured bets") for t in titles(on))

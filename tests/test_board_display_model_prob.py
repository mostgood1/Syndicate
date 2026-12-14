"""SYNDICATE_BOARD_DISPLAY_MODEL_PROB (2026-12-10): a projection's display-only number reaches the page's Sim cell,
in the row's own side, under a name nothing prices -- never as `model_probability` / `confidence`."""

from __future__ import annotations

from pathlib import Path

import pytest

from syndicate.features.shared.layer2_board import _layer2_board_columns

ENV = "SYNDICATE_BOARD_DISPLAY_MODEL_PROB"
QUOTE = {"price": -110, "bookmaker": "fanduel", "fair_probability": 0.5, "books_quoting": 2}
SCORE = {"score": 1.0}


def _total(side):
    projection = {"side": "over", "projected": 1.9, "display_prob_over": 0.62, "model_prob_over": None,
                  "basis": "hockeysim_period_total_distribution"}
    return {"sport": "nhl", "event_id": "e1", "market": "totals", "segment": "p1", "side": side, "line": 1.5,
            "home_team": "Boston Bruins", "away_team": "Toronto Maple Leafs", "projection": projection}


def _h2h(side):
    projection = {"side": "Boston Bruins", "projected": None, "display_prob_over": 0.58, "period_tie_prob": 0.31,
                  "basis": "hockeysim_period_margin_tie_refunded"}
    return {"sport": "nhl", "event_id": "e1", "market": "h2h", "segment": "p2", "side": side,
            "home_team": "Boston Bruins", "away_team": "Toronto Maple Leafs", "projection": projection}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)


def test_off_publishes_nothing_new():
    cols = _layer2_board_columns(_total("over"), QUOTE, SCORE)
    assert "display_model_probability" not in cols
    assert "model_probability" not in cols and "confidence" not in cols


@pytest.mark.parametrize("side,want", [("over", 0.62), ("under", 0.38)])
def test_on_totals_in_the_rows_own_side(monkeypatch, side, want):
    monkeypatch.setenv(ENV, "1")
    cols = _layer2_board_columns(_total(side), QUOTE, SCORE)
    assert cols["display_model_probability"] == pytest.approx(want)
    assert cols["display_model_basis"] == "hockeysim_period_total_distribution"
    # display only: nothing that prices, ranks or sizes gets the number
    assert "model_probability" not in cols and "confidence" not in cols


@pytest.mark.parametrize("side,want", [("home", 0.58), ("away", 0.42)])
def test_on_period_moneyline_both_sides(monkeypatch, side, want):
    monkeypatch.setenv(ENV, "on")
    cols = _layer2_board_columns(_h2h(side), QUOTE, SCORE)
    assert cols["display_model_probability"] == pytest.approx(want)
    assert "model_probability" not in cols


def test_a_priced_model_number_wins_and_no_display_field(monkeypatch):
    monkeypatch.setenv(ENV, "1")
    row = _total("over")
    row["projection"] = {**row["projection"], "model_prob_over": 0.55}
    cols = _layer2_board_columns(row, QUOTE, SCORE)
    assert cols["model_probability"] == pytest.approx(0.55)
    assert "display_model_probability" not in cols


def test_the_sim_cell_marks_it_unmeasured_and_keeps_confidence_null():
    src = (Path(__file__).resolve().parents[1] / "syndicate/templates/intelligence.html").read_text(encoding="utf-8")
    i = src.index("numeric(item.display_model_probability)")
    block = src[i - 200: i + 900]
    assert "shown === null" in block and "unmeasured" in block

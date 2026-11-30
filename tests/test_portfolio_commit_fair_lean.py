"""The fair's measured side lean: a per-line calibration of NFL player-prop fairs on MARKET-ONLY rows.

Lane `fair-price-v2` `[2026-11-29, user "Yes, build it"; loan "Take the loan (Recommended)"]`. Pre-registered in
`.syndicate/findings_2026-11-29_nfl_prop_fair_lean_preregistration.md` (section 3 lists these tests). A row in
scope is priced on `sigmoid(logit(f) + s * LAMBDA)`, s = +1 over / -1 under, LAMBDA frozen at -0.141. Every line
is still decided on its own EV: a big enough over edge is still admitted. Off unless
`SYNDICATE_PORTFOLIO_FAIR_LEAN` names a cell.
"""
from __future__ import annotations

import math

import pytest

from syndicate.features.shared import portfolio_commit as pc

LEAN_ENV = "SYNDICATE_PORTFOLIO_FAIR_LEAN"
FAIR_ENV = "SYNDICATE_PORTFOLIO_MARKET_FAIR_SPORTS"
NOISE_ENV = "SYNDICATE_PORTFOLIO_FAIR_NOISE_PP"
LAMBDA = -0.141


def _row(**over):
    row = {
        "sport": "nfl", "venue": "kalshi", "event_id": "evt-nfl-1", "kind": "prop", "market": "Receptions",
        "segment": "full", "player_name": "Test Receiver", "home_team": "Detroit Lions",
        "away_team": "Chicago Bears", "side": "over", "line": 3.5, "market_state": "pregame",
        "commence_time": "2026-12-06T18:00:00Z",
        "quote": {"bookmaker": "kalshi", "price": -110, "books_quoting": 9, "fair_method": "consensus"},
        "ev_pct": 4.5, "score": {"score": 50.0, "price_reliability": 1.0},
    }
    quote = over.pop("quote", None)
    row.update(over)
    if quote is not None:
        row["quote"] = {**row["quote"], **quote}
    return row


def _sig(x):
    return 1.0 / (1.0 + math.exp(-x))


def _fair(row):
    profit = 100 / 110
    return (row["ev_pct"] / 100 + 1) / (profit + 1)


def _expected_shift(row, side_sign):
    f = _fair(row)
    return _sig(math.log(f / (1 - f)) + side_sign * LAMBDA) - f


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv(FAIR_ENV, "nfl")
    monkeypatch.delenv(LEAN_ENV, raising=False)
    monkeypatch.delenv(NOISE_ENV, raising=False)


def test_the_frozen_cell_is_the_pre_registered_one():
    assert pc.FAIR_LEAN_CELLS == {"nfl_props": ("nfl", -0.141)}


def test_off_is_the_old_derivation_bit_for_bit():
    """Flag absent: the market-only Kelly probability is the fair less its noise, and no new provenance key."""
    row = _row()
    inputs, reason, prov = pc.sizing_inputs_with_provenance(row)
    assert reason is None
    profit = 100 / 110
    expected = ((4.5 - 5.0 / math.sqrt(9)) / 100 + 1) / (profit + 1)
    assert inputs.model_probability == pytest.approx(expected, rel=1e-12)
    assert "fair_lean_pct" not in prov
    assert pc._fair_lean_shift(row) == 0.0 and pc._fair_lean_ev_pct(row) == 0.0


def test_reachability_on_ne_off_for_an_over_and_its_under(monkeypatch):
    off_over = pc.sizing_inputs_with_provenance(_row())[0]
    off_under = pc.sizing_inputs_with_provenance(_row(side="under"))[0]
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    on_over, _, prov_over = pc.sizing_inputs_with_provenance(_row())
    on_under, _, prov_under = pc.sizing_inputs_with_provenance(_row(side="under"))
    assert on_over.model_probability == pytest.approx(off_over.model_probability + _expected_shift(_row(), +1))
    assert on_under.model_probability == pytest.approx(off_under.model_probability + _expected_shift(_row(), -1))
    assert on_over.model_probability < off_over.model_probability
    assert on_under.model_probability > off_under.model_probability
    assert on_over.market_fair_probability == off_over.market_fair_probability     # the raw fair is kept
    dec = 1 + 100 / 110
    assert prov_over["fair_lean_pct"] == pytest.approx(round(_expected_shift(_row(), +1) * dec * 100, 4))
    assert prov_under["fair_lean_pct"] > 0 > prov_over["fair_lean_pct"]


def test_the_ev_points_match_the_calibrated_fair(monkeypatch):
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    dec = 1 + 100 / 110
    assert pc._fair_lean_ev_pct(_row()) == pytest.approx(_expected_shift(_row(), +1) * dec * 100)
    assert pc._fair_lean_ev_pct(_row(side="under")) == pytest.approx(_expected_shift(_row(), -1) * dec * 100)
    assert pc._fair_lean_ev_pct(_row()) == pytest.approx(-6.6, abs=0.2)      # at -110, f 0.547: about -6.6 EV pts


@pytest.mark.parametrize("row", [
    _row(kind="game", market="totals", player_name=None),                          # a game line
    _row(market="Anytime TD", side="yes"),                                          # a yes/no market
    _row(quote={"fair_method": "one_sided_fair"}),                                  # a one-sided fair
    _row(quote={"fair_method": None}),                                              # an unknown fair method
    _row(model_edge_pct=3.0),                                                       # a model-backed row
    _row(commence_time="2027-01-20T21:00:00Z"),                                     # the postseason
    _row(commence_time=None),                                                       # an unknown date
    _row(sport="nba", market="Points"),                                             # another sport
], ids=["game_line", "yes_no", "one_sided", "no_method", "model_backed", "postseason", "no_date", "nba"])
def test_rows_out_of_scope_are_unchanged_with_the_flag_on(monkeypatch, row):
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    assert pc._fair_lean_shift(row) == 0.0
    assert pc._fair_lean_ev_pct(row) == 0.0


def test_a_central_date_decides_the_phase(monkeypatch):
    """Sunday night 01-10 CST is 01-11 UTC: still the regular season by the Central calendar."""
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    assert pc._fair_lean_shift(_row(commence_time="2027-01-11T01:20:00Z")) == pytest.approx(LAMBDA)
    assert pc._fair_lean_shift(_row(side="under", commence_time="2027-01-11T01:20:00Z")) == pytest.approx(-LAMBDA)


@pytest.mark.parametrize("value", ["yes", "1", "true", "nfl", "NFL_PROPS_V2", "garbage", " , "])
def test_an_unknown_value_is_off(monkeypatch, value):
    monkeypatch.setenv(LEAN_ENV, value)
    assert pc._fair_lean_cells_enabled() == frozenset()
    assert pc._fair_lean_shift(_row()) == 0.0


def test_the_cell_name_is_case_and_space_insensitive(monkeypatch):
    monkeypatch.setenv(LEAN_ENV, " NFL_Props ")
    assert pc._fair_lean_cells_enabled() == frozenset({"nfl_props"})


def _commit(rows, monkeypatch):
    monkeypatch.setattr(pc, "refuse_if_compute_in_request_path", lambda *_: None)
    return pc.commit_portfolio(rows, selected_date="2026-12-06")


def test_commit_portfolio_refuses_a_thin_over_by_name_and_admits_it_with_the_flag_off(monkeypatch):
    """Reachability at the production call site: effective EV 4.5 - 5/3 = 2.83 clears the cut; less 6.6 does not."""
    off = _commit([_row()], monkeypatch)
    assert "below_min_ev_pct_after_fair_lean" not in off["refusals"]
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    on = _commit([_row()], monkeypatch)
    assert on["refusals"].get("below_min_ev_pct_after_fair_lean") == 1


def test_every_line_is_its_own_decision_a_big_over_edge_is_still_admitted(monkeypatch):
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    plan = _commit([_row(ev_pct=14.0)], monkeypatch)
    assert "below_min_ev_pct_after_fair_lean" not in plan["refusals"]


def test_an_under_is_never_refused_by_the_lean(monkeypatch):
    monkeypatch.setenv(LEAN_ENV, "nfl_props")
    plan = _commit([_row(side="under")], monkeypatch)
    assert "below_min_ev_pct_after_fair_lean" not in plan["refusals"]

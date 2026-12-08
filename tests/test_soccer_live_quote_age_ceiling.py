"""Soccer's live quote-age ceiling: 600 s off (absent), 120 s with `SYNDICATE_LIVE_GAMELINE_SOCCER_QUOTE_AGE` on."""
from __future__ import annotations

import pytest

from syndicate.features.shared import live_gameline_join as J

ENV = J.SOCCER_QUOTE_AGE_ENV


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv(ENV, raising=False)
    monkeypatch.delenv("SYNDICATE_LIVE_GAMELINE_MAX_QUOTE_AGE_SECONDS", raising=False)


@pytest.mark.parametrize("value,on", [("", False), ("off", False), ("0", False), ("on", True), ("1", True),
                                      ("TRUE", True)])
def test_switch_values(monkeypatch, value, on):
    monkeypatch.setenv(ENV, value)
    assert J.soccer_quote_age_on() is on


def test_off_keeps_the_600_s_default():
    assert J.max_quote_age_seconds("soccer") == 600.0
    assert J.quote_age_verdict(599.0, sport="soccer") is None


def test_on_refuses_a_soccer_quote_older_than_120_s_and_names_it(monkeypatch):
    assert J.quote_age_verdict(300.0, sport="soccer") is None                       # off
    monkeypatch.setenv(ENV, "on")
    assert J.max_quote_age_seconds("soccer") == 120.0
    assert J.quote_age_verdict(120.0, sport="soccer") is None
    verdict = J.quote_age_verdict(300.0, sport="soccer")                             # off != on
    assert verdict["priceable"] is False and verdict["withheld_reason"] == J.REASON_STALE_QUOTE


def test_on_touches_no_other_sport(monkeypatch):
    before = {s: J.max_quote_age_seconds(s) for s in ("nhl", "nfl", "mlb", "nba", None)}
    monkeypatch.setenv(ENV, "on")
    assert {s: J.max_quote_age_seconds(s) for s in before} == before


def test_the_global_incident_knob_still_wins(monkeypatch):
    monkeypatch.setenv(ENV, "on")
    monkeypatch.setenv("SYNDICATE_LIVE_GAMELINE_MAX_QUOTE_AGE_SECONDS", "45")
    assert J.max_quote_age_seconds("soccer") == 45.0


# --------------------------------------------------------------- reachability: the real soccer index and join

def test_the_soccer_join_reaches_the_ceiling_off_prices_on_refuses(tmp_path, monkeypatch):
    """Soccer's index entries carry no `sport`, so the ceiling must be named from the join's own sport."""
    from tests import test_soccer_live_lane_age_gate as H

    monkeypatch.setattr("syndicate.features.shared.refresh_state_store.data_root", lambda: tmp_path)
    H._write_aggregate(tmp_path, [H._game()])
    index = H.src.soccer_live_gameline_index(H.DATE, data_root=tmp_path)
    assert "sport" not in next(iter(index.values()))

    def price():
        row = dict(H._row(), age_seconds=300.0)          # a 5-minute-old quote
        coverage = J.attach_live_gamelines([row], index, sport="soccer", now=H.LENS_AT)
        return H._priced(row, coverage)

    assert price() == (True, None)                                        # off: 600 s, priced as today
    monkeypatch.setenv(ENV, "on")
    assert price() == (False, J.REASON_STALE_QUOTE)                       # on: off != on

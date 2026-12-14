"""Per-cell NFL live distributions (`SYNDICATE_NFL_LIVE_DISTRIBUTIONS`, lane nfl-live-cells). DEFAULT OFF.

Reachability before correctness (`model_engine_standard.md`): off is byte-identical; record changes no lane's
pricing keys in or out of the band but keeps the histograms; cells opens ONLY an allowlisted cell, and the board's
join then reads that cell's histogram.
"""

from __future__ import annotations

import json

import pytest

from syndicate.features.nfl import live_distributions as D
from syndicate.features.nfl import live_close_anchor as A
from syndicate.features.nfl import live_player_box
from syndicate.features.nfl import live_resim as R
from syndicate.features.shared import live_gameline_join as J
from syndicate.features.shared import live_player_status as lps

# Q2, home 7 - away 3: cell (market, "Q2", "0-7").
LIVE_ROW = {"state": "in", "event_id": "401999001", "period": 2, "clock_seconds": 900,
            "home_score": 7, "away_score": 3, "possession_owner": None}
GAMES = [{"away_team": "NE", "home_team": "DET", "live_key": "g1"}]
RATINGS = {"DET": (27.0, 19.0), "NE": (20.0, 24.0)}
BASE_ENV = {"SYNDICATE_NFL_LIVE_RESIM": "1", lps.ENV_SWITCH: "off"}
IN_BAND, OUT_OF_BAND = (0.0, 1.0), (2.0, 2.0)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    monkeypatch.setattr(R, "_attach_live_player_stats", lambda targets, **kw: {"stubbed": True})
    monkeypatch.setattr(live_player_box, "_fetch_summary", lambda event_id: {})
    yield


def _snap(monkeypatch, *, band, mode=None, cells=None, anchor=None):
    env = dict(BASE_ENV)
    if mode is not None:
        env[D.MODE_ENV] = mode
    if cells is not None:
        env[D.CELLS_ENV] = cells
    if anchor is not None:
        env[A.SWITCH_ENV] = anchor
    monkeypatch.setattr(R, "UNINFORMATIVE_BAND", band)
    return R.build_live_lens_snapshot("2026-12-06", games=GAMES, live_index={"g1": dict(LIVE_ROW)},
                                      ratings=RATINGS, sims=16, env=env, now="2026-12-06T20:00:00+00:00")


def _strip(snap, *, drop_record=True):
    s = json.loads(json.dumps(snap))
    s["coverage"].pop("elapsed_seconds", None)
    s["coverage"].pop("live_distributions", None)
    for g in s["games"]:
        for lane in g["gameLens"]:
            lane.pop("elapsed_seconds", None)
            if drop_record:
                lane.pop(D.RECORD_KEY, None)
    return s


def _lane(snap):
    return snap["games"][0]["gameLens"][0]


# ------------------------------------------------------------------ reachability

@pytest.mark.parametrize("value", [None, "", "off", "0", "garbage"])
@pytest.mark.parametrize("band", [IN_BAND, OUT_OF_BAND])
def test_unset_or_unknown_is_off_and_byte_identical(value, band, monkeypatch):
    assert D.mode({} if value is None else {D.MODE_ENV: value}) == "off"
    base = _snap(monkeypatch, band=band)
    other = _snap(monkeypatch, band=band, mode=value, cells="spreads:*:*")
    assert "live_distributions" not in other["coverage"]
    assert D.RECORD_KEY not in _lane(other)
    assert _strip(base, drop_record=False) == _strip(other, drop_record=False)


def test_record_out_of_band_keeps_histograms_and_prices_nothing(monkeypatch):
    off = _snap(monkeypatch, band=OUT_OF_BAND)
    rec = _snap(monkeypatch, band=OUT_OF_BAND, mode="record")
    assert _strip(off) == _strip(rec)
    lane = _lane(rec)
    assert lane["ok"] is True and lane["source"] == R.LIVE_RESIM_LENS_SOURCE
    assert "marginDist" not in lane["projection"] and "totalRunsDist" not in lane["projection"]
    block = lane[D.RECORD_KEY]
    assert block["in_band"] is False
    assert sum(block["margin_dist"].values()) == block["sims_run"] == sum(block["total_dist"].values())
    assert block["live_state"] == {"period": 2, "clock_seconds": 900, "home_score": 7, "away_score": 3}
    assert rec["coverage"]["live_distributions"] == {"mode": "record", "recorded": 1, "priced_spreads": 0,
                                                     "priced_totals": 0}


def test_record_in_band_keeps_todays_refusal_and_adds_the_histograms(monkeypatch):
    off = _snap(monkeypatch, band=IN_BAND)
    rec = _snap(monkeypatch, band=IN_BAND, mode="record")
    assert _lane(off)["refusal"]["reason"] == "uninformative_probability"
    assert _strip(off) == _strip(rec)
    block = _lane(rec)[D.RECORD_KEY]
    assert block["in_band"] is True and block["margin_dist"] and block["total_dist"]


def test_cells_with_no_list_is_record(monkeypatch):
    rec = _snap(monkeypatch, band=OUT_OF_BAND, mode="record")
    cells = _snap(monkeypatch, band=OUT_OF_BAND, mode="cells")
    assert _strip(rec, drop_record=False) == _strip(cells, drop_record=False)


def test_cells_opens_only_the_allowlisted_cell(monkeypatch):
    snap = _snap(monkeypatch, band=OUT_OF_BAND, mode="cells", cells="spreads:Q2:0-7")
    projection = _lane(snap)["projection"]
    assert projection["marginDist"] == _lane(snap)[D.RECORD_KEY]["margin_dist"]
    assert "totalRunsDist" not in projection
    assert snap["coverage"]["live_distributions"]["priced_spreads"] == 1
    assert snap["coverage"]["live_distributions"]["priced_totals"] == 0


@pytest.mark.parametrize("cells", ["spreads:Q3:*", "spreads:Q2:8-16", "totals:Q1:*", "bogus", "moneyline:*:*"])
def test_cells_off_the_list_price_nothing(cells, monkeypatch):
    snap = _snap(monkeypatch, band=OUT_OF_BAND, mode="cells", cells=cells)
    projection = _lane(snap)["projection"]
    assert "marginDist" not in projection and "totalRunsDist" not in projection


def test_cells_never_prices_an_in_band_tick(monkeypatch):
    snap = _snap(monkeypatch, band=IN_BAND, mode="cells", cells="*:*:*")
    lane = _lane(snap)
    assert lane["ok"] is False and "projection" not in lane
    assert lane[D.RECORD_KEY]["in_band"] is True


def test_the_join_reads_an_opened_cell_and_not_a_recorded_one(monkeypatch):
    opened = _snap(monkeypatch, band=OUT_OF_BAND, mode="cells", cells="totals:Q2:*")
    hit = J.live_gameline_from_lens(opened["games"][0]["gameLens"], sources=J.LIVE_LENS_SOURCES_BY_SPORT["nfl"])
    assert hit["total_runs_dist"] and not hit["margin_dist"]
    recorded = _snap(monkeypatch, band=OUT_OF_BAND, mode="record")
    hit = J.live_gameline_from_lens(recorded["games"][0]["gameLens"], sources=J.LIVE_LENS_SOURCES_BY_SPORT["nfl"])
    assert not hit["total_runs_dist"] and not hit["margin_dist"]


@pytest.mark.parametrize("band", [IN_BAND, OUT_OF_BAND])
def test_close_anchor_sees_the_same_result_with_record_on(band, monkeypatch):
    monkeypatch.setattr(A, "closing_home_margin_for", lambda dates, home, away, **kw: (-3.0, 9))
    A._QUOTE_SOURCES.clear(); A._CLOSE_CACHE.clear(); A._E0_CACHE.clear()
    shadow = _snap(monkeypatch, band=band, anchor="shadow")
    A._QUOTE_SOURCES.clear(); A._CLOSE_CACHE.clear(); A._E0_CACHE.clear()
    both = _snap(monkeypatch, band=band, anchor="shadow", mode="record")
    for s in (shadow, both):
        s["coverage"].pop("close_anchor", None)
    assert _strip(shadow) == _strip(both)
    assert both["games"][0]["closeAnchor"] == shadow["games"][0]["closeAnchor"]


# ------------------------------------------------------------------ cells

@pytest.mark.parametrize("period,home,away,cell", [
    (1, 0, 0, ("spreads", "Q1", "0-7")), (4, 30, 13, ("spreads", "Q4", "17+")), (5, 20, 10, ("spreads", "OT", "8-16")),
    (3, 14, 21, ("spreads", "Q3", "0-7")),
])
def test_cell_of(period, home, away, cell):
    state = type("S", (), {"period": period, "home_score": home, "away_score": away})()
    assert D.cell_of(state, "spreads") == cell


def test_cell_of_unknown_state_never_prices():
    state = type("S", (), {"period": None, "home_score": 1, "away_score": 0})()
    assert D.cell_of(state, "spreads") is None
    assert D.cell_is_priced(None, (("*", "*", "*"),)) is False


@pytest.mark.parametrize("band", [IN_BAND, OUT_OF_BAND])
def test_the_evidence_log_keeps_the_record_block_in_or_out_of_band(band, monkeypatch):
    from syndicate.features.shared import live_evidence_log as L
    snap = _snap(monkeypatch, band=band, mode="record")
    game = snap["games"][0]
    row = L.lane_row("nfl", "2026-12-06", snap["generated_at"], "2026-12-06T20:00:05+00:00", game, game["gameLens"][0])
    kept = row["extra"][D.RECORD_KEY]
    assert kept["margin_dist"] == _lane(snap)[D.RECORD_KEY]["margin_dist"]
    assert "dropped" not in row


# ------------------------------------------------------------------ the moneyline band, per cell (coordinator 12-06)

def test_an_allowlisted_h2h_cell_admits_its_in_band_tick(monkeypatch):
    off = _snap(monkeypatch, band=IN_BAND)
    snap = _snap(monkeypatch, band=IN_BAND, mode="cells", cells="h2h:Q2:0-7")
    assert _lane(off)["ok"] is False
    lane = _lane(snap)
    assert lane["ok"] is True and lane["source"] == R.LIVE_RESIM_LENS_SOURCE
    assert lane["cellAdmission"] == {"cell": "h2h:Q2:0-7", "band": "0.35-0.65"}
    assert lane["modelHomeWinProb"] == lane[D.RECORD_KEY]["model_home_win_prob"]
    assert "_band_refusal" not in lane
    assert "marginDist" not in lane["projection"]  # spreads still need their own cell
    hit = J.live_gameline_from_lens(snap["games"][0]["gameLens"], sources=J.LIVE_LENS_SOURCES_BY_SPORT["nfl"])
    assert hit is not None


def test_an_admitted_tick_prices_its_spread_only_with_the_spread_cell(monkeypatch):
    snap = _snap(monkeypatch, band=IN_BAND, mode="cells", cells="h2h:Q2:*,spreads:Q2:0-7")
    assert _lane(snap)["projection"]["marginDist"] == _lane(snap)[D.RECORD_KEY]["margin_dist"]


@pytest.mark.parametrize("cells", ["h2h:Q3:*", "h2h:Q2:8-16", "*:*:*", "spreads:*:*"])
def test_band_holds_off_the_h2h_list_and_never_on_a_wildcard_market(cells, monkeypatch):
    lane = _lane(_snap(monkeypatch, band=IN_BAND, mode="cells", cells=cells))
    assert lane["ok"] is False and lane["refusal"]["reason"] == "uninformative_probability"


def test_h2h_list_does_nothing_in_record(monkeypatch):
    lane = _lane(_snap(monkeypatch, band=IN_BAND, mode="record", cells="h2h:*:*"))
    assert lane["ok"] is False and lane["refusal"]["reason"] == "uninformative_probability"


def test_a_refused_lane_carries_the_score_for_display(monkeypatch):
    lane = _lane(_snap(monkeypatch, band=IN_BAND))
    assert lane["source"] == R.PREGAME_LENS_SOURCE and lane["ok"] is False
    assert lane["live_state"] == {"period": 2, "clock_seconds": 900, "home_score": 7, "away_score": 3}

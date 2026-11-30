"""The default-off NFL live close anchor (todo #879, lane nfl-closegame-study).

Reachability before correctness (`model_engine_standard.md`): off is byte-identical, shadow changes no lane, on
reaches the published number -- then the math, each input, and each refusal.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone

import pytest

from syndicate.features.nfl import live_close_anchor as A
from syndicate.features.nfl import live_player_box
from syndicate.features.nfl import live_resim as R
from syndicate.features.shared import live_player_status as lps

LIVE_ROW = {
    "state": "in", "event_id": "401999001", "period": 2, "clock_seconds": 900,
    "home_score": 7, "away_score": 3, "possession_owner": None,
}
GAMES = [{"away_team": "NE", "home_team": "DET", "live_key": "g1"}]
RATINGS = {"DET": (27.0, 19.0), "NE": (20.0, 24.0)}
BASE_ENV = {"SYNDICATE_NFL_LIVE_RESIM": "1", lps.ENV_SWITCH: "off"}


def _summary(home_yards=180, home_plays=30, away_yards=120, away_plays=30):
    def team(side, yards, plays):
        return {"homeAway": side, "statistics": [{"name": "totalYards", "displayValue": str(yards)},
                                                  {"name": "totalOffensivePlays", "displayValue": str(plays)}]}
    return {"boxscore": {"teams": [team("away", away_yards, away_plays), team("home", home_yards, home_plays)]}}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    A._QUOTE_SOURCES.clear()
    A._CLOSE_CACHE.clear()
    A._E0_CACHE.clear()
    monkeypatch.setattr(R, "_attach_live_player_stats", lambda targets, **kw: {"stubbed": True})
    monkeypatch.setattr(live_player_box, "_fetch_summary", lambda event_id: _summary())
    monkeypatch.setattr(A, "closing_home_margin_for", lambda dates, home, away, **kw: (-3.0, 9))
    yield


def _snap(mode=None, band=None, monkeypatch=None):
    env = dict(BASE_ENV)
    if mode is not None:
        env[A.SWITCH_ENV] = mode
    if band is not None:
        monkeypatch.setattr(R, "UNINFORMATIVE_BAND", band)
    return R.build_live_lens_snapshot("2026-11-29", games=GAMES, live_index={"g1": dict(LIVE_ROW)},
                                      ratings=RATINGS, sims=16, env=env, now="2026-11-29T20:00:00+00:00")


def _strip(snap):
    """The snapshot without the anchor's own additions and timing fields."""
    s = json.loads(json.dumps(snap))
    s["coverage"].pop("close_anchor", None)
    s["coverage"].pop("elapsed_seconds", None)
    for g in s["games"]:
        g.pop("closeAnchor", None)
        for lane in g["gameLens"]:
            lane.pop("elapsed_seconds", None)
    return s


# ------------------------------------------------------------------ reachability

@pytest.mark.parametrize("value", [None, "", "off", "0", "garbage"])
def test_unset_or_unknown_is_off_and_byte_identical(value, monkeypatch):
    assert A.mode({} if value is None else {A.SWITCH_ENV: value}) == "off"
    base = _snap(monkeypatch=monkeypatch)
    other = _snap(mode=value, monkeypatch=monkeypatch)
    assert "close_anchor" not in other["coverage"]
    assert "closeAnchor" not in other["games"][0]
    assert _strip(base) == _strip(other)


@pytest.mark.parametrize("band", [(0.0, 1.0), (2.0, 2.0)])
def test_shadow_changes_no_lane_in_or_out_of_band(band, monkeypatch):
    off = _snap(band=band, monkeypatch=monkeypatch)
    shadow = _snap(mode="shadow", band=band, monkeypatch=monkeypatch)
    assert _strip(off) == _strip(shadow)
    block = shadow["games"][0]["closeAnchor"]
    assert block["mode"] == "shadow" and "anchoredHomeWinProb" in block
    assert block["insideUninformativeBand"] is (band == (0.0, 1.0))
    assert shadow["coverage"]["close_anchor"]["anchored"] == 1


def test_on_publishes_the_anchored_number_inside_the_band(monkeypatch):
    off = _snap(band=(0.0, 1.0), monkeypatch=monkeypatch)
    on = _snap(mode="on", band=(0.0, 1.0), monkeypatch=monkeypatch)
    assert off["games"][0]["gameLens"][0]["refusal"]["reason"] == "uninformative_probability"
    lane = on["games"][0]["gameLens"][0]
    block = on["games"][0]["closeAnchor"]
    assert lane["ok"] is True and lane["source"] == R.LIVE_RESIM_LENS_SOURCE
    assert lane["modelHomeWinProb"] == block["anchoredHomeWinProb"] != block["engineHomeWinProb"]
    assert lane["engine_model_home_win_prob"] == block["engineHomeWinProb"]
    assert "_band_refusal" not in lane
    assert R.validate_live_lens_snapshot(on)[0] is True
    json.dumps(on)  # serialisable: no refusal object leaked into the lane


def test_on_but_refused_keeps_todays_band_refusal(monkeypatch):
    monkeypatch.setattr(A, "closing_home_margin_for", lambda *a, **k: None)
    off = _snap(band=(0.0, 1.0), monkeypatch=monkeypatch)
    on = _snap(mode="on", band=(0.0, 1.0), monkeypatch=monkeypatch)
    assert _strip(off) == _strip(on)
    assert on["games"][0]["closeAnchor"]["refusal"] == "no_closing_spread"
    assert on["coverage"]["close_anchor"]["refused:no_closing_spread"] == 1


def test_fourth_quarter_needs_its_own_switch_to_serve_and_shadow_still_records_it(monkeypatch):
    global LIVE_ROW
    saved = LIVE_ROW
    LIVE_ROW = {**saved, "period": 4, "clock_seconds": 600}
    try:
        on = _snap(mode="on", band=(0.0, 1.0), monkeypatch=monkeypatch)
        shadow = _snap(mode="shadow", band=(0.0, 1.0), monkeypatch=monkeypatch)
        BASE_ENV[A.Q4_SWITCH_ENV] = "on"
        q4 = _snap(mode="on", band=(0.0, 1.0), monkeypatch=monkeypatch)
    finally:
        LIVE_ROW = saved
        BASE_ENV.pop(A.Q4_SWITCH_ENV, None)
    assert on["games"][0]["closeAnchor"]["refusal"] == "q4_switch_off"
    assert "anchoredHomeWinProb" in on["games"][0]["closeAnchor"]
    assert on["games"][0]["gameLens"][0]["refusal"]["reason"] == "uninformative_probability"
    assert "refusal" not in shadow["games"][0]["closeAnchor"]
    assert "anchoredHomeWinProb" in shadow["games"][0]["closeAnchor"]
    assert q4["games"][0]["gameLens"][0]["modelHomeWinProb"] == q4["games"][0]["closeAnchor"]["anchoredHomeWinProb"]


def test_kickoff_sims_are_bounded_per_tick_and_cached(monkeypatch):
    ctx = A.TickContext(mode_="on", date_str="2026-11-29", max_kickoff_sims=0)
    state = R.NflLiveGameState(away_team="NE", home_team="DET", period=2, clock_seconds=900, home_score=7,
                               away_score=3, event_id="401999001")
    res = R.resim_live_game(state, home_offense=27, home_defense=19, away_offense=20, away_defense=24, sims=16,
                            env=BASE_ENV, band_guard=False)
    out, block = A.resolve(dict(res), state=state, home_name="Detroit Lions", away_name="New England Patriots",
                           ratings=(27, 19, 20, 24), sims=16, ctx=ctx, env=BASE_ENV)
    assert block["refusal"] == "kickoff_margin_pending"
    ctx2 = A.TickContext(mode_="on", date_str="2026-11-29")
    A.resolve(dict(res), state=state, home_name="Detroit Lions", away_name="New England Patriots",
              ratings=(27, 19, 20, 24), sims=16, ctx=ctx2, env=BASE_ENV)
    ctx3 = A.TickContext(mode_="on", date_str="2026-11-29", max_kickoff_sims=0)
    _out, block3 = A.resolve(dict(res), state=state, home_name="Detroit Lions", away_name="New England Patriots",
                             ratings=(27, 19, 20, 24), sims=16, ctx=ctx3, env=BASE_ENV)
    assert ctx2.kickoff_sims == 1 and ctx3.kickoff_sims == 0 and "anchoredHomeWinProb" in block3


def test_band_guard_default_is_unchanged_and_the_deferred_refusal_is_identical(monkeypatch):
    monkeypatch.setattr(R, "UNINFORMATIVE_BAND", (0.0, 1.0))
    state = R.NflLiveGameState(away_team="NE", home_team="DET", period=2, clock_seconds=900, home_score=7,
                               away_score=3, event_id="401999001")
    kw = dict(home_offense=27, home_defense=19, away_offense=20, away_defense=24, sims=16, env=BASE_ENV)
    guarded = R.resim_live_game(state, **kw)
    deferred = R.resim_live_game(state, band_guard=False, **kw)["_band_refusal"]
    assert isinstance(guarded, R.NflResimRefusal)
    assert (guarded.reason, guarded.detail, guarded.display) == (deferred.reason, deferred.detail, deferred.display)


# ------------------------------------------------------------------ the math and the inputs

def test_formula_is_the_graded_c5():
    # Phase A's c34(r, k, w) with mu 2.9, sd 11.66, M 3.25, E0 -2.18, ypp 0.8, r 0.5
    mu, sd, M, e0, ypp, r = 2.9, 11.66, 3.25, -2.18, 0.8, 0.5
    expected = 0.5 * (1 + math.erf(((mu + (M + 6.0 * ypp * (1 - r) - e0) * r) / (1.25 * sd)) / math.sqrt(2)))
    got = A.anchored_win_prob(mu=mu, sd=sd, market_margin=M, kickoff_margin=e0, ypp_diff=ypp, remaining=r)
    assert got == pytest.approx(expected, abs=1e-12)
    # at kickoff with no yards yet and the engine's own mean, the number is the market's margin over k x sd
    assert A.anchored_win_prob(mu=-2.0, sd=10.0, market_margin=3.0, kickoff_margin=-2.0, ypp_diff=0.0,
                               remaining=1.0) == pytest.approx(0.5 * (1 + math.erf((3.0 / 12.5) / math.sqrt(2))))


def test_remaining_share():
    assert A.remaining_share(1, 900) == 1.0
    assert A.remaining_share(2, 900) == 0.75
    assert A.remaining_share(3, 900) == 0.5
    assert A.remaining_share(4, 0) == 0.0
    assert A.remaining_share(5, 600) == 0.0


def test_yards_per_play_diff_reads_espn_box_and_refuses_zero_plays():
    diff, plays = A.yards_per_play_diff(_summary(180, 30, 120, 30))
    assert diff == pytest.approx(2.0) and plays == 60
    assert A.yards_per_play_diff(_summary(0, 0, 50, 5)) is None
    assert A.yards_per_play_diff({}) is None
    assert A.yards_per_play_diff(None) is None


def test_closing_margin_is_pre_commence_median_and_orientation_safe(monkeypatch):
    monkeypatch.undo()  # the autouse stub replaced the function under test
    A._QUOTE_SOURCES.clear()
    A._CLOSE_CACHE.clear()
    commence = "2026-11-29T18:00:00Z"

    def row(book, line, ts, home="Detroit Lions", away="New England Patriots"):
        return {"market": "spreads", "selection": "home", "segment": "full", "line": line, "bookmaker": book,
                "snapshot_ts": ts, "commence_time": commence, "home_team": home, "away_team": away}

    rows = [row("a", -3.0, "2026-11-29T10:00:00Z"), row("a", -3.5, "2026-11-29T17:59:00Z"),
            row("b", -2.5, "2026-11-29T17:00:00Z"), row("c", -3.0, "2026-11-29T16:00:00Z"),
            row("b", -10.0, "2026-11-29T18:30:00Z")]  # in play: never votes
    now = datetime(2026, 11, 29, 20, tzinfo=timezone.utc)
    got = A.closing_home_margin_for(["2026-11-29"], "Detroit Lions", "New England Patriots",
                                    rows_for=lambda d: rows, now=now)
    assert got == (3.0, 3)
    # swapped orientation in the feed: the margin is negated
    A._QUOTE_SOURCES.clear()
    A._CLOSE_CACHE.clear()
    flipped = [row("a", 3.0, "2026-11-29T17:00:00Z", home="New England Patriots", away="Detroit Lions")]
    assert A.closing_home_margin_for(["2026-11-29"], "Detroit Lions", "New England Patriots",
                                     rows_for=lambda d: flipped, now=now) == (3.0, 1)


def test_anchor_dates_include_the_day_before():
    assert A.anchor_dates("2026-11-30") == ["2026-11-30", "2026-11-29"]

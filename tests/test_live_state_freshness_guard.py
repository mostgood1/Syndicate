"""Lane live-state-freshness-guard: the Games rail's stale-state hold (display only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from syndicate.features.shared import live_endgame_freshness as endgame
from syndicate.features.shared import live_stale_hold as hold

NOW = datetime(2026, 11, 29, 23, 30, 0, tzinfo=timezone.utc)


def _iso(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat()


def _snap(away: str, home: str, *, age: float | None, period=None, clock=None, source="live_resim"):
    lane = {"key": "live", "source": source, "projection": {"period": period, "clockSeconds": clock}}
    if age is not None:
        lane["liveStateAsOf"] = _iso(age)
    return {"games": [{"away_name": away, "home_name": home, "gameLens": [lane]}]}


def _row(sport: str, away: str, home: str, **extra):
    return {"sport": sport, "away_team": away, "home_team": home, "market": "spreads", "segment": "full", **extra}


# --- the end-game window -------------------------------------------------------------------------------------------

def test_rail_hold_sports_keep_the_pricing_table_unchanged():
    assert endgame.GATED_SPORTS == {"nba": (4, 720), "ncaaf": (4, 900), "nhl": (3, 1200)}
    for sport, (periods, length) in endgame.GATED_SPORTS.items():
        assert endgame.RAIL_HOLD_SPORTS[sport] == (periods, length, endgame.ENDGAME_SHARE)


def test_ncaab_window_is_the_last_four_minutes_and_overtime():
    # H2 4:01 left: outside; H2 3:59 left: inside; OT: inside whatever the clock.
    assert endgame.rail_hold_reason("ncaab", 2, 241, _iso(90), NOW) is None
    assert endgame.rail_hold_reason("ncaab", 2, 239, _iso(90), NOW) == endgame.REASON_STALE
    assert endgame.rail_hold_reason("ncaab", 3, 290, _iso(90), NOW) == endgame.REASON_STALE


def test_end_game_state_age_limit_is_60s_college_30s_elsewhere_and_absent_time_holds():
    assert endgame.rail_hold_reason("ncaab", 2, 30, _iso(59), NOW) is None
    assert endgame.rail_hold_reason("ncaab", 2, 30, _iso(61), NOW) == endgame.REASON_STALE
    assert endgame.rail_hold_reason("wncaab", 4, 30, _iso(61), NOW) == endgame.REASON_STALE
    assert endgame.rail_hold_reason("nba", 4, 30, _iso(29), NOW) is None
    assert endgame.rail_hold_reason("ncaab", 2, 30, None, NOW) == endgame.REASON_TIME_ABSENT
    assert endgame.rail_hold_reason("nba", 4, 30, _iso(31), NOW) == endgame.REASON_STALE
    # NBA Q4 with 1:00 left of 12:00 is past 95%; 2:30 left is not.
    assert endgame.rail_hold_reason("nba", 4, 150, _iso(400), NOW) is None


def test_unreadable_state_or_unlisted_sport_is_not_judged():
    assert endgame.rail_hold_reason("ncaab", None, 30, _iso(400), NOW) is None
    assert endgame.rail_hold_reason("soccer", 2, 30, _iso(400), NOW) is None


# --- the per-game hold ---------------------------------------------------------------------------------------------

def test_nba_end_game_on_a_413s_state_is_held():
    # BOS @ SAS on the fleet 23:29Z: Q4 1:51 on a state 413 s old.
    rows = [_row("nba", "Boston Celtics", "San Antonio Spurs")]
    counts = hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "nba": _snap("Boston Celtics", "San Antonio Spurs", age=413, period=4, clock=111)})
    assert rows[0][hold.HOLD_KEY] == hold.REASON_END_GAME
    assert rows[0][hold.HOLD_AGE_KEY] == 413.0
    assert counts == {"nba:end_game_state_stale": 1}


def test_mid_game_state_under_the_ceiling_is_not_held_and_over_it_is():
    # #836: before the end game the state's age was not measured to cost anything, so 572 s mid-game stands...
    rows = [_row("nba", "Denver Nuggets", "Toronto Raptors")]
    hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "nba": _snap("Denver Nuggets", "Toronto Raptors", age=572, period=1, clock=472)})
    assert hold.HOLD_KEY not in rows[0]
    # ...and past the join's own 600 s ceiling it is held.
    hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "nba": _snap("Denver Nuggets", "Toronto Raptors", age=601, period=1, clock=472)})
    assert rows[0][hold.HOLD_KEY] == hold.REASON_LANE_CEILING


def test_every_row_of_a_held_game_is_stamped_including_intervals_and_either_orientation():
    rows = [_row("ncaab", "Rice Owls", "Arkansas State Red Wolves"),
            _row("ncaab", "Rice Owls", "Arkansas State Red Wolves", segment="h2", market="totals"),
            _row("ncaab", "Arkansas State Red Wolves", "Rice Owls"),
            _row("ncaab", "Lipscomb Bisons", "Ohio State Buckeyes")]
    hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "ncaab": _snap("Rice Owls", "Arkansas State Red Wolves", age=180, period=2, clock=38)})
    assert [row.get(hold.HOLD_KEY) for row in rows] == [hold.REASON_END_GAME] * 3 + [None]


def test_pregame_only_lane_and_absent_snapshot_hold_nothing():
    rows = [_row("nba", "Los Angeles Lakers", "Memphis Grizzlies")]
    assert hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "nba": _snap("Los Angeles Lakers", "Memphis Grizzlies", age=None, source="pregame_only")}) == {}
    assert hold.apply_holds(rows, now=NOW, env={}, snapshots={}) == {}
    assert hold.HOLD_KEY not in rows[0]


def test_nfl_takes_the_ceiling_only():
    rows = [_row("nfl", "Washington Commanders", "Arizona Cardinals")]
    hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "nfl": _snap("Washington Commanders", "Arizona Cardinals", age=900, period=4, clock=10)})
    assert hold.HOLD_KEY not in rows[0]
    hold.apply_holds(rows, now=NOW, env={}, snapshots={
        "nfl": _snap("Washington Commanders", "Arizona Cardinals", age=1801)})
    assert rows[0][hold.HOLD_KEY] == hold.REASON_LANE_CEILING


# --- the switch: off != on (reachability before correctness) ------------------------------------------------------

def test_off_stamps_nothing_and_on_stamps_the_same_input():
    snaps = {"nba": _snap("Boston Celtics", "San Antonio Spurs", age=413, period=4, clock=111)}
    off_rows = [_row("nba", "Boston Celtics", "San Antonio Spurs")]
    on_rows = [_row("nba", "Boston Celtics", "San Antonio Spurs")]
    assert hold.apply_holds(off_rows, now=NOW, env={hold.FLAG: "off"}, snapshots=snaps) == {}
    assert off_rows == [_row("nba", "Boston Celtics", "San Antonio Spurs")]
    assert hold.apply_holds(on_rows, now=NOW, env={}, snapshots=snaps) != {}
    assert off_rows != on_rows


def test_absent_switch_is_on_and_only_explicit_off_values_turn_it_off():
    assert hold.stale_hold_enabled({}) is True
    assert hold.stale_hold_enabled({hold.FLAG: "on"}) is True
    assert hold.stale_hold_enabled({hold.FLAG: "typo"}) is True
    for value in ("off", "0", "false", "no", "OFF"):
        assert hold.stale_hold_enabled({hold.FLAG: value}) is False


# --- the rail's endpoint calls it (reachability through the real payload) -----------------------------------------

def test_live_rail_payload_stamps_held_rows_and_off_leaves_them(monkeypatch):
    from syndicate.features.shared import live_rail_rows

    card = {"kind": "game", "market_state": "live", "sport": "nba", "away_team": "Boston Celtics",
            "home_team": "San Antonio Spurs", "market": "spreads", "live_model_probability": 0.6}
    monkeypatch.setattr(live_rail_rows, "board_cards_from_overlay",
                        lambda date_str: ([dict(card)], {"sports": {"nba": 1}, "newest_written_at": None}))
    stale = (datetime.now(timezone.utc) - timedelta(seconds=400)).isoformat()
    snap = {"games": [{"away_name": "Boston Celtics", "home_name": "San Antonio Spurs", "gameLens": [
        {"key": "live", "source": "live_resim", "liveStateAsOf": stale, "projection": {"period": 4, "clockSeconds": 60}}]}]}
    monkeypatch.setattr(hold, "_read_snapshot", lambda name: snap if name == "nba_live_resim.json" else None)

    monkeypatch.delenv(hold.FLAG, raising=False)
    on = live_rail_rows.live_rail_payload("2026-11-29", env={})
    assert on["stale_hold"] == {"nba:end_game_state_stale": 1}
    assert on["rows"][0][hold.HOLD_KEY] == hold.REASON_END_GAME

    monkeypatch.setenv(hold.FLAG, "off")
    off = live_rail_rows.live_rail_payload("2026-11-29", env={})
    assert off["stale_hold"] == {}
    assert hold.HOLD_KEY not in off["rows"][0]


# --- NFL display-only projected final on the chip (user 2026-11-29 9:46 PM CST) ----------------------------------

def test_nfl_band_refusal_shows_its_projected_final_on_the_chip_display_only(monkeypatch):
    from syndicate.features.shared import game_chip_intervals as gci
    from tests.test_game_chip_intervals import _other_chip, _patch_sources

    gci.clear_cache()
    refused = {"source": "pregame", "ok": False, "as_of": "t",
               "refusal": {"reason": "uninformative_probability", "detail": "p=0.5403"},
               "displayProjection": {"total": 41.6, "homeMargin": 1.8, "simsRun": 300, "liveStateAsOf": "t2"}}
    _patch_sources(monkeypatch, other_live={"nfl": {"games": [
        {"away_name": "las vegas raiders", "home_name": "cleveland browns", "away_code": "LV", "home_code": "CLE",
         "gameLens": [refused]}]}})
    chip = _other_chip("nfl", state="live", key="2026_12_LV_CLE", away=("Las Vegas Raiders", "las vegas raiders", "LV"),
                       home=("Cleveland Browns", "cleveland browns", "CLE"))
    gci.attach_interval_projections([chip], "2026-11-29")
    block = chip["intervals"]
    assert block["source"] == "live_resim" and block["display_only"] == "uninformative_probability"
    assert block["final"]["total"] == 41.6 and block["final"]["home_margin"] == 1.8
    assert block["final"]["home_win_prob"] is None and block["as_of"] == "t2" and block["sims"] == 300


def test_nfl_refusal_without_a_display_projection_still_gives_no_block(monkeypatch):
    from syndicate.features.shared import game_chip_intervals as gci
    from tests.test_game_chip_intervals import _other_chip, _patch_sources

    gci.clear_cache()
    refused = {"source": "pregame", "ok": False, "as_of": "t", "refusal": {"reason": "game_not_in_progress"}}
    _patch_sources(monkeypatch, other_live={"nfl": {"games": [
        {"away_name": "las vegas raiders", "home_name": "cleveland browns", "gameLens": [refused]}]}})
    chip = _other_chip("nfl", state="live", away=("Las Vegas Raiders", "las vegas raiders", "LV"),
                       home=("Cleveland Browns", "cleveland browns", "CLE"))
    gci.attach_interval_projections([chip], "2026-11-29")
    assert "intervals" not in chip


def test_nfl_band_refusal_carries_its_projection_and_the_lane_stays_unpriceable():
    from syndicate.features.nfl import live_resim as nfl
    from syndicate.features.shared.live_gameline_join import live_gameline_from_lens

    refusal = nfl.NflResimRefusal("uninformative_probability", "p=0.54",
                                  display={"total": 41.6, "homeMargin": 1.8, "simsRun": 300})
    lane = nfl.build_game_lens(None, refusal, live_state_as_of="2026-11-30T03:18:07Z")[0]
    assert lane["source"] == nfl.PREGAME_LENS_SOURCE and lane["ok"] is False
    assert lane["refusal"] == {"reason": "uninformative_probability", "detail": "p=0.54"}
    assert lane["displayProjection"] == {"total": 41.6, "homeMargin": 1.8, "simsRun": 300,
                                         "liveStateAsOf": "2026-11-30T03:18:07Z"}
    # The join indexes nothing from it: no price, no live probability on any board row.
    assert live_gameline_from_lens([lane]) is None
    # A refusal with no display (every other reason) is byte-for-byte the old lane.
    plain = nfl.build_game_lens(None, nfl.NflResimRefusal("game_final", "x"), live_state_as_of="t")[0]
    assert plain == {"source": nfl.PREGAME_LENS_SOURCE, "ok": False, "as_of": "t",
                     "refusal": {"reason": "game_final", "detail": "x"}}


def test_the_real_band_refusal_sets_display_from_the_same_draws():
    from syndicate.features.nfl import live_resim as nfl
    from tests.test_nfl_live_resim import SEPARATED

    for seed_period, clock in ((1, 900), (2, 450), (3, 600)):
        out = nfl.resim_live_game(
            nfl.NflLiveGameState(away_team="A", home_team="B", period=seed_period, clock_seconds=clock,
                                 home_score=0, away_score=0),
            **SEPARATED, sims=40, env={"SYNDICATE_NFL_LIVE_RESIM": "1"})
        if isinstance(out, nfl.NflResimRefusal) and out.reason == "uninformative_probability":
            assert set(out.display) == {"total", "homeMargin", "simsRun"} and out.display["simsRun"] == 40
            return
    import pytest

    pytest.skip("no draw landed in the band for these states")

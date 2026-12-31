"""The closing tier: starting soon AND inside the last 30 min -> a shorter sweep interval. Default OFF."""

from __future__ import annotations

import pytest

from syndicate.features.shared import slate_phase as sp

NOW = 1_790_000_000.0
BASE = {"SYNDICATE_SLATE_STARTING_SOON_ENABLED": "true", "SYNDICATE_SLATE_STARTING_SOON_SWEEP_INTERVAL_SECONDS": "900"}
CLOSING = {**BASE, "SYNDICATE_SLATE_CLOSING_SWEEP_INTERVAL_SECONDS": "300"}


def _phase(seconds_out, sport="nba", env=BASE, is_live=False):
    return sp.classify(sport, now_epoch=NOW, next_fixture_epoch=NOW + seconds_out, is_live=is_live, env=env)


def test_off_by_default_changes_nothing():
    phase = _phase(10 * 60)
    assert sp.closing_sweep_interval_seconds("nba", BASE) == 0
    assert not sp.closing_active("nba", phase, BASE)
    assert sp.apply_starting_soon_interval("nba", 7200, phase, env=BASE) == (900, "starting_soon:within_10800s")


def test_reachability_off_differs_from_on_inside_the_window():
    phase = _phase(10 * 60, env=CLOSING)
    off = sp.apply_starting_soon_interval("nba", 7200, phase, env=BASE)
    on = sp.apply_starting_soon_interval("nba", 7200, phase, env=CLOSING)
    assert off[0] == 900 and on[0] == 300
    assert on[1].startswith("closing:")


@pytest.mark.parametrize("sport", ["nba", "nhl", "nfl", "ncaaf", "ncaab", "wncaab", "mlb", "wnba"])
def test_every_sport_gets_the_ladder_900_then_300(sport):
    far = sp.apply_starting_soon_interval(sport, 7200, _phase(2 * 3600, sport, CLOSING), env=CLOSING)
    near = sp.apply_starting_soon_interval(sport, 7200, _phase(20 * 60, sport, CLOSING), env=CLOSING)
    pre = sp.apply_starting_soon_interval(sport, 7200, _phase(5 * 3600, sport, CLOSING), env=CLOSING)
    assert far[0] == 900 and near[0] == 300 and pre == (7200, None)


def test_soccer_is_still_excluded():
    phase = _phase(10 * 60, "soccer", CLOSING)
    assert sp.apply_starting_soon_interval("soccer", 7200, phase, env=CLOSING) == (7200, None)


def test_needs_starting_soon_enabled():
    only_closing = {"SYNDICATE_SLATE_CLOSING_SWEEP_INTERVAL_SECONDS": "300"}
    phase = _phase(10 * 60, env=only_closing)
    assert phase.phase == sp.PHASE_PREGAME or not sp.closing_active("nba", phase, only_closing)
    assert sp.apply_starting_soon_interval("nba", 7200, phase, env=only_closing) == (7200, None)


def test_window_edges_and_started_games():
    assert sp.closing_active("nba", _phase(30 * 60, env=CLOSING), CLOSING)
    assert not sp.closing_active("nba", _phase(30 * 60 + 1, env=CLOSING), CLOSING)
    assert not sp.closing_active("nba", _phase(-60, env=CLOSING), CLOSING)  # kickoff grace is not "closing"
    assert not sp.closing_active("nba", _phase(10 * 60, env=CLOSING, is_live=True), CLOSING)


def test_never_lengthens():
    phase = _phase(10 * 60, env=CLOSING)
    assert sp.apply_starting_soon_interval("nba", 120, phase, env=CLOSING) == (120, None)
    assert sp.apply_starting_soon_interval("nba", 0, phase, env=CLOSING) == (0, None)


def test_per_sport_override_and_window():
    env = {**CLOSING, "SYNDICATE_SLATE_CLOSING_SWEEP_INTERVAL_SECONDS_NHL": "120", "SYNDICATE_SLATE_CLOSING_WINDOW_SECONDS": "3600"}
    assert sp.apply_starting_soon_interval("nhl", 7200, _phase(45 * 60, "nhl", env), env=env)[0] == 120
    assert sp.apply_starting_soon_interval("nba", 7200, _phase(45 * 60, "nba", env), env=env)[0] == 300


def test_relaunch_cooldown_is_capped_by_the_closing_interval():
    inside = _phase(10 * 60, env=CLOSING)
    outside = _phase(2 * 3600, env=CLOSING)
    assert sp.starting_soon_relaunch_cooldown_for("nba", inside, CLOSING) == 300
    assert sp.starting_soon_relaunch_cooldown_for("nba", outside, CLOSING) == sp.DEFAULT_STARTING_SOON_RELAUNCH_COOLDOWN_SECONDS
    assert sp.starting_soon_relaunch_cooldown_for("nba", inside, BASE) == sp.DEFAULT_STARTING_SOON_RELAUNCH_COOLDOWN_SECONDS

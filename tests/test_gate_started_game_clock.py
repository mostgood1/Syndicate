"""`game_state_of` reads a started game as live when the grid says so or the kickoff has passed (default off).

Switch: SYNDICATE_GATE_STARTED_GAME_CLOCK. Same rule as execution's `_refuses_started_game` (PR 517): grid-live
counts always; the kickoff clock counts except for delayed and warm-up games.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from syndicate.features.shared import opportunity_gate as og

KICKOFF = "2026-12-26T19:00:00Z"
AFTER = datetime(2026, 12, 26, 19, 40, tzinfo=timezone.utc)
BEFORE = datetime(2026, 12, 26, 18, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(og.STARTED_GAME_CLOCK_ENV, raising=False)


def _row(**kw):
    row = {"sport": "ncaaf", "event_id": "e1", "game_state": "scheduled", "is_live": False, "commence_time": KICKOFF}
    row.update(kw)
    return row


def test_off_by_default_a_stuck_pregame_row_stays_pregame():
    assert og.game_state_of(_row(), now=AFTER) == "pregame"
    assert og.game_state_of(_row(market_state="live"), now=AFTER) == "pregame"


def test_on_a_stuck_pregame_row_after_kickoff_is_live(monkeypatch):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(), now=AFTER) == "live"


def test_on_off_differs_only_by_the_switch(monkeypatch):
    off = og.game_state_of(_row(), now=AFTER)
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert (off, og.game_state_of(_row(), now=AFTER)) == ("pregame", "live")


def test_before_kickoff_is_untouched(monkeypatch):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(), now=BEFORE) == "pregame"


@pytest.mark.parametrize("state", ["Delayed", "Warmup", "Rain delay", "Delayed - Weather"])
def test_delayed_and_warmup_are_exempt_on_the_clock_alone(monkeypatch, state):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(game_state=state), now=AFTER) == "pregame"


@pytest.mark.parametrize("state", ["Delayed", "Warmup", "Rain delay"])
def test_delayed_with_the_grid_live_is_live(monkeypatch, state):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(game_state=state, market_state="live"), now=BEFORE) == "live"


def test_grid_live_flag_counts_before_the_clock(monkeypatch):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(is_live=True), now=BEFORE) == "live"
    assert og.game_state_of(_row(market_state="live"), now=BEFORE) == "live"


def test_unreadable_or_missing_kickoff_is_not_started(monkeypatch):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(commence_time="soon"), now=AFTER) == "pregame"
    assert og.game_state_of(_row(commence_time=None), now=AFTER) == "pregame"


def test_final_is_never_changed(monkeypatch):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.game_state_of(_row(game_state="Final"), now=AFTER) == "final"


def test_a_typo_does_not_turn_it_on(monkeypatch):
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "enabled")
    assert og.game_state_of(_row(), now=AFTER) == "pregame"


def test_evaluate_treats_a_started_stuck_row_as_live_in_the_gate(monkeypatch):
    row = _row(player_name="X", quote={"price": 110, "book_age_seconds": 5.0, "fair_probability": 0.5})
    monkeypatch.setenv(og.STARTED_GAME_CLOCK_ENV, "on")
    assert og.evaluate(row, now=AFTER).market_state == "live"
    monkeypatch.delenv(og.STARTED_GAME_CLOCK_ENV)
    assert og.evaluate(row, now=AFTER).market_state == "pregame"

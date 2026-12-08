"""NBA: a key exit is MODELLED instead of refusing the game (lane nba-live-projection, 2026-12-07; the NBA port of
lane ncaab-model-key-exits).

With SYNDICATE_NBA_LIVE_MODEL_KEY_EXITS=on an ejected / injured / off-floor starter whose name maps onto the engine frame
is pinned at the foul limit (the engine then drops every lineup holding him, as for a foul-out) and the game stays
priced. Absent, the gate refuses `key_player_out` exactly as before. Harness: `test_nba_live_resim_player_exit`'s."""
from __future__ import annotations

import pytest

from syndicate.features.nba import live_resim as lr
from syndicate.features.ncaab.live_resim import PINNED_BY
from syndicate.features.shared import live_player_exit_hold as H
from tests.test_nba_live_resim_player_exit import _lane, _root_with_h1, _snap, _summary


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv(lr.MODEL_KEY_EXITS_ENV, raising=False)


@pytest.mark.parametrize("value", [None, "", "off", "shadow"])
def test_switch_reads_only_an_explicit_on(value):
    env = {} if value is None else {lr.MODEL_KEY_EXITS_ENV: value}
    assert lr.model_key_exits_enabled(env) is False
    assert lr.model_key_exits_enabled({lr.MODEL_KEY_EXITS_ENV: "on"}) is True


def test_absent_still_refuses(monkeypatch, tmp_path):
    snap, sims = _snap(monkeypatch, _root_with_h1(tmp_path, mapped=True), _summary(ejected="H1"))
    assert _lane(snap)["liveResimRefusal"] == "key_player_out" and sims == []


def test_on_prices_the_game_with_the_player_pinned(monkeypatch, tmp_path):
    monkeypatch.setenv(lr.MODEL_KEY_EXITS_ENV, "on")
    snap, sims = _snap(monkeypatch, _root_with_h1(tmp_path, mapped=True), _summary(ejected="H1"))
    game = snap["games"][0]
    assert _lane(snap)["source"] == lr.LIVE_RESIM_LENS_SOURCE and sims == [1], "off != on: the game is priced"
    assert [(p["player"], p["reason"], p["modelled"], p.get("modelledBy")) for p in game["playersOut"]] == [
        ("H1", "ejection", True, PINNED_BY)]
    assert snap["playerExits"]["pinned_exits"] == 1 and snap["refusalsByReason"] == {}
    assert H.ExitHold(read_fn=lambda sport: snap, env={}).check(
        "nba", "Golden State Warriors", "New York Knicks")["verdict"] == "pass"


def test_on_pins_the_state_the_draws_run_from(monkeypatch, tmp_path):
    monkeypatch.setenv(lr.MODEL_KEY_EXITS_ENV, "on")
    states = []
    monkeypatch.setattr(lr, "resim_live_game", lambda inputs, gs, **k: states.append(gs) or dict(
        sims_run=200, home_win_prob=0.4, total_mean=1.0, home_margin_mean=-1.0, total_dist={"1": 200},
        margin_dist={"-1": 200}, segments={}, player_remainders={"home": {}, "away": {}}))
    lr.build_live_lens_snapshot("2026-01-15", fetch_scoreboard=lambda *_a: {"events": [{"id": "999", "competitions": [
        {"status": {"type": {"state": "in"}}, "competitors": []}]}]}, fetch_summary=lambda *_a: _summary(ejected="H1"),
        inputs_root=_root_with_h1(tmp_path, mapped=True), carry=False, remember_lines=False)
    assert len(states) == 1 and states[0].home_player_fouls.get("H1", 0) >= 6


def test_on_still_refuses_a_name_the_frames_cannot_match(monkeypatch, tmp_path):
    monkeypatch.setenv(lr.MODEL_KEY_EXITS_ENV, "on")
    snap, sims = _snap(monkeypatch, _root_with_h1(tmp_path, mapped=False), _summary(ejected="H1"))
    assert _lane(snap)["liveResimRefusal"] == "key_player_out" and sims == []

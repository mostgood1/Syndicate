"""A key exit is MODELLED instead of refusing the game (lane ncaab-model-key-exits, 2026-12-06).

With SYNDICATE_COLLEGE_LIVE_MODEL_KEY_EXITS=on an ejection / injury / off-floor starter is pinned at the foul limit in
the engine state (the engine then drops every lineup holding him, as for a foul-out) and the game stays priced.
Absent, the gate refuses `key_player_out` exactly as before. Harness: the player-exit tests' fakes.
"""
from __future__ import annotations

import pandas as pd
import pytest

from syndicate.features.basketball_engine.resume import GameState
from syndicate.features.ncaab import live_resim as lr
from tests.test_ncaab_live_resim_player_exit import _lane, _summary, tick  # noqa: F401 -- the fixture

HOME_FRAME = pd.DataFrame({"player_name": ["H1", "H2", "H3", "H4", "H5", "H6", "H7"]})
AWAY_FRAME = pd.DataFrame({"player_name": ["A1", "A2", "A3", "A4", "A5", "A6", "A7"]})


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SYNDICATE_LIVE_GAMELINE_LANE_AGE_GATE", "off")
    monkeypatch.setenv("SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR", "0")
    monkeypatch.delenv(lr.MODEL_KEY_EXITS_ENV, raising=False)


def _gs(**kw):
    base = dict(period=2, seconds_remaining=600, home_period_pts=(30, 10), away_period_pts=(28, 10),
                home_on_floor=("H1", "H2", "H3", "H4", "H5"), away_on_floor=("A1", "A2", "A3", "A4", "A5"))
    return GameState(**{**base, **kw})


def _exit(player, reason="ejection", key=True):
    return {"player": player, "reason": reason, "key": key, "team": "T"}


@pytest.fixture
def frames(monkeypatch):
    """-> the engine states pin_key_exits handed on (the state the draws then run from)."""
    monkeypatch.setattr(lr, "build_engine_inputs",
                        lambda *a, **k: {"home_players": HOME_FRAME, "away_players": AWAY_FRAME})
    seen = []
    real = lr.pin_key_exits

    def capture(*a, **k):
        gs, n = real(*a, **k)
        seen.append(gs)
        return gs, n
    monkeypatch.setattr(lr, "pin_key_exits", capture)
    return seen


@pytest.mark.parametrize("value", [None, "", "off", "shadow"])
def test_switch_reads_only_an_explicit_on(value):
    env = {} if value is None else {lr.MODEL_KEY_EXITS_ENV: value}
    assert lr.model_key_exits_enabled(env) is False
    assert lr.model_key_exits_enabled({lr.MODEL_KEY_EXITS_ENV: "on"}) is True


def test_pin_sets_the_limit_clears_the_five_and_stamps_modelled():
    out = [_exit("H1"), _exit("A6", "off_floor"), _exit("Z9", "injury"), _exit("H7", "ejection", key=False),
           _exit("H2", "foul_out")]
    gs, n = lr.pin_key_exits(_gs(home_player_fouls={"H3": 2}), out, 5, HOME_FRAME, AWAY_FRAME)
    assert n == 2
    assert gs.home_player_fouls == {"H3": 2, "H1": 5} and gs.away_player_fouls == {"A6": 5}
    assert gs.home_on_floor == () and len(gs.away_on_floor) == 5   # H1 was on the floor; A6 was not
    assert [p.get("modelled") for p in out] == [True, True, None, None, None]
    assert out[0]["modelledBy"] == lr.PINNED_BY


def test_a_name_in_both_frames_is_not_guessed():
    both = pd.DataFrame({"player_name": ["H1", "X"]})
    out = [_exit("X")]
    gs, n = lr.pin_key_exits(_gs(), out, 5, both, both)
    assert n == 0 and not out[0].get("modelled")


def test_absent_still_refuses(tick, frames, monkeypatch):
    seen = frames
    snap, resimmed, _ = tick({"0": _summary(ejected="H1")}, gs=_gs())
    assert _lane(snap["games"][0])["liveResimRefusal"] == "key_player_out" and resimmed == [] and seen == []


def test_on_prices_the_game_with_the_player_pinned(tick, frames, monkeypatch):
    seen = frames
    monkeypatch.setenv(lr.MODEL_KEY_EXITS_ENV, "on")
    snap, resimmed, _ = tick({"0": _summary(ejected="H1")}, gs=_gs())
    game = snap["games"][0]
    assert _lane(game)["source"] == lr.LIVE_RESIM_LENS_SOURCE and resimmed == ["x"]
    assert len(seen) == 1 and seen[0].home_player_fouls.get("H1") == 5 and seen[0].home_on_floor == ()
    assert [(p["player"], p["modelled"], p.get("modelledBy")) for p in game["playersOut"]] == [
        ("H1", True, lr.PINNED_BY)]
    assert snap["playerExits"]["pinned_exits"] == 1 and snap["refusalsByReason"] == {}


def test_on_still_refuses_a_name_the_frames_cannot_match(tick, frames, monkeypatch):
    seen = frames
    monkeypatch.setenv(lr.MODEL_KEY_EXITS_ENV, "on")
    monkeypatch.setattr(lr, "build_engine_inputs",
                        lambda *a, **k: {"home_players": AWAY_FRAME, "away_players": AWAY_FRAME.iloc[:0]})
    snap, resimmed, _ = tick({"0": _summary(ejected="H1")}, gs=_gs())
    assert _lane(snap["games"][0])["liveResimRefusal"] == "key_player_out" and resimmed == []
    assert seen and seen[0].home_player_fouls == {}   # tried, matched nothing, pinned nothing

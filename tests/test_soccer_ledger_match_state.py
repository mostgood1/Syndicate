"""Soccer live ledger rows carry the match state the re-sim started from (lane soccer-ledger-match-state).

Asserted on VALUES at the ledger, through the soccer index and the shared join: the join copies a hit's state keys
by an explicit list, so a key set only on the index would reach the ledger as None with every unit test green.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import soccer_live_gameline_source as src
from syndicate.features.shared.live_gameline_join import attach_live_gamelines
from syndicate.features.shared.live_gameline_ledger import build_records
from syndicate.features.soccer.ledger_match_state import ledger_match_state

DATE = "2026-11-29"
AT = datetime(2026, 11, 29, 15, 0, tzinfo=timezone.utc)
HOME, AWAY = "Arsenal", "Chelsea"


def _game(**over):
    g = {
        "event_id": "401999001", "home_team": HOME, "away_team": AWAY, "half": 2, "clock_remaining": 1200.0,
        "score_home": 1, "score_away": 0, "status_display_clock": "70'",
        "generated_at": AT.isoformat(),
        "projection": {"simulations": 400, "home_win_probability": 0.71, "draw_probability": 0.2,
                       "away_win_probability": 0.09, "projected_final_home_goals": 1.8,
                       "projected_final_away_goals": 0.5, "projected_final_total": 2.3,
                       "over_2_5_probability": 0.4},
    }
    g.update(over)
    return g


def _write(root, games):
    d = root / "soccer_source" / "epl" / "api" / "live_state"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"live_state_{DATE}.json").write_text(json.dumps({
        "league": "epl", "date": DATE, "generated_at": AT.isoformat(), "count": len(games),
        "games": {g["event_id"]: g for g in games}, "match_box": {},
    }), encoding="utf-8")


# ------------------------------------------------------------------------------------------------ the helper

@pytest.mark.parametrize("half,remaining,fraction,minute", [
    (1, 2700.0, 0.0, 0.0),
    (1, 900.0, 0.3333, 30.0),
    (1, 0.0, 0.5, 45.0),        # stoppage folded into the first half
    (2, 1200.0, 0.7778, 70.0),
    (2, 0.0, 1.0, 90.0),
    (3, 600.0, 1.0, None),      # past regulation reads full, no minute
])
def test_progress_is_the_share_of_ninety_minutes(half, remaining, fraction, minute):
    s = ledger_match_state({"half": half, "clock_remaining": remaining, "score_home": 2, "score_away": 1})
    assert s["progress"]["fraction"] == pytest.approx(fraction, abs=1e-4)
    assert s["progress"]["minute"] == (None if minute is None else pytest.approx(minute))
    assert (s["state_home_score"], s["state_away_score"], s["state_period"], s["state_clock_seconds"]) == \
        (2.0, 1.0, half, remaining)


def test_missing_clock_gives_no_progress_and_none_state():
    s = ledger_match_state({"score_home": None})
    assert s == {"state_home_score": None, "state_away_score": None, "state_period": None,
                 "state_clock_seconds": None, "progress": {}}


# ------------------------------------------------------------------------------------------------ reachability

def test_the_index_carries_the_state(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SOCCER_LEDGER_MATCH_STATE", "on")
    _write(tmp_path, [_game()])
    hit = src.soccer_live_gameline_index(DATE, data_root=tmp_path).get((AWAY, HOME))
    assert hit is not None
    assert (hit["state_home_score"], hit["state_away_score"], hit["state_period"], hit["state_clock_seconds"]) == \
        (1.0, 0.0, 2, 1200.0)
    assert hit["progress"]["fraction"] == pytest.approx(0.7778, abs=1e-4)


def test_the_ledger_records_the_state_through_the_join(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SOCCER_LEDGER_MATCH_STATE", "on")
    _write(tmp_path, [_game()])
    index = src.soccer_live_gameline_index(DATE, data_root=tmp_path)
    row = {"kind": "game", "market": "h2h", "segment": "full", "line": None, "sides": ["home", "away"],
           "away_team": AWAY, "home_team": HOME, "age_seconds": 20.0,
           "updated_at": (AT + timedelta(seconds=5)).isoformat(),
           "game": {"state": "live", "home_score": 1, "away_score": 0},
           "projection": {"market_fair_prob_home": 0.66}}
    attach_live_gamelines([row], index, sport="soccer", now=AT + timedelta(seconds=10))
    assert "live_gameline" in row
    recs = [r for r in build_records([row], sport="soccer", date_str=DATE) if r.get("market") == "h2h"]
    assert recs, "the soccer h2h row reached the ledger"
    rec = recs[0]
    assert (rec["state_home_score"], rec["state_away_score"], rec["state_period"], rec["state_clock_seconds"]) == \
        (1.0, 0.0, 2, 1200.0)
    assert rec["progress_fraction"] == pytest.approx(0.7778, abs=1e-4)


@pytest.mark.parametrize("raw", [None, "", "off", "0", "shadow"])
def test_switch_off_leaves_the_index_and_ledger_as_before(tmp_path, monkeypatch, raw):
    """off != on: absent (or anything but on) adds no key, so the same row records None as before this lane."""
    if raw is None:
        monkeypatch.delenv("SYNDICATE_SOCCER_LEDGER_MATCH_STATE", raising=False)
    else:
        monkeypatch.setenv("SYNDICATE_SOCCER_LEDGER_MATCH_STATE", raw)
    _write(tmp_path, [_game()])
    index = src.soccer_live_gameline_index(DATE, data_root=tmp_path)
    hit = index.get((AWAY, HOME))
    assert not any(k in hit for k in ("state_home_score", "state_away_score", "state_period",
                                      "state_clock_seconds", "progress"))
    row = {"kind": "game", "market": "h2h", "segment": "full", "line": None, "sides": ["home", "away"],
           "away_team": AWAY, "home_team": HOME, "age_seconds": 20.0,
           "updated_at": (AT + timedelta(seconds=5)).isoformat(),
           "game": {"state": "live", "home_score": 1, "away_score": 0},
           "projection": {"market_fair_prob_home": 0.66}}
    attach_live_gamelines([row], index, sport="soccer", now=AT + timedelta(seconds=10))
    rec = next(r for r in build_records([row], sport="soccer", date_str=DATE) if r.get("market") == "h2h")
    assert rec["state_period"] is None and rec["progress_fraction"] is None


# ------------------------------------------------------------------------------------------------ the pregame number

def _freeze(root, home_p=0.55, frozen=True):
    d = root / "soccer_source" / "epl" / "api" / "recommendations"
    d.mkdir(parents=True, exist_ok=True)
    entry = {"kickoff": "2026-11-29T15:00:00Z",
             "match": {"event_id": "401999001", "win_probability": {"home": home_p, "draw": 0.25, "away": 0.2}}}
    if frozen:
        entry["frozen_at"] = "2026-11-29T14:40:00+00:00"
    (d / f"recommendations_prekickoff_{DATE}.local-refresh-worker.json").write_text(json.dumps({
        "league": "epl", "date": DATE, "matches": {"401999001": entry}}), encoding="utf-8")


def test_the_ledger_records_the_pregame_number_from_the_freeze(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SOCCER_LEDGER_MATCH_STATE", "on")
    _write(tmp_path, [_game()])
    _freeze(tmp_path)
    index = src.soccer_live_gameline_index(DATE, data_root=tmp_path)
    assert index.get((AWAY, HOME))["pregame_home_win_prob"] == pytest.approx(0.55)
    row = {"kind": "game", "market": "h2h", "segment": "full", "line": None, "sides": ["home", "away"],
           "away_team": AWAY, "home_team": HOME, "age_seconds": 20.0,
           "updated_at": (AT + timedelta(seconds=5)).isoformat(),
           "game": {"state": "live", "home_score": 1, "away_score": 0},
           "projection": {"market_fair_prob_home": 0.66}}
    attach_live_gamelines([row], index, sport="soccer", now=AT + timedelta(seconds=10))
    rec = next(r for r in build_records([row], sport="soccer", date_str=DATE) if r.get("market") == "h2h")
    assert rec["pregame_home_win_prob"] == pytest.approx(0.55)


@pytest.mark.parametrize("case", ["no_freeze", "not_frozen", "off"])
def test_no_pregame_number_without_a_frozen_entry_or_with_the_switch_off(tmp_path, monkeypatch, case):
    monkeypatch.setenv("SYNDICATE_SOCCER_LEDGER_MATCH_STATE", "off" if case == "off" else "on")
    _write(tmp_path, [_game()])
    if case != "no_freeze":
        _freeze(tmp_path, frozen=(case != "not_frozen"))
    hit = src.soccer_live_gameline_index(DATE, data_root=tmp_path).get((AWAY, HOME))
    assert hit.get("pregame_home_win_prob") is None

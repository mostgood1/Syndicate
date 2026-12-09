"""UEFA live display projection (lane uefa-display-sims, 2026-12-09).

The live poller gave UCL/UEL/UECL a scoreboard-only entry (`projection: None`), so every live number there was empty
by construction. Behind SYNDICATE_SOCCER_UEFA_LIVE_PROJECTIONS (on its own: the poller's role, live-odds-worker, has no pregame key) the poller now
adds a display-only live projection under its OWN key. These tests pin:

* off: the poller entry is byte-identical (no key at all) and the history row unchanged;
* off != on (reachability through the real `poll_league`);
* the number itself: kickoff = the pregame model, full time = the score, red cards move it the right way;
* the priced key `projection` stays None, and the live join's reader never names the new key.
"""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from syndicate.features.soccer import uefa_projections as up
from syndicate.features.soccer.features import live_projection_history as lph

REPO_ROOT = Path(__file__).resolve().parents[1]

RATINGS = {
    "as_of": "2026-12-08", "generated_at": "2026-12-08T12:00:00+00:00",
    "mu": 0.1, "eta": 0.3, "beta": 1.7, "offsets": {}, "prior": {"A": -0.6, "D": -0.5},
    "clubs": [
        {"team_id": "1", "name": "Sabah", "aliases": [], "kind": "out_of_scope", "A": -0.2, "D": -0.3},
        {"team_id": "2", "name": "Dortmund", "aliases": [], "kind": "in_scope", "A": 0.45, "D": 0.3},
    ],
}
LIVE_STATE = {
    "home_team": "Sabah", "away_team": "Dortmund", "half": 2, "clock_remaining": 1200.0,
    "score_home": 0, "score_away": 2, "home_red_cards": 0, "away_red_cards": 0,
    "home_shots_so_far": 3, "away_shots_so_far": 11, "home_shots_on_target_so_far": 1,
    "away_shots_on_target_so_far": 5, "home_corners_so_far": 2, "away_corners_so_far": 6,
}


def _env(monkeypatch, *, base: bool, live: bool):
    for key, on in ((up.UEFA_PROJECTIONS_ENV, base), (up.UEFA_LIVE_ENV, live)):
        if on:
            monkeypatch.setenv(key, "on")
        else:
            monkeypatch.delenv(key, raising=False)


def _write_ratings(root: Path) -> None:
    path = up.model_dir(root) / up.RATINGS_LATEST
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(RATINGS), encoding="utf-8")


def _poll(root: Path, league: str = "ucl"):
    from scripts import poll_soccer_live_state as poller

    event = {"event_id": "e1", "home_team": "Sabah", "away_team": "Dortmund", "clock": 4200.0}

    def _fake_fetch_events(_league, *, date_windows, statuses=None, timeout=20):
        return [event] if set(statuses or ()) == {"in"} else []

    with patch.object(poller, "fetch_events", side_effect=_fake_fetch_events), \
            patch.object(poller, "fetch_match_summary", return_value={}), \
            patch.object(poller, "build_live_state", return_value=dict(LIVE_STATE)), \
            patch.object(poller, "_load_team_ratings", side_effect=SystemExit("no team history")):
        return poller.poll_league(league, "2026-12-09", source_root=root, out_root=root, simulations=5)


# --------------------------------------------------------------------------- switch and reachability

@pytest.mark.parametrize("base,live", [(False, False), (True, False)])
def test_off_leaves_the_poller_entry_exactly_as_before(monkeypatch, tmp_path, base, live):
    _env(monkeypatch, base=base, live=live)
    _write_ratings(tmp_path)
    game = _poll(tmp_path)["games"]["e1"]
    assert up.LIVE_PAYLOAD_KEY not in game
    assert game["projection"] is None


def test_the_live_key_alone_turns_it_on(monkeypatch, tmp_path):
    # The poller runs on live-odds-worker, which does not carry the pregame key; the live key must suffice.
    _env(monkeypatch, base=False, live=True)
    _write_ratings(tmp_path)
    assert up.LIVE_PAYLOAD_KEY in _poll(tmp_path)["games"]["e1"]


def test_on_adds_the_display_projection_and_off_differs(monkeypatch, tmp_path):
    _env(monkeypatch, base=True, live=False)
    _write_ratings(tmp_path)
    off = _poll(tmp_path)["games"]["e1"]
    _env(monkeypatch, base=True, live=True)
    on = _poll(tmp_path)["games"]["e1"]
    assert off != on  # reachability: the switch reaches the real poll_league
    live = on[up.LIVE_PAYLOAD_KEY]
    assert live["display_only"] is True and live["priced"] is False and live["source"] == up.LIVE_SOURCE_LABEL
    assert 0.0 < live["both_teams_scored_probability"] < 1.0
    assert live["away_win_probability"] > 0.8  # 0-2 with 20 minutes left
    # The priced key is untouched: the live join must never see a UEFA number.
    assert on["projection"] is None
    assert {k: v for k, v in on.items() if k != up.LIVE_PAYLOAD_KEY} == off


def test_no_ratings_and_no_projection_file_means_no_key(monkeypatch, tmp_path):
    _env(monkeypatch, base=True, live=True)
    game = _poll(tmp_path)["games"]["e1"]
    assert up.LIVE_PAYLOAD_KEY not in game


def test_domestic_league_never_gets_the_key(monkeypatch, tmp_path):
    _env(monkeypatch, base=True, live=True)
    from scripts import poll_soccer_live_state as poller
    with patch.object(poller, "fetch_events", return_value=[]):
        payload = poller.poll_league("epl", "2026-12-09", source_root=tmp_path, out_root=tmp_path, simulations=5)
    assert all(up.LIVE_PAYLOAD_KEY not in g for g in (payload.get("games") or {}).values())


def test_the_pregame_projection_file_supplies_the_rates(monkeypatch, tmp_path):
    _env(monkeypatch, base=True, live=True)
    _write_ratings(tmp_path)
    path = up.projection_path(tmp_path, "ucl", "2026-12-09")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"matches": [{"event_id": "e1", "expected_goals": {"home": 0.9, "away": 1.8}}]}),
                    encoding="utf-8")
    live = _poll(tmp_path)["games"]["e1"][up.LIVE_PAYLOAD_KEY]
    assert live["pregame_rates"] == {"home": 0.9, "away": 1.8, "basis": "pregame_projection_file"}


# --------------------------------------------------------------------------- the model

def test_at_kickoff_it_is_the_pregame_model():
    live = up.project_live(1.4, 1.1, score_home=0, score_away=0, half=1, clock_remaining=2700)
    pre = up.project_rates(1.4, 1.1)
    assert live["remaining_goal_share"] == 1.0
    assert live["home_win_probability"] == pytest.approx(pre["win_probability"]["home"], abs=1e-4)
    assert live["both_teams_scored_probability"] == pytest.approx(pre["btts_yes"], abs=1e-4)
    assert live["over_2_5_probability"] == pytest.approx(pre["totals"]["over_2.5"], abs=1e-4)


def test_at_full_time_it_is_the_score():
    live = up.project_live(1.4, 1.1, score_home=2, score_away=1, half=2, clock_remaining=0)
    assert live["home_win_probability"] == 1.0
    assert live["both_teams_scored_probability"] == 1.0
    assert live["over_2_5_probability"] == 1.0
    assert live["projected_final_total"] == 3.0


def test_second_half_carries_more_goals_than_the_first():
    half_time = up.remaining_goal_share(1, 0)
    assert half_time == pytest.approx(1.292 / 2.292, abs=1e-4)
    assert up.remaining_goal_share(2, 1350) == pytest.approx(half_time / 2, abs=1e-4)


def test_a_red_card_moves_the_rates_the_right_way():
    base = up.project_live(1.4, 1.1, score_home=0, score_away=0, half=1, clock_remaining=1800)
    carded = up.project_live(1.4, 1.1, score_home=0, score_away=0, half=1, clock_remaining=1800, home_red_cards=1)
    assert carded["projected_remaining_home_goals"] < base["projected_remaining_home_goals"]
    assert carded["projected_remaining_away_goals"] > base["projected_remaining_away_goals"]
    assert carded["home_red_card_applied"] is True


def test_probabilities_sum_to_one():
    live = up.project_live(1.6, 0.9, score_home=1, score_away=1, half=2, clock_remaining=900)
    assert live["home_win_probability"] + live["draw_probability"] + live["away_win_probability"] == pytest.approx(1, abs=2e-4)


# --------------------------------------------------------------------------- history and readers

def test_history_row_is_unchanged_without_the_key(monkeypatch):
    monkeypatch.setenv(lph.LIVE_BTTS_HISTORY_ENV, "on")
    game = {**LIVE_STATE, "projection": None}
    row = lph.history_row(game, "t")
    assert "projection_source" not in row and row["both_teams_scored_probability"] is None


def test_history_row_records_the_uefa_number_tagged_with_its_source(monkeypatch):
    monkeypatch.setenv(lph.LIVE_BTTS_HISTORY_ENV, "on")
    live = up.project_live(1.2, 1.5, score_home=0, score_away=1, half=1, clock_remaining=600)
    row = lph.history_row({**LIVE_STATE, "projection": None, up.LIVE_PAYLOAD_KEY: live}, "t")
    assert row["projection_source"] == up.LIVE_SOURCE_LABEL
    assert row["both_teams_scored_probability"] == live["both_teams_scored_probability"]
    assert row["projected_final_total"] == live["projected_final_total"]


def test_live_lens_card_shows_it_labelled_display():
    from syndicate.features.soccer import live_lens

    live = up.project_live(1.2, 1.5, score_home=0, score_away=1, half=1, clock_remaining=600)
    card = live_lens._rank_card({**LIVE_STATE, "event_id": "e1", "projection": None, up.LIVE_PAYLOAD_KEY: live},
                                league="ucl", week=6, season=2026)
    assert "DISPLAY" in card["meta"]
    btts = next(m for m in card["metrics"] if m["label"] == "BTTS")
    assert btts["value"] != "-"


def test_no_pricing_reader_names_the_display_key():
    # The live join reads soccer's in-play matches through these modules; none may open the display key.
    for rel in ("syndicate/features/shared/soccer_live_gameline_source.py",
                "syndicate/features/shared/live_gameline_join.py",
                "syndicate/features/shared/bet_status_soccer.py"):
        path = REPO_ROOT / rel
        if path.exists():
            assert up.LIVE_PAYLOAD_KEY not in path.read_text(encoding="utf-8"), rel

"""NFL live re-sim prices a QB-out game on adjusted ratings when SYNDICATE_NFL_KEY_EXIT_RESIM is on.

Same real NE @ DET halftime payload as test_nfl_live_resim_player_exit (Drake Maye hurt 2026-11-15).
"""
from __future__ import annotations

import gzip
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from syndicate.features.nfl import live_key_exit as K
from syndicate.features.nfl import live_player_box
from syndicate.features.nfl import live_resim as R
from syndicate.features.shared.live_player_exit_hold import ExitHold

FIX = Path(__file__).parent / "fixtures" / "live_player_status" / "nfl_401873053_halftime_2026-11-15.json.gz"
LIVE_ROW = {"state": "in", "event_id": "401873053", "period": 3, "clock_seconds": 600, "home_score": 21,
            "away_score": 3, "possession_owner": "home", "down": 2, "distance": 7, "field_position": 41}
GAMES = [{"away_team": "NE", "home_team": "DET", "live_key": "g1"}]
RATINGS = {"DET": (0.30, 0.10), "NE": (0.05, -0.05)}
ON = {"SYNDICATE_NFL_LIVE_RESIM": "on", K.ENV_SWITCH: "on"}


def _table(age_days=0.5, delta=-0.3, starter="Drake Maye"):
    made = (datetime.now(timezone.utc) - timedelta(days=age_days)).isoformat()
    return {"generated_at": made, "teams": {"NE": {"starter": {"name": starter, "espn_id": ""},
                                                     "backup": {"name": "Backup Guy"},
                                                     "method": "league_backup_pool", "delta_engine": delta}}}


@pytest.fixture
def summary():
    with gzip.open(FIX, "rt", encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture
def run(monkeypatch, summary):
    monkeypatch.setattr(R, "_attach_live_player_stats", lambda targets, **kw: {"stubbed": True})
    monkeypatch.setattr(live_player_box, "_fetch_summary", lambda event_id: summary)

    def _run(env, table):
        monkeypatch.setattr(K, "load_table", lambda path=None: table)
        return R.build_live_lens_snapshot("2026-11-15", games=GAMES, live_index={"g1": LIVE_ROW},
                                          ratings=RATINGS, sims=60, env=env)
    return _run


def test_off_is_todays_refusal(run):
    snap = run({"SYNDICATE_NFL_LIVE_RESIM": "on"}, _table())
    assert snap["games"][0]["gameLens"][0]["refusal"]["reason"] == "key_player_out"
    assert "keyExitResim" not in snap["games"][0]
    assert "key_exit_resim" not in snap["coverage"]
    assert not any(p.get("gamelineModelled") for p in snap["games"][0]["playersOut"])


def test_on_prices_the_game_and_flags_only_the_starter(run):
    snap = run(ON, _table())
    game = snap["games"][0]
    assert game["gameLens"][0]["ok"] is True
    assert game["keyExitResim"]["applied"][0] == {"team": "NE", "player": "Drake Maye", "delta_engine": -0.3,
                                                   "method": "league_backup_pool", "backup": "Backup Guy"}
    flagged = [p["player"] for p in game["playersOut"] if p.get("gamelineModelled")]
    assert flagged == ["Drake Maye"]
    assert not any(p.get("modelled") for p in game["playersOut"])  # his props stay refused
    assert snap["coverage"]["key_exit_resim"] == {"applied": 1, "table_loaded": True}


def test_the_delta_reaches_the_sim(run, monkeypatch):
    seen = []
    real = R.resim_live_game

    def spy(state, **kw):
        seen.append(kw["away_offense"])
        return real(state, **kw)

    monkeypatch.setattr(R, "resim_live_game", spy)
    run(ON, _table(delta=-0.3))
    run(ON, _table(delta=-0.6))
    assert seen == [pytest.approx(0.05 - 0.3), pytest.approx(0.05 - 0.6)]


@pytest.mark.parametrize("table,reason", [
    (None, "key_exit_table_missing"),
    (_table(age_days=9), "key_exit_table_stale"),
    (_table(starter="Somebody Else"), "key_exit_not_a_listed_starter"),
])
def test_anything_unpriceable_keeps_the_refusal_by_name(run, table, reason):
    snap = run(ON, table)
    game = snap["games"][0]
    assert game["gameLens"][0]["refusal"]["reason"] == "key_player_out"
    assert game["keyExitResim"]["refused"] == reason
    assert snap["coverage"]["key_exit_resim"][reason] == 1


def test_delta_is_clamped_one_sided():
    out, block = K.adjust([{"player": "Drake Maye"}], home_code="DET", away_code="NE",
                          ratings=(0.3, 0.1, 0.05, -0.05), table=_table(delta=+0.4))
    assert out == (0.3, 0.1, 0.05, -0.05) and block["applied"][0]["delta_engine"] == 0.0
    out, _ = K.adjust([{"player": "Drake Maye"}], home_code="DET", away_code="NE",
                      ratings=(0.3, 0.1, 0.05, -0.05), table=_table(delta=-5.0))
    assert out[2] == pytest.approx(0.05 + K.MAX_DOWNGRADE)


def test_espn_id_and_washington_code_resolve():
    table = {"generated_at": datetime.now(timezone.utc).isoformat(),
             "teams": {"WAS": {"starter": {"name": "Jayden Daniels", "espn_id": "4426348"}, "delta_engine": -0.07}}}
    out, block = K.adjust([{"player": "J. Daniels", "player_id": "4426348"}], home_code="TEN", away_code="WSH",
                          ratings=(0.0, 0.0, 0.2, 0.0), table=table)
    assert out[2] == pytest.approx(0.13) and block["applied"][0]["team"] == "WAS"


def test_the_hold_passes_a_modelled_game_and_fails_an_unmodelled_one(tmp_path):
    def hold(players_out):
        h = ExitHold(env={})
        h._snapshot = lambda sport: {"games": [{"home_name": "Detroit Lions", "away_name": "New England Patriots",
                                                "playersOut": players_out}]}
        return h.check("nfl", "Detroit Lions", "New England Patriots")["verdict"]

    maye = {"team": "NE", "player": "Drake Maye", "reason": "injured_in_play", "key": True}
    assert hold([maye]) == "fail"
    assert hold([{**maye, "gamelineModelled": True}]) == "pass"


def test_rating_scale_matches_the_generator():
    src = (Path(__file__).parents[1] / "scripts" / "generate_smartsim2_nfl_projections.py").read_text(encoding="utf-8")
    from scripts.build_nfl_key_exit_table import NFL_RATING_SCALE
    assert float(re.search(r"^NFL_RATING_SCALE = ([0-9.]+)", src, re.M).group(1)) == NFL_RATING_SCALE
    alias = re.search(r"_PBP_TEAM_CODE_ALIASES: dict\[str, str\] = (\{[^}]*\})", src, re.S).group(1)
    assert eval(alias) == K.PBP_TEAM_CODE_ALIASES  # noqa: S307 -- a literal dict in our own source

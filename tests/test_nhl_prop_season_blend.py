"""NHL props season-average blend (default OFF): `syndicate/features/nhl/prop_season_blend.py`.

- the averages read only finished REGULAR-season games dated before the slate;
- the blend applies the frozen per-market weight, and leaves goals/saves/short histories alone;
- reachability: the props producer's output is unchanged with the switch absent and differs with it on.
"""
from __future__ import annotations

import csv
import json
from types import SimpleNamespace

import pytest

from syndicate.features.nhl import prop_season_blend as B
from syndicate.features.nhl.sim_engine.hockeysim.contracts import HockeyPropProjection


def _box(gid: str, day: str, state: str = "OFF", sog: int = 4, assists: int = 1, pid: int = 77):
    skater = {"playerId": pid, "toi": "18:30", "sog": sog, "goals": 0, "assists": assists, "points": assists}
    scratch = {"playerId": 99, "toi": "0:00", "sog": 0, "goals": 0, "assists": 0, "points": 0}
    return {"gameState": state, "gameDate": day,
            "playerByGameStats": {"homeTeam": {"forwards": [skater, scratch], "defense": [], "goalies": []},
                                  "awayTeam": {"forwards": [], "defense": [], "goalies": []}}}


def _write_cache(tmp_path, n_regular=6):
    cache = tmp_path / "ingestion_cache"
    cache.mkdir()
    for i in range(n_regular):
        (cache / f"boxscore_20260200{i + 10}.json").write_text(json.dumps(_box(f"20260200{i + 10}", f"2026-11-0{i + 1}")))
    # preseason, a same-day game and an unfinished game must not count
    (cache / "boxscore_2026010001.json").write_text(json.dumps(_box("2026010001", "2026-09-25", sog=20)))
    (cache / "boxscore_2026020099.json").write_text(json.dumps(_box("2026020099", "2026-11-20", sog=20)))
    (cache / "boxscore_2026020098.json").write_text(json.dumps(_box("2026020098", "2026-11-19", state="LIVE", sog=20)))
    return cache


def _proj(market="SOG", lam=2.0, pid=77):
    return HockeyPropProjection(date="2026-11-20", player_id=pid, player="P", team="A", opp="B", market=market,
                                proj_lambda=lam, proj=lam)


def test_enabled_absent_is_off():
    assert B.enabled({}) is False
    assert B.enabled({B.ENV: "1"}) is True
    assert B.enabled({B.ENV: "off"}) is False


def test_season_averages_use_only_prior_regular_finished_games(tmp_path):
    avgs = B.season_averages(_write_cache(tmp_path), "2026-11-20")
    games, per_game = avgs[77]
    assert games == 6
    assert per_game["SOG"] == pytest.approx(4.0)
    assert per_game["ASSISTS"] == pytest.approx(1.0)
    assert 99 not in avgs  # 0:00 TOI is not a game played


def test_blend_weights_and_refusals():
    hist = (6, {"SOG": 4.0, "ASSISTS": 1.0, "POINTS": 1.0, "GOALS": 1.0})
    assert B.blend_lambda("SOG", 2.0, hist) == pytest.approx(0.6 * 2.0 + 0.4 * 4.0)
    assert B.blend_lambda("ASSISTS", 0.5, hist) == pytest.approx(0.7 * 0.5 + 0.3 * 1.0)
    assert B.blend_lambda("GOALS", 0.3, hist) == 0.3          # fitted weight 0: not blended
    assert B.blend_lambda("SAVES", 25.0, hist) == 25.0
    assert B.blend_lambda("SOG", 2.0, (4, {"SOG": 4.0})) == 2.0  # under MIN_GAMES
    assert B.blend_lambda("SOG", 2.0, None) == 2.0


def test_apply_season_blend_counts_and_replaces():
    counts = {}
    out = B.apply_season_blend([_proj(), _proj("GOALS", 0.3), _proj(pid=5)], {77: (6, {"SOG": 4.0, "GOALS": 1.0})},
                               counts)
    assert out[0].proj_lambda == pytest.approx(2.8) and out[0].proj == pytest.approx(2.8)
    assert out[1].proj_lambda == 0.3
    assert out[2].proj_lambda == 2.0
    assert counts == {"blended": 1, "no_history": 1}


def test_producer_off_is_unchanged_and_on_differs(tmp_path, monkeypatch):
    import scripts.build_nhl_artifacts as M

    root = tmp_path / "nhl_source"
    (root / "data" / "processed").mkdir(parents=True)
    _write_cache(root / "data")
    game = SimpleNamespace(game_pk=2026020200, home_players=(), away_players=())
    lines = [{"market": "SOG", "line": 2.5, "player_name": "P", "over_price": -110, "under_price": -110, "book": "b"}]
    monkeypatch.setattr(M, "_ensure_confirmed_goalies", lambda d, r: None)
    monkeypatch.setattr(M, "build_slate_features", lambda d, root=None: [game])
    monkeypatch.setattr(M, "load_props_lines", lambda d, root=None: lines)
    monkeypatch.setattr(M, "_match_lines_to_game", lambda g, ls: {0: 77})
    monkeypatch.setattr(M, "build_prop_projections", lambda g, lines=None, n_sims=0: [_proj()])
    monkeypatch.setattr(M, "_starter_goalie_id", lambda players: None)

    def run(tag):
        out = tmp_path / tag
        out.mkdir()
        M.build_props_for_date("2026-11-20", root=root, out_dir=out)
        with (out / "props_recommendations_all_markets_2026-11-20.csv").open() as fh:
            return [r["proj_lambda"] for r in csv.DictReader(fh)]

    monkeypatch.delenv(B.ENV, raising=False)
    off = run("off")
    monkeypatch.setenv(B.ENV, "1")
    on = run("on")
    assert off == ["2.0"]
    assert on == ["2.8"] and on != off

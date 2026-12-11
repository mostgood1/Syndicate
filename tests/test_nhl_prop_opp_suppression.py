"""NHL SOG opponent shots-allowed scaling (default OFF): `syndicate/features/nhl/prop_opp_suppression.py`.

- shots allowed read only finished REGULAR-season games dated before the slate;
- the factor is shrunk to the league and refused under MIN_GAMES;
- only SOG is scaled, by factor ** ELASTICITY;
- reachability: the props producer's output is unchanged with the switch absent and differs with it on.
"""
from __future__ import annotations

import csv
import json
from types import SimpleNamespace

import pytest

from syndicate.features.nhl import prop_opp_suppression as S
from syndicate.features.nhl.sim_engine.hockeysim.contracts import HockeyPropProjection


def _box(day: str, home: str, away: str, home_sog: int, away_sog: int, state: str = "OFF"):
    sk = lambda n: [{"playerId": 1, "toi": "18:00", "sog": n}]
    return {"gameState": state, "gameDate": day, "homeTeam": {"abbrev": home}, "awayTeam": {"abbrev": away},
            "playerByGameStats": {"homeTeam": {"forwards": sk(home_sog), "defense": []},
                                  "awayTeam": {"forwards": sk(away_sog), "defense": []}}}


def _write_cache(base, n=6):
    cache = base / "ingestion_cache"
    cache.mkdir(parents=True)
    # LEAK allows 40 a game, TIGHT allows 20, both shoot 30
    for i in range(n):
        (cache / f"boxscore_20260201{i + 10}.json").write_text(json.dumps(
            _box(f"2026-11-0{i + 1}", "LEAK", "TIGHT", home_sog=20, away_sog=40)))
    # preseason, same-day and unfinished games must not count
    (cache / "boxscore_2026010001.json").write_text(json.dumps(_box("2026-09-25", "LEAK", "TIGHT", 0, 99)))
    (cache / "boxscore_2026020199.json").write_text(json.dumps(_box("2026-11-20", "LEAK", "TIGHT", 0, 99)))
    (cache / "boxscore_2026020198.json").write_text(json.dumps(_box("2026-11-19", "LEAK", "TIGHT", 0, 99, "LIVE")))
    return cache


def _proj(market="SOG", lam=2.0, team="A"):
    return HockeyPropProjection(date="2026-11-20", player_id=7, player="P", team=team, opp="B", market=market,
                                proj_lambda=lam, proj=lam)


def test_enabled_absent_is_off():
    assert S.enabled({}) is False
    assert S.enabled({S.ENV: "1"}) is True
    assert S.enabled({S.ENV: "0"}) is False


def test_shots_allowed_prior_regular_finished_only(tmp_path):
    t = S.shots_allowed(_write_cache(tmp_path), "2026-11-20")
    assert t["LEAK"] == (6, pytest.approx(40.0))
    assert t["TIGHT"] == (6, pytest.approx(20.0))


def test_opponent_factor_shrunk_and_refused():
    table = {"LEAK": (6, 40.0), "TIGHT": (6, 20.0)}
    league = 30.0
    assert S.opponent_factor(table, "leak") == pytest.approx(((6 * 40 + 10 * league) / 16) / league)
    assert S.opponent_factor(table, "TIGHT") < 1.0
    assert S.opponent_factor({"X": (4, 40.0), "Y": (6, 20.0)}, "X") is None  # under MIN_GAMES
    assert S.opponent_factor(table, "NOPE") is None
    assert S.opponent_factor({}, "LEAK") is None


def test_apply_scales_sog_only():
    counts = {}
    out = S.apply_opp_suppression([_proj(), _proj("GOALS", 0.3), _proj(team="Z")], {"A": 1.21}, counts)
    assert out[0].proj_lambda == pytest.approx(2.0 * 1.21 ** S.ELASTICITY, abs=1e-4)
    assert out[0].proj == out[0].proj_lambda
    assert out[1].proj_lambda == 0.3
    assert out[2].proj_lambda == 2.0
    assert counts == {"scaled": 1, "no_factor": 1}


def test_producer_off_is_unchanged_and_on_differs(tmp_path, monkeypatch):
    import scripts.build_nhl_artifacts as M
    from syndicate.features.nhl import prop_season_blend as B

    root = tmp_path / "nhl_source"
    (root / "data" / "processed").mkdir(parents=True)
    _write_cache(root / "data")
    game = SimpleNamespace(game_pk=2026020200, home_players=(), away_players=(),
                           home=SimpleNamespace(name="A", abbrev="TIGHT"), away=SimpleNamespace(name="B", abbrev="LEAK"))
    lines = [{"market": "SOG", "line": 2.5, "player_name": "P", "over_price": -110, "under_price": -110, "book": "b"}]
    monkeypatch.setattr(M, "_ensure_confirmed_goalies", lambda d, r: None)
    monkeypatch.setattr(M, "build_slate_features", lambda d, root=None: [game])
    monkeypatch.setattr(M, "load_props_lines", lambda d, root=None: lines)
    monkeypatch.setattr(M, "_match_lines_to_game", lambda g, ls: {0: 7})
    monkeypatch.setattr(M, "build_prop_projections", lambda g, lines=None, n_sims=0: [_proj()])
    monkeypatch.setattr(M, "_starter_goalie_id", lambda players: None)
    monkeypatch.delenv(B.ENV, raising=False)

    def run(tag):
        out = tmp_path / tag
        out.mkdir()
        M.build_props_for_date("2026-11-20", root=root, out_dir=out)
        with (out / "props_recommendations_all_markets_2026-11-20.csv").open() as fh:
            return [float(r["proj_lambda"]) for r in csv.DictReader(fh)]

    monkeypatch.delenv(S.ENV, raising=False)
    off = run("off")
    monkeypatch.setenv(S.ENV, "1")
    on = run("on")
    assert off == [2.0]
    # team A plays LEAK (allows 40 vs league 30): its SOG mean goes UP
    f = ((6 * 40 + 10 * 30) / 16) / 30
    assert on[0] == pytest.approx(2.0 * f ** S.ELASTICITY, abs=1e-4) and on[0] > off[0]

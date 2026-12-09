"""Lane ncaaf-bowls: the default-off NCAAF postseason switch (SYNDICATE_NCAAF_POSTSEASON)."""
from __future__ import annotations

import gzip
import json

import pytest

from syndicate.features.ncaaf import postseason as post
from syndicate.features.ncaaf.week_state import build_week_state, target_week_from_state


def _reg(gid, week, home="Army", away="Navy", completed=True, start="2026-12-12T20:00:00Z"):
    return {"id": gid, "week": week, "seasonType": "regular", "homeTeam": home, "awayTeam": away,
            "completed": completed, "startDate": start, "homeClassification": "fbs", "awayClassification": "fbs"}


def _bowl(gid, home, away, start="2026-12-19T20:00:00Z", home_cls="fbs", away_cls="fbs"):
    return {"id": gid, "week": 1, "seasonType": "postseason", "homeTeam": home, "awayTeam": away,
            "completed": False, "startDate": start, "neutralSite": True,
            "homeClassification": home_cls, "awayClassification": away_cls}


@pytest.fixture
def cache(tmp_path):
    rows = [_bowl(901, "Tulsa", "Kennesaw State"), _bowl(902, "North Texas", "Buffalo"),
            _bowl(903, "TBD", "TBD", home_cls=None, away_cls=None)]
    with gzip.open(tmp_path / "games_2026_postseason.json.gz", "wt", encoding="utf-8") as h:
        json.dump(rows, h)
    return tmp_path


def test_mode_defaults_off_and_unknown_is_off():
    assert post.postseason_mode({}) == "off"
    assert post.postseason_mode({post.MODE_ENV: "Display"}) == "display"
    assert post.postseason_mode({post.MODE_ENV: "on"}) == "on"
    assert post.postseason_mode({post.MODE_ENV: "true"}) == "off"


def test_virtual_week_is_one_past_the_last_regular_week():
    assert post.virtual_week([_reg(1, 14), _reg(2, 15), _bowl(9, "A", "B")]) == 16
    assert post.virtual_week([]) is None


def test_as_virtual_week_keeps_fbs_pairs_and_marks_rows():
    out = post.as_virtual_week([_bowl(1, "A", "B"), _bowl(2, "C", "D", away_cls="fcs"), _reg(3, 1)], 16)
    assert [r["id"] for r in out] == [1]
    assert out[0]["week"] == 16 and out[0]["postseasonWeek"] == 1 and out[0]["seasonType"] == "postseason"


def test_off_returns_the_same_object(cache):
    rows = [_reg(1, 15)]
    assert post.with_postseason(rows, 2026, cache_dir=cache, env={}) is rows


def test_on_appends_bowls_at_the_virtual_week_once(cache):
    rows = [_reg(1, 15)]
    out = post.with_postseason(rows, 2026, cache_dir=cache, env={post.MODE_ENV: "display"})
    assert [(r["id"], r["week"]) for r in out] == [(1, 15), (901, 16), (902, 16)]
    again = post.with_postseason(out, 2026, cache_dir=cache, env={post.MODE_ENV: "on"})
    assert len(again) == 3


def test_week_state_off_drops_postseason_on_moves_the_board(monkeypatch, cache):
    rows = [_reg(1, 15, completed=True)]
    on_rows = post.with_postseason(rows, 2026, cache_dir=cache, env={post.MODE_ENV: "on"})
    now = 1_765_000_000.0  # 2025-12-06; kickoffs below are in the future of it
    monkeypatch.delenv(post.MODE_ENV, raising=False)
    off = build_week_state(2026, games=on_rows, now=now)
    assert set(off["weeks"]) == {"15"} and target_week_from_state(off, now=now) is None
    monkeypatch.setenv(post.MODE_ENV, "display")
    on = build_week_state(2026, games=on_rows, now=now)
    assert on["weeks"]["16"] == {"games": 2, "completed": 0, "unplayed": 2}
    assert target_week_from_state(on, now=now) == 16


def test_off_week_state_is_identical_to_regular_only(monkeypatch):
    monkeypatch.delenv(post.MODE_ENV, raising=False)
    rows = [_reg(1, 15), _bowl(9, "A", "B")]
    assert build_week_state(2026, games=rows, now=1.0) == build_week_state(2026, games=rows[:1], now=1.0)


def test_generator_reads_the_virtual_week_from_the_schedule(monkeypatch, cache):
    import scripts.generate_smartsim2_ncaaf_projections as gen
    from syndicate.features.football.sim_engine.smartsim2.historical_truth import ncaaf_historical_loader as loader

    schedule = post.with_postseason([_reg(1, 15)], 2026, cache_dir=cache, env={post.MODE_ENV: "on"})
    monkeypatch.setattr(loader, "load_games_season", lambda season, **_: schedule)
    monkeypatch.setenv(post.MODE_ENV, "on")
    index = gen.load_cfbd_games(2026, 16)
    assert {g["id"] for g in index.values()} == {901, 902}
    monkeypatch.delenv(post.MODE_ENV)
    assert gen._postseason_games_for_week(2026, 16) is None


def test_display_guard_withholds_only_postseason_edges():
    norm = str.lower
    pairs = post.postseason_pairs([_bowl(1, "Tulsa", "Kennesaw State"), _reg(2, 15)], norm)
    grid = [
        {"home_team": "Kennesaw State", "away_team": "Tulsa", "projection": {"edge_vs_market_pct": 4.2}},
        {"home_team": "Tulsa", "away_team": "Kennesaw State", "projection": {"edge_vs_market_pct": None}},
        {"home_team": "Army", "away_team": "Navy", "projection": {"edge_vs_market_pct": 3.0}},
    ]
    counts = post.apply_postseason_display_guard(
        grid, pairs, lambda r: frozenset((norm(r["home_team"]), norm(r["away_team"]))))
    assert counts == {"postseason_games": 1, "postseason_rows": 2, "postseason_edges_withheld": 1}
    assert grid[0]["projection"]["edge_vs_market_pct"] is None
    assert grid[0]["projection"]["withheld_edge_pct"] == 4.2
    assert grid[0]["projection"]["edge_unavailable_reason"] == post.REASON
    assert grid[2]["projection"]["edge_vs_market_pct"] == 3.0


def test_refresh_writes_refuses_short_and_throttles(tmp_path):
    rows = [_bowl(1, "A", "B"), _bowl(2, "C", "D")]
    out = post.refresh_postseason_cache(2026, cache_dir=tmp_path, now=100_000.0, fetch=lambda p, q: rows)
    assert out["status"] == "refreshed" and out["rows"] == 2
    assert [r["id"] for r in post.load_postseason_games(2026, cache_dir=tmp_path)] == [1, 2]
    path = post.cache_path(2026, tmp_path)
    import os
    os.utime(path, (0, 0))
    short = post.refresh_postseason_cache(2026, cache_dir=tmp_path, now=100_000.0 + 7 * 3600, fetch=lambda p, q: rows[:1])
    assert short["status"] == "short_payload_refused"
    throttled = post.refresh_postseason_cache(2026, cache_dir=tmp_path, now=100_000.0 + 8 * 3600, fetch=lambda p, q: rows)
    assert throttled["status"] == "throttled"
    empty = post.refresh_postseason_cache(2026, cache_dir=tmp_path, now=100_000.0 + 20 * 3600, fetch=lambda p, q: [])
    assert empty["status"] == "empty_payload_refused"


def test_refresh_never_raises(tmp_path):
    def boom(p, q):
        raise RuntimeError("quota")

    out = post.refresh_postseason_cache(2026, cache_dir=tmp_path, now=1.0, fetch=boom)
    assert out["status"] == "fetch_failed"

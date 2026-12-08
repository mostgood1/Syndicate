"""The NCAAF games cache age rule (`SYNDICATE_NCAAF_GAMES_CACHE_AGE_REFRESH`), lane ncaaf-schedule-refresh. DEFAULT OFF.

THE BUG. 2026-12-04: the fleet's `games_2026.json.gz` was last fetched 11-29 16:00Z. Conference championship games
scheduled after that (Mountain West, North Dakota State @ New Mexico) were never in it, so the board card had no
time, score, line or sim. Every row was completed or in the future, so `games_payload_is_stale` never fired.

REACHABILITY FIRST: off, a fresh-by-content cache is NOT refetched and no stamp is written (today's behaviour);
on, the same cache IS refetched when no successful fetch is stamped or the stamp is over a day old.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from syndicate.features.football.sim_engine.smartsim2.historical_truth import (  # noqa: E402
    ncaaf_historical_loader as loader,
)

NOW = 1_796_000_000.0
DAY = 24 * 3600.0


def _game(week, completed, kickoff_epoch, home="H", away="A"):
    import datetime as dt

    return {"week": week, "seasonType": "regular", "completed": completed, "homeTeam": f"{home}{week}",
            "awayTeam": f"{away}{week}",
            "startDate": dt.datetime.fromtimestamp(kickoff_epoch, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}


def _write(cache_dir: Path, games) -> Path:
    path = cache_dir / "games_2026.json.gz"
    cache_dir.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(games, fh)
    return path


@pytest.fixture
def setup(tmp_path, monkeypatch):
    # Fresh by CONTENT: one game played and completed, one in the future. Exactly the 12-04 shape.
    existing = [_game(14, True, NOW - 6 * DAY), _game(15, False, NOW + 2 * DAY)]
    path = _write(tmp_path, existing)
    fetched = existing + [_game(15, False, NOW + 0.5 * DAY, home="NewMexico", away="NDSU")]
    calls = []

    def fake_get(route, params, api_key=None, timeout=60.0):
        calls.append((route, dict(params)))
        return fetched

    monkeypatch.setattr(loader, "_cfbd_get_latched", fake_get)
    monkeypatch.delenv(loader.GAMES_AGE_REFRESH_ENV, raising=False)
    return tmp_path, path, calls


def _rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def test_REACHABILITY_off_keeps_todays_behaviour(setup):
    cache_dir, path, calls = setup
    out = loader.refresh_games_cache(2026, cache_dir=cache_dir, now=NOW)
    assert out["status"] == "fresh" and calls == []
    assert len(_rows(path)) == 2
    assert not (cache_dir / "games_2026.refreshed_at").exists()


def test_REACHABILITY_on_refetches_an_unstamped_cache_and_stamps_it(setup, monkeypatch):
    cache_dir, path, calls = setup
    monkeypatch.setenv(loader.GAMES_AGE_REFRESH_ENV, "on")
    out = loader.refresh_games_cache(2026, cache_dir=cache_dir, now=NOW)
    assert out["status"] == "refreshed" and len(calls) == 1
    assert any(g["homeTeam"] == "NewMexico15" for g in _rows(path))
    assert float((cache_dir / "games_2026.refreshed_at").read_text()) == NOW


def test_on_a_recent_stamp_is_fresh(setup, monkeypatch):
    cache_dir, _path, calls = setup
    monkeypatch.setenv(loader.GAMES_AGE_REFRESH_ENV, "1")
    (cache_dir / "games_2026.refreshed_at").write_text(str(NOW - 3600))
    assert loader.refresh_games_cache(2026, cache_dir=cache_dir, now=NOW)["status"] == "fresh"
    assert calls == []


def test_on_an_old_stamp_refetches(setup, monkeypatch):
    cache_dir, _path, calls = setup
    monkeypatch.setenv(loader.GAMES_AGE_REFRESH_ENV, "yes")
    (cache_dir / "games_2026.refreshed_at").write_text(str(NOW - DAY - 1))
    assert loader.refresh_games_cache(2026, cache_dir=cache_dir, now=NOW)["status"] == "refreshed"
    assert len(calls) == 1


def test_on_the_retry_throttle_still_applies(setup, monkeypatch):
    cache_dir, _path, calls = setup
    monkeypatch.setenv(loader.GAMES_AGE_REFRESH_ENV, "on")
    (cache_dir / "games_2026.refresh_attempt").write_text(str(NOW - 600))
    assert loader.refresh_games_cache(2026, cache_dir=cache_dir, now=NOW)["status"] == "throttled"
    assert calls == []


@pytest.mark.parametrize("value", ["", "off", "0", "false", "nope"])
def test_switch_values_that_are_off(monkeypatch, value):
    monkeypatch.setenv(loader.GAMES_AGE_REFRESH_ENV, value)
    assert loader.games_age_refresh_enabled() is False

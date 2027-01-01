"""The football season a date belongs to (syndicate/features/shared/football_season.py).

A football season is named for the year it starts, so January and February belong to the season that began the previous autumn. The worker used
`date.today().year` and from 2027-01-01 asked for a season with no schedule file while NFL and NCAAF playoff games were being played."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest

from syndicate.features.shared.football_season import football_season

REPO = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("day,expected", [
    (date(2026, 12, 31), 2026),
    (date(2027, 1, 1), 2026),
    (date(2027, 1, 19), 2026),
    (date(2027, 2, 14), 2026),
    (date(2027, 2, 28), 2026),
    (date(2027, 3, 1), 2027),
    (date(2027, 8, 20), 2027),
    (date(2027, 12, 31), 2027),
])
def test_season_by_date(day, expected):
    assert football_season(day) == expected


def test_default_uses_the_central_date(monkeypatch):
    from syndicate.features.shared import football_season as fs
    monkeypatch.setattr(fs, "central_today", lambda: date(2027, 1, 1))
    assert fs.football_season() == 2026


def test_the_refresh_worker_no_longer_takes_the_season_from_the_calendar_year():
    """Every `season = ...` in the worker goes through the helper; a bare `date.today().year` assignment would bring the bug back."""
    text = (REPO / "scripts" / "run_refresh_worker.py").read_text(encoding="utf-8")
    bad = [m.group(0) for m in re.finditer(r"^\s*season\s*=\s*date\.today\(\)\.year.*$", text, re.M)]
    assert bad == []
    assert text.count("football_season()") >= 9


def test_ncaaf_props_capture_season_on_new_years_day(monkeypatch):
    """2027-01-01 00:00 UTC is still Dec 31 in Central, and even on Jan 1 the playoff is season 2026: the capture must not file under 2027 week 1."""
    import importlib.util, sys
    spec = importlib.util.spec_from_file_location("refresh_odds_sources_ny", REPO / "scripts" / "refresh_odds_sources.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    from syndicate.features.shared import football_season as fs
    monkeypatch.setattr(fs, "central_today", lambda: date(2027, 1, 1))
    season, _week = mod._infer_ncaaf_context(None, None)
    assert season == 2026


def test_ncaaf_auto_refresh_does_not_skip_a_playoff_week(monkeypatch):
    import importlib.util, sys
    from datetime import datetime, timezone
    spec = importlib.util.spec_from_file_location("refresh_ncaaf_oddsapi_ny", REPO / "scripts" / "refresh_ncaaf_oddsapi.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    from syndicate.features.shared import football_season as fs
    monkeypatch.setattr(fs, "central_today", lambda: date(2027, 1, 1))
    assert mod._should_skip_auto_refresh(prediction_season=2026, latest_game_dt=datetime.now(timezone.utc)) is False

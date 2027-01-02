"""The football season a date belongs to (syndicate/features/shared/football_season.py).

A football season is named for the year it starts, so January and February belong to the season that began the previous autumn. The worker used
`date.today().year` and from 2027-01-01 asked for a season with no schedule file while NFL and NCAAF playoff games were being played."""
from __future__ import annotations

from datetime import date

import pytest

from syndicate.features.shared.football_season import football_season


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

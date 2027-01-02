"""The NFL / NCAAF season a date belongs to. One rule, used everywhere a football season is taken from a date.

WHY (2026-12-31, lane live-rail): the plain calendar year of today's date was used as the football season at ten places. A football season is named for the year it STARTS, so
January and February still belong to the season that began the previous autumn (NFL playoffs and the Super Bowl, the college playoff and title game). From
January 1 the calendar year names a season with no schedule file, `nfl_target_week(2027)` and `ncaaf_target_week(2027)` return None, and the live re-sim
ticks and the projection autoruns skip with `no_target_week` while real games are being played. The full suite failed at midnight UTC on the same line.

March to December are the calendar year (the new schedule is published in spring, and preseason, the regular season and the bowls are all in that season).
The date is Central time, the same clock the board uses, so the roll happens at midnight Central on every machine.
"""
from __future__ import annotations

from datetime import date

from syndicate.features.shared.timezone import central_today

LAST_MONTH_OF_PREVIOUS_SEASON = 2  # February


def football_season(today: date | None = None) -> int:
    d = today or central_today()
    return d.year - 1 if d.month <= LAST_MONTH_OF_PREVIOUS_SEASON else d.year

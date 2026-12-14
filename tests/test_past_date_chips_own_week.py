"""A past date more than 14 days old reaches the artifacts written the week after it (lead 2026-12-01).

11-26/11-27's NFL week-12 chips are undated and read `pregame` in their frozen copy; the 11-30 artifact holds them
final, but it is further than 14 dates back from 12-14. `SYNDICATE_PAST_DATE_CHIPS_OWN_WEEK` extends the search.
"""
from __future__ import annotations

from syndicate.blueprints import intelligence as bp


class _Index:
    def __init__(self, by_date):
        self.by_date = by_date
        self.reads = []

    def get(self, day):
        self.reads.append(day)
        return self.by_date.get(day, {})


def _chip(state):
    return {"sport": "nfl", "game_key": "G1", "state": state, "start_time_utc": None}


def _run(monkeypatch, on):
    if on:
        monkeypatch.setenv(bp.PAST_DATE_CHIPS_OWN_WEEK_ENV, "on")
    else:
        monkeypatch.delenv(bp.PAST_DATE_CHIPS_OWN_WEEK_ENV, raising=False)
    index = _Index({"2026-11-30": {("nfl", "G1"): _chip("final")}})
    chips = [_chip("pregame")]
    out = bp._refresh_from_newer_artifacts(chips, "2026-11-26", today="2026-12-14", artifacts=index)
    return chips, out, index


def test_off_a_date_beyond_the_window_stays_frozen(monkeypatch):
    chips, out, index = _run(monkeypatch, on=False)
    assert chips[0]["state"] == "pregame"
    assert out["resolved"] == 0 and out["rebuilt_sports"] == ["nfl"]
    assert "2026-11-30" not in index.reads


def test_on_the_week_after_resolves_it(monkeypatch):
    chips, out, index = _run(monkeypatch, on=True)
    assert chips[0]["state"] == "final"
    assert out["resolved"] == 1 and out["rebuilt_sports"] == []


def test_on_extension_is_bounded_and_never_after_today():
    order = bp._extend_with_following_days(["2026-12-14"], "2026-12-10", today="2026-12-12")
    assert order == ["2026-12-14", "2026-12-12", "2026-12-11"]
    assert len(bp._extend_with_following_days([], "2026-11-01", today="2026-12-14")) == 8
    assert bp._extend_with_following_days(["x"], "garbage", today="2026-12-14") == ["x"]

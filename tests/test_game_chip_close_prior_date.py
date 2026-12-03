"""The worker closes yesterday's chip artifact once its roll-over games end (todo #871, 2026-12-03)."""

from __future__ import annotations

import pytest

from syndicate.features.shared import game_chip_publisher as pub

DAY, TODAY = "2026-11-25", "2026-11-26"


def _chip(sport, key, state, start="2026-11-26T03:00:00Z", **extra):
    return {"sport": sport, "game_key": key, "state": state, "start_time_utc": start, **extra}


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    pub._state.pop("last_prior_close_at", None)
    monkeypatch.setenv(pub.PRIOR_DATE_CLOSE_ENV, "1")
    yield
    pub._state.pop("last_prior_close_at", None)


def _run(artifact, rebuilt, now=1000.0):
    calls = {"built": [], "written": []}

    def build(day, sports):
        calls["built"].append((day, list(sports)))
        return rebuilt

    out = pub.maybe_close_prior_date(TODAY, build=build, write=lambda d, c: calls["written"].append((d, c)),
                                     read=lambda d: {"chips": artifact} if d == DAY else None, now=now)
    return out, calls


def test_a_roll_over_game_is_closed_and_only_its_sport_rebuilt():
    artifact = [_chip("nba", "g1", "live"), _chip("nba", "g2", "final"), _chip("nhl", "h1", "final")]
    out, calls = _run(artifact, [_chip("nba", "g1", "final", away={"score": "101"}), _chip("nba", "g2", "final")])
    assert calls["built"] == [(DAY, ["nba"])]
    assert out == {"date": DAY, "open": 1, "closed": 1}
    day, written = calls["written"][0]
    assert day == DAY and written[0]["state"] == "final" and written[0]["away"] == {"score": "101"}
    assert written[1:] == artifact[1:]


def test_still_live_writes_nothing():
    out, calls = _run([_chip("nba", "g1", "live")], [_chip("nba", "g1", "live")])
    assert out is None and calls["written"] == []


def test_closed_dates_and_later_dated_chips_cost_nothing():
    later = _chip("nfl", "w1", "pregame", start="2026-11-30T18:00:00Z")
    out, calls = _run([_chip("nba", "g1", "final"), later], [])
    assert out is None and calls["built"] == []


def test_on_by_default_off_restores_and_throttled(monkeypatch):
    artifact = [_chip("nba", "g1", "live")]
    monkeypatch.setenv(pub.PRIOR_DATE_CLOSE_ENV, "off")
    assert _run(artifact, [_chip("nba", "g1", "final")])[1]["built"] == []
    monkeypatch.delenv(pub.PRIOR_DATE_CLOSE_ENV)
    assert pub.prior_date_close_enabled()
    _run(artifact, [_chip("nba", "g1", "live")], now=1000.0)
    assert _run(artifact, [_chip("nba", "g1", "final")], now=1300.0)[1]["built"] == []  # within 10 min
    assert _run(artifact, [_chip("nba", "g1", "final")], now=1700.0)[0]["closed"] == 1

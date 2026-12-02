"""A PAST date's final chip artifact is served whatever its age (lane past-date-chips-latency, 2026-11-29).

THE COST IT REMOVES, measured on the fleet: for a past date the worker's chip artifact is always older than the
120 s freshness bound, so every past-date `/api/board/game-chips` request rebuilt all nine sports inline in the
request thread. On Saturday 11-28 the three browser loads of 11-27's full board took 80.0, 72.5 and 68.7 s. Each
shared its web worker with the page's board query (36-50 s), a home-page embed build (35 s) and an overlay board
build, and the same build took 2-10 s for the 8 AM grader. The worker's last write for a past date lands after the
date ends (12:37-5:53 AM CST the next morning, 11-19..11-28), and on a clean date it equals the inline build on
every chip dated that day except `plays`, which the serve re-reads.

`off != on`: with SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT=off the same request builds inline
(`test_the_switch_off_restores_the_inline_build`), so the branch is reachable and is what changes the outcome.
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from syndicate.blueprints import intelligence as bp
from syndicate.features.shared.timezone import CENTRAL_TIMEZONE, central_today_iso


def _iso_z(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _past(days: int = 3) -> str:
    return (date.fromisoformat(central_today_iso()) - timedelta(days=days)).isoformat()


def _start_on(day: str, hour: int = 19) -> str:
    d = date.fromisoformat(day)
    return _iso_z(datetime(d.year, d.month, d.day, hour, 0, tzinfo=CENTRAL_TIMEZONE))


def _chip(sport: str, key: str, day: str, state: str = "final", **extra) -> dict:
    chip = {"sport": sport, "game_key": key, "state": state, "start_time_utc": _start_on(day)}
    chip.update(extra)
    return chip


def _artifact(chips, *, written_at: str | None = None) -> dict:
    return {
        "written_at": written_at or _iso_z(datetime.now(timezone.utc) - timedelta(seconds=600)),
        "chips": chips,
    }


@pytest.fixture()
def client():
    from flask import Flask

    app = Flask(__name__)
    app.register_blueprint(bp.intelligence_bp)
    return app.test_client()


def _get(client, selected, artifacts, *, env=None, sports="nba,soccer", build_raises=False):
    """GET the endpoint with `artifacts` as the worker's store ({date: payload}); returns (body, built, plays)."""
    calls = {"built": 0, "built_sports": [], "plays": [], "linescores": 0}

    def fake_build(selected_date, sports_list):
        calls["built"] += 1
        calls["built_sports"].append(list(sports_list))
        if build_raises:
            raise RuntimeError("provider exploded")
        return [{"sport": "nba", "game_key": "inline", "state": "final"}]

    def fake_plays(chips, day, *, cards=None):
        calls["plays"].append(day)
        for chip in chips:
            chip["plays"] = {"total": 1, "from": "record"}

    def fake_linescores(chips, day):
        calls["linescores"] += 1

    def fake_read(day):
        payload = artifacts.get(day)
        # A fresh copy per read, as the store's JSON decode gives.
        return None if payload is None else {**payload, "chips": [dict(c) for c in payload["chips"]]}

    env = {"SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT": "", **(env or {})}
    with patch("pipeline.intelligence_state.read_game_chips", side_effect=fake_read), \
         patch.object(bp, "build_game_chips", side_effect=fake_build), \
         patch("syndicate.features.shared.game_chip_plays.attach_plays", side_effect=fake_plays), \
         patch("syndicate.features.shared.game_chip_scoreboard.attach_served_linescores", side_effect=fake_linescores), \
         patch.dict(os.environ, env):
        body = client.get(f"/api/board/game-chips?date={selected}&sports={sports}").get_json()
    return body, calls


def test_a_final_past_date_artifact_is_served_without_building(client):
    day = _past()
    body, calls = _get(client, day, {day: _artifact([_chip("nba", "g1", day), _chip("nhl", "g2", day)])})
    assert body["source"] == "worker_artifact_past_date"
    assert calls["built"] == 0, "a final past date must not rebuild inline"
    assert [c["game_key"] for c in body["chips"]] == ["g1"], "the sports filter still applies"
    assert body["past_date_artifact"]["used"] is True
    assert body["past_date_artifact"]["reason"] == "ok"
    assert calls["linescores"] == 1


def test_the_switch_off_restores_the_inline_build(client):
    # off != on: the SAME request, the switch the only difference.
    day = _past()
    store = {day: _artifact([_chip("nba", "g1", day)])}
    on, on_calls = _get(client, day, store)
    off, off_calls = _get(client, day, store, env={"SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT": "off"})
    assert on["source"] == "worker_artifact_past_date" and on_calls["built"] == 0
    assert off["source"] == "inline_artifact_stale" and off_calls["built"] == 1
    assert off["past_date_artifact"] == {"used": False, "reason": "off"}
    assert [c["game_key"] for c in off["chips"]] == ["inline"]


def test_plays_are_re_read_from_the_record(client):
    # Prop grading lands after the worker's last write: `plays.prop_results` was the only field that differed
    # from the inline build on 11-21 / 11-26 / 11-27.
    day = _past()
    stale_plays = {"total": 1, "prop_results": {"win": 0, "loss": 0, "pending": 9}}
    body, calls = _get(client, day, {day: _artifact([_chip("nba", "g1", day, plays=stale_plays)])})
    assert calls["plays"] == [day]
    assert body["chips"][0]["plays"] == {"total": 1, "from": "record"}


def test_today_keeps_the_120s_rule(client):
    today = central_today_iso()
    body, calls = _get(client, today, {today: _artifact([_chip("nba", "g1", today)])})
    assert body["source"] == "inline_artifact_stale"
    assert calls["built"] == 1
    assert body["past_date_artifact"] is None


def test_an_artifact_written_before_the_day_ended_builds_inline(client):
    day = _past()
    d = date.fromisoformat(day)
    late_evening = _iso_z(datetime(d.year, d.month, d.day, 23, 30, tzinfo=CENTRAL_TIMEZONE))
    body, calls = _get(client, day, {day: _artifact([_chip("nba", "g1", day)], written_at=late_evening)})
    assert calls["built"] == 1
    assert body["past_date_artifact"] == {"used": False, "reason": "written_before_day_end"}


def test_a_stale_live_chip_rebuilds_only_its_sport(client):
    # 11-25's last write held 5 NBA and 3 NCAAB games `live` at 5:32 AM CST; the inline build had them final.
    # No newer artifact lists an NBA game of a past day, so NBA alone is rebuilt; soccer stays the artifact's.
    day = _past()
    store = {day: _artifact([_chip("nba", "g1", day, state="live"), _chip("soccer", "s1", day)])}
    body, calls = _get(client, day, store)
    assert body["source"] == "worker_artifact_past_date"
    assert calls["built_sports"] == [["nba"]], "one sport, not the whole date"
    assert [c["game_key"] for c in body["chips"]] == ["inline", "s1"], "the rebuilt sport keeps its place"
    assert body["past_date_artifact"]["rebuilt_sports"] == ["nba"]
    assert body["past_date_artifact"]["resolved"] == 0


def test_a_stale_live_chip_takes_a_newer_artifacts_copy_without_building(client):
    # 11-28's DAL @ POR sat at `101'` in its own date's last write; a newer artifact listing the same game was
    # built later from the same sources an inline build reads.
    day = _past(2)
    newer = _past(1)
    store = {
        day: _artifact([_chip("soccer", "dal-por", day, state="live", status_token="101'")]),
        newer: _artifact([_chip("soccer", "dal-por", day, state="final", status_token="FT")]),
    }
    body, calls = _get(client, day, store, sports="soccer")
    assert calls["built"] == 0
    assert body["chips"][0]["state"] == "final"
    assert body["past_date_artifact"]["resolved"] == 1
    assert body["past_date_artifact"]["rebuilt_sports"] == []


def test_an_unclosed_pregame_chip_of_that_day_takes_todays_copy(client):
    # 11-25's last write held GB @ LA (NFL week 12) undated and `pregame`; the inline build had it FINAL, and
    # today's artifact (the same week's chips) lists it final.
    day = _past(4)
    today = central_today_iso()
    frozen = {"sport": "nfl", "game_key": "2026_12_GB_LA", "state": "pregame", "start_time_utc": None}
    store = {
        day: _artifact([frozen]),
        today: _artifact([_chip("nfl", "2026_12_GB_LA", day, state="final", status_token="FINAL")]),
    }
    body, calls = _get(client, day, store, sports="nfl")
    assert calls["built"] == 0
    assert body["chips"][0]["state"] == "final"
    assert body["past_date_artifact"]["stale"] == 1
    assert body["past_date_artifact"]["resolved"] == 1


def test_a_later_dated_game_with_no_own_date_artifact_takes_todays_copy(client):
    # 11-27's two postponed soccer games (dated 12-03) read `pregame` in the frozen copy; no 12-03 artifact
    # exists, and today's lists them postponed.
    day = _past(2)
    today = central_today_iso()
    future = (date.fromisoformat(today) + timedelta(days=4)).isoformat()
    store = {
        day: _artifact([_chip("soccer", "s-ppd", future, state="pregame")]),
        today: _artifact([_chip("soccer", "s-ppd", future, state="postponed")]),
    }
    body, calls = _get(client, day, store, sports="soccer")
    assert calls["built"] == 0
    assert body["chips"][0]["state"] == "postponed"
    assert body["past_date_artifact"]["spliced"] == 1


def test_a_suspended_chip_of_that_day_is_refreshed(client):
    day = _past()
    body, calls = _get(client, day, {day: _artifact([_chip("nba", "g1", day, state="suspended")])})
    assert calls["built_sports"] == [["nba"]], "suspended is not over: no newer copy, so its sport is rebuilt"


def test_terminal_chips_of_that_day_are_never_refreshed(client):
    day = _past()
    today = central_today_iso()
    store = {
        day: _artifact([_chip("nba", "a", day), _chip("nba", "b", day, state="postponed"),
                        _chip("nba", "c", day, state="cancelled")]),
        today: _artifact([_chip("nba", "a", day, state="live")]),
    }
    body, calls = _get(client, day, store, sports="nba")
    assert calls["built"] == 0
    assert [c["state"] for c in body["chips"]] == ["final", "postponed", "cancelled"]
    assert body["past_date_artifact"]["stale"] == 0


def test_the_newest_artifact_wins(client):
    day = _past(3)
    store = {
        day: _artifact([_chip("soccer", "g", day, state="live")]),
        _past(2): _artifact([_chip("soccer", "g", day, state="live", status_token="older")]),
        _past(0): _artifact([_chip("soccer", "g", day, state="final", status_token="newest")]),
    }
    body, _calls = _get(client, day, store, sports="soccer")
    assert body["chips"][0]["status_token"] == "newest"


def test_an_undated_live_chip_counts_as_that_days(client):
    day = _past()
    chip = {"sport": "nba", "game_key": "g1", "state": "live"}
    body, calls = _get(client, day, {day: _artifact([chip])})
    assert calls["built_sports"] == [["nba"]]
    assert body["past_date_artifact"]["rebuilt_sports"] == ["nba"]


def test_a_failed_rebuild_keeps_the_artifacts_copy(client):
    day = _past()
    body, calls = _get(client, day, {day: _artifact([_chip("nba", "g1", day, state="live")])}, build_raises=True)
    assert body["source"] == "worker_artifact_past_date"
    assert [c["game_key"] for c in body["chips"]] == ["g1"]
    assert body["past_date_artifact"]["rebuild_failed"] is True


def test_a_missing_artifact_builds_inline_and_says_why(client):
    day = _past()
    body, calls = _get(client, day, {})
    assert body["source"] == "inline_artifact_missing"
    assert calls["built"] == 1
    assert body["past_date_artifact"] == {"used": False, "reason": "no_artifact"}


def test_later_dated_games_take_their_own_dates_artifact(client):
    # A date's list also holds later games (soccer's matchday window, the NFL week). They are not that day's,
    # so a live one does not block, and each takes its state from the artifact of the day it is on.
    day = _past(3)
    later = _past(1)
    store = {
        day: _artifact([
            _chip("soccer", "s-today", day),
            _chip("soccer", "s-later", later, state="pregame"),
            _chip("soccer", "s-future-unknown", later, state="pregame"),
        ]),
        later: _artifact([_chip("soccer", "s-later", later, state="final", away={"score": "2"})]),
    }
    body, calls = _get(client, day, store, sports="soccer")
    assert calls["built"] == 0
    by_key = {c["game_key"]: c for c in body["chips"]}
    assert by_key["s-later"]["state"] == "final"
    assert by_key["s-later"]["away"] == {"score": "2"}
    assert by_key["s-future-unknown"]["state"] == "pregame", "no copy elsewhere: the frozen one stays"
    assert by_key["s-today"]["state"] == "final"
    assert body["past_date_artifact"]["spliced"] == 1


def test_a_later_dated_game_frozen_in_its_own_dates_artifact_takes_a_newer_final_copy(client):
    # The fleet, read 2026-12-02: 11-26's NFL chips held 10 week-12 games dated 11-29 `pregame`. 11-29's last write
    # predated their end, today's lists week 13 only, and 11-30's artifact holds them final.
    day = _past(6)
    sunday = _past(3)
    monday = _past(2)
    today = central_today_iso()
    store = {
        day: _artifact([_chip("nfl", "w12-thu", day), _chip("nfl", "w12-sun", sunday, state="pregame")]),
        sunday: _artifact([_chip("nfl", "w12-sun", sunday, state="pregame")]),
        monday: _artifact([_chip("nfl", "w12-sun", sunday, state="final", away={"score": "24"})]),
        today: _artifact([_chip("nfl", "w13-sun", today, state="pregame")]),
    }
    body, calls = _get(client, day, store, sports="nfl")
    assert calls["built"] == 0
    by_key = {c["game_key"]: c for c in body["chips"]}
    assert by_key["w12-sun"]["state"] == "final"
    assert by_key["w12-sun"]["away"] == {"score": "24"}
    assert body["past_date_artifact"]["spliced"] == 1


def test_a_later_dated_game_whose_day_has_not_ended_keeps_todays_copy(client):
    # A later game dated TODAY has no newer day to look in: today's copy stands, terminal or not.
    day = _past(2)
    today = central_today_iso()
    store = {
        day: _artifact([_chip("nfl", "g-today", today, state="pregame")]),
        today: _artifact([_chip("nfl", "g-today", today, state="live")]),
    }
    body, calls = _get(client, day, store, sports="nfl")
    assert body["chips"][0]["state"] == "live"


def test_a_live_later_dated_game_does_not_block_the_past_date():
    day = _past(3)
    later = _past(0)
    published = _artifact([_chip("nba", "g1", day), _chip("soccer", "s1", later, state="live")])
    assert bp._past_date_chip_artifact_decision(day, published) == (True, "ok")


@pytest.mark.parametrize(
    "selected, published, reason",
    [
        ("not-a-date", {"chips": [], "written_at": "2026-11-28T11:00:00Z"}, "bad_date"),
        ("2026-11-27", {"chips": [], "written_at": "garbage"}, "undateable"),
        ("2026-11-27", {"chips": [], "written_at": ""}, "undateable"),
        ("2026-11-27", {"written_at": "2026-11-28T11:53:15Z"}, "no_artifact"),
        ("2026-11-27", None, "no_artifact"),
        # 2026-11-28 06:00Z is 00:00 CST: the earliest write that counts.
        ("2026-11-27", {"chips": [], "written_at": "2026-11-28T05:59:59Z"}, "written_before_day_end"),
        ("2026-11-27", {"chips": [], "written_at": "2026-11-28T06:00:00Z"}, "ok"),
        # The fleet's own 11-27 artifact: written 5:53 AM CST 11-28, nothing live.
        ("2026-11-27", {"chips": [{"sport": "nba", "state": "final"}], "written_at": "2026-11-28T11:53:15Z"}, "ok"),
        ("2026-11-29", {"chips": [], "written_at": "2026-11-30T11:00:00Z"}, "not_past"),
    ],
)
def test_the_decision_names_each_refusal(selected, published, reason):
    used, why = bp._past_date_chip_artifact_decision(selected, published, today="2026-11-29")
    assert why == reason
    assert used is (reason == "ok")

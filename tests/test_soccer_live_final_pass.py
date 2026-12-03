"""A soccer match still in play at the midnight-Central roll is finished by the next day's tick
(lane soccer-live-final-pass). `SYNDICATE_SOCCER_LIVE_FINAL_PASS`: absent = off = today's date only."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import poll_soccer_live_state as P

SWITCH = P.FINAL_PASS_SWITCH


def _write(root: Path, league: str, date: str, boxes: dict) -> Path:
    path = root / league / "api" / "live_state" / f"live_state_{date}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"league": league, "date": date, "games": {}, "match_box": boxes}), encoding="utf-8")
    return path


STUCK = {"event_id": "401933721", "status_state": "in", "final": False, "status_detail": "Penalties",
         "home_team": "Portland Timbers", "away_team": "FC Dallas", "score_home": "2", "score_away": "2"}
DONE = {"event_id": "1", "status_state": "post", "final": True, "status_detail": "FT",
        "home_team": "A", "away_team": "B", "score_home": "1", "score_away": "0"}


@pytest.fixture
def tick(monkeypatch, tmp_path):
    polled: list[tuple[str, str]] = []

    def fake_poll(league, iso_date, *, source_root, out_root, simulations, fixture_cache=None):
        polled.append((league, iso_date))
        return {"league": league, "date": iso_date, "games": {}, "match_box": {}}

    monkeypatch.setattr(P, "poll_league", fake_poll)
    monkeypatch.setattr(P, "active_leagues_for_date", lambda d: ["mls", "epl"])

    def run():
        return P.poll_active_leagues_for_tick("2026-11-29", source_root=tmp_path, out_root=tmp_path, simulations=10)

    return run, polled, tmp_path


@pytest.mark.parametrize("value", [None, "", "off", "0", "shadow"])
def test_off_polls_today_only_and_returns_the_same_keys(monkeypatch, tick, value):
    run, polled, root = tick
    _write(root, "mls", "2026-11-28", {"401933721": STUCK})
    if value is None:
        monkeypatch.delenv(SWITCH, raising=False)
    else:
        monkeypatch.setenv(SWITCH, value)
    result = run()
    assert polled == [("mls", "2026-11-29"), ("epl", "2026-11-29")]
    assert "finalPass" not in result


def test_on_repolls_only_the_stuck_league_for_the_previous_date(monkeypatch, tick):
    run, polled, root = tick
    _write(root, "mls", "2026-11-28", {"401933721": STUCK, "1": DONE})
    _write(root, "epl", "2026-11-28", {"1": DONE})
    _write(root, "mls", "2026-11-27", {"401933721": STUCK})          # two days back: out of scope
    monkeypatch.setenv(SWITCH, "on")
    result = run()
    assert polled == [("mls", "2026-11-29"), ("epl", "2026-11-29"), ("mls", "2026-11-28")]
    assert result["finalPass"]["date"] == "2026-11-28"
    assert [x["league"] for x in result["finalPass"]["leagues"]] == ["mls"]


def test_on_with_nothing_stuck_fetches_nothing(monkeypatch, tick):
    run, polled, root = tick
    _write(root, "mls", "2026-11-28", {"1": DONE})
    _write(root, "epl", "2026-11-28", {"2": {**DONE, "event_id": "2"}, "3": {"status_state": "pre"}})
    monkeypatch.setenv(SWITCH, "on")
    result = run()
    assert polled == [("mls", "2026-11-29"), ("epl", "2026-11-29")]
    assert result["finalPass"]["leagues"] == []


def test_unplayed_and_corrupt_files_are_not_stuck(tmp_path):
    _write(tmp_path, "mls", "2026-11-28", {"9": {**STUCK, "status_detail": "Postponed"}})
    bad = tmp_path / "epl" / "api" / "live_state" / "live_state_2026-11-28.json"
    bad.parent.mkdir(parents=True)
    bad.write_text("{not json", encoding="utf-8")
    assert P._stuck_leagues("2026-11-28", out_root=tmp_path) == []


def test_a_failing_repoll_never_fails_the_tick(monkeypatch, tick):
    run, polled, root = tick
    _write(root, "mls", "2026-11-28", {"401933721": STUCK})
    real = P.poll_league

    def flaky(league, iso_date, **kw):
        if iso_date == "2026-11-28":
            raise RuntimeError("espn down")
        return real(league, iso_date, **kw)

    monkeypatch.setattr(P, "poll_league", flaky)
    monkeypatch.setenv(SWITCH, "on")
    result = run()
    assert "espn down" in result["finalPass"]["errors"]["mls"]
    assert result["errors"] == {}


def test_the_real_poll_league_finalises_the_stuck_box(monkeypatch, tmp_path):
    """Through the real `poll_league` with ESPN stubbed: yesterday's box flips to final, the other is untouched."""
    _write(tmp_path, "mls", "2026-11-28", {"401933721": STUCK, "1": DONE})
    asked = []

    def fake_events(league, *, date_windows, statuses=None, timeout=20):
        asked.append((tuple(date_windows), frozenset(statuses or ())))
        if "post" in (statuses or ()):
            return [{"event_id": "401933721", "status_state": "post"}, {"event_id": "1", "status_state": "post"}]
        return []

    built = []

    def fake_boxes(league, iso_date, *, out_path, summaries):
        prior = json.loads(out_path.read_text(encoding="utf-8"))["match_box"]
        built.append(iso_date)
        return {**prior, "401933721": {**prior["401933721"], "status_state": "post", "final": True,
                                         "status_detail": "FT-Pens"}}

    monkeypatch.setattr(P, "fetch_events", fake_events)
    monkeypatch.setattr(P, "_build_match_boxes", fake_boxes)
    monkeypatch.setenv(SWITCH, "on")
    out = P._previous_date_final_pass("2026-11-29", source_root=tmp_path, out_root=tmp_path, simulations=10)
    assert out["leagues"] == [{"league": "mls", "still_in_play": 0}]
    assert built == ["2026-11-28"] and {w for w, _ in asked} == {("20261128",)}
    saved = json.loads((tmp_path / "mls/api/live_state/live_state_2026-11-28.json").read_text(encoding="utf-8"))
    assert saved["match_box"]["401933721"]["final"] is True and saved["match_box"]["1"] == DONE
    assert P._stuck_leagues("2026-11-28", out_root=tmp_path) == []            # the next tick does nothing

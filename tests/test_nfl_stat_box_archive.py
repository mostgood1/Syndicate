"""Final NFL games archive the full-stat rows (receptions etc.) behind a switch."""
from __future__ import annotations

import json

import pytest

from syndicate.features.nfl import live_player_box as lpb

SUMMARY = {
    "boxscore": {
        "players": [
            {
                "team": {"abbreviation": "NE"},
                "statistics": [
                    {
                        "name": "receiving",
                        "keys": ["receptions", "receivingYards", "receivingTouchdowns", "receivingTargets"],
                        "athletes": [{"athlete": {"displayName": "Zed Rec"}, "stats": ["7", "81", "1", "9"]}],
                    }
                ],
            }
        ]
    }
}


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    monkeypatch.setattr(lpb, "_cache", {})
    monkeypatch.setattr(lpb, "_archived_events", set())
    monkeypatch.setattr(lpb, "_fetch_summary", lambda event_id: SUMMARY)
    monkeypatch.setattr(lpb, "_in_web_request", lambda: False)
    monkeypatch.setattr(lpb, "stat_archive_path", lambda event_id: tmp_path / f"stat_{event_id}.json")
    monkeypatch.setattr(lpb, "persist_event", lambda *a, **k: {"recorded": False, "archived": False})
    return tmp_path


def _run():
    lpb.nfl_player_box_index([("e1", True)])


def test_off_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_NFL_STAT_BOX_ARCHIVE", raising=False)
    _run()
    assert not list(tmp_path.glob("stat_*.json"))


def test_on_archives_receptions_for_final_only(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_NFL_STAT_BOX_ARCHIVE", "on")
    lpb.nfl_player_box_index([("live1", False)])
    assert not list(tmp_path.glob("stat_*.json"))
    lpb._cache.clear()
    _run()
    rec = json.loads((tmp_path / "stat_e1.json").read_text())
    assert rec["final"] is True
    assert rec["rows"][0]["receptions"] == 7.0 and rec["rows"][0]["targets"] == 9.0


def test_never_overwrites(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_NFL_STAT_BOX_ARCHIVE", "on")
    target = tmp_path / "stat_e1.json"
    target.write_text("keep")
    _run()
    assert target.read_text() == "keep"

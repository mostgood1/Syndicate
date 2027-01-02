from __future__ import annotations

import json

from scripts import backfill_nfl_stat_box_archives as bf
from syndicate.features.nfl import live_player_box as lpb

SUMMARY = {"boxscore": {"players": [{"team": {"abbreviation": "NE"}, "statistics": [{
    "name": "receiving", "keys": ["receptions", "receivingYards", "receivingTouchdowns", "receivingTargets"],
    "athletes": [{"athlete": {"displayName": "Zed Rec"}, "stats": ["7", "81", "1", "9"]}]}]}]}}


def test_backfill_writes_once_without_the_switch_and_respects_limit(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_NFL_STAT_BOX_ARCHIVE", raising=False)
    monkeypatch.setattr(lpb, "stat_archive_path", lambda eid: tmp_path / f"s_{eid}.json")
    calls = []
    monkeypatch.setattr(lpb, "_fetch_summary", lambda eid: calls.append(eid) or SUMMARY)
    (tmp_path / "s_e3.json").write_text("keep")
    out = bf.backfill(["e1", "e2", "e3", "e4"], pause=0, limit=2, dry_run=False)
    assert out["written"] == 2 and out["already"] == 1 and calls == ["e1", "e2"]
    assert json.loads((tmp_path / "s_e1.json").read_text())["rows"][0]["receptions"] == 7.0
    assert (tmp_path / "s_e3.json").read_text() == "keep"
    again = bf.backfill(["e1", "e2"], pause=0, limit=5, dry_run=False)
    assert again["already"] == 2 and len(calls) == 2


def test_dry_run_fetches_nothing(monkeypatch, tmp_path):
    monkeypatch.setattr(lpb, "stat_archive_path", lambda eid: tmp_path / f"s_{eid}.json")
    monkeypatch.setattr(lpb, "_fetch_summary", lambda eid: (_ for _ in ()).throw(AssertionError("fetched")))
    assert bf.backfill(["e1", "e2"], pause=0, limit=9, dry_run=True)["would_fetch"] == 2


def test_event_ids_from_card_archive(tmp_path):
    (tmp_path / "player_box_e401.json").write_text("{}")
    (tmp_path / "other.json").write_text("{}")
    assert bf.archived_event_ids(tmp_path) == ["401"]

"""Order candidates (props census 2026-12-06): default-off, disk-only, uncapped by display.

Fixture EVs stay under ~5.26 for the reason `test_layer2_game_cap.py` documents.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import layer2_order_candidates as loc
from syndicate.features.shared.layer2_board import select_shortlist

_NOW = datetime(2026, 12, 6, 18, 0, tzinfo=timezone.utc)


def _row(*, event_id, ev, kind="prop", sport="nba", player="p"):
    return {
        "sport": sport,
        "kind": kind,
        "event_id": event_id,
        "market": "player_points",
        "player_name": player,
        "ev_pct": ev,
        "commence_time": (_NOW + timedelta(hours=3)).isoformat().replace("+00:00", "Z"),
        "quote": {"book_age_seconds": 60.0},
        "score": {"score": ev},
    }


def _pool():
    # 30 props on one game: the per-game cap keeps only a few on the display board.
    rows = [_row(event_id="g1", ev=4.0 - i * 0.05, player=f"p{i}") for i in range(30)]
    rows += [_row(event_id="g1", ev=3.0, kind="game")]
    return rows


def test_off_is_byte_identical():
    a = select_shortlist(_pool(), now=_NOW)
    b = select_shortlist(_pool(), now=_NOW, collect_order_candidates=False)
    assert "order_candidates" not in a
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def test_on_collects_props_the_display_caps_cut():
    off = select_shortlist(_pool(), now=_NOW)
    on = select_shortlist(_pool(), now=_NOW, collect_order_candidates=True)
    candidates = on.pop("order_candidates")
    # reachability: on != off, and the display board itself is unchanged
    assert json.dumps(off, sort_keys=True, default=str) == json.dumps(on, sort_keys=True, default=str)
    displayed_props = [r for r in off["rows"] if r["kind"] == "prop"]
    assert len(candidates) > len(displayed_props)
    assert all(r["kind"] == "prop" for r in candidates)


def test_flag_parsing(monkeypatch):
    monkeypatch.delenv(loc.FLAG, raising=False)
    assert loc.enabled() is False
    for value in ("1", "on", "TRUE", "yes"):
        monkeypatch.setenv(loc.FLAG, value)
        assert loc.enabled() is True
    for value in ("0", "off", ""):
        monkeypatch.setenv(loc.FLAG, value)
        assert loc.enabled() is False


def test_write_and_read_round_trip(monkeypatch, tmp_path):
    monkeypatch.setattr(loc, "order_candidates_path", lambda d: tmp_path / "layer2" / f"oc_{d}.json")
    rows = [_row(event_id="g1", ev=1.0), _row(event_id="g2", ev=2.0, sport="nhl")]
    summary = loc.write_order_candidates(rows, "2026-12-06", now=_NOW)
    assert summary["rows"] == 2
    assert summary["rows_by_sport"] == {"nba": 1, "nhl": 1}
    assert "error" not in summary and summary["bytes"] > 0
    payload = loc.read_order_candidates("2026-12-06")
    assert payload["version"] == loc.ARTIFACT_VERSION
    assert len(payload["rows"]) == 2
    assert not list((tmp_path / "layer2").glob("*.tmp*"))


def test_write_never_raises(monkeypatch, tmp_path):
    blocker = tmp_path / "file"
    blocker.write_text("x")
    monkeypatch.setattr(loc, "order_candidates_path", lambda d: blocker / "sub" / "oc.json")
    summary = loc.write_order_candidates([_row(event_id="g", ev=1.0)], "2026-12-06")
    assert "error" in summary


def test_default_path_is_under_the_data_root(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    path = loc.order_candidates_path("2026-12-06")
    assert str(path).startswith(str(tmp_path))

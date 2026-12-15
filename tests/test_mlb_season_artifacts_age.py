"""Age alarm for the MLB season artifacts (plan row 16, 2026-12-14)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from scripts import publish_mlb_season_artifacts as m


def _write(root, season, when):
    for _s, tmpl in m.BUILDERS:
        p = root / tmpl.format(season=season)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"generated_at": when}), encoding="utf-8")


def test_rebuild_only_on_monday_unless_daily_flag():
    monday = datetime(2027, 4, 5, 9, tzinfo=timezone.utc)
    tuesday = monday + timedelta(days=1)
    assert m.rebuild_today(monday, {}) is True
    assert m.rebuild_today(tuesday, {}) is False  # default off: absent flag keeps the weekly cadence
    assert m.rebuild_today(tuesday, {m.DAILY_ENV: "1"}) is True
    assert m.rebuild_today(tuesday, {m.DAILY_ENV: "0"}) is False


def test_stale_artifacts_reads_generated_at(tmp_path):
    now = datetime(2027, 4, 6, 9, tzinfo=timezone.utc)
    _write(tmp_path, 2027, (now - timedelta(days=2)).isoformat())
    assert m.stale_artifacts(tmp_path, 2027, now) == []
    _write(tmp_path, 2027, (now - timedelta(days=9)).isoformat())
    assert len(m.stale_artifacts(tmp_path, 2027, now)) == len(m.BUILDERS)


def test_missing_artifact_is_stale(tmp_path):
    now = datetime(2027, 4, 6, 9, tzinfo=timezone.utc)
    assert len(m.stale_artifacts(tmp_path, 2027, now)) == len(m.BUILDERS)

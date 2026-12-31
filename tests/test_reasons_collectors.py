"""Reason-data collectors: the freshness check and the NHL daily stop (no network)."""
from __future__ import annotations

import csv
import datetime as dt
import gzip
import importlib.util
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _gz(path: Path, rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def test_check_flags_old_snap_counts_and_clears_when_fresh(tmp_path):
    chk = _load("reasons_feeds_check")
    now = dt.datetime(2026, 12, 31, 12, tzinfo=dt.timezone.utc)
    pack, farm, nhl = tmp_path / "pack", tmp_path / "farm", tmp_path / "nhl"
    _gz(pack / "snap_counts" / "snap_counts_2026.csv.gz", [{"week": "15", "game_type": "REG"}])
    _gz(pack / "schedules" / "schedules_games.csv.gz", [
        {"season": "2026", "game_type": "REG", "week": "16", "gameday": "2026-12-20"},
        {"season": "2026", "game_type": "REG", "week": "17", "gameday": "2026-12-30"}])
    p = pack / "snap_counts" / "snap_counts_2026.csv.gz"
    os.utime(p, (now.timestamp() - 3600, now.timestamp() - 3600))
    rows = {r["feed"]: r for r in chk.evaluate(farm, pack, nhl, now)}
    snap = rows["nfl snap_counts"]
    assert snap["status"] == "STALE" and "week 16" in snap["why"]  # file is fresh by age, one week behind by content
    _gz(p, [{"week": "16", "game_type": "REG"}])
    os.utime(p, (now.timestamp() - 3600, now.timestamp() - 3600))
    assert {r["feed"]: r for r in chk.evaluate(farm, pack, nhl, now)}["nfl snap_counts"]["status"] == "FRESH"


def test_check_old_file_is_stale_in_season_and_offseason_otherwise(tmp_path):
    chk = _load("reasons_feeds_check")
    pack, farm, nhl = tmp_path / "pack", tmp_path / "farm", tmp_path / "nhl"
    f = pack / "pfr_def" / "advstats_week_def_2026.csv.gz"
    _gz(f, [{"week": "1"}])
    now = dt.datetime(2026, 12, 31, tzinfo=dt.timezone.utc)
    os.utime(f, (now.timestamp() - 200 * 3600,) * 2)
    assert {r["feed"]: r for r in chk.evaluate(farm, pack, nhl, now)}["nfl pfr_def"]["status"] == "STALE"
    july = dt.datetime(2026, 7, 15, tzinfo=dt.timezone.utc)
    assert {r["feed"]: r for r in chk.evaluate(farm, pack, nhl, july)}["nfl pfr_def"]["status"] == "OFFSEASON"


def test_nhl_content_check_catches_a_file_that_is_rewritten_but_old(tmp_path):
    chk = _load("reasons_feeds_check")
    now = dt.datetime(2026, 12, 31, 12, tzinfo=dt.timezone.utc)
    nhl = tmp_path / "nhl"
    f = nhl / "nhl_pp_toi_2026.csv.gz"
    _gz(f, [{"game_date": "2026-12-10"}])
    got = {r["feed"]: r for r in chk.evaluate(tmp_path / "farm", tmp_path / "pack", nhl, now)}["nhl pp/sh minutes"]
    assert got["status"] == "STALE" and "2026-12-10" in got["why"]
    _gz(f, [{"game_date": "2026-12-30"}])
    assert {r["feed"]: r for r in chk.evaluate(tmp_path / "farm", tmp_path / "pack", nhl, now)}["nhl pp/sh minutes"]["status"] == "FRESH"


def test_notify_runs_once_for_a_standing_breach(tmp_path, monkeypatch):
    chk = _load("reasons_feeds_check")
    out = tmp_path / "sent.txt"
    argv = ["x", "--farm", str(tmp_path / "farm"), "--nfl-pack", str(tmp_path / "pack"), "--nhl", str(tmp_path / "nhl"),
            "--notify-cmd", f"cat >> {out}", "--now", "2026-12-31T12:00:00+00:00"]
    for _ in range(3):
        monkeypatch.setattr(sys, "argv", argv)
        assert chk.main() == 1
    assert out.read_text().count("reason-data feeds not fresh") == 1
    assert list((tmp_path / "farm").glob("ALERT_*"))


def test_nhl_daily_mode_stops_after_unplayed_games(tmp_path, monkeypatch):
    mod = _load("collect_nhl_pp_toi_history")
    calls = []

    def fake_fetch(url, pause, state, stop_after):
        calls.append(url)
        return '{"gameState": "FUT"}'

    monkeypatch.setattr(mod, "_fetch", fake_fetch)
    monkeypatch.setattr(sys, "argv", ["x", "--seasons", "2026", "--out-dir", str(tmp_path / "o"),
                                      "--cache-dir", str(tmp_path / "c"), "--pause", "0", "--stop-after-unplayed", "4"])
    assert mod.main() == 0
    assert len(calls) == 4  # not 1,312


def test_fleet_alarm_reads_the_collectors_freshness_file(tmp_path):
    ff = _load("feed_freshness")
    now = dt.datetime(2026, 12, 31, 12, tzinfo=dt.timezone.utc)
    p = tmp_path / "FRESHNESS.json"
    assert ff.farm_rows(now, p) == []  # not installed yet: silent
    import json
    p.write_text(json.dumps({"checked_at": "2026-12-31T10:00:00+00:00", "feeds": [
        {"feed": "nfl snap_counts", "status": "STALE", "age_h": 60, "max_age_h": 36, "files": 1},
        {"feed": "nhl pp/sh minutes", "status": "FRESH", "age_h": 2, "max_age_h": 30, "files": 1}]}))
    rows = ff.farm_rows(now, p)
    assert [r["status"] for r in rows] == ["STALE", "FRESH"]
    old = now + dt.timedelta(hours=10)
    assert ff.farm_rows(old, p)[0]["feed"] == "collector check stopped"
    p.write_text("not json")
    assert ff.farm_rows(now, p)[0]["status"] == "STALE"

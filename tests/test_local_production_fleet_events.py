"""The fleet events file (lane fleet-ops-owner, 2026-12-08).

supervisor.log's lines carry no timestamp, so a restart, a Redis restart or a job could not be
dated from it, and every area marking a confounded window had to guess. The supervisor now
appends one timestamped JSON line per event to logs/fleet_events.jsonl. Off until `up` sets the
path; never raises.
"""

from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

from scripts import local_production as lp


@pytest.fixture()
def events_path(tmp_path: Path):
    path = tmp_path / "logs" / lp.FLEET_EVENTS_LOG
    lp.set_fleet_events_path(path)
    yield path
    lp.set_fleet_events_path(None)


def _read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_no_path_writes_nothing(tmp_path: Path) -> None:
    lp.set_fleet_events_path(None)
    assert lp.fleet_event("up", commit="abc") is None
    assert not any(tmp_path.rglob("*.jsonl"))


def test_event_is_timestamped_json_line(events_path: Path) -> None:
    entry = lp.fleet_event("role_exit", role="refresh-worker", code=1, ran_s=13481)
    assert entry is not None
    rows = _read(events_path)
    assert len(rows) == 1
    row = rows[0]
    assert row["event"] == "role_exit" and row["role"] == "refresh-worker" and row["code"] == 1
    ts = dt.datetime.fromisoformat(row["ts"])
    assert ts.tzinfo is not None
    assert abs((dt.datetime.now(dt.timezone.utc) - ts).total_seconds()) < 60
    assert isinstance(row["supervisor_pid"], int)


def test_events_append_in_order(events_path: Path) -> None:
    for name in ("up", "redis_start", "role_start", "down_begin", "down_done"):
        lp.fleet_event(name)
    assert [r["event"] for r in _read(events_path)] == ["up", "redis_start", "role_start", "down_begin", "down_done"]


def test_unwritable_path_never_raises(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    lp.set_fleet_events_path(blocker / "logs" / lp.FLEET_EVENTS_LOG)  # parent is a file
    try:
        assert lp.fleet_event("up") is None
    finally:
        lp.set_fleet_events_path(None)


def test_job_events_from_run_due_jobs(tmp_path: Path, events_path: Path) -> None:
    settings = lp.Settings(home=tmp_path / "home", port=12345)
    settings.run_dir.mkdir(parents=True)
    settings.logs_dir.mkdir(parents=True)
    script = tmp_path / "noop.py"
    script.write_text("pass\n", encoding="utf-8")
    job = lp.ScheduledJob("noop", 0, 0, (str(script),))
    running: dict[str, subprocess.Popen] = {}
    now = dt.datetime(2026, 12, 8, 1, 0, tzinfo=dt.timezone.utc)
    lp.run_due_jobs(settings, dict(__import__("os").environ), running, now=now, jobs=[job])
    running["noop"].wait(timeout=30)
    lp.run_due_jobs(settings, dict(__import__("os").environ), running, now=now, jobs=[job])
    rows = [r for r in _read(events_path) if r.get("job") == "noop"]
    assert [r["event"] for r in rows] == ["job_start", "job_finish"]
    assert rows[1]["rc"] == 0 and rows[0]["pid"] == rows[1]["pid"]


def test_role_start_event_from_spawn(tmp_path: Path, events_path: Path) -> None:
    item = lp.Supervised("refresh-worker", [sys.executable, "-c", "pass"], {"SYNDICATE_INSTANCE_ID": "local-refresh-worker-1"},
                         tmp_path / "logs" / "refresh-worker.log")
    lp._spawn(item)
    item.process.wait(timeout=30)
    rows = _read(events_path)
    assert rows[-1]["event"] == "role_start"
    assert rows[-1]["role"] == "refresh-worker" and rows[-1]["instance_id"] == "local-refresh-worker-1"
    assert rows[-1]["pid"] == item.process.pid

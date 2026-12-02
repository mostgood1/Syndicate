"""`down` must not silently kill the supervisor's scheduled jobs (lane `down-kills-supervisor-jobs`, 2026-12-02).

The 11-29 08:23Z drained down/up killed that day's ci-suite mid-run, and `job_is_due` then skipped it for the rest of
the UTC day (`last_run_date` is stamped at START). data-backup (09:15-~09:39Z) is exposed the same way. Two guards:
`down` names and records the jobs it kills (it never refuses: the 12-08 window batch's down lands inside ci-suite by
design), and a fresh supervisor reruns a daily job the previous one killed, KILLED_RERUN_DELAY_S after first seeing it.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from scripts import local_production as lp


class _Stop(Exception):
    pass


@pytest.fixture()
def fleet(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("INVOCATION_ID", raising=False)
    settings = lp.Settings(home=tmp_path / "home", port=12345)
    claims = tmp_path / "claims"
    claims.mkdir()
    (claims / "refresh-worker.json").write_text(
        json.dumps({"holder": "test-lane", "acquired_at": time.time() - 30, "ttl_seconds": 2700}), encoding="utf-8")
    settings.run_dir.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    (settings.run_dir / lp.PIDFILE_NAME).write_text(
        json.dumps({"supervisor_pid": os.getpid(), "roles": {}}), encoding="utf-8")
    settings.env_file.parent.mkdir(parents=True, exist_ok=True)
    settings.env_file.write_text(f"SYNDICATE_DEPLOY_CLAIM_DIR={claims}\n", encoding="utf-8")
    return settings


def _jobs(settings, rows: dict) -> None:
    (settings.run_dir / "scheduled_jobs.json").write_text(json.dumps(rows), encoding="utf-8")


def _dead_pid() -> int:
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait(timeout=30)
    return p.pid


def _down(settings, monkeypatch, **extra):
    argv = ["--home", str(settings.home), "down", "--timeout", "1"]
    for k, v in extra.items():
        argv += [f"--{k.replace('_', '-')}", v]
    sent = {}
    real = Path.write_text

    def spy(self, data, *a, **k):
        if self.name == "stop":
            sent["stop"] = True
            raise _Stop()
        return real(self, data, *a, **k)

    monkeypatch.setattr(Path, "write_text", spy)
    try:
        rc = lp.cmd_down(lp.parse_args(argv))
    except _Stop:
        rc = "stop-sent"
    monkeypatch.setattr(Path, "write_text", real)
    return rc, sent


def _events(settings) -> list[dict]:
    path = settings.logs_dir / lp.ROLE_RESTARTS_LOG
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_down_names_and_records_the_jobs_it_kills_and_still_stops(fleet, monkeypatch, capsys):
    # Never refuses: the 12-08 window batch's down lands inside ci-suite (08:00-~09:12Z) by design.
    _jobs(fleet, {"ci-suite": {"last_run_date": "2026-12-02", "started_at": "2026-12-02T08:00:00+00:00",
                               "pid": os.getpid()}})
    rc, sent = _down(fleet, monkeypatch)
    assert rc == "stop-sent" and sent
    assert "WARNING" in capsys.readouterr().out
    ev = _events(fleet)[-1]
    assert ev["event"] == "down" and ev["killed_jobs"] == ["ci-suite"]


@pytest.mark.parametrize("row", [
    {"last_run_date": "2026-12-02", "started_at": "2026-12-02T08:00:00+00:00", "finished_at": "2026-12-02T08:20:00+00:00",
     "pid": "SELF", "last_rc": 0},                                    # finished
    {"last_run_date": "2026-12-02", "started_at": "2026-12-02T08:00:00+00:00", "pid": "DEAD"},  # killed earlier
])
def test_down_records_no_killed_job_when_none_runs(fleet, monkeypatch, row):
    row = dict(row, pid=os.getpid() if row["pid"] == "SELF" else _dead_pid())
    _jobs(fleet, {"ci-suite": row})
    rc, sent = _down(fleet, monkeypatch)
    assert rc == "stop-sent" and sent
    assert _events(fleet)[-1].get("killed_jobs") is None


def _now():
    return dt.datetime(2026, 12, 2, 12, 0, tzinfo=dt.timezone.utc)


def test_fresh_supervisor_reruns_a_job_killed_mid_run_after_the_delay(fleet):
    job = lp.ScheduledJob("probe", 8, 0, ("-c", "pass"))
    _jobs(fleet, {"probe": {"last_run_date": "2026-12-02", "started_at": "2026-12-02T08:00:00+00:00",
                            "pid": _dead_pid()}})
    running: dict = {}
    lp.run_due_jobs(fleet, {}, running, now=_now(), jobs=(job,))
    assert running == {}  # seen as killed; held for the cold-start delay
    state = json.loads((fleet.run_dir / "scheduled_jobs.json").read_text(encoding="utf-8"))
    assert state["probe"]["last_run_date"] is None and state["probe"]["killed_at"]
    lp.run_due_jobs(fleet, {}, running, now=_now() + dt.timedelta(seconds=lp.KILLED_RERUN_DELAY_S - 60), jobs=(job,))
    assert running == {}
    lp.run_due_jobs(fleet, {}, running, now=_now() + dt.timedelta(seconds=lp.KILLED_RERUN_DELAY_S), jobs=(job,))
    assert "probe" in running  # reaches the launch
    running["probe"].wait(timeout=30)
    state = json.loads((fleet.run_dir / "scheduled_jobs.json").read_text(encoding="utf-8"))
    assert state["probe"]["last_run_date"] == "2026-12-02" and "killed_at" not in state["probe"]


def test_finished_job_is_not_rerun_and_live_orphan_is_not_doubled(fleet):
    done = lp.ScheduledJob("done", 8, 0, ("-c", "pass"))
    orphan = lp.ScheduledJob("orphan", 8, 0, ("-c", "pass"))
    _jobs(fleet, {
        "done": {"last_run_date": "2026-12-02", "started_at": "2026-12-02T08:00:00+00:00",
                 "finished_at": "2026-12-02T08:10:00+00:00", "pid": _dead_pid(), "last_rc": 0},
        "orphan": {"last_run_date": "2026-11-30", "started_at": "2026-11-30T08:00:00+00:00", "pid": os.getpid()},
    })
    running: dict = {}
    lp.run_due_jobs(fleet, {}, running, now=_now(), jobs=(done, orphan))
    assert running == {}

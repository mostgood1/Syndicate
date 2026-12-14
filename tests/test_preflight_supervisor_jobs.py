"""Preflight reports the supervisor's running scheduled jobs on refresh-worker (lane down-kills-supervisor-jobs, 12-09).

Reported, never a HOLD: a `down` kills them and the next `up` reruns them.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture()
def pf():
    name = "deploy_preflight_supervisor_jobs_test"
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / "deploy_preflight.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop(name, None)


def test_running_jobs_are_read_and_named(pf, monkeypatch):
    seen = {}

    def shell(script, timeout=120):
        seen["script"] = script
        return "noise\n" + json.dumps({"running": [{"name": "ci-suite", "pid": 42, "started_at": "2026-12-09T08:00:00Z"}]})

    monkeypatch.setattr(pf, "_fleet_shell", shell)
    jobs, err = pf.read_supervisor_jobs()
    assert err == "" and [j["name"] for j in jobs] == ["ci-suite"]
    assert "scheduled_jobs.json" in seen["script"] and "SUPERVISOR_JOBS_PY" in seen["script"]
    line = pf.supervisor_jobs_line(jobs, err)
    assert "RUNNING" in line and "ci-suite pid 42" in line and "`down` kills" in line


def test_none_running(pf, monkeypatch):
    monkeypatch.setattr(pf, "_fleet_shell", lambda s, timeout=120: json.dumps({"running": []}))
    jobs, err = pf.read_supervisor_jobs()
    assert jobs == [] and "none running" in pf.supervisor_jobs_line(jobs, err)


@pytest.mark.parametrize("out, exc", [(json.dumps({"error": "FileNotFoundError"}), None), ("", None), (None, RuntimeError("rc=1"))])
def test_unreadable_is_none_never_raises(pf, monkeypatch, out, exc):
    def shell(script, timeout=120):
        if exc:
            raise exc
        return out

    monkeypatch.setattr(pf, "_fleet_shell", shell)
    jobs, err = pf.read_supervisor_jobs()
    assert jobs is None and err
    assert "UNREADABLE" in pf.supervisor_jobs_line(jobs, err)


def test_embedded_reader_skips_finished_dead_and_unstarted(pf, tmp_path, monkeypatch):
    """Run the script the fleet runs, against a fake home, with /proc reads faked for this platform."""
    (tmp_path / "run").mkdir()
    state = {
        "live": {"started_at": "x", "pid": 101},
        "finished": {"started_at": "x", "finished_at": "y", "pid": 102},
        "zombie": {"started_at": "x", "pid": 103},
        "gone": {"started_at": "x", "pid": 104},
        "never": {"last_run_date": "2026-12-08"},
    }
    (tmp_path / "run" / "scheduled_jobs.json").write_text(json.dumps(state), encoding="utf-8")
    stats = {"/proc/101/stat": "101 (python3) S 1 2", "/proc/103/stat": "103 (python (x)) Z 1 2"}
    real_open = open

    def fake_open(path, *a, **k):
        if str(path).startswith("/proc/"):
            if path not in stats:
                raise FileNotFoundError(path)
            import io
            return io.StringIO(stats[path])
        return real_open(path, *a, **k)

    printed = []
    monkeypatch.setattr(sys, "argv", ["-", str(tmp_path)])
    exec(compile(pf._SUPERVISOR_JOBS_PY, "<fleet>", "exec"),
         {"__name__": "__main__", "open": fake_open, "print": printed.append})
    assert [j["name"] for j in json.loads(printed[-1])["running"]] == ["live"]

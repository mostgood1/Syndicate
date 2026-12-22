"""Preflight can read the LAPTOP over ssh (12-22): fails closed, and a running scheduled job is a HOLD."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture()
def pf():
    name = "deploy_preflight_laptop_mode_test"
    spec = importlib.util.spec_from_file_location(name, REPO / "scripts" / "deploy_preflight.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    yield module
    sys.modules.pop(name, None)


def test_unset_means_old_behaviour(pf, monkeypatch):
    monkeypatch.delenv("SYNDICATE_FLEET_SSH", raising=False)
    assert pf.laptop_ssh_args() == []
    assert pf.laptop_jobs_verdict("refresh-worker", ([{"name": "x"}], "")) is None


def test_ssh_command_is_used_and_script_goes_on_stdin(pf, monkeypatch):
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "-i /k/key mostgood@100.1.1.1")
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, b"ok", b""

    def run(command, input=None, capture_output=None, timeout=None):
        seen.update(command=command, input=input)
        return Done()

    monkeypatch.setattr(pf.subprocess, "run", run)
    assert pf._fleet_shell("echo hi") == "ok"
    assert seen["command"][0] == "ssh" and "mostgood@100.1.1.1" in seen["command"] and seen["command"][-2:] == ["bash", "-ls"]
    assert "BatchMode=yes" in seen["command"] and seen["input"] == b"echo hi"
    assert "wsl" not in seen["command"]


def test_unreachable_laptop_raises_so_callers_say_unknown(pf, monkeypatch):
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "mostgood@100.1.1.1")

    class Done:
        returncode, stdout, stderr = 255, b"", b"ssh: connect to host: timed out"

    monkeypatch.setattr(pf.subprocess, "run", lambda *a, **k: Done())
    with pytest.raises(RuntimeError):
        pf._fleet_shell("true")
    jobs, err = pf.read_supervisor_jobs()
    assert jobs is None and err  # unreadable, never "none running"


def test_running_job_holds_unreadable_is_unknown_web_exempt(pf, monkeypatch):
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "mostgood@100.1.1.1")
    running = ([{"name": "kalshi-lip-pilot", "pid": 7, "started_at": "2026-12-22T16:00:07Z"}], "")
    verdict, code, reason = pf.laptop_jobs_verdict("refresh-worker", running)
    assert (verdict, code) == ("HOLD", pf.EXIT_HOLD) and "kalshi-lip-pilot" in reason
    verdict, code, _ = pf.laptop_jobs_verdict("live-odds-worker", (None, "RuntimeError: fleet shell rc=255"))
    assert (verdict, code) == ("UNKNOWN", pf.EXIT_UNKNOWN)
    verdict, code, _ = pf.laptop_jobs_verdict("live-odds-worker", None)
    assert (verdict, code) == ("UNKNOWN", pf.EXIT_UNKNOWN)
    assert pf.laptop_jobs_verdict("web", running) is None  # reload-web kills no job
    assert pf.laptop_jobs_verdict("refresh-worker", ([], "")) is None  # none running: this gate passes


def test_head_falls_back_to_deployed_commit(pf, monkeypatch):
    monkeypatch.delenv("SYNDICATE_FLEET_SSH", raising=False)
    seen = {}

    def shell(script, timeout=120):
        seen["script"] = script
        return "HEAD=abc1234def\n"

    monkeypatch.setattr(pf, "_fleet_shell", shell)
    head, _ = pf.fleet_status()
    assert head == "abc1234def" and ".deployed_commit" in seen["script"]


def test_check_deploy_safety_reads_the_laptop_over_ssh(monkeypatch):
    spec = importlib.util.spec_from_file_location("cds_laptop_mode_test", REPO / "scripts" / "check_deploy_safety.py")
    cds = importlib.util.module_from_spec(spec)
    sys.modules["cds_laptop_mode_test"] = cds
    spec.loader.exec_module(cds)
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "-i /k mostgood@100.1.1.1")
    seen = []

    class Done:
        def __init__(self, rc, out=b"", err=b""):
            self.returncode, self.stdout, self.stderr = rc, out, err

    def run(command, capture_output=None, timeout=None, input=None):
        seen.append(command)
        return Done(0, b"1 0 100 S python run_refresh_worker.py\n")

    monkeypatch.setattr("subprocess.run", run)
    assert cds._fleet_process_table()[0][0] == 1
    assert seen[0][0] == "ssh" and seen[0][-1].endswith("args=") and "wsl" not in seen[0]
    monkeypatch.setattr("subprocess.run", lambda *a, **k: Done(255, b"", b"timed out"))
    with pytest.raises(RuntimeError):
        cds._fleet_process_table()
    monkeypatch.setenv("SYNDICATE_FLEET_REFRESH_LOG", "~/syndicate-prod/logs/refresh-worker.log")
    with pytest.raises(RuntimeError):
        cds._fleet_log_tail()


def test_log_tail_goes_over_ssh_stdin(monkeypatch):
    spec = importlib.util.spec_from_file_location("cds_laptop_tail_test", REPO / "scripts" / "check_deploy_safety.py")
    cds = importlib.util.module_from_spec(spec)
    sys.modules["cds_laptop_tail_test"] = cds
    spec.loader.exec_module(cds)
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "mostgood@100.1.1.1")
    monkeypatch.setenv("SYNDICATE_FLEET_REFRESH_LOG", "~/syndicate-prod/logs/refresh-worker.log")
    monkeypatch.setattr(cds.sys, "platform", "win32")
    seen = {}

    class Done:
        returncode, stdout, stderr = 0, b"a\nb\n", b""

    def run(command, input=None, capture_output=None, timeout=None):
        seen.update(command=command, input=input)
        return Done()

    monkeypatch.setattr("subprocess.run", run)
    assert cds._fleet_log_tail() == ["a", "b"]
    assert seen["command"][-2:] == ["bash", "-ls"] and b"tail -c" in seen["input"] and b"refresh-worker.log" in seen["input"]


def _jobs(*names):
    return ([{"name": n, "pid": 1, "started_at": "2026-12-22T16:00:07Z"} for n in names], "")


def test_lip_pilot_exempt_only_when_env_and_state_both_shadow(pf, monkeypatch):
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "mostgood@100.1.1.1")
    import json as _json

    def shell_for(env, state):
        return lambda script, timeout=120: "noise\n" + _json.dumps({"env": env, "state": state})

    monkeypatch.setattr(pf, "_fleet_shell", shell_for("shadow", "shadow"))
    assert pf.laptop_jobs_verdict("refresh-worker", _jobs("kalshi-lip-pilot")) is None  # exempt
    verdict = pf.laptop_jobs_verdict("refresh-worker", _jobs("kalshi-lip-pilot", "decision-policy-paper"))
    assert verdict[0] == "HOLD" and "decision-policy-paper" in verdict[2] and "kalshi-lip-pilot" not in verdict[2]
    for env, state in (("live", "shadow"), ("shadow", "live"), (None, "shadow"), ("shadow", None), ("paper", "paper")):
        monkeypatch.setattr(pf, "_fleet_shell", shell_for(env, state))
        assert pf.laptop_jobs_verdict("refresh-worker", _jobs("kalshi-lip-pilot"))[0] == "HOLD", (env, state)


def test_lip_pilot_unreadable_mode_blocks(pf, monkeypatch):
    monkeypatch.setenv("SYNDICATE_FLEET_SSH", "mostgood@100.1.1.1")

    def boom(script, timeout=120):
        raise RuntimeError("fleet shell rc=255")

    monkeypatch.setattr(pf, "_fleet_shell", boom)
    assert pf.laptop_jobs_verdict("live-odds-worker", _jobs("kalshi-lip-pilot"))[0] == "HOLD"
    monkeypatch.setattr(pf, "_fleet_shell", lambda s, timeout=120: "not json")
    assert pf.laptop_jobs_verdict("live-odds-worker", _jobs("kalshi-lip-pilot"))[0] == "HOLD"
    # no other job is ever exempt, and web stays exempt from the gate itself
    monkeypatch.setattr(pf, "_fleet_shell", lambda s, timeout=120: '{"env": "shadow", "state": "shadow"}')
    assert pf.laptop_jobs_verdict("refresh-worker", _jobs("kalshi-combo-capture"))[0] == "HOLD"
    assert pf.laptop_jobs_verdict("web", _jobs("kalshi-combo-capture")) is None

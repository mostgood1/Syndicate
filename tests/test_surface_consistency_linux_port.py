"""Laptop (Linux) port of the daily surface check (2026-12-22): fleet readers without WSL, the runner, the alert default."""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import surface_consistency_check as scc

REPO = Path(__file__).resolve().parents[1]


def _fake_run(stdout=b"", stderr=b"", returncode=0, seen=None):
    def run(argv, **kwargs):
        if seen is not None:
            seen.append(argv)
        return SimpleNamespace(stdout=stdout, stderr=stderr, returncode=returncode)
    return run


def test_linux_align_sh_has_no_wsl_home():
    sh = scc._linux_align_sh()
    assert "/home/amyn" not in sh and '"$HOME/Syndicate"' in sh


def test_linux_reader_runs_bash_directly_and_parses(monkeypatch):
    seen: list = []
    monkeypatch.setattr(subprocess, "run", _fake_run(b'{"plans": 3}', seen=seen))
    doc, err = scc._linux_fleet_reader(Path("/x/reader.py"), "2026-12-22", require_doc=True)
    assert (doc, err) == ({"plans": 3}, None)
    assert seen[0][0] == "bash" and seen[0][2:] == [str(Path("/x/reader.py")), "2026-12-22"] and "wsl" not in seen[0]


@pytest.mark.parametrize("stdout,rc,require,expect_err", [
    (b'{"error": "no refresh-worker process"}', 0, True, "no refresh-worker process"),
    (b"", 0, True, "reader rc 0"),          # alignment reader: an empty document is an error
    (b"", 0, False, None),                   # verdict reader: it is not
    (b"not json", 0, False, "not JSON"),
    (b'{"a": 1}', 2, False, "reader rc 2"),
])
def test_linux_reader_error_rules_match_the_wsl_path(monkeypatch, stdout, rc, require, expect_err):
    monkeypatch.setattr(subprocess, "run", _fake_run(stdout, b"boom", rc))
    doc, err = scc._linux_fleet_reader(Path("/x/r.py"), "d", require_doc=require)
    if expect_err is None:
        assert err is None
    else:
        assert expect_err in (err or "") and doc == {}


def test_plan_and_verdict_readers_dispatch_to_linux(monkeypatch):
    calls = []
    monkeypatch.setattr(scc, "_LINUX", True)
    monkeypatch.setattr(scc, "_linux_fleet_reader",
                        lambda reader, day, require_doc: calls.append((reader.name, day, require_doc)) or ({}, None))
    scc.read_fleet_plans("2026-12-22")
    scc.read_fleet_verdict("2026-12-22")
    assert calls == [("portfolio_alignment_reader.py", "2026-12-22", True),
                     ("live_verdict_fleet_reader.py", "2026-12-22", False)]


def test_alert_default_root_is_home_when_there_is_no_windows_mount():
    from scripts import surface_consistency_alert as alert

    assert alert.default_root(windows=False, wsl_mount=False) == str(Path.home() / "surface_consistency")
    assert alert.default_root(windows=False, wsl_mount=True).startswith("/mnt/c/")
    assert alert.default_root(windows=True, wsl_mount=False).startswith("/mnt/c/")


# ---- the runner, end to end against a stub repo --------------------------------------------------------------

BASH = shutil.which("bash")
needs_bash = pytest.mark.skipif(not BASH or not shutil.which("nice") or not shutil.which("timeout"),
                                reason="needs bash + nice + timeout")


def _stub_repo(tmp_path: Path, check_body: str) -> Path:
    scripts = tmp_path / "repo" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy(REPO / "scripts" / "surface_consistency_daily.sh", scripts / "surface_consistency_daily.sh")
    (scripts / "surface_consistency_check.py").write_text(check_body, encoding="utf-8")
    (scripts / "surface_consistency_alert.py").write_text(
        "import sys, pathlib\npathlib.Path(sys.argv[sys.argv.index('--root') + 1], 'alert.args').write_text(' '.join(sys.argv[1:]))\n",
        encoding="utf-8")
    return scripts / "surface_consistency_daily.sh"


def _run(script: Path, tmp_path: Path, **env):
    root = tmp_path / "root"
    full = {**os.environ, "SURFACE_ROOT": root.as_posix(), "SYNDICATE_PYTHON": Path(sys.executable).as_posix(), **env}
    result = subprocess.run([BASH, script.as_posix()], capture_output=True, text=True, env=full, timeout=60)
    return result, root


CHECK = """import sys, json, pathlib
args = sys.argv
out = args[args.index('--write') + 1]
pathlib.Path(out).write_text('{}')
with open(args[args.index('--history') + 1], 'a') as h:
    h.write(json.dumps({'date': args[args.index('--date') + 1], 'rc': %d}) + '\\n')
print('surface consistency  date=x')
print('  OK   a   bad 0 of 1')
print('HTTP_COMPRESSION noise')
sys.exit(%d)
"""


@needs_bash
def test_runner_clean_reading_sends_nothing(tmp_path):
    script = _stub_repo(tmp_path, CHECK % (0, 0))
    result, root = _run(script, tmp_path)
    assert result.returncode == 0 and result.stdout.rstrip().endswith("RC=0")
    assert "HTTP_COMPRESSION" not in result.stdout and "bad 0 of 1" in result.stdout
    assert not (root / "alert.args").exists() and (root / "history.jsonl").exists()


@needs_bash
def test_runner_over_reading_emails_and_keeps_the_check_code(tmp_path):
    script = _stub_repo(tmp_path, CHECK % (1, 1))
    result, root = _run(script, tmp_path)
    assert result.returncode == 1 and result.stdout.rstrip().endswith("RC=1")
    assert (root / "alert.args").read_text().startswith("--rc 1 --root ")


@needs_bash
def test_runner_timeout_is_rc_timeout_exit_3_and_alerts(tmp_path):
    script = _stub_repo(tmp_path, "import time\ntime.sleep(30)\n")
    result, root = _run(script, tmp_path, SURFACE_TIMEOUT_S="1")
    assert result.returncode == 3 and "TIMEOUT after 1 s" in result.stdout and result.stdout.rstrip().endswith("RC=TIMEOUT")
    assert (root / "alert.args").read_text().startswith("--rc TIMEOUT --root ")

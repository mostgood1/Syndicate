"""Tests for scripts/ride_along_check.py (tiny temp git repo)."""
import importlib.util
import subprocess
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "ride_along_check", Path(__file__).resolve().parents[1] / "scripts" / "ride_along_check.py")
rac = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rac)


def _git(repo, *args):
    return subprocess.run(
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", *args],
        cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


def _commit(repo, files, msg="c"):
    for rel, text in files.items():
        p = Path(repo) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-m", msg)
    return _git(repo, "rev-parse", "HEAD")


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    return _commit(tmp_path, {"README.md": "x\n"}, "base")


def test_clean(tmp_path):
    base = _repo(tmp_path)
    _commit(tmp_path, {"tests/test_a.py": "x=1\n", "scripts/a.py": "y=1\n"})
    _commit(tmp_path, {".syndicate/lanes.md": "z\n", "docs/a.md": "z\n"})
    res = rac.analyse(base, "HEAD", cwd=str(tmp_path))
    assert res["verdict"] == "CLEAN"
    assert len(res["commits"]) == 1
    assert rac.main([base, "HEAD", "--repo", str(tmp_path)]) == 0


def test_review_env_default_off(tmp_path):
    base = _repo(tmp_path)
    _commit(tmp_path, {"syndicate/f.py": 'import os\nV = os.environ.get("SYNDICATE_NEW", "off")\n'})
    res = rac.analyse(base, "HEAD", cwd=str(tmp_path))
    assert res["verdict"] == "REVIEW"
    env = res["commits"][0]["env"][0]
    assert env["key"] == "SYNDICATE_NEW" and env["default"] == "off"
    assert not env["default_on_risk"]
    assert rac.main([base, "HEAD", "--repo", str(tmp_path)]) == 3


def test_review_runtime_without_env(tmp_path):
    base = _repo(tmp_path)
    _commit(tmp_path, {"pipeline/p.py": "x = 1\n"})
    assert rac.analyse(base, "HEAD", cwd=str(tmp_path))["verdict"] == "REVIEW"


def test_risk_default_on(tmp_path):
    base = _repo(tmp_path)
    _commit(tmp_path, {"syndicate/f.py": 'import os\nV = os.getenv("SYNDICATE_X", "1")\n'})
    res = rac.analyse(base, "HEAD", cwd=str(tmp_path))
    assert res["verdict"] == "RISK"
    assert "default_on_risk:SYNDICATE_X" in res["commits"][0]["flags"]
    assert rac.main([base, "HEAD", "--repo", str(tmp_path)]) == 4


def test_risk_requirements_and_supervisor(tmp_path):
    base = _repo(tmp_path)
    _commit(tmp_path, {"requirements.txt": "flask\n"})
    assert rac.analyse(base, "HEAD", cwd=str(tmp_path))["verdict"] == "RISK"
    mid = _git(tmp_path, "rev-parse", "HEAD")
    _commit(tmp_path, {"scripts/local_production.py": "def up(): pass\n"})
    res = rac.analyse(mid, "HEAD", cwd=str(tmp_path))
    assert res["verdict"] == "RISK"


def test_literal_first_arg_helper(tmp_path):
    recs = rac.scan_line('flag = _env_flag("SYNDICATE_Z", "true")')
    assert recs[0]["key"] == "SYNDICATE_Z" and recs[0]["default_on_risk"]
    assert rac.scan_line('os.environ["FOO"]')[0]["key"] == "FOO"


def test_helper_read_reported(tmp_path):
    recs = rac.scan_line('if _flag("SYNDICATE_FOO"):')
    assert [r["key"] for r in recs] == ["SYNDICATE_FOO"]
    assert [r["key"] for r in rac.scan_line('X_ENV = "SYNDICATE_BAR"')] == ["SYNDICATE_BAR"]
    assert rac.scan_line('os.environ.get("SYNDICATE_DATA_ROOT")') == []
    base = _repo(tmp_path)
    _commit(tmp_path, {"syndicate/f.py": 'FLAG = "SYNDICATE_PILOT"\n'})
    res = rac.analyse(base, "HEAD", cwd=str(tmp_path))
    assert res["commits"][0]["env"][0]["key"] == "SYNDICATE_PILOT"


def test_scheduled_job_supervisor_is_review(tmp_path):
    base = _repo(tmp_path)
    _commit(tmp_path, {"scripts/local_production.py": "x = 1\n"})
    mid = _git(tmp_path, "rev-parse", "HEAD")
    _commit(tmp_path, {"scripts/local_production.py": 'x = 1\nJOBS = [ScheduledJob("a")]\n'})
    res = rac.analyse(mid, "HEAD", cwd=str(tmp_path))
    assert res["verdict"] == "REVIEW"
    assert "supervisor (scheduled job)" in res["commits"][0]["notes"]
    _commit(tmp_path, {"scripts/local_production.py": 'x = 1\ndef up(): pass\n'})
    assert rac.analyse(mid, "HEAD", cwd=str(tmp_path))["verdict"] == "RISK"

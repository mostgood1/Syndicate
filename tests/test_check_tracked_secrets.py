from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts import check_tracked_secrets as cts

FAKE = "a1b2c3d4e5f60718293a4b5c6d7e8f90"


def test_json_spec_entry_with_real_value_is_found_and_value_never_returned() -> None:
    text = json.dumps({"roles": {"web": [{"key": "ODDS_API_KEY", "source": "value", "value": FAKE}]}}, indent=2)
    found = cts.scan_text("spec.json", text)
    assert [(f[0], f[2]) for f in found] == [("spec.json", "ODDS_API_KEY")]
    assert FAKE not in repr(found)


def test_no_value_forms_and_placeholders_pass() -> None:
    ok = json.dumps({"roles": {"web": [
        {"key": "ODDS_API_KEY", "source": "sync_false"},
        {"key": "ADMIN_TOKEN", "source": "generate"},
        {"key": "ANTHROPIC_API_KEY", "source": "value", "value": "<set me>"},
    ]}})
    assert cts.scan_text("spec.json", ok) == []
    assert cts.scan_text(".env.example", "ODDS_API_KEY=\nADMIN_TOKEN=changeme-please\nX_TOKEN=${TOKEN}\n") == []


def test_render_yaml_key_value_pair_and_env_line_are_found() -> None:
    yaml_text = f"      - key: ODDS_API_KEY\n        value: {FAKE}\n      - key: SPORT_KEY\n        value: baseball_mlb_long_value\n"
    assert [f[2] for f in cts.scan_text("render.yaml", yaml_text)] == ["ODDS_API_KEY"]
    assert [f[2] for f in cts.scan_text("run.ps1", f'$x=1\nADMIN_TOKEN = "{FAKE}"\n')] == ["ADMIN_TOKEN"]


def test_cli_exits_nonzero_without_printing_the_value(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / "cfg.env").write_text(f"ODDS_API_KEY={FAKE}\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "cfg.env"], check=True)
    run = subprocess.run(
        [sys.executable, str(Path(cts.__file__)), "--root", str(tmp_path)], capture_output=True, text=True
    )
    assert run.returncode == 1
    assert "ODDS_API_KEY" in run.stdout and FAKE not in run.stdout + run.stderr


def test_every_occurrence_is_reported_not_just_the_first() -> None:
    entry = {"key": "ODDS_API_KEY", "source": "value", "value": FAKE}
    text = json.dumps({"roles": {"web": [entry], "refresh-worker": [entry], "live-odds-worker": [entry]}}, indent=2)
    found = cts.scan_text("spec.json", text)
    assert len(found) == 3
    assert len({line for _, line, _ in found}) == 3


def test_no_secret_value_is_tracked_in_this_repo() -> None:
    """The gate itself: runs in the pytest-baseline CI job, prints names only."""
    root = Path(cts.__file__).resolve().parent.parent
    assert cts.main(["--root", str(root)]) == 0

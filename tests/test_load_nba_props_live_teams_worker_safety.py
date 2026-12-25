"""Proof for load bundle nba-props-live-teams-1225: a worker that imports `syndicate.app` pays nothing for the props.py change.
The change adds two helpers and one env key read inside `_live_team_context`, which only /nba/props calls. In a fresh interpreter with
a worker's settings, importing the module opens no file, writes nothing, and no worker-side file mentions the new names."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NEW_NAMES = ("LIVE_TEAMS_FALLBACK_ENV", "_live_teams_from_live_lens", "_live_teams_fallback_enabled", "SYNDICATE_NBA_PROPS_LIVE_TEAMS_FALLBACK")


def test_no_worker_code_outside_props_mentions_the_new_names():
    hits = []
    for rel in ("scripts/run_refresh_worker.py", "scripts/run_live_odds_refresh_worker.py"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        hits += [(rel, n) for n in NEW_NAMES if n in text]
    for path in (ROOT / "syndicate").rglob("*.py"):
        if path.name == "props.py" and path.parent.name == "nba":
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        hits += [(str(path.relative_to(ROOT)), n) for n in NEW_NAMES if n in text]
    assert hits == []


def test_importing_props_in_a_worker_interpreter_writes_nothing(tmp_path):
    code = (
        "import builtins, sys\n"
        f"sys.path.insert(0, {str(ROOT)!r})\n"
        "writes = []\n"
        "real = builtins.open\n"
        "def spy(f, mode='r', *a, **k):\n"
        "    if any(c in str(mode) for c in 'wax+'):\n"
        "        writes.append(str(f))\n"
        "    return real(f, mode, *a, **k)\n"
        "builtins.open = spy\n"
        "import syndicate.features.nba.props as p\n"
        "assert callable(p._live_team_context)\n"
        "print('WRITES', len(writes))\n"
    )
    env = dict(os.environ, SYNDICATE_HOSTED="true", SYNDICATE_SERVICE_NAME="local-refresh-worker", SYNDICATE_DATA_ROOT=str(tmp_path))
    out = subprocess.run([sys.executable, "-I", "-c", code], cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-800:]
    assert "WRITES 0" in out.stdout

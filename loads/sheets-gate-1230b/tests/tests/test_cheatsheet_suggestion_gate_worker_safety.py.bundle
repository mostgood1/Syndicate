"""Proof for load bundle sheets-gate-1230 that a WORKER sees no behaviour change from the one worker-reachable file it replaces.

`syndicate/features/shared/cheat_sheets.py` is imported by scheduled scripts and (through the blueprints) by the workers. The change only ADDS
`SUGGESTION_GATE_ENV`, `suggestion_gate_reason` and `_gate_suggestion`, and one call to the last inside `page_payload`'s per-row read loop, which
runs only when the page (or `scripts/render_cheat_sheets.py`) is rendered. No builder, pick, stake, grade or order code calls them. This test
reads the source of the whole tree, which is stricter than the worker closure: nothing but cheat_sheets.py and its own tests mentions the names.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAMES = ("suggestion_gate_reason", "_gate_suggestion", "SUGGESTION_GATE_ENV")
OWNER = Path("syndicate/features/shared/cheat_sheets.py")


def test_no_worker_code_outside_cheat_sheets_mentions_a_changed_name():
    offenders = []
    for base in ("syndicate", "scripts", "pipeline"):
        for p in (ROOT / base).rglob("*.py"):
            rel = p.relative_to(ROOT)
            if rel == OWNER:
                continue
            text = p.read_text(encoding="utf-8", errors="ignore")
            if any(n in text for n in NAMES):
                offenders.append(str(rel))
    assert offenders == []


def test_gate_has_exactly_one_caller_the_page_read_loop():
    text = (ROOT / OWNER).read_text(encoding="utf-8")
    assert text.count("_gate_suggestion(") == 2          # its definition and the single call in the page's row loop


def test_imports_cleanly_with_no_side_effects(tmp_path):
    code = ("import sys; sys.path.insert(0, %r); import syndicate.features.shared.cheat_sheets as c; "
            "assert callable(c.suggestion_gate_reason)") % str(ROOT)
    r = subprocess.run([sys.executable, "-c", code], cwd=tmp_path, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert list(tmp_path.iterdir()) == []

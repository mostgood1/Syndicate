"""Proof for load bundle bet-slip-watch-1231: `syndicate/blueprints/bet_slip.py` is only reached by the workers because they import `syndicate.app`,
which registers the blueprints. The one new name is a helper that reads a single env key and is called only while serving /bet-slip."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BLUEPRINT = ROOT / "syndicate" / "blueprints" / "bet_slip.py"


def test_no_other_code_mentions_the_new_name_or_switch():
    hits = []
    for base in ("syndicate", "scripts", "pipeline"):
        for path in (ROOT / base).rglob("*.py"):
            if path == BLUEPRINT:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            if "_watch_label_enabled" in text or "SYNDICATE_BET_SLIP_WATCH_LABEL" in text:
                hits.append(str(path.relative_to(ROOT)))
    assert hits == [], hits


def test_the_helper_reads_one_env_key_and_writes_nothing():
    tree = ast.parse(BLUEPRINT.read_text(encoding="utf-8"))
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "_watch_label_enabled")
    src = ast.get_source_segment(BLUEPRINT.read_text(encoding="utf-8"), fn)
    assert len(re.findall(r"os\.environ", src)) == 1 and ".get(\"SYNDICATE_BET_SLIP_WATCH_LABEL\")" in src
    assert not re.search(r"open\(|write|subprocess|requests|urlopen|\.put\(|\.set\(", src)

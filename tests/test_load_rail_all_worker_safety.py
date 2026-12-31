"""Proof for load bundle rail-all-1231 that a WORKER sees no behaviour change from the worker-reachable .py files it adds or replaces.

`blueprints/intelligence.py` and the three chip modules (`chip_current_line`, `chip_display_abbr`, `chip_display_start`) are reachable by workers only because
`syndicate.app` registers the page blueprints at start-up. The blueprint gains three display hooks inside `board_game_chips_api`, a request handler. No
worker-reachable code outside the blueprints mentions a new name; each module imports cleanly in a fresh interpreter under worker settings and writes nothing.
"""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = {"syndicate/features/shared/chip_current_line.py", "syndicate/features/shared/chip_display_abbr.py", "syndicate/features/shared/chip_display_start.py"}
MODULES = ["chip_current_line", "chip_display_abbr", "chip_display_start"]
CHANGED = ["attach_current_lines", "attach_display_abbr", "attach_display_start", *MODULES]
WORKERS = ("scripts/run_refresh_worker.py", "scripts/run_live_odds_refresh_worker.py")


def _closure() -> set[str]:
    seen: set[str] = set()
    todo = [w for w in WORKERS if (ROOT / w).is_file()]
    while todo:
        rel = todo.pop()
        if rel in seen:
            continue
        seen.add(rel)
        tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else (
                [node.module or ""] + [f"{node.module}.{a.name}" for a in node.names] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
            for name in names:
                for candidate in (name, name.rsplit(".", 1)[0]):
                    p = Path(*candidate.split("."))
                    for target in (p.with_suffix(".py"), p / "__init__.py"):
                        if candidate and (ROOT / target).is_file():
                            todo.append(target.as_posix())
    return seen


def test_no_worker_code_outside_the_one_file_mentions_a_changed_name():
    hits = []
    for rel in sorted(_closure() - FILES - {"syndicate/app.py"}):
        if rel.startswith("syndicate/blueprints/"):
            continue  # a blueprint serves requests; it is web
        for node in ast.walk(ast.parse((ROOT / rel).read_text(encoding="utf-8"))):
            name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
            if name in CHANGED:
                hits.append(f"{rel}:{node.lineno} {name}")
            if isinstance(node, ast.ImportFrom) and node.module and node.module.rsplit(".", 1)[-1] in MODULES:
                hits.append(f"{rel}:{node.lineno} imports {node.module}")
    assert not hits, "worker-reachable code uses a name this load changes:\n" + "\n".join(hits)


def test_each_module_imports_cleanly_in_a_fresh_interpreter_and_writes_nothing(tmp_path):
    for mod in MODULES:
        code = f"import importlib, os; os.chdir({str(tmp_path)!r}); importlib.import_module('syndicate.features.shared.{mod}'); print(sorted(os.listdir('.')))"
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                             env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin", "SYNDICATE_HOSTED": "true",
                                  "SYNDICATE_SERVICE_NAME": "local-refresh-worker", "SYNDICATE_DATA_ROOT": str(tmp_path)})
        assert out.returncode == 0, out.stderr[-800:]
        assert out.stdout.strip().endswith("[]"), out.stdout

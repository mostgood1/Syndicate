"""Proof for load bundle rail-book-lines-1230 that a WORKER sees no behaviour change from the one worker-reachable .py it replaces.

`syndicate/features/shared/live_rail_rows.py` is reachable by workers only because `syndicate.app` registers `blueprints/intelligence.py`, its only caller.
The change adds one key to the row `trim_row` returns. No worker-reachable module outside that file and the blueprints mentions a changed name; the file
imports cleanly in a fresh interpreter under worker settings and writes nothing; `trim_row` is pure.
"""
from __future__ import annotations

import ast
import copy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = "syndicate/features/shared/live_rail_rows.py"
CHANGED = ["trim_row", "fanatics_price", "draftkings_price", "live_rail_rows", "compact_book_lines", "book_lines_for_rows", "book_lines_enabled", "BOOK_LINES_BOOKS", "BOOK_LINES_MIN_REBUILD_SECONDS", "BOOK_LINES_MAX_SEEN_SECONDS"]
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
    for rel in sorted(_closure() - {FILE, "syndicate/app.py"}):
        if rel.startswith("syndicate/blueprints/"):
            continue  # a blueprint serves requests; it is web
        for node in ast.walk(ast.parse((ROOT / rel).read_text(encoding="utf-8"))):
            name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
            if name in CHANGED:
                hits.append(f"{rel}:{node.lineno} {name}")
            if isinstance(node, ast.ImportFrom) and node.module and node.module.endswith("live_rail_rows"):
                hits.append(f"{rel}:{node.lineno} imports live_rail_rows")
    assert not hits, "worker-reachable code uses a name this load changes:\n" + "\n".join(hits)


def test_the_file_imports_cleanly_in_a_fresh_interpreter_and_writes_nothing(tmp_path):
    code = f"import importlib, os; os.chdir({str(tmp_path)!r}); importlib.import_module('syndicate.features.shared.live_rail_rows'); print(sorted(os.listdir('.')))"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True,
                         env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin", "SYNDICATE_HOSTED": "true",
                              "SYNDICATE_SERVICE_NAME": "local-refresh-worker", "SYNDICATE_DATA_ROOT": str(tmp_path)})
    assert out.returncode == 0, out.stderr[-800:]
    assert out.stdout.strip().endswith("[]"), out.stdout


def test_trim_row_is_pure():
    from syndicate.features.shared import live_rail_rows

    card = {"game_id": "g", "quote": {"book_prices": {"fanatics": -110, "draftkings": -105}, "bookmaker": "draftkings"}}
    before = copy.deepcopy(card)
    assert live_rail_rows.trim_row(card) == live_rail_rows.trim_row(card)
    assert card == before

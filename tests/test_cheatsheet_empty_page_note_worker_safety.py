"""The empty-page note touches only the page route's body: no new module-level name and no change a worker can reach."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "syndicate" / "blueprints" / "cheat_sheets.py"


def test_late_for_appears_only_inside_the_page_route():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    for node in tree.body:
        text = ast.get_source_segment(SRC.read_text(encoding="utf-8"), node) or ""
        if "late_for" in text:
            assert isinstance(node, ast.FunctionDef) and node.name == "cheat_sheets_page"


def test_imports_cleanly_with_no_side_effects():
    import importlib

    mod = importlib.import_module("syndicate.blueprints.cheat_sheets")
    assert hasattr(mod, "cheat_sheets_bp") and hasattr(mod, "cheat_sheets_page")

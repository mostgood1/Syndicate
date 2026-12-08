"""`SYNDICATE_BOARD_ROW_WINDOW`: the blotter draws its first N rows and a "Show more" button; default off."""
from __future__ import annotations

import re
from pathlib import Path

from jinja2 import Environment

from syndicate.blueprints import intelligence as intel

TEMPLATE = Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html"


def test_switch_reads_absent_and_junk_as_off(monkeypatch):
    for value in (None, "", "0", "junk", "-3"):
        if value is None:
            monkeypatch.delenv("SYNDICATE_BOARD_ROW_WINDOW", raising=False)
        else:
            monkeypatch.setenv("SYNDICATE_BOARD_ROW_WINDOW", value)
        assert intel._board_row_window() == 0
    monkeypatch.setenv("SYNDICATE_BOARD_ROW_WINDOW", "300")
    assert intel._board_row_window() == 300


def _window_line(**ctx) -> str:
    src = TEMPLATE.read_text(encoding="utf-8")
    line = next(l for l in src.splitlines() if "const BOARD_ROW_WINDOW =" in l)
    return Environment().from_string(line).render(**ctx).strip()


def test_template_constant_off_and_on():
    assert _window_line() == "const BOARD_ROW_WINDOW = 0;"
    assert _window_line(board_row_window=0) == "const BOARD_ROW_WINDOW = 0;"
    assert _window_line(board_row_window=300) == "const BOARD_ROW_WINDOW = 300;"


def test_both_page_renders_pass_it_and_the_blotter_uses_it():
    src = Path(intel.__file__).read_text(encoding="utf-8")
    assert len(re.findall(r"board_row_window=_board_row_window\(\)", src)) == 2
    page = TEMPLATE.read_text(encoding="utf-8")
    assert "${shownRows.map((item) => {" in page and "${sorted.map((item) => {" not in page
    assert "data-blotter-more" in page and "state.blotterRowLimit = Number.MAX_SAFE_INTEGER" in page

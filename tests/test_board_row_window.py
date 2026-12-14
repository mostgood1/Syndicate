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


# --- SYNDICATE_BOARD_RENDER_COALESCE (2026-12-08): chip / price-edge arrivals defer to an in-flight query's render ---

def test_coalesce_switch_and_constant(monkeypatch):
    monkeypatch.delenv("SYNDICATE_BOARD_RENDER_COALESCE", raising=False)
    assert intel._board_render_coalesce() is False
    monkeypatch.setenv("SYNDICATE_BOARD_RENDER_COALESCE", "on")
    assert intel._board_render_coalesce() is True
    src = TEMPLATE.read_text(encoding="utf-8")
    line = next(l for l in src.splitlines() if "const BOARD_RENDER_COALESCE =" in l)
    env = Environment()
    assert env.from_string(line).render().strip() == "const BOARD_RENDER_COALESCE = false;"
    assert env.from_string(line).render(board_render_coalesce=False).strip() == "const BOARD_RENDER_COALESCE = false;"
    assert env.from_string(line).render(board_render_coalesce=True).strip() == "const BOARD_RENDER_COALESCE = true;"
    assert len(re.findall(r"board_render_coalesce=_board_render_coalesce\(\)", Path(intel.__file__).read_text(encoding="utf-8"))) == 2


def test_async_arrivals_go_through_the_coalescer_and_the_query_flushes():
    src = TEMPLATE.read_text(encoding="utf-8")
    assert src.count("renderBoardBody({ soon: true });") == 4  # price edges + 3 game-chip exits
    assert "if (options && options.soon && BOARD_RENDER_COALESCE && currentIntelligenceRequest) {" in src
    fin = src[src.index("      } finally {\n        currentIntelligenceRequest = null;"):][:300]
    assert "if (boardRenderDeferred) renderBoardBody();" in fin
    body = src[src.index("  function renderBoardBody(options) {"):][:300]
    assert "boardRenderDeferred = false;" in body
    assert "var boardRenderDeferred = false;" in src  # var: renderBoardBody may run before the declaration line

"""Fanatics first on the Layer 1 board (Amyn 2026-12-29). Display only: the page script puts the Fanatics column first and labels a
different number and a missing line; the Python book list that book SELECTION reads is untouched."""
from __future__ import annotations

import pathlib

from syndicate.features.shared import book_shortlist

_TPL = (pathlib.Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "shared" / "layer1_board.html").read_text(encoding="utf-8")


def test_fanatics_column_is_moved_first_by_the_page_only():
    assert "function fanaticsFirst(list)" in _TPL and "function booksFor(rows) { return fanaticsFirst(booksForUnordered(rows)); }" in _TPL
    # selection's list keeps its own order: fanatics is still after draftkings, fanduel, betmgm, williamhill_us, betrivers
    assert book_shortlist.DEFAULT_BOOKS.index("fanatics") == 5


def test_fanatics_cell_says_different_number_age_and_no_line():
    for text in ("a different number, so our chance does not apply", "quote seen ", "no Fanatics line on this row", "no line"):
        assert text in _TPL

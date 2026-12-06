"""Per-sport book-grid row cap and per-kind reserve (props census, 2026-12-06).

Default-off: with no env key the bound must be exactly `grid[:6000]`.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import book_grid_artifact as bga

ENV_KEYS = (
    "SYNDICATE_BOOK_GRID_MAX_ROWS",
    "SYNDICATE_BOOK_GRID_MAX_ROWS_SOCCER",
    "SYNDICATE_BOOK_GRID_MAX_ROWS_NBA",
    "SYNDICATE_BOOK_GRID_KIND_RESERVE",
)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for key in ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _grid(games: int, props: int) -> list[dict]:
    # Sorted the way the builder sorts: game lines are quoted by more books.
    rows = [{"kind": "game", "i": i, "books_quoting": 40} for i in range(games)]
    rows += [{"kind": "prop", "i": i, "books_quoting": 5} for i in range(props)]
    return rows


def test_absent_env_is_the_old_cap():
    assert bga.book_grid_max_rows("soccer") == bga.BOOK_GRID_ARTIFACT_MAX_ROWS == 6000
    assert bga.book_grid_kind_reserve() == 0


def test_absent_env_bound_is_exactly_the_old_slice():
    grid = _grid(7000, 3000)
    assert bga.bound_grid_rows(grid, 6000) == grid[:6000]
    assert bga.bound_grid_rows(grid, 6000, kind_reserve=0) == grid[:6000]


def test_per_sport_key_wins_over_global(monkeypatch):
    monkeypatch.setenv("SYNDICATE_BOOK_GRID_MAX_ROWS", "7000")
    monkeypatch.setenv("SYNDICATE_BOOK_GRID_MAX_ROWS_SOCCER", "10000")
    assert bga.book_grid_max_rows("soccer") == 10000
    assert bga.book_grid_max_rows("nba") == 7000
    assert bga.book_grid_max_rows("mlb") == 7000


@pytest.mark.parametrize("raw", ["0", "-5", "lots", " "])
def test_bad_values_fall_back_to_default(monkeypatch, raw):
    monkeypatch.setenv("SYNDICATE_BOOK_GRID_MAX_ROWS_SOCCER", raw)
    monkeypatch.setenv("SYNDICATE_BOOK_GRID_KIND_RESERVE", raw)
    assert bga.book_grid_max_rows("soccer") == 6000
    assert bga.book_grid_kind_reserve() == 0


def test_override_is_clamped_to_the_ceiling(monkeypatch):
    monkeypatch.setenv("SYNDICATE_BOOK_GRID_MAX_ROWS_SOCCER", "999999")
    assert bga.book_grid_max_rows("soccer") == bga.BOOK_GRID_ARTIFACT_MAX_ROWS_CEILING


def test_reserve_keeps_props_that_the_plain_slice_cuts():
    grid = _grid(7000, 3000)
    plain = bga.bound_grid_rows(grid, 6000)
    reserved = bga.bound_grid_rows(grid, 6000, kind_reserve=1000)
    # reachability: on != off
    assert plain != reserved
    assert sum(r["kind"] == "prop" for r in plain) == 0
    assert sum(r["kind"] == "prop" for r in reserved) == 1000
    assert len(reserved) == 6000
    # grid order is preserved
    positions = {id(r): n for n, r in enumerate(grid)}
    assert [positions[id(r)] for r in reserved] == sorted(positions[id(r)] for r in reserved)


def test_reserve_never_exceeds_the_cap():
    grid = _grid(5000, 5000)
    out = bga.bound_grid_rows(grid, 100, kind_reserve=80)
    assert len(out) == 100


def test_reserve_is_a_no_op_when_nothing_is_truncated():
    grid = _grid(10, 10)
    assert bga.bound_grid_rows(grid, 6000, kind_reserve=5) == grid


def test_builder_resolves_the_per_sport_cap(monkeypatch):
    seen = []

    def fake_build(sport, date_str, *, max_rows):
        seen.append((sport, max_rows))
        return {"rows": []}

    monkeypatch.setattr(bga, "_build_book_grid_artifact", fake_build)
    monkeypatch.setenv("SYNDICATE_BOOK_GRID_MAX_ROWS_SOCCER", "10000")
    bga.build_book_grid_artifact("soccer", "2026-12-06")
    bga.build_book_grid_artifact("nba", "2026-12-06")
    bga.build_book_grid_artifact("nba", "2026-12-06", max_rows=7)
    assert seen == [("soccer", 10000), ("nba", 6000), ("nba", 7)]

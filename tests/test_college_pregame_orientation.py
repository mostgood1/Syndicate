"""Pregame college join for a game the odds feed and ESPN orient differently (lane college-pregame-orientation).

The 2026-12-05 case: ESPN has Saint Joseph's @ Villanova (not neutral), the odds feed "Villanova @ Saint Joseph's".
The slate keeps ESPN's order for a true home game, so the sim's home is Villanova, and every board row was refused
as "teams match the sim reversed". With SYNDICATE_COLLEGE_PREGAME_JOIN_ORIENTATION=on the row gets the sim restated
in its own frame; absent, nothing changes.
"""
from __future__ import annotations

import pytest

from syndicate.features.shared import college_game_projections as cgp
from syndicate.features.shared.team_aliases import chip_join_key

NOVA, SJU = "Villanova Wildcats", "Saint Joseph's Hawks"
MARGIN = {"12": 3, "-3": 1, "5": 2, "0": 1, "20": 1}  # Villanova (sim home) minus Saint Joseph's
TOTAL = {"140": 2, "150": 3, "160": 3}


def _entry(home, away, margin, *, dist_extra=None, seg_extra=None):
    block = {"margin": margin, "total": TOTAL, **(seg_extra or {})}
    dist = {"segments": {"full": block, "h1": {"margin": margin, "total": TOTAL}}, **(dist_extra or {})}
    return cgp.CollegeGameEntry(
        league="ncaab", slate_date="2026-12-05", event_id="401929280",
        home_key=chip_join_key("ncaab", home), away_key=chip_join_key("ncaab", away),
        home_name=home, away_name=away, dist=dist, sims=8,
    )


def _index(entry):
    return cgp.CollegeGameProjectionIndex(league="ncaab", entries=[entry])


def _row(market, *, home=SJU, away=NOVA, line=None, segment="full_game", sides=("home", "away"), prices=(-110, -110)):
    return {"kind": "game", "sport": "ncaab", "market": market, "segment": segment, "line": line, "home_team": home,
            "away_team": away, "commence_time": "2026-12-06 00:30:00+00:00", "sides": list(sides),
            "consensus": dict(zip(sides, prices))}


def _grid():
    return [
        _row("h2h", prices=(425, -600)),
        _row("spreads", line=9.5),
        _row("spreads", line=10.5),
        _row("totals", line=145.5, sides=("over", "under")),
        _row("totals", line=36.5, segment="h1", sides=("over", "under")),
    ]


@pytest.fixture(autouse=True)
def _no_calibration(tmp_path, monkeypatch):
    # No total calibration on disk: totals are served raw, so the comparison is of the sim's own numbers.
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv(cgp.PREGAME_ORIENTATION_ENV, raising=False)


def test_absent_is_off_and_refuses_as_before():
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(_entry(NOVA, SJU, MARGIN)))
    assert coverage["rows_with_projection"] == 0
    assert coverage["unprojected_by_reason"] == {cgp.REVERSED_REASON: 5}
    assert coverage["pregame_join_orientation"] == "off"
    assert coverage["rows_orientation_reversed_would_join"] == 5 and coverage["rows_orientation_reversed_joined"] == 0
    assert all("projection" not in row for row in grid)


@pytest.mark.parametrize("value", ["off", "shadow", "0", ""])
def test_only_an_explicit_on_files_views(monkeypatch, value):
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, value)
    grid = _grid()
    assert cgp.attach_college_game_projections(grid, _index(_entry(NOVA, SJU, MARGIN)))["rows_with_projection"] == 0


def test_on_prices_the_row_exactly_as_a_sim_in_the_rows_frame(monkeypatch):
    # The reachability check and the correctness check at once: on != off, and the view equals a sim that had been
    # run with the row's home as home (the hand-negated histogram).
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, "on")
    viewed = _grid()
    coverage = cgp.attach_college_game_projections(viewed, _index(_entry(NOVA, SJU, MARGIN)))
    assert coverage["rows_with_projection"] == 5 and coverage["rows_orientation_reversed_joined"] == 5
    assert coverage["pregame_join_orientation"] == "on"

    direct = _grid()
    negated = {str(-int(k)): v for k, v in MARGIN.items()}
    cgp.attach_college_game_projections(direct, _index(_entry(SJU, NOVA, negated)))
    for got, want in zip(viewed, direct):
        g, w = dict(got["projection"]), dict(want["projection"])
        assert g.pop("orientation_reversed") is True and "orientation_reversed" not in w
        assert g == w


def test_the_view_keeps_villanova_the_favourite(monkeypatch):
    # The sim gave Villanova home court and the win; restated, the row's home (Saint Joseph's) is the underdog.
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, "on")
    grid = _grid()
    cgp.attach_college_game_projections(grid, _index(_entry(NOVA, SJU, MARGIN)))
    h2h = grid[0]["projection"]
    assert h2h["p_model_raw"] == pytest.approx(1 / 7, abs=1e-4)  # P(SJU wins | no tie): one draw of seven
    assert grid[1]["projection"]["projected"] < 0  # Saint Joseph's minus Villanova
    assert grid[3]["projection"]["projected"] == pytest.approx(151.25)  # totals untouched


def test_exact_pair_always_wins(monkeypatch):
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, "on")
    exact = _entry(SJU, NOVA, {"4": 1, "-2": 1})
    index = cgp.CollegeGameProjectionIndex(league="ncaab", entries=[_entry(NOVA, SJU, MARGIN), exact])
    entry, reason = index.lookup(SJU, NOVA, "2026-12-06 00:30:00+00:00")
    assert reason is None and entry is exact and not entry.orientation_reversed


@pytest.mark.parametrize("kwargs, why", [
    ({"dist_extra": {"home_points": {}}}, "dist key not restatable: home_points"),
    ({"seg_extra": {"home_score": {}}}, "segment full key not restatable: home_score"),
])
def test_unknown_keys_refuse_the_view(monkeypatch, kwargs, why):
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, "on")
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(_entry(NOVA, SJU, MARGIN, **kwargs)))
    assert coverage["rows_with_projection"] == 0
    assert coverage["unprojected_by_reason"] == {f"reversed view refused: {why}": 5}


def test_non_integer_margin_key_refuses_the_view(monkeypatch):
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, "on")
    entry, reason = cgp.reversed_entry(_entry(NOVA, SJU, {"2.5": 1, "3": 1}))
    assert entry is None and reason == "reversed view refused: segment full margin key not an integer: 2.5"


def test_a_refused_sim_stays_refused_in_the_other_frame(monkeypatch):
    monkeypatch.setenv(cgp.PREGAME_ORIENTATION_ENV, "on")
    refused = cgp.CollegeGameEntry(league="ncaab", slate_date="2026-12-05", event_id="1",
                                   home_key=chip_join_key("ncaab", NOVA), away_key=chip_join_key("ncaab", SJU),
                                   home_name=NOVA, away_name=SJU, dist=None, refused="team_unrated")
    grid = _grid()
    coverage = cgp.attach_college_game_projections(grid, _index(refused))
    assert coverage["unprojected_by_reason"] == {"pregame sim refused this game: team_unrated": 5}

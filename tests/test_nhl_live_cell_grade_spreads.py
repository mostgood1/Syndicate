import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "nhl_live_cell_grade", Path(__file__).resolve().parents[1] / "scripts" / "nhl_live_cell_grade.py")
g = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(g)


def test_home_favourite_known_final():
    # Home favoured by 5.5: away-frame line +5.5. Final 80-70 -> home by 10 covers; 80-76 -> home by 4 does not.
    assert g.spread_home_covers(80, 70, 5.5) == 1.0
    assert g.spread_home_covers(80, 76, 5.5) == 0.0


def test_away_favourite_known_final():
    # Away favoured by 3.5: away-frame line -3.5. Final 70-72 -> home loses by 2, covers +3.5; 66-72 -> does not.
    assert g.spread_home_covers(70, 72, -3.5) == 1.0
    assert g.spread_home_covers(66, 72, -3.5) == 0.0


def test_push_and_no_line():
    assert g.spread_home_covers(3, 2, 1) is None
    assert g.spread_home_covers(3, 2, None) is None

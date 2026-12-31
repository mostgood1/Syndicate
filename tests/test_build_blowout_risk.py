import importlib.util
from pathlib import Path

import pandas as pd

_p = Path(__file__).resolve().parents[1] / "scripts" / "build_blowout_risk.py"
_s = importlib.util.spec_from_file_location("build_blowout_risk", _p)
m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(m)


def test_name_key_merges_la_clippers():
    assert m.nk("LA Clippers") == m.nk("Los Angeles Clippers")


def test_american_prob():
    assert abs(m.american_prob(100) - 0.5) < 1e-9
    assert m.american_prob(-200) > 0.66


def test_prefix_map_college_names():
    lines = pd.DataFrame({"home_team": ["Marquette Golden Eagles"], "away_team": ["Notre Dame Fighting Irish"]})
    out = m.prefix_map(lines, {"marquette", "notredame", "notre"})
    assert out[m.nk("Marquette Golden Eagles")] == "marquette"
    assert out[m.nk("Notre Dame Fighting Irish")] == "notredame"


def test_team_games_margin():
    pl = pd.DataFrame({"game_id": ["1", "1"], "game_date": ["2026-12-01"] * 2, "team_name": ["A", "B"], "pts": [100, 80]})
    tg = m.team_games_from_players(pl, "pts")
    assert tg.set_index("team_name").loc["A", "margin"] == 20

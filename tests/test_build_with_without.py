"""With-and-without builder: a regular who is absent is OUT, the pair table splits on it, as-of cuts the future."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pandas as pd

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
spec = importlib.util.spec_from_file_location("build_with_without", REPO / "scripts" / "build_with_without.py")
bw = importlib.util.module_from_spec(spec)
sys.modules["build_with_without"] = bw
spec.loader.exec_module(bw)


def _frame():
    rows = []
    # star S plays games 1-8 and 11-12, sits 9-10; teammate T is a regular who gets more minutes when S sits
    for g in range(1, 13):
        date = f"2026-11-{g:02d}"
        s_in = g not in (9, 10)
        rows.append(dict(season="2026-27", game_id=str(g), game_date=date, team="AAA", player_key="T", player="T", minutes=30.0 if s_in else 38.0, usage=0.2, pts=10, reb=3, ast=2))
        rows.append(dict(season="2026-27", game_id=str(g), game_date=date, team="AAA", player_key="U", player="U", minutes=24.0, usage=0.15, pts=8, reb=3, ast=2))
        if s_in:
            rows.append(dict(season="2026-27", game_id=str(g), game_date=date, team="AAA", player_key="S", player="S", minutes=34.0, usage=0.3, pts=25, reb=5, ast=5))
    return pd.DataFrame(rows)


def test_absent_regular_is_out_and_splits_the_pair():
    per_game, table = bw.build("nba", _frame(), None, min_games=5)
    out = per_game.set_index("game_id")["out_regulars"]
    assert out["9"].startswith("S|S") and out["10"].startswith("S|S")
    assert out["8"] == ""  # present
    row = table[(table["player_key"] == "T") & (table["teammate_key"] == "S")].iloc[0]
    assert (row["n_without"], row["minutes_without"], row["minutes_with"]) == (2, 38.0, 30.0)
    assert not row["ready"]  # n_without < 3: a small sample is not a finding


def test_as_of_does_not_see_later_games():
    _, table = bw.build("nba", _frame(), "2026-11-09", min_games=5)
    row = table[(table["player_key"] == "T") & (table["teammate_key"] == "S")].iloc[0]
    assert row["n_without"] == 1 and row["as_of"] == "2026-11-09"

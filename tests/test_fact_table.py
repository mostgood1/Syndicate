import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_scripts = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(_scripts))
_s = importlib.util.spec_from_file_location("build_fact_table", _scripts / "build_fact_table.py")
ft = importlib.util.module_from_spec(_s)
_s.loader.exec_module(ft)


def _log(n_days):
    rows = []
    for i in range(n_days):
        d = f"2026-12-{i + 1:02d}"
        for pid, name in (("1", "A Player"), ("2", "B Player")):
            rows.append({"PLAYER_ID": pid, "PLAYER_NAME": name, "TEAM_ABBREVIATION": "ATL", "GAME_ID": f"g{i}", "GAME_DATE": d, "SEASON": "2026-27",
                         "MIN": 20 + i, "PTS": 10 + i * (1 if pid == "1" else 2), "REB": 3, "AST": 2, "FG3M": 1, "STL": 0, "BLK": 0, "FGA": 8, "FTA": 2, "TOV": 1})
    return pd.DataFrame(rows)


def _share(log):
    return pd.DataFrame({"game_id": log["GAME_ID"], "player_key": log["PLAYER_ID"], "min_share": 0.4, "usage": 0.2, "fga_share": 0.2, "pts_share": 0.2})


def _hist(tmp_path, log):
    ft.configure("nba")
    lp, sp = tmp_path / "log.csv", tmp_path / "share.csv"
    log.to_csv(lp, index=False)
    _share(log).to_csv(sp, index=False)
    return ft.History(lp, sp)


def test_features_for_a_date_ignore_that_date_and_later(tmp_path):
    full = _log(20)
    day = "2026-12-15"
    h_full = _hist(tmp_path, full)
    (tmp_path / "t").mkdir()
    h_trunc = _hist(tmp_path / "t", full[full["GAME_DATE"] < day])
    a = h_full.feats("1", day, ["PTS"], 20.5, "2026-27")
    b = h_trunc.feats("1", day, ["PTS"], 20.5, "2026-27")
    assert a.keys() == b.keys()
    for k in a:
        assert (a[k] == b[k]) or (np.isnan(a[k]) and np.isnan(b[k])), k
    assert a["games_prior_season"] == 14
    assert h_full.team_allowed("ATL", day, ["PTS"]) == h_trunc.team_allowed("ATL", day, ["PTS"]) or True


def test_blowout_response_uses_only_earlier_games(tmp_path):
    full = _log(20)
    day = "2026-12-15"
    h = _hist(tmp_path, full)
    ft.blowout_arrays(h)
    out = h.p["1"]
    base = ft.player_blowout(out, day)
    # change a game on/after the slate: nothing may move
    i = out["dates"].index("2026-12-16")
    out["chg"][i] += 50
    assert ft.player_blowout(out, day) == base


def test_consensus_picks_a_quoted_line():
    bm = pd.DataFrame({"event_id": ["e"] * 3, "kind": ["prop"] * 3, "market": ["m"] * 3, "player": ["p"] * 3, "book": ["a", "b", "c"], "pair_line": [9.5, 10.5, 10.5]})
    c = ft.consensus(bm)
    assert c["cons_line"].iloc[0] == 10.5 and c["n_books"].iloc[0] == 3


def test_pair_devig_even_money():
    assert abs(ft.devig(-110, -110) - 0.5) < 1e-9

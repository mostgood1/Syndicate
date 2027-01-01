import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_soccer_player_history as b  # noqa: E402


def _log():
    rows = []
    opp = ["X", "Y", "X", "Z", "X", "Y"]
    for k in range(6):
        rows.append({"league": "epl", "season": 2026, "date": str(pd.Timestamp("2026-09-01") + pd.Timedelta(days=7 * k))[:10], "event_id": f"e{k}", "team": "T", "opponent": opp[k], "side": "home",
                     "player_id": "p1", "player_name": "P One", "position": "Forward", "starter": 1 if k != 2 else 0, "minutes": 90 if k != 2 else 30,
                     "shots": k, "shots_on_target": k // 2, "goals": 1 if k == 3 else 0, "assists": 0})
    return pd.DataFrame(rows)


def test_before_columns_and_versus_opponent():
    d = _log()
    t = b.build(d).sort_values("date").reset_index(drop=True)
    assert pd.isna(t.loc[0, "starts_rate_pct_l5_before"]) and t.loc[0, "matches_n_l5_before"] == 0
    # match 5 (index 4) is the third against X: two earlier meetings (matches 0 and 2)
    assert t.loc[4, "matches_n_vs_opp_before"] == 2
    assert abs(t.loc[4, "shots_per90_vs_opp_before"] - (0 + 2) / (90 + 30) * 90) < 1e-9
    assert abs(t.loc[4, "starts_rate_pct_vs_opp_before"] - 50.0) < 1e-9
    assert t.loc[5, "matches_n_l5_before"] == 5 and abs(t.loc[5, "starts_rate_pct_l5_before"] - 80.0) < 1e-9
    assert t.loc[3, "days_rest_before"] == 7


def test_cutting_the_log_before_a_match_gives_the_same_before_values():
    d = _log()
    full = b.build(d).sort_values("date").reset_index(drop=True)
    cut = b.build(d[d["date"] < "2026-10-06"]).sort_values("date").reset_index(drop=True)  # drops the last match
    cols = [c for c in full.columns if c.endswith("_before")]
    pd.testing.assert_frame_equal(full.loc[:len(cut) - 1, cols], cut[cols], check_dtype=False)


def test_a_match_does_not_see_its_own_result():
    d = _log()
    a = b.build(d).sort_values("date").reset_index(drop=True)
    d2 = d.copy()
    d2.loc[d2["event_id"] == "e4", ["shots", "minutes", "goals"]] = [99, 10, 5]
    c = b.build(d2).sort_values("date").reset_index(drop=True)
    cols = [x for x in a.columns if x.endswith("_before")]
    pd.testing.assert_series_equal(a.loc[4, cols], c.loc[4, cols], check_dtype=False)
    assert a.loc[5, "shots_per90_l5_before"] != c.loc[5, "shots_per90_l5_before"]

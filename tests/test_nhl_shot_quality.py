import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_nhl_shot_quality as b  # noqa: E402
import collect_nhl_shot_attempts as c  # noqa: E402


def _play(n, ev, team, x, y, code="1551", secs="00:10", per=1, **kw):
    d = {"eventOwnerTeamId": team, "xCoord": x, "yCoord": y, "shootingPlayerId": 100 + team}
    d.update(kw)
    return {"eventId": n, "sortOrder": n, "typeDescKey": ev, "periodDescriptor": {"number": per, "periodType": "REG"}, "timeInPeriod": secs,
            "situationCode": code, "homeTeamDefendingSide": "left", "details": d}


PBP = {"id": 2026020001, "startTimeUTC": "2026-10-10T23:00:00Z", "homeTeam": {"id": 1, "abbrev": "AAA"}, "awayTeam": {"id": 2, "abbrev": "BBB"},
       "plays": [_play(1, "shot-on-goal", 1, 70, 0), _play(2, "goal", 1, 75, 5, secs="00:12", scoringPlayerId=101),
                 _play(3, "missed-shot", 2, -80, -10, secs="01:00"), _play(4, "faceoff", 1, 0, 0), _play(5, "shot-on-goal", 2, -60, 0, code="0651", secs="02:00")]}


def test_direction_and_score_state():
    r = c.parse_game(PBP, "t")
    assert [x["event"] for x in r] == ["shot-on-goal", "goal", "missed-shot", "shot-on-goal"]
    # home team defends the left end, so home attacks +x; the away team's attacks are mirrored to +x too
    assert r[0]["x_ft"] == 70 and r[2]["x_ft"] == 80 and r[2]["y_ft"] == -10.0
    assert abs(r[0]["distance_ft"] - 19.0) < 1e-6 and r[0]["angle_deg"] == 0.0
    assert r[1]["seconds_since_prev_attempt_same_team"] == 2 and r[1]["prev_attempt_event"] == "shot-on-goal"
    assert r[2]["goals_against"] == 1 and r[2]["goals_for"] == 0   # the goal came before this attempt
    assert r[3]["empty_net"] == 0 and r[3]["skaters_for"] == 6 and r[3]["skaters_against"] == 5  # away team with its goalie pulled still shoots at a goalie


def test_empty_net_flag_uses_the_defending_goalie():
    # code "0651": away goalie 0 (pulled), 6 away skaters. The HOME team shoots at the away net -> empty net; the away team shoots at a goalie.
    p = dict(PBP, plays=[_play(1, "shot-on-goal", 1, 70, 0, code="0651"), _play(2, "shot-on-goal", 2, -70, 0, code="0651", secs="00:30")])
    r = c.parse_game(p, "t")
    assert r[0]["empty_net"] == 1 and r[1]["empty_net"] == 0


def _attempts():
    rng = np.random.default_rng(0)
    rows = []
    for g in range(1, 9):
        for k in range(12):
            rows.append({"game_id": f"2026{g:06d}", "game_start_utc": f"2026-10-{g:02d}T23:00:00Z", "event_id": k, "period": 1, "period_type": "REG", "seconds_elapsed": k * 30,
                         "event": rng.choice(["goal", "shot-on-goal", "missed-shot", "blocked-shot"], p=[.1, .4, .3, .2]), "shooter_id": 7, "shooter_team": "AAA",
                         "home_away": "home", "shot_type": "wrist", "x_ft": 70.0, "y_ft": 3.0, "distance_ft": 10 + g + rng.random() * 20, "angle_deg": 10 + rng.random() * 30,
                         "skaters_for": 5, "skaters_against": 5, "empty_net": 0, "goalie_id": 1, "seconds_since_prev_attempt_same_team": 20.0,
                         "prev_attempt_event": "x", "goals_for": 0, "goals_against": 0})
    a = pd.DataFrame(rows)
    a["season"] = "2026"
    a["slate"] = b.slate_day(a["game_start_utc"])
    return a


def test_before_columns_use_only_earlier_games():
    a = _attempts()
    sc, lr, _, _ = b.fit_xg(a)
    pg = b.add_before(b.player_game(b.score(a, sc, lr)), ["player_id"]).sort_values("slate").reset_index(drop=True)
    assert pg["attempts_n_l5_before"].isna().iloc[0] and pg["games_before_n"].iloc[0] == 0
    # game k's l5 is the mean of the actual counts of the (up to) five games before it, never including itself
    for k in range(1, len(pg)):
        prev = pg["actual_attempts_n"].iloc[max(0, k - 5):k]
        assert abs(pg["attempts_n_l5_before"].iloc[k] - prev.mean()) < 1e-9
    # changing a game's own result changes nothing in its own before-columns
    a2 = a.copy()
    a2.loc[a2["game_id"] == pg["game_id"].iloc[4], "event"] = "goal"
    pg2 = b.add_before(b.player_game(b.score(a2, sc, lr)), ["player_id"]).sort_values("slate").reset_index(drop=True)
    assert abs(pg2["shots_on_goal_n_l5_before"].iloc[4] - pg["shots_on_goal_n_l5_before"].iloc[4]) < 1e-9
    assert pg2["shots_on_goal_n_l5_before"].iloc[5] != pg["shots_on_goal_n_l5_before"].iloc[5]


def test_late_start_keeps_its_slate_day():
    assert b.slate_day(pd.Series(["2026-10-11T02:00:00Z"])).iloc[0] == "2026-10-10"
    assert b.slate_day(pd.Series(["2026-10-10T17:00:00Z"])).iloc[0] == "2026-10-10"

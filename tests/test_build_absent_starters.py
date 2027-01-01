import sys
sys.path.insert(0, "scripts")
import build_absent_starters as b


def game(gid, start, playing, out=()):
    rows = []
    for i in range(1, 7):
        pid = "p%d" % i
        if pid in out:
            continue
        rows.append({"game_id": gid, "game_start_utc": start, "sport": "mens", "team_id": "1", "team": "T", "opp_team_id": "2",
                     "home_away": "home", "player_id": pid, "player": pid, "position": "G", "starter": int(i <= 5),
                     "did_not_play": 0, "minutes": "30", "points": "5"})
    return rows


def test_regular_missing_last_and_this_game():
    rows = []
    for k in range(1, 5):
        rows += game("g%d" % k, "2026-12-0%dT00:00Z" % k, None)
    rows += game("g5", "2026-12-05T00:00Z", None, out=("p1",))   # p1 misses game 5
    rows += game("g6", "2026-12-06T00:00Z", None)                # p1 back
    out = {r["game_id"]: r for r in b.build(rows)}
    assert out["g5"]["absent_names"] == "p1" and out["g5"]["inferred_out_count"] == 0
    assert out["g6"]["inferred_out_names"] == "p1" and out["g6"]["absent_count"] == 0
    assert out["g2"]["n_regulars_before"] == 0  # too few prior games

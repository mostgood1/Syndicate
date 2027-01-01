"""Team season profiles from the saved player-game box, and the live team box the box writer now carries. Reads scripts/, so not part of a load bundle."""
import csv
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def _rows(path):
    hdr = "season,game_id,date,team_id,opp_id,athlete_id,player_name,starter,dnp,min,pts,fga,fgm,threes_att,threes,fta,ftm,oreb,dreb,reb,ast,tov,stl,blk,pf".split(",")
    rows = []
    for gid in range(1, 5):
        for tid, opp, pts in (("1", "2", 80), ("2", "1", 70)):
            rows.append(dict(zip(hdr, ["2027", str(gid), "2026-11-0%d" % gid, tid, opp, "9", "p", "1", "0", "30", str(pts), "60", "28", "24", "8", "20", "14", "10", "25", "35", "12", "12", "5", "3", "15"])))
        rows.append(dict(zip(hdr, ["2027", str(gid), "2026-11-0%d" % gid, "1", "2", "8", "dnp", "0", "1", "0"] + ["0"] * 15)))
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, hdr); w.writeheader(); w.writerows(rows)


def test_profiles_have_pace_efficiency_shooting_and_opponent_level(tmp_path):
    P = _load("build_ncaab_team_profiles")
    f = tmp_path / "box.csv"; _rows(f)
    d = P.profiles(P.team_games(f), min_games=3)
    t1, t2 = d["teams"]["1"], d["teams"]["2"]
    assert t1["games"] == 4 and t1["ortg"] > t1["drtg"] > 0 and t2["ortg"] < t2["drtg"]
    assert 0.4 < t1["efg"] < 0.6 and t1["opp_net"] == t2["net"] and d["league"]["pace"] > 0
    assert P.profiles(P.team_games(f), min_games=9)["teams"] == {}                      # too few games: no profile


def test_box_writer_carries_each_teams_live_shooting_totals():
    B = _load("write_live_box_ncaab")
    st = lambda name, v: {"name": name, "displayValue": v}  # noqa: E731
    team = {"statistics": [st("fieldGoalsMade-fieldGoalsAttempted", "5-20"), st("threePointFieldGoalsMade-threePointFieldGoalsAttempted", "1-8"), st("freeThrowsMade-freeThrowsAttempted", "2-3"),
                           st("offensiveRebounds", "2"), st("defensiveRebounds", "6"), st("totalTurnovers", "3")]}
    b = B._team_box(team)
    assert (b["fgm"], b["fga"], b["tpm"], b["tpa"], b["ftm"], b["fta"], b["orb"], b["tov"]) == (5, 20, 1, 8, 2, 3, 2, 3)
    assert B._team_box({"statistics": []}) is None and B._team_box(None) is None

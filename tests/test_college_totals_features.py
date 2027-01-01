import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("ctf", Path(__file__).parent.parent / "scripts" / "college_totals_features.py")
ctf = importlib.util.module_from_spec(spec); spec.loader.exec_module(ctf)


def _g(gid, day, a, b, pa, pb, poss=70.0):
    out = {}
    for tid, oid, p, q in ((a, b, pa, pb), (b, a, pb, pa)):
        out[(gid, tid)] = {"game_id": gid, "team_id": tid, "opp_id": oid, "date": day, "season": 2027, "pts": float(p), "opp_pts": float(q), "poss": poss, "gmin": 40.0, "pace": poss, "date_et": day}
    return out


def _season(extra=None):
    tg = {}
    for i in range(6):                                   # teams 1 and 2 each play 6 games against others, so both have >= 5 before game G
        tg.update(_g(f"x1{i}", f"2026-11-{10 + i:02d}", "1", f"9{i}", 70 + i, 60))
        tg.update(_g(f"x2{i}", f"2026-11-{10 + i:02d}", "2", f"8{i}", 80, 70 + i))
    tg.update(_g("G", "2026-11-20", "1", "2", 999, 999, poss=999.0))      # the game itself: its result must never be read
    tg.update(extra or {})
    return tg


def test_as_of_morning_and_min_five_games():
    rows = {r["game_id"]: r for r in ctf.build_rows(_season(), {}, {}, {})}
    g = rows["G"]
    assert g["n_a"] == 6 and g["n_b"] == 6 and g["f1_pace"] == 70.0 and g["f7_margin_gap"] != ""
    assert rows["x10"]["f1_pace"] == ""                   # a team's first game has no history: blank, not zero


def test_the_games_own_result_and_later_games_change_nothing():
    base = {r["game_id"]: r for r in ctf.build_rows(_season(), {}, {}, {})}["G"]
    later = _g("L", "2026-11-25", "1", "2", 20, 20, poss=40.0)                 # a LATER game with wild numbers
    tg = _season(later)
    for k in (("G", "1"), ("G", "2")):
        tg[k]["pts"] = 0.0; tg[k]["opp_pts"] = 0.0; tg[k]["poss"] = 1.0; tg[k]["pace"] = 1.0
    again = {r["game_id"]: r for r in ctf.build_rows(tg, {}, {}, {})}["G"]
    assert again == base


def test_rest_and_travel_and_neutral():
    a = ctf.miles((40.0, -75.0), (40.0, -75.0))
    assert a == 0
    assert 2400 < ctf.miles((40.71, -74.0), (34.05, -118.24)) < 2500      # New York to Los Angeles
    tg = _season()
    tg.update(_g("R", "2026-11-17", "1", "2", 60, 60))                    # day after their 11-16 games -> a 11-18 game sees rest = 1
    tg.update(_g("S", "2026-11-18", "1", "2", 60, 60))
    rows = {r["game_id"]: r for r in ctf.build_rows(tg, {}, {}, {})}
    assert rows["S"]["f4_rest"] == 1 and rows["G"]["f4_rest"] in (0, 1)
    sched = {"S": {"date_et": "2026-11-18", "neutral": True, "home": "1", "away": "2", "city": "Nowhere", "state": "ZZ", "start": "x"}}
    assert {r["game_id"]: r for r in ctf.build_rows(tg, sched, {}, {})}["S"]["f5_travel_miles"] == ""       # neutral: blank

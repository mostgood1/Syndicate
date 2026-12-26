from datetime import datetime, timezone

from scripts import build_game_id_map as m


def T(loc, name, abbr, disp=None):
    return {"location": loc, "name": name, "abbreviation": abbr, "displayName": disp or f"{loc} {name}", "shortDisplayName": name}


def G(h, a, start, sport="nba"):
    return {"sport": sport, "league": sport, "espn_id": "1", "start": start, "home": h["displayName"], "away": a["displayName"],
            "home_obj": h, "away_obj": a, "status": "STATUS_SCHEDULED"}


def D(*a):
    return datetime(*a, tzinfo=timezone.utc)


ORL, CHA = T("Orlando", "Magic", "ORL"), T("Charlotte", "Hornets", "CHA")


def test_team_names():
    assert m.team_score("CHA Hornets", CHA) >= 0.9
    assert m.team_score("Tampa Bay", T("Tampa Bay", "Lightning", "TB")) >= 0.9
    assert m.team_score("Arizona St.", T("Arizona State", "Sun Devils", "ASU")) >= 0.9
    assert m.team_score("Boston", CHA) == 0


def test_certain_and_flip_not_trusted():
    spine = [G(ORL, CHA, D(2026, 12, 24, 0, 0))]
    k = {"sport": "nba", "home": "ORL Magic", "away": "CHA Hornets", "start": D(2026, 12, 24, 0, 0), "id": "k1"}
    _, att = m.attach(spine, [k], "kalshi")
    assert att[0]["verdict"] == "certain"
    kf = dict(k, home="CHA Hornets", away="ORL Magic")
    _, att = m.attach(spine, [kf], "kalshi")
    assert att[0]["verdict"] == "uncertain"


def test_two_claimants_downgrade_and_far_start_unmatched():
    spine = [G(ORL, CHA, D(2026, 12, 24, 0, 0))]
    a = {"sport": "nba", "home": "Orlando Magic", "away": "Charlotte Hornets", "start": D(2026, 12, 24, 0, 0), "id": "a"}
    b = dict(a, id="b")
    left, att = m.attach(spine, [a, b], "odds")
    assert att[0]["verdict"] == "uncertain" and len(left) == 1
    far = dict(a, start=D(2026, 12, 26, 0, 0))
    left, att = m.attach(spine, [far], "odds")
    assert not att and left == [far]


def test_build_orphans():
    rows = m.build([G(ORL, CHA, D(2026, 12, 24, 0, 0))], [], [{"sport": "nba", "league": "NBA", "home": "X", "away": "Y",
                   "start": D(2026, 12, 24, 0, 0), "id": "k", "ticker": "T", "status": "scheduled"}])
    assert rows[0]["match_kalshi"] == "none" and rows[1]["notes"] == "Kalshi game with no ESPN game"

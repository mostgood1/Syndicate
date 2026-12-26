from datetime import datetime, timezone

from syndicate.features.shared import game_id_map as m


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
    _, att = m.attach(spine, [k])
    assert att[0]["verdict"] == "certain"
    kf = dict(k, home="CHA Hornets", away="ORL Magic")
    _, att = m.attach(spine, [kf])
    assert att[0]["verdict"] == "uncertain"


def test_two_claimants_downgrade_and_far_start_unmatched():
    spine = [G(ORL, CHA, D(2026, 12, 24, 0, 0))]
    a = {"sport": "nba", "home": "Orlando Magic", "away": "Charlotte Hornets", "start": D(2026, 12, 24, 0, 0), "id": "a"}
    b = dict(a, id="b")
    left, att = m.attach(spine, [a, b])
    assert att[0]["verdict"] == "uncertain" and len(left) == 1
    far = dict(a, start=D(2026, 12, 26, 0, 0))
    left, att = m.attach(spine, [far])
    assert not att and left == [far]


def test_build_orphans():
    rows = m.build([G(ORL, CHA, D(2026, 12, 24, 0, 0))], [], [{"sport": "nba", "league": "NBA", "home": "X", "away": "Y",
                   "start": D(2026, 12, 24, 0, 0), "id": "k", "ticker": "T", "status": "scheduled"}])
    assert rows[0]["match_kalshi"] == "none" and rows[1]["notes"] == "Kalshi game with no ESPN game"


import json
import os
import time


def _fetch_factory():
    def fetch(url):
        if "scoreboard" in url and "basketball/nba" in url and "dates=20261225" in url:
            return {"events": [{"id": "9", "date": "2026-12-25T17:00Z", "status": {"type": {"name": "STATUS_SCHEDULED"}},
                                "competitions": [{"competitors": [{"homeAway": "home", "team": ORL}, {"homeAway": "away", "team": CHA}]}]}]}
        if "milestones" in url:
            return {"milestones": [{"category": "Sports", "id": "m1", "title": "CHA Hornets at ORL Magic", "start_date": "2026-12-25T17:00:00Z",
                                    "type": "basketball_game", "details": {"league": "NBA", "main_game_event_ticker": "KXNBAGAME-X", "status": "scheduled"}}]}
        return {"events": []}
    return fetch


def test_refresh_writes_and_keeps_last_good(tmp_path):
    now = m.parse_ts("2026-12-25T12:00:00Z")
    meta = m.refresh(tmp_path, now, _fetch_factory(), _fetch_factory(), log=lambda s: None)
    assert meta["ok"] and meta["rows"] == 1
    r = m.read_map(tmp_path)
    assert r["rows"][0]["kalshi_milestone_id"] == "m1" and r["rows"][0]["match_kalshi"] == "certain" and r["fresh"]
    bad = m.refresh(tmp_path, now, lambda u: {"events": []}, _fetch_factory(), log=lambda s: None)
    assert not bad["ok"] and len(m.read_map(tmp_path)["rows"]) == 1  # last good file kept


def test_maybe_refresh_default_off_and_throttled(tmp_path, monkeypatch):
    monkeypatch.delenv("SYNDICATE_GAME_ID_MAP", raising=False)
    called = []
    assert m.maybe_refresh(tmp_path, run=lambda: called.append(1)) is False and not called
    monkeypatch.setenv("SYNDICATE_GAME_ID_MAP", "1")
    assert m.maybe_refresh(tmp_path, run=lambda: called.append(1)) is True
    m._THREAD.join(5)
    assert called == [1]
    (tmp_path / "live").mkdir(parents=True, exist_ok=True)
    (tmp_path / "live" / "game_id_map.csv").write_text("x")
    assert m.maybe_refresh(tmp_path, run=lambda: called.append(2)) is False  # file is fresh
    old = time.time() - 3600
    os.utime(tmp_path / "live" / "game_id_map.csv", (old, old))
    assert m.maybe_refresh(tmp_path, run=lambda: called.append(3)) is True
    m._THREAD.join(5)
    assert called == [1, 3]

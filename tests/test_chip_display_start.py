import json
from pathlib import Path

from syndicate.features.shared import chip_display_start as M


def _write(root: Path, name: str, doc: dict) -> None:
    (root / "scenario").mkdir(parents=True, exist_ok=True)
    (root / "scenario" / name).write_text(json.dumps(doc), encoding="utf-8")


def _chip(**kw):
    c = {"sport": "nba", "state": "pregame", "game_key": "7", "start_time_utc": "2026-12-31T18:10:00+00:00", "status_token": "12:10P CT",
         "away": {"name": "San Antonio Spurs"}, "home": {"name": "Charlotte Hornets"}}
    c.update(kw)
    return c


def test_nba_chip_shows_espn_time_and_keeps_the_books_fields(tmp_path, monkeypatch):
    monkeypatch.setattr("syndicate.features.shared.game_chip_scoreboard.central_today_iso", lambda: "2026-12-31")
    _write(tmp_path, "slate_board_nba.json", {"games": [{"id": "7", "away": "San Antonio Spurs", "home": "Charlotte Hornets", "start": "2026-12-31T18:00Z"}]})
    chips = [_chip()]
    assert M.attach_display_start(chips, tmp_path) == 1
    assert chips[0]["status_display"] == "12:00P CT" and chips[0]["start_display_utc"].startswith("2026-12-31T18:00")
    assert chips[0]["status_token"] == "12:10P CT" and chips[0]["start_time_utc"] == "2026-12-31T18:10:00+00:00"


def test_same_time_unjoined_live_and_other_sports_get_nothing(tmp_path):
    _write(tmp_path, "slate_board_nba.json", {"games": [{"id": "7", "away": "A", "home": "B", "start": "2026-12-31T18:10Z"}]})
    same, live, mlb, none = _chip(), _chip(state="live"), _chip(sport="mlb"), _chip(game_key="9", away={"name": "X"}, home={"name": "Y"})
    assert M.attach_display_start([same, live, mlb, none], tmp_path) == 0
    assert all("status_display" not in c for c in (same, live, mlb, none))


def test_join_by_names_when_the_key_is_not_the_espn_id_and_hoops_use_the_live_box(tmp_path, monkeypatch):
    monkeypatch.setattr("syndicate.features.shared.game_chip_scoreboard.central_today_iso", lambda: "2026-12-31")
    _write(tmp_path, "slate_board_nhl.json", {"games": [{"id": "x", "away": "Boston Bruins", "home": "Utah Mammoth", "start": "2026-12-31T23:00Z"}]})
    _write(tmp_path, "live_box_ncaab.json", {"upcoming": [{"id": "55", "start": "2026-12-31T22:00:00+00:00"}]})
    nhl = _chip(sport="nhl", game_key="1", start_time_utc="2026-12-31T23:10:00+00:00", away={"name": "Boston Bruins"}, home={"name": "Utah Mammoth"})
    hoops = _chip(sport="ncaab", game_key="55", start_time_utc="2026-12-31T22:10:00+00:00")
    assert M.attach_display_start([nhl, hoops], tmp_path) == 2
    assert nhl["status_display"] == "5:00P CT" and hoops["status_display"] == "4:00P CT"

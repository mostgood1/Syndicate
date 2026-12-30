"""Ask's opening list of today's men's college games: live first with the Fanatics total and its age, not-started games marked NOT LIVE, no Fanatics said plainly."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from syndicate.features.scenario import slate as SL

NOW = 1_800_000_000.0
ISO = lambda t: datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")  # noqa: E731


def _write(root, box, lines):
    (root / "scenario").mkdir(parents=True, exist_ok=True)
    (root / "scenario" / "live_box_ncaab.json").write_text(json.dumps(box))
    (root / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps(lines))


def _live(eid="1", **kw):
    g = {"home": "Clemson Tigers", "away": "Virginia Cavaliers", "home_pts": 30, "away_pts": 28, "period": 1, "clock_seconds": 125.0, "state": "in", "final": False}
    g.update(kw)
    return g


def _books(fan_at=NOW - 20, dk_at=NOW - 5, fan=True):
    rows = [{"book": "draftkings", "line": 140.5, "over": -112, "under": -108, "at": ISO(dk_at), "live": True}]
    if fan:
        rows.append({"book": "fanatics", "line": 141.5, "over": -110, "under": -110, "at": ISO(fan_at), "live": True})
    return rows


def test_live_row_leads_with_fanatics_and_its_own_age(tmp_path):
    _write(tmp_path, {"games": {"1": _live()}, "upcoming": []}, {"games": {"1": {"g": {"books": _books()}}}})
    r = SL.build("ncaamb", tmp_path, NOW)
    g = r["games"][0]
    assert r["live"] == 1 and g["status"] == "live" and g["clock"] == "1st half 2:05"
    assert g["quote"]["fanatics"] and g["quote"]["line"] == 141.5 and g["quote"]["age_s"] == 20
    assert g["turn"] == "Virginia Cavaliers Clemson Tigers what is the total"


def test_no_fanatics_is_flagged_never_passed_off_as_fanatics_and_stale_is_hidden(tmp_path):
    _write(tmp_path, {"games": {"1": _live()}}, {"games": {"1": {"g": {"books": _books(fan=False)}}}})
    q = SL.build("ncaamb", tmp_path, NOW)["games"][0]["quote"]
    assert q["fanatics"] is False and q["book"] == "draftkings"
    _write(tmp_path, {"games": {"1": _live()}}, {"games": {"1": {"g": {"books": _books(fan_at=NOW - 900)}}}})
    q = SL.build("ncaamb", tmp_path, NOW)["games"][0]["quote"]
    assert q["fanatics"] and q["stale"] and "line" not in q
    _write(tmp_path, {"games": {"1": _live()}}, {"games": {}})
    assert SL.build("ncaamb", tmp_path, NOW)["games"][0]["quote"] is None


def test_upcoming_games_show_tip_and_pregame_fanatics_marked_not_live_after_the_live_ones(tmp_path):
    box = {"games": {"1": _live(), "2": _live(state="post", final=True)},
           "upcoming": [{"id": "9", "start": ISO(NOW + 7200), "away": "Duke", "home": "Campbell"}, {"id": "8", "start": ISO(NOW + 3600), "away": "A", "home": "B"},
                        {"id": "7", "start": ISO(NOW - 60), "away": "Gone", "home": "Started"}]}
    lines = {"games": {}, "pre": {"9": {"tip": ISO(NOW + 7200), "books": [{"book": "fanatics", "line": 150.5, "over": -110, "under": -110, "at": ISO(NOW - 600)}]}}}
    _write(tmp_path, box, lines)
    r = SL.build("ncaamb", tmp_path, NOW)
    assert [g["id"] for g in r["games"]] == ["1", "8", "9"]
    assert [g["status"] for g in r["games"]] == ["live", "pre", "pre"]
    assert r["games"][2]["quote"]["line"] == 150.5 and r["games"][2]["turn"] is None and r["games"][1]["quote"] is None


def test_unknown_league_and_missing_files_are_empty_not_errors(tmp_path):
    assert SL.build("nope", tmp_path, NOW)["available"] is False
    assert SL.build("ncaamb", tmp_path, NOW)["games"] == []


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    from syndicate.app import app
    return app.test_client()


def test_endpoint_is_off_with_the_men_switch_and_lists_games_when_on(client, tmp_path):
    _write(tmp_path, {"games": {"1": _live()}}, {"games": {"1": {"g": {"books": _books()}}}})
    assert client.get("/api/ask/slate?league=ncaamb").get_json()["enabled"] is False
    (tmp_path / "scenario" / "ask_ncaab.json").write_text('{"on": true}')
    j = client.get("/api/ask/slate?league=ncaamb").get_json()
    assert j["enabled"] and j["games"][0]["status"] == "live"
    assert client.get("/api/ask/slate?league=nba").get_json()["enabled"] is False


def test_card_has_score_fanatics_first_books_table_and_a_read_that_is_not_a_bet_call(tmp_path):
    g = _live(period=1, clock_seconds=600.0, home_pts=30, away_pts=28, home_fouls_half=2, away_fouls_half=3)
    books = _books() + [{"book": "betmgm", "line": 141.5, "over": -110, "under": -110, "at": ISO(NOW - 70), "live": True}]
    _write(tmp_path, {"games": {"1": g}}, {"games": {"1": {"g": {"books": books}, "h1": {"books": [{"book": "caesars", "line": 70.5, "over": -110, "under": -110, "at": ISO(NOW - 40), "live": True}]}}}})
    c = SL.card("ncaamb", tmp_path, "1", NOW)
    assert c["available"] and c["points"] == 58 and c["clock"] == "1st half 10:00"
    s = c["segments"]["g"]
    assert s["fanatics"]["line"] == 141.5 and s["books"][0]["book"] == "Fanatics" and [b["book"] for b in s["books"]] == ["Fanatics", "DraftKings", "BetMGM"]
    assert any("not a bet call" in x for x in s["read"]) and any("58 points so far in 10 minutes" in x for x in s["read"])
    assert any("needs the game to speed up" in x or "under needs the game to slow down" in x for x in s["read"])
    h = c["segments"]["h1"]
    assert h["fanatics"] is None and h["books"][0]["book"] == "Caesars"
    g2 = dict(g, period=2)
    _write(tmp_path, {"games": {"1": g2}}, {"games": {"1": {"g": {"books": books}}}})
    assert "h1" not in SL.card("ncaamb", tmp_path, "1", NOW)["segments"]
    assert SL.card("ncaamb", tmp_path, "nope", NOW)["available"] is False


def test_card_endpoint_follows_the_men_switch(client, tmp_path):
    _write(tmp_path, {"games": {"1": _live()}}, {"games": {}})
    assert client.get("/api/ask/card?league=ncaamb&id=1").get_json()["enabled"] is False
    (tmp_path / "scenario" / "ask_ncaab.json").write_text('{"on": true}')
    j = client.get("/api/ask/card?league=ncaamb&id=1").get_json()
    assert j["enabled"] and j["available"] and j["away"] == "Virginia Cavaliers"


def _bet_root(tmp_path, period=1, clock=600.0, with_books=True):
    import time as _t
    now = _t.time()
    g = _live(period=period, clock_seconds=clock, home_pts=20, away_pts=18)
    bk = [{"book": "fanatics", "line": 71.5, "over": -110, "under": -110, "at": ISO(now - 10), "live": True}]
    seg = lambda ln, b: {"line": ln, "fresh": True, "at": ISO(now - 10), "books": [dict(b, line=ln)]}  # noqa: E731
    lines = {"games": {"1": {"h1": seg(71.5, bk[0]), "g": seg(141.5, bk[0])}}} if with_books else {"games": {}}
    _write(tmp_path, {"games": {"1": g}}, lines)
    (tmp_path / "scenario" / "ask_ncaab.json").write_text('{"on": true}')
    import shutil
    shutil.copy("syndicate/features/scenario/ncaab_totals_model_v1.json", tmp_path / "scenario" / "ncaab_totals_model.json")


def test_card_bet_is_a_preview_with_four_labelled_rows_for_a_first_half_over(client, tmp_path):
    _bet_root(tmp_path)
    j = client.get("/api/ask/card_bet?league=ncaamb&id=1&seg=h1&side=over&line=71.5&price=-110&stake=50").get_json()
    assert j["available"]
    assert [r["label"] for r in j["rows"]] == ["Based on", "Chance", "Price check", "Needs", "Fair cash-out", "Hedge"]
    by = {r["label"]: r["text"] for r in j["rows"]}
    assert "not a bet call" in by["Chance"] and "$50" not in by["Needs"] and "trust your screen" in by["Based on"]
    assert not any("Saved:" in d for d in j["details"])
    assert not (tmp_path / "scenario" / "ask_bets.json").exists()


def test_card_bet_without_a_stake_shows_chance_and_needs_and_asks_for_a_stake(client, tmp_path):
    _bet_root(tmp_path)
    j = client.get("/api/ask/card_bet?league=ncaamb&id=1&seg=h1&side=over&line=71.5&price=-110").get_json()
    rows = {r["label"]: r["text"] for r in j["rows"]}
    assert "pick a stake" in rows["Fair cash-out"] and "pick a stake" in rows["Hedge"] and rows["Chance"].startswith("about")


def test_card_bet_with_no_live_prices_gives_no_chance_and_no_cash_out(client, tmp_path):
    _bet_root(tmp_path, with_books=False)
    j = client.get("/api/ask/card_bet?league=ncaamb&id=1&seg=g&side=under&line=141.5&price=-110&stake=50").get_json()
    rows = {r["label"]: r["text"] for r in j["rows"]}
    assert rows["Chance"].startswith("none shown") and "not given" in rows["Fair cash-out"]


def test_card_bet_is_off_with_the_switch_and_for_a_game_not_live(client, tmp_path):
    _bet_root(tmp_path)
    (tmp_path / "scenario" / "ask_ncaab.json").write_text('{"on": false}')
    assert client.get("/api/ask/card_bet?league=ncaamb&id=1&seg=g&side=under&line=141.5").get_json()["enabled"] is False
    (tmp_path / "scenario" / "ask_ncaab.json").write_text('{"on": true}')
    assert client.get("/api/ask/card_bet?league=ncaamb&id=zzz&seg=g&side=under&line=141.5").get_json()["available"] is False


def test_quiet_market_we_checked_stays_listed_and_a_book_our_pull_dropped_is_flagged(tmp_path):
    g = _live(period=2, clock_seconds=600.0)
    old = ISO(NOW - 400)
    books = [{"book": "fanatics", "line": 141.5, "over": -110, "under": -110, "at": old, "seen": ISO(NOW - 20), "gone": False, "live": True},
             {"book": "draftkings", "line": 140.5, "over": -112, "under": -108, "at": ISO(NOW - 100), "seen": ISO(NOW - 100), "gone": True, "live": True},
             {"book": "betmgm", "line": 141.5, "over": -110, "under": -110, "at": old, "live": True}]
    _write(tmp_path, {"games": {"1": g}}, {"games": {"1": {"g": {"books": books}}}})
    r = SL.build("ncaamb", tmp_path, NOW)["games"][0]["quote"]
    assert r["fanatics"] and not r["stale"] and r["age_s"] == 400 and r["seen_age_s"] == 20 and r["gone"] is False   # moved 400 s ago, checked 20 s ago: still current
    c = SL.card("ncaamb", tmp_path, "1", NOW)["segments"]["g"]
    by = {b["book"]: b for b in c["books"]}
    assert "Fanatics" in by and by["Fanatics"]["seen_age_s"] == 20 and by["DraftKings"]["gone"] is True and "BetMGM" not in by   # old and never re-checked: dropped from the table


def test_my_screen_shows_replaces_feed_score_and_clock_and_drops_feed_pace(tmp_path):
    _write(tmp_path, {"games": {"1": _live(possessions=10.0, last_play_at=ISO(NOW - 40), updated=ISO(NOW - 5))}, "upcoming": []}, {"games": {"1": {"g": {"books": _books()}}}})
    feed = SL.card("ncaamb", tmp_path, "1", NOW)
    me = SL.card("ncaamb", tmp_path, "1", NOW, screen={"period": 1, "away_pts": 40, "home_pts": 38, "clock_seconds": 90.0})
    assert (feed["away_pts"], feed["home_pts"]) == (28, 30) and (me["away_pts"], me["home_pts"]) == (40, 38)
    assert me["clock"] == "1st half 1:30" and me["points"] == 78
    assert "YOUR SCREEN" in me["segments"]["g"]["basis"] and "feed read" not in me["segments"]["g"]["basis"]
    assert not any("possessions each so far" in x for x in me["segments"]["g"].get("ours", []))


def test_nba_live_card_uses_twelve_minute_quarters_books_only_and_no_chance(tmp_path):
    (tmp_path / "scenario").mkdir(parents=True, exist_ok=True)
    g = {"home": "Utah Jazz", "away": "New York Knicks", "home_pts": 60, "away_pts": 58, "period": 2, "clock_seconds": 300.0, "state": "in", "final": False}
    (tmp_path / "scenario" / "live_box_nba.json").write_text(json.dumps({"games": {"9": g}}))
    rows = [{"book": "draftkings", "line": 231.5, "over": -110, "under": -110, "at": ISO(NOW - 10), "live": True}, {"book": "fanduel", "line": 232.5, "over": -110, "under": -110, "at": ISO(NOW - 12), "live": True}]
    (tmp_path / "scenario" / "live_total_lines_nba.json").write_text(json.dumps({"games": {"9": {"g": {"books": rows}}}}))
    lst = SL.build("nbalive", tmp_path, NOW)
    assert lst["live"] == 1 and lst["games"][0]["clock"] == "Q2 5:00"
    c = SL.card("nbalive", tmp_path, "9", NOW)
    s = c["segments"]["g"]
    assert "h1" not in c["segments"] and c["clock"] == "Q2 5:00"
    txt = " ".join(s["ours"]) + " " + " ".join(s["books_read"]["lines"])
    assert "118 points in 19 minutes" in " ".join(s["read"]) or "points so far in 19 minutes" in " ".join(s["read"])
    assert "not been checked" in txt and "232" in txt and "chance of the over" in txt.lower() or "no-vig" in txt


def test_live_rows_carry_the_age_of_the_score_file(tmp_path):
    _write(tmp_path, {"updated": ISO(NOW - 12), "games": {"1": _live()}, "upcoming": []}, {"games": {"1": {"g": {"books": _books()}}}})
    assert SL.build("ncaamb", tmp_path, NOW)["games"][0]["score_age_s"] == 12


def test_card_bet_rows_carry_points_still_to_come_against_the_room_the_line_allows(tmp_path):
    from syndicate.features.scenario import slate_bet as SB
    from syndicate.features.scenario import ncaab_totals as NT
    g = {"home": "A", "away": "B", "home_pts": 40, "away_pts": 38, "period": 2, "clock_seconds": 600.0, "state": "in", "final": False}
    (tmp_path / "scenario").mkdir()
    import shutil
    shutil.copy("syndicate/features/scenario/ncaab_totals_model_v1.json", tmp_path / "scenario" / "ncaab_totals_model.json")
    model = NT.load_model(tmp_path)
    r = SB.rows(g, {"g": {"line": 150.5, "over": -110, "under": -110, "age_s": 5}}, model, "g", "under", 150.5, -110, 10.0, NOW)
    assert "to_go" in r, r
    if True:
        assert r["points_to_line"] == 72.5 and r["to_go"] > 0 and r["to_go_checked"] is True and "past games" in r["to_go_label"]

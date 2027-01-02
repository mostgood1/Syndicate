"""Ask never says "no line" while some sportsbook has one: Fanatics first, then DraftKings, then the best fresh quote, always named; an old quote is marked old; no line only when no book has one.
Today's shapes (2026-12-31): men's first half with DraftKings but no Fanatics; NBA first half; women's with BetRivers only; a game no book quotes."""
import json
import time

from syndicate.features.scenario import ncaab_talk as NT
from syndicate.features.scenario import slate as SL

NOW = 1_800_000_000.0


def _iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def _bk(book, line, age, seen=None, **kw):
    d = {"book": book, "line": line, "over": -110, "under": -110, "at": _iso(NOW - age), "live": kw.pop("live", True), "source": "fleet"}
    if seen is not None:
        d["seen"] = _iso(NOW - seen)
    d.update(kw)
    return d


def _root(tmp_path, box_name, lines_name, games, lines):
    (tmp_path / "scenario").mkdir(parents=True, exist_ok=True)
    (tmp_path / "scenario" / box_name).write_text(json.dumps({"updated": _iso(NOW - 5), "games": games, "upcoming": []}))
    (tmp_path / "scenario" / lines_name).write_text(json.dumps({"updated": _iso(NOW - 5), "games": lines, "pre": {}, "spreads": {}}))
    return tmp_path


def _g(home, away, period=1, clock=600.0, pts=(20, 18)):
    return {"home": home, "away": away, "state": "in", "final": False, "period": period, "clock_seconds": clock, "home_pts": pts[0], "away_pts": pts[1]}


def test_men_first_half_without_fanatics_uses_draftkings_and_names_it(tmp_path):
    root = _root(tmp_path, "live_box_ncaab.json", "live_total_lines_ncaab.json", {"1": _g("Georgia State Panthers", "Southern Miss Golden Eagles")},
                 {"1": {"g": {"books": [_bk("fanatics", 160.5, 40), _bk("draftkings", 161.5, 30)]},
                        "h1": {"books": [_bk("betmgm", 76.5, 20), _bk("draftkings", 77.5, 50), _bk("bovada", 77.0, 10)]}}})
    c = SL.card("ncaamb", root, "1", NOW)
    h1, full = c["segments"]["h1"], c["segments"]["g"]
    assert full["chosen"]["fanatics"] and full["chosen"]["book"] == "Fanatics" and full["chosen"]["note"] is None
    assert h1["fanatics"] is None and h1["chosen"]["book"] == "DraftKings" and h1["chosen"]["line"] == 77.5 and h1["chosen"]["tier"] == "draftkings"
    assert h1["chosen"]["note"] == "DraftKings 77.5 (over -110, under -110), 50 s old. Fanatics has no first-half total for this game."
    assert any("77.5" in line for line in h1["read"])           # the read works from the chosen line, not "no line"


def test_best_other_book_when_neither_lead_book_has_it_and_old_is_marked_old(tmp_path):
    root = _root(tmp_path, "live_box_wncaab.json", "live_total_lines_wncaab.json", {"2": _g("Northern Kentucky Norse", "Oakland Golden Grizzlies", period=2, clock=300.0)},
                 {"2": {"g": {"books": [_bk("betrivers", 129.5, 90), _bk("bovada", 130.5, 20)]}}})
    s = SL.card("ncaaw", root, "2", NOW)["segments"]["g"]
    assert s["chosen"]["tier"] == "best available" and s["chosen"]["book"] in ("BetRivers", "Bovada") and s["chosen"]["note"].endswith("Fanatics has no total for this game.")
    row = SL._pick([_bk("betrivers", 129.5, 900)], "g", SL.LINE_MAX_AGE_S, NOW)[0]
    q = SL._quote(row, False, NOW, SL.LINE_MAX_AGE_S)
    assert q["stale"] and q["line"] == 129.5 and q["note"].startswith("Old quote:")


def test_nba_first_half_is_shown_until_halftime_from_draftkings(tmp_path):
    lines = {"3": {"g": {"books": [_bk("fanatics", 205.5, 40)]}, "h1": {"books": [_bk("draftkings", 104.5, 40)]}}}
    root = _root(tmp_path, "live_box_nba.json", "live_total_lines_nba.json", {"3": _g("Charlotte Hornets", "San Antonio Spurs", period=1, clock=400.0, pts=(30, 33))}, lines)
    h1 = SL.card("nbalive", root, "3", NOW)["segments"]["h1"]
    assert h1["chosen"]["book"] == "DraftKings" and h1["fanatics"] is None
    assert not any("over" in r.lower() and "first half is over" in r.lower() for r in h1["read"])
    root = _root(tmp_path, "live_box_nba.json", "live_total_lines_nba.json", {"3": _g("Charlotte Hornets", "San Antonio Spurs", period=3, clock=400.0)}, lines)
    assert "h1" not in SL.card("nbalive", root, "3", NOW)["segments"]          # the first half is over after the second quarter


def test_a_steady_quote_that_was_rechecked_is_not_dropped_for_age(tmp_path):
    root = _root(tmp_path, "live_box_ncaab.json", "live_total_lines_ncaab.json", {"1": _g("Georgia State Panthers", "Southern Miss Golden Eagles")},
                 {"1": {"g": {"books": [_bk("draftkings", 161.5, 900, seen=30), _bk("fanatics", 160.5, 40, live=False)]}}})
    row, fan = SL._pick(list(json.loads((root / "scenario" / "live_total_lines_ncaab.json").read_text())["games"]["1"]["g"]["books"]), "g", SL.LINE_MAX_AGE_S, NOW)
    assert fan and row["line"] == 160.5          # Fanatics' quote 120+ s behind the freshest book is still Fanatics' (it used to be hidden as "not live")
    rows = NT.book_rows({"books": [{"book": "draftkings", "line": 77.5, "age_s": 400, "seen_age_s": 20, "gone": False}, {"book": "bovada", "line": 77.0, "age_s": 700, "seen_age_s": 600}]})
    assert [b["book"] for b in rows] == ["draftkings"]


def test_no_line_only_when_no_book_has_one(tmp_path):
    root = _root(tmp_path, "live_box_ncaab.json", "live_total_lines_ncaab.json", {"1": _g("Hampton Pirates", "Regent Royals")}, {})
    s = SL.card("ncaamb", root, "1", NOW)["segments"]["g"]
    assert s["chosen"] is None and s["books"] == []


def test_counts_include_only_games_that_start_today_central(tmp_path):
    from datetime import datetime, timezone
    now = datetime(2026, 12, 31, 18, 0, tzinfo=timezone.utc).timestamp()          # 12:00 PM Central
    up = [{"id": "a", "start": "2026-12-31T23:00Z", "home": "H1", "away": "A1"}, {"id": "b", "start": "2027-01-01T02:00Z", "home": "H2", "away": "A2"},      # 8 PM CT today
          {"id": "c", "start": "2027-01-01T19:00Z", "home": "H3", "away": "A3"}]                                                                       # tomorrow
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "live_box_ncaab.json").write_text(json.dumps({"updated": "x", "games": {}, "upcoming": up}))
    (tmp_path / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {}, "pre": {}}))
    d = SL.build("ncaamb", tmp_path, now)
    assert d["counts"] == {"live": 0, "today": 2, "later": 1} and [g["day"] for g in d["games"]] == ["today", "today", "later"]
    gs = [{"id": "1", "state": "pre", "start": "2026-12-31T20:00Z"}, {"id": "2", "state": "pre", "start": "2027-01-01T20:00Z"}, {"id": "3", "state": "in", "start": "2026-12-31T16:00Z"}]
    (tmp_path / "scenario" / "slate_board_nba.json").write_text(json.dumps({"games": gs}))
    t = SL.board_tabs(tmp_path, now)["nba"]
    assert (t["games"], t["live"], t["later"], t["today"]) == (3, 1, 1, 2)      # the desk page counts every game not over in "games" and its own "today"; "later" is added for the page to show tomorrow apart


def test_counts_today_means_games_not_started_today_central_live_and_final_are_separate(tmp_path):
    from datetime import datetime, timezone
    now = datetime(2026, 12, 31, 18, 0, tzinfo=timezone.utc).timestamp()
    gs = [{"id": "1", "state": "pre", "start": "2026-12-31T20:00Z"}, {"id": "2", "state": "pre", "start": "2027-01-01T20:00Z"}, {"id": "3", "state": "in", "start": "2026-12-31T16:00Z"},
          {"id": "4", "state": "post", "final": True, "start": "2026-12-31T15:00Z"}]
    (tmp_path / "scenario").mkdir()
    (tmp_path / "scenario" / "slate_board_nba.json").write_text(json.dumps({"games": gs}))
    d = SL.board("nba", tmp_path, now)
    assert d["counts"] == {"live": 1, "today": 1, "later": 1}           # one not-started game today; the live and the final game are not in `today`
    assert {g["id"]: g["day"] for g in d["games"]} == {"1": "today", "2": "later", "3": "today", "4": "today"}

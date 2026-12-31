"""The cheat-sheet page is never empty: a day with no sheet shows the last good one and says it is late (2026-12-31: blank at
11:50 AM CT while saying "publish at 8:30")."""
import json

from syndicate.app import app
from syndicate.blueprints import cheat_sheets as bp


def _write(root, sport, day, generated_at="2026-12-30T16:07:00+00:00"):
    d = root / "cheatsheets" / sport
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.json").write_text(json.dumps({"sport": sport, "date": day, "generated_at": generated_at,
                                               "rows": [{"event_id": "e", "player": "P"}], "games": [], "picks": []}))


def _meta(html):
    i = html.index("const META = ") + len("const META = ")
    return json.JSONDecoder().raw_decode(html[i:])[0]


def _data(html):
    i = html.index("const DATA = ") + len("const DATA = ")
    return json.JSONDecoder().raw_decode(html[i:])[0]


def test_today_with_no_sheet_shows_the_last_good_one_and_says_it_is_late(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(bp, "_today", lambda: "2026-12-31")
    _write(tmp_path, "nba", "2026-12-30")
    html = app.test_client().get("/cheatsheets").get_data(as_text=True)
    meta = _meta(html)
    assert meta["late_for"] == "2026-12-31" and meta["date"] == "2026-12-30" and meta["today"] == "2026-12-31"
    assert "nba" in _data(html) and "Today's sheets are late" in html


def test_a_day_with_a_sheet_has_no_late_note(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(bp, "_today", lambda: "2026-12-31")
    _write(tmp_path, "nba", "2026-12-30")
    meta = _meta(app.test_client().get("/cheatsheets?date=2026-12-30").get_data(as_text=True))
    assert "late_for" not in meta and meta["date"] == "2026-12-30"


def test_a_day_ahead_with_no_sheet_does_not_borrow_todays(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(bp, "_today", lambda: "2026-12-31")
    _write(tmp_path, "nba", "2026-12-30")
    meta = _meta(app.test_client().get("/cheatsheets?date=2027-01-01").get_data(as_text=True))
    assert "late_for" not in meta


def test_nothing_published_at_all_keeps_the_plain_message(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.setattr(bp, "_today", lambda: "2026-12-31")
    html = app.test_client().get("/cheatsheets").get_data(as_text=True)
    assert "late_for" not in _meta(html) and "Not published yet today" in html

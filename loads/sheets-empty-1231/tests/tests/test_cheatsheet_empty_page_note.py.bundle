"""An empty cheat-sheet page says why and names the last sheet (2026-12-31: blank at 11:50 AM CT, no word)."""
import json

from syndicate.app import app


def _write(root, sport, day):
    d = root / "cheatsheets" / sport
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.json").write_text(json.dumps({"sport": sport, "date": day, "rows": [{"event_id": "e", "player": "P"}], "games": [], "picks": []}))


def _meta(html):
    i = html.index("const META = ") + len("const META = ")
    return json.JSONDecoder().raw_decode(html[i:])[0]


def test_empty_day_carries_the_last_sheet(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    _write(tmp_path, "nba", "2026-12-30")
    html = app.test_client().get("/cheatsheets?date=2026-12-31&sport=nba").get_data(as_text=True)
    assert _meta(html)["last_sheet"] == "2026-12-30"
    assert "Not published yet today" in html


def test_a_day_with_a_sheet_has_no_note(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    _write(tmp_path, "nba", "2026-12-30")
    html = app.test_client().get("/cheatsheets?date=2026-12-30&sport=nba").get_data(as_text=True)
    assert "last_sheet" not in _meta(html)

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


def test_the_writer_pregame_rows_are_the_latest_per_book_and_only_for_unstarted_games():
    spec = importlib.util.spec_from_file_location("wltn2", Path(__file__).resolve().parents[1] / "scripts" / "write_live_total_lines_ncaab.py")
    W = importlib.util.module_from_spec(spec); spec.loader.exec_module(W)
    names = W.name_map([{"games": [{"event_id": "4001", "home": {"name": "Duke Blue Devils"}, "away": {"name": "Campbell Fighting Camels"}}]}])
    ct = W._ts("2026-12-29T20:00:00+00:00")
    r = lambda book, side, line, price, at: json.dumps({"kind": "game", "market": "totals", "segment": "full", "selection": side, "line": line, "price": price, "bookmaker": book,  # noqa: E731
                                                         "home_team": "Duke Blue Devils", "away_team": "Campbell Fighting Camels", "commence_time": "2026-12-29T20:00:00+00:00", "book_updated_at": at})
    lines = [r("fanatics", "over", 150.5, -110, "2026-12-29T14:00:00+00:00"), r("fanatics", "under", 150.5, -110, "2026-12-29T14:00:00+00:00"),
             r("fanatics", "over", 151.5, -112, "2026-12-29T15:00:00+00:00"), r("fanatics", "under", 151.5, -108, "2026-12-29T15:00:00+00:00"),
             r("draftkings", "over", 150.5, -110, "2026-12-29T15:00:00+00:00")]
    pre = W.build_pre(list(W.fleet_quotes(lines)), names, ct - 3600)
    b = pre["4001"]["books"]
    assert b[0]["book"] == "fanatics" and b[0]["line"] == 151.5 and (b[0]["over"], b[0]["under"]) == (-112, -108)
    assert W.build_pre(list(W.fleet_quotes(lines)), names, ct + 60) == {}            # started: no pregame row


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


def test_the_box_writer_keeps_not_started_games_as_upcoming(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("wlbn", Path(__file__).resolve().parents[1] / "scripts" / "write_live_box_ncaab.py")
    B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
    ev = {"id": "55", "date": "2026-12-29T23:00Z", "status": {"type": {"state": "pre"}},
          "competitions": [{"competitors": [{"homeAway": "home", "team": {"displayName": "Clemson Tigers"}}, {"homeAway": "away", "team": {"displayName": "Virginia Cavaliers"}}]}]}
    monkeypatch.setattr(B, "_get", lambda url: {"events": [ev]})
    out = tmp_path / "live_box_ncaab.json"
    B.one_pass(out)
    doc = json.loads(out.read_text())
    assert doc["games"] == {} and doc["upcoming"] == [{"id": "55", "start": "2026-12-29T23:00Z", "home": "Clemson Tigers", "away": "Virginia Cavaliers"}]

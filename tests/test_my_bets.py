"""My bets: one list from the saved-bets ledger, open only for unfinished games, one line per settled bet, never a second store, never a guess."""
import json
import os
from unittest import mock

from syndicate.app import app
from syndicate.features.scenario import my_bets as MB

NOW = 1798761600.0  # 2026-12-31 00:00Z (Dec 30, 6 PM Chicago)


def _row(i, eid, seg, side, line, odds, stake, away, home, date="2026-12-30"):
    return {"id": f"ask:{i}", "selection": f"{side.title()} {line:g} {away} @ {home}", "odds": odds, "stake": stake, "sport": "ncaab", "market": "total", "timestamp": f"{date}T19:00:00Z",
            "features_snapshot": {"source": "ask", "college": True, "event_id": eid, "segment": seg, "side": side, "line": line, "away": away, "home": home, "game_date": date, "book": "fanatics",
                                  "placed_at": f"{date}T19:00:00Z"}}


def _setup(tmp_path, rows, finals=None, box=None):
    (tmp_path / "scenario").mkdir(parents=True, exist_ok=True)
    (tmp_path / "ask_ledger.json").write_text(json.dumps({"predictions": rows, "results": [], "schema_version": 1}))
    if finals is not None:
        (tmp_path / "scenario" / "ask_finals.json").write_text(json.dumps({"games": finals}))
    if box is not None:
        (tmp_path / "scenario" / "live_box_ncaab.json").write_text(json.dumps({"games": box}))


def _build(tmp_path, today="2026-12-30"):
    return MB.build(tmp_path, ledger_path=tmp_path / "ask_ledger.json", now=NOW, today=today)


def test_open_holds_only_unfinished_games_and_results_group_by_day(tmp_path):
    rows = [_row(1, "1", "g", "under", 138.5, -125, 250, "Duke Blue Devils", "Georgia Tech Yellow Jackets"),
            _row(2, "2", "g", "over", 140.5, -110, 100, "Troy Trojans", "App State Mountaineers", date="2099-01-01")]
    finals = {"1": {"final": True, "away": "Duke Blue Devils", "home": "Georgia Tech Yellow Jackets", "away_pts": 80, "home_pts": 60, "start": "2026-12-31T00:30Z"}}
    _setup(tmp_path, rows, finals)
    m = _build(tmp_path)
    assert m["open_count"] == 1 and m["open"][0]["bets"][0]["event_id"] == "2"   # the finished game is not open
    assert m["tiles"]["today"]["record"] == "0-1" and m["tiles"]["today"]["profit"] == -250.0
    assert m["tiles"]["all"]["bets"] == 1 and m["tiles"]["since"] == "Dec 30"
    assert [g["bets"][0]["event_id"] for g in m["results"][0]["groups"]] == ["1"]


def test_unmatched_old_bet_is_waiting_not_open_and_not_counted(tmp_path):
    _setup(tmp_path, [_row(1, "1", "g", "under", 138.5, -125, 250, "A", "B")], {})
    m = _build(tmp_path, today="2027-01-02")
    assert m["open_count"] == 0 and m["waiting_count"] == 1 and m["tiles"]["all"]["bets"] == 0


def test_live_read_arithmetic(tmp_path):
    rows = [_row(1, "7", "g", "under", 150.5, -110, 100, "Troy Trojans", "App State Mountaineers", date="2099-01-01")]
    box = {"7": {"state": "in", "final": False, "away": "Troy Trojans", "home": "App State Mountaineers", "away_pts": 40, "home_pts": 38, "period": 1, "clock_seconds": 300}}
    _setup(tmp_path, rows, None, box)
    live = _build(tmp_path)["open"][0]["bets"][0]["live"]
    assert live["total_now"] == 78 and live["room"] == 72.5 and live["minutes_left"] == 25.0 and live["period_label"] == "H1" and live["clock"] == "5:00"
    assert live["pace_so_far"] == 5.2 and live["pace_needed"] == 2.9


def test_page_renders_and_switch_redirects(tmp_path):
    _setup(tmp_path, [_row(1, "2", "g", "over", 140.5, -110, 100, "Troy Trojans", "App State Mountaineers", date="2099-01-01")])
    with mock.patch("syndicate.features.shared.refresh_state_store.data_root", return_value=tmp_path), mock.patch.dict(os.environ, {"SYNDICATE_ASK_LEDGER": str(tmp_path / "ask_ledger.json")}):
        c = app.test_client()
        r = c.get("/my-bets")
        assert r.status_code == 200
        html = r.get_data(as_text=True)
        assert "My bets" in html and "Log a bet" in html and "Open (" in html and "Automated book" in html
    with mock.patch.dict(os.environ, {"SYNDICATE_MY_BETS": "off"}):
        r = app.test_client().get("/my-bets")
        assert r.status_code == 302 and r.headers["Location"].endswith("/portfolio")


def test_our_number_comes_from_the_live_snapshot_and_a_refusal_is_none(tmp_path):
    (tmp_path / "live").mkdir()
    snap = {"generatedAt": "2026-12-31T18:00:00Z", "games": [
        {"event_id": "7", "away_name": "Troy Trojans", "home_name": "App State Mountaineers", "gameLens": [{"key": "full", "projection": {"total": 152.46}, "liveStateAsOf": "2026-12-31T17:59:30Z"}]},
        {"event_id": "8", "away_name": "A", "home_name": "B", "gameLens": [{"key": "full", "projection": {"total": 140.0}, "liveResimRefusal": "stale"}]}]}
    (tmp_path / "live" / "ncaab_live_resim.json").write_text(json.dumps(snap))
    now = 1798740030.0  # 2026-12-31T18:00:30Z
    with mock.patch("syndicate.features.shared.refresh_state_store.read_json_file", side_effect=lambda p: json.loads(open(p).read())):
        got = MB.our_number(tmp_path, "ncaab", "7", "Troy Trojans", "App State Mountaineers", now)
        assert got and got["total"] == 152.5 and got["age_s"] == 60
        assert MB.our_number(tmp_path, "ncaab", "8", "A", "B", now) is None
        assert MB.our_number(tmp_path, "ncaab", "99", "X", "Y", now) is None


def test_log_games_explains_what_cannot_be_saved(tmp_path):
    fake = lambda league, root, now=None: {"games": [{"id": "1", "status": "live", "away": "A", "home": "B", "clock": "H1 5:00", "quote": {"line": 140.5, "over": -110, "under": -110, "book": "fanatics"}},
                                                    {"id": "2", "status": "pre", "away": "C", "home": "D", "tip": "2026-12-31T23:00Z", "quote": None}]}
    with mock.patch("syndicate.features.scenario.slate.build", side_effect=fake):
        rows = MB.log_games(tmp_path)
    by = {(r["league"], r["id"]): r for r in rows}
    assert by[("ncaamb", "1")]["can_save"] and by[("ncaamb", "1")]["line"] == 140.5
    assert not by[("ncaamb", "2")]["can_save"] and "hasn't started" in by[("ncaamb", "2")]["why_not"]
    assert not by[("ncaaw", "1")]["can_save"] and "Women's games can be saved soon" in by[("ncaaw", "1")]["why_not"]


def test_boosted_flag_is_kept_on_the_saved_row(tmp_path):
    from syndicate.features.scenario import college_bets as CB
    _setup(tmp_path, [], None, {"5": {"away": "A", "home": "B", "state": "in"}})
    (tmp_path / "scenario" / "ask_log_bets.json").write_text('{"on": true}')
    CB.save(tmp_path, eid="5", seg="g", side="under", line=140.5, price=-110, stake=100, book="fanatics", boosted=True, ledger_path=tmp_path / "ask_ledger.json", now=NOW)
    rows = json.loads((tmp_path / "ask_ledger.json").read_text())["predictions"]
    assert rows and rows[0]["features_snapshot"]["boosted"] is True


def test_womens_note_goes_away_when_the_save_route_takes_women(tmp_path):
    from syndicate.features.scenario import college_bets as CB
    fake = lambda league, root, now=None: {"games": [{"id": "1", "status": "live", "away": "A", "home": "B", "clock": "Q2 3:00", "quote": None}]}
    with mock.patch("syndicate.features.scenario.slate.build", side_effect=fake), mock.patch.object(CB, "SAVES_WOMENS", True, create=True):
        by = {r["league"]: r for r in MB.log_games(tmp_path)}
    assert by["ncaaw"]["can_save"] and by["ncaaw"]["why_not"] is None

"""Saved college bets settle from a final that matches the game by id AND team names; first halves from the first-half score; never guessed."""
import importlib.util
import json
from pathlib import Path

from syndicate.features.scenario import college_bets as CB

SPEC = importlib.util.spec_from_file_location("write_ask_finals", Path(__file__).resolve().parents[1] / "scripts" / "write_ask_finals.py")
W = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(W)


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


def test_profit_at_the_saved_price():
    assert CB.profit_at(-125, 250, "won") == 200.0 and CB.profit_at(-150, 500, "won") == 333.33 and CB.profit_at(120, 100, "won") == 120.0
    assert CB.profit_at(-125, 250, "lost") == -250.0 and CB.profit_at(-125, 250, "push") == 0.0 and CB.profit_at(-125, 250, "open") is None


def test_full_game_and_first_half_settle_from_the_finals_file(tmp_path):
    rows = [_row(1, "1", "g", "under", 138.5, -125, 250, "Duke Blue Devils", "Georgia Tech Yellow Jackets"),
            _row(2, "2", "h1", "under", 85.5, -140, 500, "Oregon Ducks", "Ohio State Buckeyes"),
            _row(3, "3", "g", "under", 155.5, -125, 250, "Chattanooga Mocs", "Western Carolina Catamounts")]
    finals = {"1": {"final": True, "away": "Duke Blue Devils", "home": "Georgia Tech Yellow Jackets", "away_pts": 80, "home_pts": 60, "start": "2026-12-31T00:30Z"},
              "2": {"final": True, "away": "Oregon Ducks", "home": "Ohio State Buckeyes", "away_pts": 76, "home_pts": 94, "h1_away": 39, "h1_home": 54},
              "3": {"final": True, "away": "Chattanooga Mocs", "home": "Western Carolina Catamounts", "away_pts": 72, "home_pts": 73}}
    _setup(tmp_path, rows, finals)
    out = {r["event_id"]: r for r in CB.listing(tmp_path, ledger_path=tmp_path / "ask_ledger.json", now=1798761600.0)}
    assert (out["1"]["result"], out["1"]["profit"], out["1"]["final_score"], out["1"]["graded_total"]) == ("lost", -250.0, "Duke Blue Devils 80, Georgia Tech Yellow Jackets 60", 140.0)
    assert out["1"]["game_date"] == "2026-12-30"          # tipped 6:30 PM Chicago on the 30th, saved after midnight UTC
    assert (out["2"]["result"], out["2"]["profit"], out["2"]["graded_total"], out["2"]["segment"]) == ("lost", -500.0, 93.0, "h1")
    assert (out["3"]["result"], out["3"]["profit"]) == ("won", 200.0)


def test_a_final_for_the_wrong_teams_is_not_used_and_old_unmatched_is_not_confirmed(tmp_path):
    rows = [_row(1, "1", "g", "under", 138.5, -125, 250, "Duke Blue Devils", "Georgia Tech Yellow Jackets"), _row(2, "9", "g", "over", 140.5, -110, 100, "A", "B", date="2099-01-01")]
    _setup(tmp_path, rows, {"1": {"final": True, "away": "Other", "home": "Team", "away_pts": 1, "home_pts": 1}})
    out = {r["event_id"]: r for r in CB.listing(tmp_path, ledger_path=tmp_path / "ask_ledger.json", now=1798761600.0)}
    assert out["1"]["result"] == "not confirmed" and out["1"]["profit"] is None and out["1"]["final_score"] is None
    assert out["9"]["result"] == "open"          # a game that has not been played yet


def test_live_box_final_still_settles_a_full_game_and_a_missing_h1_is_not_confirmed(tmp_path):
    rows = [_row(1, "1", "g", "under", 150.5, -110, 100, "New Haven Chargers", "Nebraska Cornhuskers"), _row(2, "2", "h1", "under", 70.5, -110, 100, "X", "Y")]
    box = {"1": {"final": True, "state": "post", "away": "New Haven Chargers", "home": "Nebraska Cornhuskers", "away_pts": 53, "home_pts": 93},
           "2": {"final": True, "state": "post", "away": "X", "home": "Y", "away_pts": 60, "home_pts": 60}}
    _setup(tmp_path, rows, None, box)
    out = {r["event_id"]: r for r in CB.listing(tmp_path, ledger_path=tmp_path / "ask_ledger.json", now=1798761600.0)}
    assert out["1"]["result"] == "won" and out["1"]["final_source"] == "live box"
    assert out["2"]["result"] == "not confirmed"


def _summary(final=True, ls_a=(39, 37), ls_h=(54, 40), league_quarters=False):
    mk = lambda vals: [{"displayValue": str(v)} for v in vals]
    return {"header": {"competitions": [{"date": "2026-12-30T21:00Z", "status": {"type": {"completed": final, "state": "post" if final else "in"}}, "competitors": [
        {"homeAway": "home", "score": str(sum(ls_h)), "team": {"displayName": "Ohio State Buckeyes"}, "linescores": mk(ls_h)},
        {"homeAway": "away", "score": str(sum(ls_a)), "team": {"displayName": "Oregon Ducks"}, "linescores": mk(ls_a)}]}]}}


def test_writer_record_first_half_and_one_pass_matches_by_name(tmp_path):
    rec = W.record_from_summary(_summary(), "mens")
    assert (rec["away_pts"], rec["home_pts"], rec["h1_away"], rec["h1_home"], rec["final"]) == (76, 94, 39, 54, True)
    w = W.record_from_summary(_summary(ls_a=(10, 12, 9, 8), ls_h=(15, 14, 10, 9)), "womens")
    assert (w["h1_away"], w["h1_home"]) == (22, 29)
    assert "h1_away" not in W.record_from_summary(_summary(final=False, ls_a=(39,), ls_h=(54,)), "womens")
    _setup(tmp_path, [_row(2, "2", "h1", "under", 85.5, -140, 500, "Oregon Ducks", "Ohio State Buckeyes")])
    calls = []
    def fetch(url):
        calls.append(url)
        if "mens-college" in url:
            return _summary()
        raise AssertionError("women's league must not be asked after a men's match")
    W.one_pass(tmp_path, fetch=fetch)
    doc = json.loads((tmp_path / "scenario" / "ask_finals.json").read_text())
    assert doc["games"]["2"]["final"] and doc["games"]["2"]["h1_home"] == 54 and len(calls) == 1
    W.one_pass(tmp_path, fetch=fetch)          # a game already final is not fetched again
    assert len(calls) == 1

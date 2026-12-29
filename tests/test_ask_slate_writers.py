"""The two college writers keep what Ask's opening list needs: pregame totals per book, and not-started games with their tip time. (Not carried in the load bundle: it needs the writer scripts themselves.)"""
import importlib.util
import json
from pathlib import Path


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

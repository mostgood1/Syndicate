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


def test_lines_carry_when_we_last_looked_and_flag_a_book_missing_from_the_latest_pull():
    spec = importlib.util.spec_from_file_location("wltn3", Path(__file__).resolve().parents[1] / "scripts" / "write_live_total_lines_ncaab.py")
    W = importlib.util.module_from_spec(spec); spec.loader.exec_module(W)
    names = W.name_map([{"games": [{"event_id": "4001", "home": {"name": "Duke Blue Devils"}, "away": {"name": "Campbell Fighting Camels"}}]}])
    ct = "2026-12-29T20:00:00+00:00"
    r = lambda book, side, at: json.dumps({"kind": "game", "market": "totals", "segment": "full", "selection": side, "line": 150.5, "price": -110, "bookmaker": book, "event_id": "OA1",  # noqa: E731
                                           "home_team": "Duke Blue Devils", "away_team": "Campbell Fighting Camels", "commence_time": ct, "book_updated_at": at}, separators=(",", ":"))
    lines = [r(b, s, "2026-12-29T20:10:00+00:00") for b in ("fanatics", "draftkings", "betmgm") for s in ("over", "under")]
    state = {f"ncaab|game|OA1|{b}|full|totals|{s}||150.5": [150.5, -110, seen] for b, seen in (("fanatics", "2026-12-29T20:30:00+00:00"), ("draftkings", "2026-12-29T20:30:00+00:00"), ("betmgm", "2026-12-29T20:20:00+00:00")) for s in ("over", "under")}
    sm = W.seen_map([state], W.event_names(lines), names)
    assert sm[("4001", "g", "fanatics")] == W._ts("2026-12-29T20:30:00+00:00")
    games, _ = W.build(list(W.fleet_quotes(lines)), names, W._ts("2026-12-29T20:30:30+00:00"), seen=sm)
    e = games["4001"]["g"]
    rows = {b["book"]: b for b in e["books"]}
    assert rows["fanatics"]["seen"].startswith("2026-12-29T20:30:00") and rows["fanatics"]["gone"] is False and rows["betmgm"]["gone"] is True
    assert e["checked"].startswith("2026-12-29T20:30:00") and e["seen"].startswith("2026-12-29T20:30:00")
    games2, _ = W.build(list(W.fleet_quotes(lines)), names, 0.0)          # no state files: the old shape, no seen/gone
    assert "seen" not in games2["4001"]["g"]["books"][0]


def test_box_writer_records_when_the_clock_last_moved(tmp_path, monkeypatch):
    import importlib.util, json
    spec = importlib.util.spec_from_file_location("wlb", "scripts/write_live_box_ncaab.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    ev = {"id": "7", "status": {"type": {"state": "in"}}}
    clocks = iter([{"period": 2, "clock_seconds": 270.0}, {"period": 2, "clock_seconds": 270.0}, {"period": 2, "clock_seconds": 262.0}])
    monkeypatch.setattr(m, "_get", lambda url: {"events": [ev]})
    monkeypatch.setattr(m, "_fetch_one", lambda e: {"state": "in", "final": False, "home_pts": 80, "away_pts": 50, **next(clocks)})
    out = tmp_path / "scenario" / "live_box_ncaab.json"
    stamps, sstamps = [], []
    for _ in range(3):
        m.one_pass(out); doc = json.loads(out.read_text())["games"]["7"]; stamps.append(doc["clock_moved_at"]); sstamps.append(doc["score_moved_at"]); import time; time.sleep(1.1)
    assert sstamps[0] == sstamps[1] == sstamps[2]          # the score never changed
    assert stamps[0] == stamps[1] and stamps[2] != stamps[1]        # the second read had the same clock: carried; the third moved

"""College spreads on Ask's card (display only): the lines writer reads spread rows, Fanatics first, exchanges never in the table, and the read is plain arithmetic with no chance."""
import datetime as dt
import importlib.util
import json
import time
from pathlib import Path

from syndicate.features.scenario import slate as SL

spec = importlib.util.spec_from_file_location("wls", Path(__file__).resolve().parents[1] / "scripts" / "write_live_total_lines_ncaab.py")
W = importlib.util.module_from_spec(spec); spec.loader.exec_module(W)

CT = "2026-12-29T20:00:00+00:00"


def row(book, side, line, price, at, seg="full"):
    return json.dumps({"kind": "game", "market": "spreads", "segment": seg, "selection": side, "line": line, "price": price, "bookmaker": book, "event_id": "OA1",
                       "home_team": "Duke Blue Devils", "away_team": "Campbell Fighting Camels", "commence_time": CT, "book_updated_at": at}, separators=(",", ":"))


def test_the_writer_builds_both_sides_per_book_and_skips_exchanges_and_mismatched_pairs():
    names = W.name_map([{"games": [{"event_id": "4001", "home": {"name": "Duke Blue Devils"}, "away": {"name": "Campbell Fighting Camels"}}]}])
    t = "2026-12-29T21:00:00+00:00"
    lines = [row("fanatics", "home", -7.5, -110, t), row("fanatics", "away", 7.5, -110, t), row("draftkings", "home", -8.5, -105, t), row("draftkings", "away", 8.5, -115, t),
             row("kalshi", "home", -7.5, 100, t), row("kalshi", "away", 7.5, 100, t), row("betmgm", "home", -7.5, -110, t), row("betmgm", "away", 6.5, -110, t),
             row("fanatics", "home", -3.5, -110, t, "h1"), row("fanatics", "away", 3.5, -110, t, "h1")]
    out = W.build_spreads(list(W.spread_quotes(lines)), names, W._ts(t) + 5)
    g = out["4001"]["g"]["books"]
    assert [b["book"] for b in g] == ["draftkings", "fanatics"]                  # kalshi (exchange) and the mismatched betmgm pair are out
    f = next(b for b in g if b["book"] == "fanatics")
    assert f["home_line"] == -7.5 and (f["home_price"], f["away_price"]) == (-110, -110) and f["live"] is True
    assert out["4001"]["h1"]["books"][0]["home_line"] == -3.5


def test_spreads_in_the_game_card_put_fanatics_first_and_read_the_margin_as_arithmetic(tmp_path):
    now = time.time()
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    sc = tmp_path / "scenario"; sc.mkdir()
    gm = {"home": "Duke", "away": "Campbell", "home_pts": 50, "away_pts": 44, "period": 2, "clock_seconds": 600.0, "state": "in", "final": False, "updated": iso(2), "clock_moved_at": iso(3)}
    (sc / "live_box_ncaab.json").write_text(json.dumps({"updated": iso(1), "games": {"9": gm}, "upcoming": []}))
    b = lambda book, hl: {"book": book, "home_line": hl, "home_price": -110, "away_price": -110, "at": iso(20), "seen": iso(8), "live": True, "gone": False}
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {"9": {"g": {"books": []}}}, "spreads": {"9": {"g": {"books": [b("draftkings", -8.5), b("fanatics", -7.5)]}}}}))
    c = SL.card("ncaamb", tmp_path, "9", now)
    g = c["spreads"]["g"]
    assert [r["book"] for r in g["books"]] == ["Fanatics", "DraftKings"] and g["fanatics"]["home_line"] == -7.5
    t = " ".join(g["read"])
    assert "Duke lead by 6" in t and "Duke -7.5: short by 1.5" in t and "Campbell +7.5: covering right now by 1.5" in t and "not a chance and not a bet call" in t
    assert "%" not in t and "chance of" not in t
    assert "h1" not in c["spreads"]


def test_no_fanatics_spread_means_no_read_and_the_card_says_so(tmp_path):
    now = time.time()
    iso = lambda s: dt.datetime.fromtimestamp(now - s, dt.timezone.utc).isoformat()
    sc = tmp_path / "scenario"; sc.mkdir()
    gm = {"home": "Duke", "away": "Campbell", "home_pts": 30, "away_pts": 30, "period": 1, "clock_seconds": 300.0, "state": "in", "final": False, "updated": iso(2)}
    (sc / "live_box_ncaab.json").write_text(json.dumps({"games": {"9": gm}, "upcoming": []}))
    (sc / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {}, "spreads": {"9": {"g": {"books": [{"book": "draftkings", "home_line": -1.5, "home_price": -110, "away_price": -110, "at": iso(20), "live": True}]},
                                                                                           "h1": {"books": []}}}}))
    c = SL.card("ncaamb", tmp_path, "9", now)
    assert c["spreads"]["g"]["fanatics"] is None and c["spreads"]["g"]["read"] is None and c["spreads"]["g"]["books"][0]["fanatics"] is False
    assert SL._spread_read("g", gm, -1.5)[1].startswith("Duke -1.5: short by 1.5")

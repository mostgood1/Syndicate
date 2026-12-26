"""The live total line writer: books that updated after the last score or possession change are live; a suspended book's old line is not."""
import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("wl", Path(__file__).resolve().parents[1] / "scripts" / "write_live_total_lines.py")
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)

T0 = 1_766_700_000.0   # any instant


def iso(t):
    from datetime import datetime, timezone
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def q(book, seg, sel, line, price, upd, home="Denver Broncos"):
    return {"kind": "game", "market": "totals", "segment": seg, "selection": sel, "line": line, "price": price, "bookmaker": book, "book_updated_at": iso(upd), "home_team": home}


BOX = {"E1": {"home": "Denver Broncos", "away": "Buffalo Bills", "home_pts": 3, "away_pts": 3, "situation": {"poss": "away"}}}
ABBR = lambda n: (n or "").split()[-1]


def test_a_book_updated_after_the_last_change_is_live_and_the_suspended_one_is_not():
    recs = [q("fanatics", "h1", "over", 17.5, -115, T0 + 100), q("fanatics", "h1", "under", 17.5, -105, T0 + 100),
            q("draftkings", "h1", "over", 19.5, -110, T0 - 50), q("draftkings", "h1", "under", 19.5, -110, T0 - 50)]
    games, seen = W.lines_from_quotes(recs, BOX, {"E1": {"sig": "3-3-away", "since": T0}}, T0 + 130, ABBR)
    h1 = games["E1"]["h1"]
    assert h1["fresh"] and h1["book"] == "fanatics" and h1["line"] == 17.5 and h1["over"] == -115 and h1["under"] == -105
    assert [b["live"] for b in h1["books"] if b["book"] == "draftkings"] == [False]


def test_a_score_resets_the_clock_and_makes_the_old_line_stale():
    recs = [q("fanatics", "h1", "over", 17.5, -115, T0 + 100), q("fanatics", "h1", "under", 17.5, -105, T0 + 100)]
    box = {"E1": dict(BOX["E1"], away_pts=10)}
    games, seen = W.lines_from_quotes(recs, box, {"E1": {"sig": "3-3-away", "since": T0}}, T0 + 200, ABBR)
    assert seen["E1"]["since"] == T0 + 200 and games["E1"]["h1"]["fresh"] is False and "since the score" in games["E1"]["h1"]["why"]


def test_files_are_picked_by_game_date_not_by_write_time(tmp_path):
    from datetime import datetime, timezone
    for n in ("2026-12-24", "2026-12-25", "2027-01-03"):
        (tmp_path / f"{n}.jsonl").write_text("")
    got = [f.name for f in W.quote_files(tmp_path, datetime(2026, 12, 26, 3, 30, tzinfo=timezone.utc))]   # 10:30 pm ET on the 25th
    assert got == ["2026-12-24.jsonl", "2026-12-25.jsonl"]


def test_first_sight_counts_a_line_updated_in_the_last_three_minutes_as_live():
    recs = [q("fanatics", "h1", "over", 18.5, 115, T0 - 60), q("fanatics", "h1", "under", 18.5, -170, T0 - 60),
            q("draftkings", "h1", "over", 15.5, -277, T0 - 600), q("draftkings", "h1", "under", 15.5, 200, T0 - 600)]
    games, seen = W.lines_from_quotes(recs, BOX, {}, T0, ABBR)
    e = games["E1"]["h1"]
    assert e["fresh"] and e["book"] == "fanatics" and e["line"] == 18.5 and {b["book"]: b["live"] for b in e["books"]} == {"fanatics": True, "draftkings": False}


def pq(book, sel, line, price, upd, player="James Cook", market="Receptions", seg="full"):
    return {"kind": "prop", "market": market, "segment": seg, "selection": sel, "line": line, "price": price, "bookmaker": book, "book_updated_at": iso(upd),
            "home_team": "Denver Broncos", "player_name": player}


def test_prop_prices_keep_the_latest_per_book_with_the_books_own_time_and_drop_old_rows():
    recs = [pq("fanatics", "over", 4.5, 120, T0 - 300), pq("fanatics", "over", 4.5, 135, T0 - 100), pq("fanduel", "over", 4.5, 150, T0 - 200),
            pq("draftkings", "over", 4.5, 110, T0 - 5000), pq("fanatics", "under", 4.5, -170, T0 - 100),
            pq("fanatics", "over", 80.5, -120, T0 - 50, market="Receiving Yards", seg="h1"), pq("fanatics", "over", 3.5, 200, T0 - 50, market="Anytime TD")]
    out = W.props_from_quotes(recs, BOX, T0, ABBR)
    rows = out["E1"]["James Cook|rec"]
    assert len(rows) == 1 and rows[0]["line"] == 4.5
    assert {b["book"]: b["price"] for b in rows[0]["over"]} == {"fanatics": 135, "fanduel": 150} and [b["price"] for b in rows[0]["under"]] == [-170]
    assert set(out["E1"]) == {"James Cook|rec"}                                   # a half-time row and a touchdown market are not read

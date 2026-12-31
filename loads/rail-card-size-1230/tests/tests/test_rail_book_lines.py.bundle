"""Rail card: each book's OWN main number now, with how recently we saw it (display only, Amyn 2026-12-30: "Fanatics now shows 157.5 -135").

`live_rail_rows.compact_book_lines` lifts the two books' current cells out of the grid (live full-game totals and spreads only); the page picks each
book's own main (the number whose two sides price closest to even, both sides seen within LIVE_RAIL_ALT_FRESH_SECONDS of now) and shows it first for
Fanatics, then DraftKings, only where it differs from the number shown."""
from __future__ import annotations

import json
import pathlib
import shutil
import subprocess
from datetime import datetime, timezone

import pytest

from syndicate.features.shared import live_rail_rows as lrr

_TPL = (pathlib.Path(__file__).resolve().parents[1] / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")


def _cell(price, line, seen, stale=False):
    return {"price": price, "line": line, "seen_age_seconds": seen, "stale": stale}


def _grid():
    live = {"state": "live"}
    return {"generated_at": "2026-12-30T17:20:00+00:00", "rows": [
        {"event_id": "e1", "segment": "full", "market": "totals", "line": 157.5, "game": live,
         "cells": {"fanatics": {"over": _cell(-135, 157.5, 6.5), "under": _cell(100.0, 157.5, 6.5)},
                   "draftkings": {"over": _cell(-110, 157.5, 70.0), "under": _cell(-110, 157.5, 70.0, stale=True)},
                   "betmgm": {"over": _cell(-110, 157.5, 1.0)}}},
        {"event_id": "e1", "segment": "h1", "market": "totals", "line": 70.5, "game": live, "cells": {"fanatics": {"over": _cell(-110, 70.5, 1.0)}}},
        {"event_id": "e2", "segment": "full", "market": "totals", "line": 140.5, "game": {"state": "pregame"}, "cells": {"fanatics": {"over": _cell(-110, 140.5, 1.0)}}},
        {"event_id": "e1", "segment": "full", "market": "spreads", "line": -6.5, "game": live,
         "cells": {"fanatics": {"home": _cell(-110, -6.5, 5.0), "away": _cell(-110, 6.5, 5.0)}}},
    ]}


def test_compact_keeps_live_full_game_totals_and_spreads_for_the_two_books_only():
    idx = lrr.compact_book_lines(_grid())
    assert set(idx) == {"e1"} and set(idx["e1"]) == {"totals", "spreads"}
    assert set(idx["e1"]["totals"]) == {"fanatics", "draftkings"}
    fan = idx["e1"]["totals"]["fanatics"][0]
    assert fan["line"] == 157.5 and fan["sides"]["over"] == {"p": -135, "l": 157.5, "s": 6.5} and fan["sides"]["under"]["p"] == 100


def test_a_stale_cell_is_dropped_and_a_cell_unseen_for_ten_minutes_is_dropped():
    idx = lrr.compact_book_lines(_grid())
    assert list(idx["e1"]["totals"]["draftkings"][0]["sides"]) == ["over"]
    old = _grid()
    old["rows"][0]["cells"]["fanatics"]["over"]["seen_age_seconds"] = 601
    assert "over" not in lrr.compact_book_lines(old)["e1"]["totals"]["fanatics"][0]["sides"]


def test_seen_seconds_move_to_now_and_only_rows_events_are_returned(tmp_path, monkeypatch):
    from syndicate.features.shared import book_grid_artifact as bga

    path = tmp_path / "grid.json"
    path.write_text(json.dumps(_grid()), encoding="utf-8")
    monkeypatch.setattr(bga, "book_grid_artifact_path", lambda sport, date: path)
    lrr._BOOK_LINES_CACHE.clear()
    now = datetime(2026, 12, 30, 17, 20, 30, tzinfo=timezone.utc)
    out = lrr.book_lines_for_rows([{"sport_slug": "ncaab", "event_id": "e1"}, {"sport_slug": "ncaab", "event_id": "zzz"}], "2026-12-30", now=now)
    assert set(out) == {"e1"}
    assert out["e1"]["totals"]["fanatics"][0]["sides"]["over"]["s"] == 36.5  # 6.5 at build + 30 since


def test_payload_switch_off_and_default_on():
    assert lrr.book_lines_enabled({}) is True
    assert lrr.book_lines_enabled({"SYNDICATE_LIVE_RAIL_BOOK_LINES": "off"}) is False


def _run(js):
    out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-500:]
    return json.loads(out.stdout)


def _mains(book_lines, side="over", key="totals", read_at="2026-12-30T17:20:00Z", now="2026-12-30T17:20:00Z"):
    a = _TPL.index("        let bookMains = null;")
    b = _TPL.index("        out.markets.push({\n          key: spec.key, segment,")
    js = ("const liveRailNum=(v)=>{const n=Number(v);return v===null||v===undefined||!Number.isFinite(n)?null:n;};"
          "const LIVE_RAIL_ALT_FRESH_SECONDS=90;"
          f"const spec={{key:{json.dumps(key)}}};const segment='full';const nowMs=Date.parse({json.dumps(now)});"
          f"const response={{read_at:{json.dumps(read_at)},book_lines:{json.dumps(book_lines)}}};"
          f"const main={{event_id:'e1',side:{json.dumps(side)}}};\n" + _TPL[a:b] + "\nconsole.log(JSON.stringify(bookMains));")
    return _run(js)


def _entry(line, over, under, seen):
    return {"line": line, "sides": {"over": {"p": over, "l": line, "s": seen}, "under": {"p": under, "l": line, "s": seen}}}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_each_books_own_main_is_the_most_even_number_seen_recently():
    bl = {"e1": {"totals": {"fanatics": [_entry(157.5, -135, 100, 6.5), _entry(162.5, -110, -120, 300.0)],
                            "draftkings": [_entry(158.5, -110, -120, 70.0), _entry(159.5, -115, -115, 6.5)]}}}
    m = _mains(bl)
    assert m["fanatics"] == {"line": 157.5, "price": -135, "seen": 7}
    assert m["draftkings"]["line"] == 159.5 and m["draftkings"]["price"] == -115


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_a_book_not_seen_recently_is_unknown_and_ages_keep_counting_after_the_read():
    bl = {"e1": {"totals": {"fanatics": [_entry(157.5, -135, 100, 80.0)]}}}
    assert _mains(bl)["fanatics"]["line"] == 157.5
    assert _mains(bl, now="2026-12-30T17:20:30Z")["fanatics"] is None  # 80 + 30 > 90
    assert _mains({"e1": {"totals": {}}})["fanatics"] is None
    assert _mains(bl, side="under")["fanatics"]["price"] == 100


def _render(markets):
    a = _TPL.index("    const signedPrice")
    b = _TPL.index("    const fanRow = fanLines.length")
    js = "const summary={markets:" + json.dumps(markets) + "};\n" + _TPL[a:b] + "\nconsole.log(JSON.stringify(fanLines));"
    return _run(js)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_wording_fanatics_first_alternate_only_when_the_shown_number_is_no_books_main():
    base = {"key": "totals", "short": "Tot", "segment": "full", "fanaticsSide": "over", "fanaticsLine": 158.5, "fanatics": None, "draftkings": -110}
    alt = _render([{**base, "bookMains": {"fanatics": {"line": 157.5, "price": -135, "seen": 7}, "draftkings": {"line": 159.5, "price": -115, "seen": 7}}}])
    assert alt == ["Tot 158.5: no Fanatics line at this number · DraftKings -110 · alternate line, their main now: Fanatics 157.5 over -135 · DraftKings 159.5 over -115"]
    on_main = _render([{**base, "fanaticsLine": 157.5, "fanatics": -135, "bookMains": {"fanatics": {"line": 157.5, "price": -135, "seen": 7}, "draftkings": {"line": 159.5, "price": -115, "seen": 7}}}])
    assert "alternate line" not in on_main[0] and on_main[0].endswith("their main now: DraftKings 159.5 over -115")
    nothing = _render([{**base, "bookMains": {"fanatics": None, "draftkings": None}}])
    assert nothing[0].endswith("main line isn't known")
    fan_only_same = _render([{**base, "fanaticsLine": 157.5, "fanatics": -135, "bookMains": {"fanatics": {"line": 157.5, "price": -135, "seen": 7}, "draftkings": None}}])
    assert "their main now" not in fan_only_same[0] and "isn't known" not in fan_only_same[0]


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_spreads_compare_numbers_without_the_sign():
    base = {"key": "spreads", "short": "Spr", "segment": "full", "fanaticsSide": "home", "fanaticsLine": 6.5, "fanatics": -110, "draftkings": -110}
    out = _render([{**base, "bookMains": {"fanatics": {"line": -6.5, "price": -110, "seen": 5}, "draftkings": None}}])
    assert "their main now" not in out[0]


def test_the_page_falls_back_to_the_consensus_tag_when_the_payload_has_no_book_lines():
    assert "} else if (mi) {" in _TPL and "response.book_lines" in _TPL

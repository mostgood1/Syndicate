"""College basketball pregame card: our number first (with or without a sportsbook line), the gap only when there is a line, a record box that says what it is, and a slate row that carries our number."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import pytest

from syndicate.features.scenario import basketball_pregame as BP
from syndicate.features.scenario import record_cells as RC
from syndicate.features.scenario import slate as SL

NOW = datetime(2027, 1, 1, 18, 0, tzinfo=timezone.utc).timestamp()
TIP = "2027-01-02T00:00:00Z"                      # 6 PM Central on Jan 1
EID = "401902303"


def _entry(margin=6.7, total=154.5, prob=0.66):
    return {"away": {"name": "Missouri Tigers"}, "home": {"name": "Home U"}, "computed_at": "2027-01-01T12:12:47Z", "home_margin_mean": margin, "home_win_prob": prob, "total_mean": total, "sims_run": 200,
            "neutral_site": False, "start_time_utc": TIP, "dist": {"segments": {"full": {"margin": {"-10": 40, "20": 60, "5": 100}, "total": {"140": 100, "160": 100}}}}}


def _root(tmp_path, league="ncaab", day="2027-01-01", record=None):
    d = tmp_path / f"{league}_source" / "data" / "pregame_sim"
    d.mkdir(parents=True)
    (d / f"pregame_sim_{day}.json").write_text(json.dumps({"date": day, "games": {EID: _entry()}}), encoding="utf-8")
    if record is not None:
        (tmp_path / "scenario").mkdir(exist_ok=True)
        (tmp_path / "scenario" / "season_record_cards.json").write_text(json.dumps(record), encoding="utf-8")
    return tmp_path


ROW = {"id": EID, "away": "Missouri", "home": "Home U", "tip": TIP, "quote": None}


def _text(r):
    return "\n".join(t for s in r["sections"] for t in s["lines"])


def test_our_number_leads_even_when_no_sportsbook_has_a_line(tmp_path):
    r = BP.for_game("ncaamb", _root(tmp_path), ROW, NOW)
    assert [s["h"] for s in r["sections"]][:2] == ["Our number", "The books' number"] and "The gap" not in [s["h"] for s in r["sections"]]
    t = _text(r)
    assert "Home U 80.6, Missouri 73.9. Home U by 6.7, total 154.5." in t and "won 132 of 200" in t and "Made 6:12 AM CT today." in t
    assert BP.NO_LINE in t and "edge" not in t.lower() and "proven" not in t.lower()


def test_a_line_gives_the_gap_and_names_a_book_that_is_not_fanatics(tmp_path):
    q = {"fanatics": False, "book": "draftkings", "line": 150.5, "stale": False}
    t = _text(BP.for_game("ncaamb", _root(tmp_path), {**ROW, "quote": q}, NOW))
    assert "DraftKings (not Fanatics) total: 150.5." in t and "Total: we are 4.0 points higher than the book." in t
    q = {"fanatics": True, "line": 150.5, "stale": True}          # an old line is not shown as a number to compare with
    t = _text(BP.for_game("ncaamb", _root(tmp_path / "x"), {**ROW, "quote": q}, NOW))
    assert BP.NO_LINE in t and "Total: we are" not in t


def test_no_simulation_means_no_card_and_a_bad_league_means_none(tmp_path):
    assert BP.for_game("ncaamb", tmp_path, ROW, NOW) is None
    assert BP.for_game("nbalive", _root(tmp_path / "y"), ROW, NOW) is None
    assert BP.short_read("ncaamb", tmp_path, ROW, NOW) is None


def test_womens_record_is_titled_how_close_we_have_been_and_never_a_betting_record(tmp_path):
    rec = {"version": 1, "sports": {"wncaab": {"record_type": "accuracy", "summary": "On 455 women's games we missed the margin by about 10 points.", "cells": [], "accuracy": {"n": 455}},
                                    "ncaab": {"summary": "Since Dec 8 our spread side went 78-86.", "cells": [], "overall": {}}}}
    w = BP.for_game("ncaaw", _root(tmp_path / "w", "wncaab", record=rec), ROW, NOW)
    assert w["record"]["title"] == "How close we've been" and w["record"]["lines"] == ["On 455 women's games we missed the margin by about 10 points."]
    m = BP.for_game("ncaamb", _root(tmp_path / "m", "ncaab", record=rec), ROW, NOW)
    assert m["record"]["title"] == "Our record so far"


def test_a_cell_about_a_situation_never_matches_a_spot_without_one(tmp_path):
    cell = {"market": "spread", "phase": "pregame", "side": "underdog", "gap_min": 0, "gap_max": None, "line": "ranked-only line", "situation": {"ranked": True}}
    root = tmp_path; (root / "scenario").mkdir()
    (root / "scenario" / "season_record_cards.json").write_text(json.dumps({"version": 1, "sports": {"ncaaf": {"summary": "season summary", "cells": [cell]}}}), encoding="utf-8")
    assert RC.lines(root, "ncaaf", [{"market": "spread", "phase": "pregame", "side": "underdog", "gap": 3}]) == ["season summary"]
    assert RC.lines(root, "ncaaf", [{"market": "spread", "phase": "pregame", "side": "underdog", "gap": 3, "situation": {"ranked": True}}]) == ["ranked-only line"]


def test_slate_rows_carry_our_number_and_the_card_opens(tmp_path):
    root = _root(tmp_path)
    (root / "scenario").mkdir(exist_ok=True)
    (root / "scenario" / "live_box_ncaab.json").write_text(json.dumps({"updated": "2027-01-01T18:00:00Z", "games": {}, "upcoming": [{"id": EID, "away": "Missouri", "home": "Home U", "start": TIP}]}), encoding="utf-8")
    (root / "scenario" / "live_total_lines_ncaab.json").write_text(json.dumps({"games": {}, "pre": {}}), encoding="utf-8")
    b = SL.build("ncaamb", root, NOW)
    row = b["games"][0]
    assert row["pregame_read"] == "Our number: Home U by 6.7, total 154.5."
    c = SL.pregame_card("ncaamb", root, EID, NOW)
    assert c["available"] and c["our_number"]["sections"][0]["h"] == "Our number" and c["away"] == "Missouri"
    assert SL.pregame_card("ncaamb", root, "nope", NOW)["available"] is False


def test_about_even_wording_and_the_older_check_is_shown_only_without_a_record_box(tmp_path):
    root = _root(tmp_path)
    (root / "college_even").mkdir()
    d = root / "ncaab_source" / "data" / "pregame_sim" / "pregame_sim_2027-01-01.json"
    doc = json.loads(d.read_text(encoding="utf-8")); doc["games"][EID]["home_win_prob"] = 0.495; doc["games"][EID]["home_margin_mean"] = 0.9; d.write_text(json.dumps(doc), encoding="utf-8")
    r = BP.for_game("ncaamb", root, ROW, NOW)
    t = _text(r)
    assert "Win chance: about even, Home U won 99 of 200" in t and "How this number has measured" in [s["h"] for s in r["sections"]]      # no record file: the older check stays
    rec = {"version": 1, "sports": {"ncaab": {"summary": "Since Dec 8 our spread side went 78-86.", "cells": []}}}
    (root / "scenario").mkdir(exist_ok=True)
    (root / "scenario" / "season_record_cards.json").write_text(json.dumps(rec), encoding="utf-8")
    r2 = BP.for_game("ncaamb", root, ROW, NOW)
    assert "How this number has measured" not in [s["h"] for s in r2["sections"]] and r2["record"]["lines"]

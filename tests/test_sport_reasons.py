"""scripts/sport_reasons.py: one plain-words reason per suggested bet from stored, dated facts. Default off; writes only its own file."""
from __future__ import annotations

import csv
import importlib.util
import json
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("sport_reasons", Path(__file__).resolve().parents[1] / "scripts" / "sport_reasons.py")
SR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SR)


def _row(**kw):
    base = {"event_id": "e1", "player": "Ann Guard", "team_name": "Boston Celtics", "team": "Boston Celtics", "opponent": "NYK", "market": "player_points", "line": 20.5, "side": "over",
            "suggested": True, "commence_time": "2026-12-31T01:00:00Z", "projected": 22.1, "form_labels": ["2026-12-28", "2026-12-26"],
            "vs_opponent": {"games": 3, "hits": 2, "same_line": True, "results": [{"label": "2026-11-01", "value": 25, "hit": 1}]},
            "check": {"form5": {"games": 5, "hits": 3, "values": []}, "form10": {"games": 10, "hits": 6, "values": []}, "reasons": []}}
    base.update(kw)
    return base


TWO = {"ESPN": {}, "NBA official": {}}


def test_reason_is_built_from_dated_facts_and_price_is_never_in_it():
    r = SR.build_reason(_row(), "nba", "2026-12-30", TWO, None)
    assert r["has_reason"] and "projection is 22.1" in r["reason"] and "3 of the last 5" in r["reason"] and "2 of 3 past games" in r["reason"]
    assert all("as_of" in f for f in r["facts"]) and r["says_nothing_about_price"] is True
    assert "price" not in r["reason"].lower() and "EV" not in r["reason"]


def test_nothing_stored_says_so_and_a_sheet_caution_is_carried_word_for_word():
    bare = _row(projected=None, vs_opponent=None, form_labels=[], check={"form5": {"games": 0}, "form10": {"games": 0}, "reasons": []})
    r = SR.build_reason(bare, "nba", "2026-12-30", TWO, None)
    assert not r["has_reason"] and r["reason"].startswith(SR.NO_REASON) and "projection" in r["not_stored"]
    c = _row(check={"form5": {"games": 5, "hits": 1}, "form10": {"games": 10, "hits": 4}, "reasons": ["Not a bet. Our numbers for this market have been worse than the sportsbooks' this season.", "best price beats the fair by +5.0%"]})
    r2 = SR.build_reason(c, "nhl", "2026-12-30", TWO, None)
    assert "Sheet caution: Not a bet. Our numbers for this market have been worse than the sportsbooks' this season." in r2["reason"]
    assert "best price" not in r2["reason"]


def test_injury_needs_two_sources():
    both = {"ESPN": {"ann guard": {"status": "Out", "as_of": "2026-12-30"}}, "NBA official": {"ann guard": {"status": "OUT", "as_of": "2026-12-30"}}}
    assert SR.injury_fact("Ann Guard", both)["confirmed"] and SR.injury_fact("Ann Guard", both)["out"]
    one = {"ESPN": {"ann guard": {"status": "Out", "as_of": "2026-12-30"}}, "NBA official": {}}
    f = SR.injury_fact("Ann Guard", one)
    assert not f["confirmed"] and f["text"].startswith("UNCONFIRMED")
    only = {"ESPN": {}}
    f2 = SR.injury_fact("Ann Guard", only)
    assert f2["checked"] is False and "only one injury source" in f2["text"]
    assert SR.injury_fact("Bo Wing", TWO)["listed"] is False


def test_rest_is_worked_out_only_from_stored_dates():
    r = SR.fact_player_rest(_row(form_labels=["2026-12-29"]))
    assert r and r["days"] == 1 and "back-to-back" in r["text"]
    assert SR.fact_player_rest(_row(form_labels=["26-W13", "26-W12"])) is None      # football weeks are not dates
    games = [{"date": "2026-12-29", "home_team": "Boston Celtics", "visitor_team": "X"}, {"date": "2026-12-27", "home_team": "Y", "visitor_team": "Boston Celtics"}]
    t = SR.team_rest("Boston Celtics", "2026-12-30", games)
    assert t["days"] == 1 and t["games_7d"] == 2
    assert SR.team_rest("Nobody", "2026-12-30", games) is None


def _root(tmp_path: Path, rows):
    (tmp_path / "cheatsheets" / "nba").mkdir(parents=True)
    (tmp_path / "cheatsheets" / "nba" / "2026-12-30.json").write_text(json.dumps({"generated_at": "2026-12-30T13:00:00Z", "rows": rows}))
    (tmp_path / "news" / "_state").mkdir(parents=True)
    (tmp_path / "news" / "_state" / "nba_injuries.json").write_text(json.dumps({"1": {"athlete": "Ann Guard", "status": "Out", "source_updated_at": "2026-12-30T10:00Z"}}))
    raw = tmp_path / "nba_source" / "data" / "raw"
    raw.mkdir(parents=True)
    with (raw / "injuries.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "player", "status", "injury", "date", "source"])
        w.writerow(["BOS", "Ann Guard", "OUT", "knee", "2026-12-30", "nba_official"])
    return tmp_path


def test_default_off_then_forced_writes_only_its_own_file(tmp_path):
    root = _root(tmp_path, [_row(), _row(player="Not Suggested", suggested=False)])
    res = SR.run(root, "2026-12-30", ["nba"])
    assert res["written"] is False and not (root / "reports").exists()
    (root / "sport_reasons").mkdir()
    (root / "sport_reasons" / "switch.json").write_text(json.dumps({"on": True}))
    res = SR.run(root, "2026-12-30", ["nba"])
    assert res["written"] is True and res["rows"] == 1
    doc = json.loads((root / "reports" / "sport_reasons" / "sport_reasons_2026-12-30.json").read_text())
    assert doc["rows"][0]["facts"][-1]["out"] is True and "OUT by both" in doc["rows"][0]["reason"]
    assert doc["sports"]["ncaab"]["suggested"] == 0
    assert sorted(p.name for p in root.iterdir()) == ["cheatsheets", "nba_source", "news", "reports", "sport_reasons"]


def test_script_reads_and_never_calls_the_network_or_a_model():
    src = (Path(__file__).resolve().parents[1] / "scripts" / "sport_reasons.py").read_text()
    for bad in ("requests", "urllib", "http.client", "socket", "subprocess", "openai", "anthropic"):
        assert bad not in src

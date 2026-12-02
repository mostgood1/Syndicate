"""The scorecard's closing-line grading (todo #862, lane cheat-sheet-optimization, user 2026-12-01 "Yes, build it" to
"Build closing-line grading for every featured bet next?"; pre-registered in lanes.md `6f0136979`).

Each featured bet is joined by card id to the close the reconcile measured for it (`<day>.postmortem.jsonl`). These
tests run the REAL ledger writer (`play_card_results.sheet_postmortem`) on the scorecard's own fixture day, so the join
is tested against the ids the reconcile actually writes, not against ids the test chose."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from syndicate.features.shared import cheat_sheets as cs
from syndicate.features.shared import play_card_results as pcr
from syndicate.features.shared import play_cards as pc
from tests.test_cheat_sheet_scorecard import _mixed_day, _script, _write_day, _write_record

P_CLOSE = 0.55   # every bet's closing fair in the fixture ledger


def _stored_sections(sheet):
    """What the builder stores on a sheet: its row sections under its rules -- and NO `lines_value`, which no stored
    sheet carries (fleet 11-13..11-30). This helper used to add it, and so hid that the ledger never graded a game line."""
    return dict(sheet, sections=cs.sections(sheet["rows"], rules=cs.sheet_rules(sheet)))


def test_the_ledger_grades_game_line_value_on_a_sheet_that_stores_no_lines_value():
    sheet, rec, _posted = _mixed_day(rules=5)
    sheet = _stored_sections(sheet)
    assert "lines_value" not in sheet["sections"]
    value = cs.game_line_sections(sheet["game_lines"])["value"]
    want = {f"line:{cs.line_result_key(sheet['game_lines'][i])}" for i in value
            if (rec.get("lines") or {}).get(cs.line_result_key(sheet["game_lines"][i]), {}).get("y") is not None}
    assert want                                                         # the fixture features a graded game line
    got = {r["card_id"] for r in pcr.sheet_postmortem(sheet, rec) if r["sections"] == ["lines_value"]}
    assert got == want
    # a sheet that does store the section is read as stored (off != on: an empty stored section writes no line)
    stored_empty = dict(sheet, sections=dict(sheet["sections"], lines_value=[]))
    assert not [r for r in pcr.sheet_postmortem(stored_empty, rec) if r["sections"] == ["lines_value"]]


def _ledger(sheet, rec):
    """The reconcile's engine ledger for the day, every bet closing at P_CLOSE: `closes` keyed the way
    `reconcile_cheat_sheets.write_postmortem` keys them (it asks `sheet_postmortem` which bets are graded first)."""
    closes = {}
    for r in pcr.sheet_postmortem(sheet, rec):
        price = r.get("price")
        if price is not None:
            d = 1 + (price / 100 if price > 0 else 100 / -price)
            closes[r["card_id"]] = {"p_close": P_CLOSE, "ev_close_pct": round(100 * (P_CLOSE * d - 1), 2)}
    return pcr.sheet_postmortem(sheet, rec, closes=closes)


def _write_ledger(root, sheet, records):
    path = root / "cheatsheets" / sheet["sport"] / f"{sheet['date']}.postmortem.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")


def test_close_fair_inverts_the_ledgers_ev_at_the_close():
    m = _script()
    for price in (115, -120, -250, 300):
        d = m._decimal(price)
        rec = {"price": price, "ev_close_pct": round(100 * (0.51 * d - 1), 2)}
        assert abs(m.close_fair(rec) - 0.51) < 1e-4
    assert m.close_fair({"price": 115, "ev_close_pct": 9.58}) == pytest.approx(1.0958 / 2.15)
    for bad in ({"price": None, "ev_close_pct": 1.0}, {"price": 115, "ev_close_pct": None},
                {"price": 115, "ev_close_pct": True}, {"price": 1.9, "ev_close_pct": 2.0}):
        assert m.close_fair(bad) is None                      # no close, a flag, a decimal price: never a fair


def test_every_bet_the_record_counts_joins_the_close_the_reconcile_wrote(tmp_path):
    m = _script()
    sheet, rec, posted = _mixed_day(rules=5)
    sheet = _stored_sections(sheet)
    _write_day(tmp_path, sheet, rec, posted)
    _write_ledger(tmp_path, sheet, _ledger(sheet, rec))
    rec_path = tmp_path / "cheatsheets" / "nfl" / f"{sheet['date']}.reconciled.json"
    closes = m.load_closes(rec_path)
    bets = [m.with_close(b, closes) for b in m.day_bets(sheet, rec, posted)]
    assert {b["section"] for b in bets} >= {"picks", "consistency", "lines_value"}          # rows, picks and a line
    assert all(b["card"] for b in bets) and all(b["p_close"] is not None for b in bets)   # every bet joins
    for b in bets:
        assert abs(b["p_close"] - P_CLOSE) < 1e-4
        d = m._decimal(b["price"])
        assert b["ev_close"] == pytest.approx(b["ev_shown"] + b["move_pts"] * d)           # the identity, bet by bet
        assert b["move_pts"] == pytest.approx(100 * (b["p_close"] - b["p_market"]))
    # the posted row counts at its POSTED price (-105), and so does its EV at the close: not the sheet's -150
    d_ = next(b for b in bets if b["section"] == "consistency" and b["price"] == -105)
    assert d_["ev_close"] == pytest.approx(100 * (d_["p_close"] * (1 + 100 / 105) - 1))
    # off != on: without the ledger no bet carries a close
    assert all(m.with_close(b, {})["ev_close"] is None for b in bets)
    rec_path.with_name(f"{sheet['date']}.postmortem.jsonl").unlink()
    assert m.load_closes(rec_path) == {}


def _bets(n, games, ev_close, *, covered=None):
    covered = n if covered is None else covered
    return [{"event_id": f"g{i % games}", "date": "2026-11-20", "price": -110, "y": float(i % 2),
             "p_close": 0.5 if i < covered else None,
             "ev_close": (ev_close + (1.0 if i % 2 else -1.0)) if i < covered else None,
             "ev_shown": 3.0 if i < covered else None, "move_pts": (ev_close - 3.0) / 1.909 if i < covered else None}
            for i in range(n)]


def test_a_close_cell_beats_or_trails_only_beyond_noise_and_says_when_coverage_is_thin():
    m = _script()
    assert m.close_cell(_bets(40, 10, +4.0), resamples=200)["verdict"] == "beats the close"
    trails = m.close_cell(_bets(40, 10, -4.0), resamples=200)
    assert trails["verdict"] == "trails the close" and trails["ev_close_ci"][1] < 0 and trails["move_ci"][1] < 0
    assert m.close_cell(_bets(40, 10, 0.0), resamples=200)["verdict"] == "within noise"
    assert m.close_cell(_bets(20, 10, -4.0), resamples=50)["verdict"] == "reading (20 bets with a close on 10 games)"
    assert m.close_cell(_bets(40, 1, -4.0), resamples=50)["verdict"].startswith("reading")    # one game is one draw
    thin = m.close_cell(_bets(60, 10, -4.0, covered=40), resamples=200)
    assert thin["with_close"] == 40 and thin["coverage_pct"] == pytest.approx(66.7)
    assert thin["verdict"] == "trails the close; close on 67% of its bets"
    c = m.close_cell(_bets(40, 10, -4.0), resamples=50)
    assert c["ev_shown_pct"] == 3.0 and c["ev_close_pct"] == pytest.approx(-4.0) and "ev_shown_ci" not in c
    # the instrument check: hits minus the closing fair (half the bets hit, every close 0.5)
    assert c["hit_vs_close_pts"] == pytest.approx(0.0) and c["hit_vs_close_ci"][0] < 0 < c["hit_vs_close_ci"][1]
    over = m.close_cell([dict(b, y=0.0) for b in _bets(40, 10, 4.0)], resamples=200)
    assert over["verdict"] == "beats the close" and over["hit_vs_close_pts"] == pytest.approx(-50.0)   # a miscalibrated close


def test_main_prints_against_the_close_and_the_close_never_changes_the_record_check(tmp_path, capsys):
    m = _script()
    days = [_mixed_day("2026-11-19", "nfl", rules=3), _mixed_day("2026-11-20", "nhl", rules=5)]
    days = [(_stored_sections(s), r, p) for s, r, p in days]
    for d in days:
        _write_day(tmp_path, *d)
    _write_ledger(tmp_path, days[1][0], _ledger(days[1][0], days[1][1]))        # one day has its ledger, one does not
    later = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat(timespec="seconds")
    _write_record(tmp_path, days, later)
    out_json = tmp_path / "sc.json"
    assert m.main(["--data-root", str(tmp_path), "--json", str(out_json), "--resamples", "50"]) == 0
    captured = capsys.readouterr()
    assert "2 of 2 sport-days equal" in captured.out and "record_check=2/2" in captured.err
    sc = json.loads(out_json.read_text(encoding="utf-8"))
    per_day = {}
    for sport in ("nfl", "nhl"):
        per_day[sport] = sum(1 for c in sc["close_by_sport"] if c["sport"] == sport and c["with_close"])
    assert per_day["nhl"] > 0 and per_day["nfl"] == 0                               # off != on, day by day
    total = sc["scope"]["bets"]
    assert 0 < sc["scope"]["bets_with_close"] < total
    assert f"closes={sc['scope']['bets_with_close']}/{total}" in captured.err
    assert "## Against the close" in captured.out
    assert "### By section since 11-13, all sports and rules (the pre-registered decision cells)" in captured.out
    tables, run = [], []
    for line in captured.out.splitlines() + [""]:
        if line.startswith("|"):
            run.append(line.count("|"))
        elif run:
            tables.append(run)
            run = []
    assert len(tables) >= 5 and all(len(set(t)) == 1 for t in tables)   # every table: header, rule and rows align
    pooled = {c["section"]: c for c in sc["close_pooled"]["rows"]}
    cons = {c["rules"]: c["n"] for c in sc["by_rules"] if c["section"] == "consistency"}
    assert pooled["consistency"]["n"] == cons[3] + cons[5] and pooled["consistency"]["with_close"] == cons[5]
    share = 100 * cons[5] / (cons[3] + cons[5])
    assert pooled["consistency"]["coverage_pct"] == pytest.approx(share, abs=0.05)
    assert f"close on {share:.0f}% of its bets" in pooled["consistency"]["verdict"]      # thin coverage is said
    # a section the rules in force no longer feature is a reading, never a decision cell: marked, and listed last
    rows = sc["close_pooled"]["rows"]
    assert pooled["consistency"]["retired"] == cs.RETIRED_SECTIONS["consistency"]
    assert all(c["retired"] is None for c in rows if c["section"] not in cs.RETIRED_SECTIONS)
    assert any(c["retired"] is None for c in rows)
    order = [c["retired"] is not None for c in rows]
    assert order == sorted(order)
    line = next(ln for ln in captured.out.splitlines()
                if ln.startswith(f"| Consistency (retired {cs.RETIRED_SECTIONS['consistency'][5:]}) |"))
    assert "| reading, retired: " in line and "**" not in line
    nhl_cons = next(c for c in sc["close_by_sport"] if c["sport"] == "nhl" and c["section"] == "consistency")
    assert nhl_cons["coverage_pct"] == 100.0 and nhl_cons["move_pts"] is not None
    assert pc.card_id("nhl", "2026-11-20", days[1][0]["rows"][0]) in {b for b in m.load_closes(
        tmp_path / "cheatsheets" / "nhl" / "2026-11-20.reconciled.json")}

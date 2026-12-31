"""Live college chance: read from the live game-line ledger, joined by side, with the time of the sim and the quote; never current once the score moves; default off."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from syndicate.features.shared import live_college_chance as lcc
from syndicate.features.shared import signal_score_lists as ssl

NOW = datetime(2026, 12, 30, 20, 0, 0, tzinfo=timezone.utc).timestamp()


def _ledger(root: Path, rows, sport="ncaab", date="2026-12-30"):
    p = lcc.ledger_file(root, sport, date)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in rows) + "\n", encoding="utf-8")


def _row(**kw):
    base = {"event_id": "ev1", "segment": "full", "market": "totals", "line": 150.5, "model_home_win_prob": 0.62, "priceable": True, "live_state_as_of": "2026-12-30T19:59:30+00:00",
            "quote_updated_at": "2026-12-30 19:59:45+00:00", "recorded_at": "2026-12-30T19:59:50+00:00", "state_home_score": 60, "state_away_score": 50, "state_period": 2, "state_clock_seconds": 600.0}
    base.update(kw)
    return base


def _pop(side="over", line=150.5, market="totals", seg="full", **kw):
    r = {"k": f"ev1|{market}||{seg}|{side}|{line}", "sport": "ncaab", "kind": "game", "gs": "live", "mp": None, "fp": 0.5, "bq": 3, "vc": None, "ba": 10, "px": -110, "bk": "draftkings",
         "t": "2026-12-30T19:59:55Z", "ct": "2026-12-30T18:00:00Z", "ht": "Home", "at": "Away", "n2": 0.0}
    r.update(kw)
    return r


def test_off_by_default(monkeypatch):
    monkeypatch.delenv(lcc.ENV_FLAG, raising=False)
    assert lcc.enabled() is False


def test_totals_chance_is_for_the_lines_own_side_and_carries_both_times(tmp_path):
    _ledger(tmp_path, [_row(model_home_win_prob=0.40), _row(model_home_win_prob=0.62)])    # the later record wins
    find = lcc.lookup_from(lcc.load_latest(tmp_path, "2026-12-30"))
    over, under = find(_pop("over")), find(_pop("under"))
    assert round(over["p"], 3) == 0.62 and round(under["p"], 3) == 0.38
    assert over["sim_at"] == "2026-12-30T19:59:30Z" and over["quote_at"] == "2026-12-30T19:59:45Z"
    assert find(_pop("over", line=151.5)) is None                  # another line is another market


def test_spreads_use_the_ledgers_away_frame_line(tmp_path):
    _ledger(tmp_path, [_row(market="spreads", line=16.5, model_home_win_prob=0.62)])   # P(home covers) when margin > 16.5
    find = lcc.lookup_from(lcc.load_latest(tmp_path, "2026-12-30"))
    assert round(find(_pop("home", line=-16.5, market="spreads"))["p"], 3) == 0.62     # home -16.5
    assert round(find(_pop("away", line=16.5, market="spreads"))["p"], 3) == 0.38      # away +16.5
    assert find(_pop("home", line=16.5, market="spreads")) is None                      # the wrong sign is another market


def test_unpriced_rows_are_not_read(tmp_path):
    _ledger(tmp_path, [_row(priceable=False, model_home_win_prob=None)])
    assert lcc.load_latest(tmp_path, "2026-12-30") == {}


def test_a_chance_is_current_only_while_its_state_is_recent_and_the_score_unmoved():
    info = {"sim_at": "2026-12-30T19:59:30+00:00", "state": {"home": 60, "away": 50}}
    assert lcc.sim_current(info, NOW)[0] == "met"
    assert lcc.sim_current(info, NOW + 300)[0] == "unmet"                                            # too old
    assert lcc.sim_current(info, NOW, {"home": 63, "away": 50})[0] == "unmet"                       # the score moved after the chance was worked out
    assert lcc.sim_current(info, NOW, {"home": 60, "away": 50})[0] == "met"
    assert lcc.sim_current({"sim_at": None, "state": {}}, NOW)[0] == "unknown"


def test_lists_borrow_the_chance_mark_it_and_never_call_a_moved_score_current(tmp_path):
    _ledger(tmp_path, [_row()])
    find = lcc.lookup_from(lcc.load_latest(tmp_path, "2026-12-30"))
    b = ssl.ListsBuilder("2026-12-30", now=NOW, live_chance=find, current_state=lambda ev: {"home": 64, "away": 50})
    b.add(_pop("over"))
    line = next(iter(b.files()["games"].values()))["lines"][0]
    assert line["reason_numbers"]["sim_p"] == 0.62 and line["sim_source"] == "live_gameline_ledger"
    assert line["sim_at"] == "2026-12-30T19:59:30Z" and line["quote_at"] == "2026-12-30T19:59:45Z"
    sc = next(n for n in line["needs"]["opportunity"] if n["need"] == "sim_current")
    assert sc["status"] == "unmet" and "score has moved" in sc["why"]
    assert line["live"]["score_home"] == 60 and line["live"]["source"] == "live_gameline_ledger"
    # still never above Watch: the proven-signal need stays unmet
    assert next(n for n in line["needs"]["opportunity"] if n["need"] == "proven_signal")["status"] == "unmet"


def test_without_the_lookup_nothing_changes():
    b = ssl.ListsBuilder("2026-12-30", now=NOW)
    b.add(_pop("over"))
    line = next(iter(b.files()["games"].values()))["lines"][0]
    assert line["reason_numbers"]["sim_p"] is None and "sim_current" not in {n["need"] for n in line["needs"]["opportunity"]}


def test_job_is_off_without_its_switch(tmp_path):
    r = subprocess.run([sys.executable, "-m", "syndicate.features.shared.signal_score_jobs", "lists", "--data-root", str(tmp_path)], capture_output=True, text=True, env={"PATH": "/usr/bin:/bin"}, cwd=Path(__file__).resolve().parents[1])
    assert r.returncode == 0 and "switch off" in r.stdout and not (tmp_path / "signal_score").exists()


def test_spread_sides_on_real_finished_games(tmp_path):
    """Real 12-30 ledger rows, late in the second half, with the final score: the joined chance is high for the side that covered and low for the other, on BOTH keys.
    (Over all 33 finished games with a clear result it was on the right side 19 of 20 times on each key.)"""
    fx = json.loads((Path(__file__).parent / "fixtures" / "live_college_spread_sides_1230.json").read_text())
    assert {c["covered"] for c in fx["cases"]} == {"home", "away"}
    for c in fx["cases"]:
        _ledger(tmp_path, [{**_row(market="spreads", line=c["line"], model_home_win_prob=c["model_home_win_prob"], event_id=c["event_id"]), "live_state_as_of": c["live_state_as_of"]}])
        find = lcc.lookup_from(lcc.load_latest(tmp_path, "2026-12-30"))
        L = c["line"]
        home = find({"k": f"{c['event_id']}|spreads||full|home|{-L:g}"})["p"]
        away = find({"k": f"{c['event_id']}|spreads||full|away|{L:g}"})["p"]
        margin = c["final_home"] - c["final_away"]
        assert (margin > L) == (c["covered"] == "home")                 # the fixture's own outcome
        covered_p, other_p = (home, away) if c["covered"] == "home" else (away, home)
        assert covered_p > 0.65 and other_p < 0.35, c

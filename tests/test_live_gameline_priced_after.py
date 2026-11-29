"""scripts/live_gameline_age_grade.py's priced window (--priced-after / --priced-before) and its coverage, one-bet
and engine-read output. Todo #780's post-ceiling re-grade (lane live-gameline-post-ceiling-grade, 2026-11-29).

Off (no flag) must grade every priced row, the old population; on must drop rows priced before the bound and say
how many. The NCAAB totals PREREG_780 window stays held out either way (lane ncaab-live-edge20-prereg).
"""
import importlib
import json
import os
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
FAR_FUTURE = 4102444800  # 2100-01-01: a cached scoreboard is always "fresh" (no network in tests)


@pytest.fixture()
def grade_mod(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import live_totals_grade as g
    import live_gameline_age_grade as a
    importlib.reload(g)
    a = importlib.reload(a)

    def no_network(*_a, **_k):
        raise AssertionError("the test must not reach the network")
    monkeypatch.setattr(a.g.urllib.request, "urlopen", no_network)
    monkeypatch.setattr(a.g.time, "sleep", lambda *_: None)
    return a


def _team(name, location, short):
    return {"displayName": name, "shortDisplayName": short, "location": location, "name": short}


def _scoreboard(home, away, hs, as_):
    return {"events": [{"id": "1", "competitions": [{"status": {"type": {"completed": True}}, "competitors": [
        {"homeAway": "home", "score": str(hs), "team": home},
        {"homeAway": "away", "score": str(as_), "team": away}]}]}]}


def _write_cache(cache, sport, day, group, payload):
    p = Path(cache) / sport / f"{day}_{group}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload))
    os.utime(p, (FAR_FUTURE, FAR_FUTURE))


def _row(sport, date, market, recorded_at, state_as_of, line, pm, pf, home, away, **kw):
    r = {"v": 7, "recorded_at": recorded_at, "sport": sport, "date": date, "event_id": f"{sport}-ev1",
         "home_team": home, "away_team": away, "segment": "full", "market": market, "line": line,
         "model_home_win_prob": pm, "market_fair_prob": pf, "priceable": True, "quote_age_seconds": 20.0,
         "live_state_as_of": state_as_of, "home_score": "40", "away_score": "38", "model_total_mean": 205.0,
         "model_margin_mean": 4.0}
    r.update(kw)
    return r


@pytest.fixture()
def nba_fleet(tmp_path, grade_mod, monkeypatch):
    """One NBA game on 2026-11-01 (final 110-100): two states priced 23:00Z, two priced 01:00Z 11-02."""
    data = tmp_path / "data"
    led = data / "nba_source" / "data" / "live_gameline_ledger"
    led.mkdir(parents=True)
    home, away = "Boston Celtics", "Miami Heat"
    rows = []
    for rec, st in (("2026-11-01T23:00:00+00:00", "2026-11-01T22:59:50+00:00"),
                    ("2026-11-01T23:05:00+00:00", "2026-11-01T23:04:50+00:00"),
                    ("2026-11-02T01:00:00+00:00", "2026-11-02T00:59:50+00:00"),
                    ("2026-11-02T01:05:00+00:00", "2026-11-02T01:04:50+00:00")):
        rows.append(_row("nba", "2026-11-01", "totals", rec, st, 200.5, 0.70, 0.50, home, away))
        rows.append(_row("nba", "2026-11-01", "spreads", rec, st, 5.5, 0.62, 0.50, home, away))
        rows.append(_row("nba", "2026-11-01", "h2h", rec, st, None, 0.75, 0.60, home, away))
    rows.append(_row("nba", "2026-11-01", "totals", None, "2026-11-01T23:30:00+00:00", 201.5, 0.6, 0.5, home, away))
    (led / "live_gameline_ledger_2026-11-01.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    cache = tmp_path / "espn"
    _write_cache(cache, "nba", "20261101", None,
                 _scoreboard(_team(home, "Boston", "Celtics"), _team(away, "Miami", "Heat"), 110, 100))
    _write_cache(cache, "nba", "20261102", None, {"events": []})
    monkeypatch.setattr(grade_mod.g, "DATA", str(data))
    monkeypatch.setenv("ESPN_CACHE", str(cache))
    monkeypatch.setenv("SPORTS", "nba")
    monkeypatch.setenv("MARKETS", "totals,spreads,h2h")
    monkeypatch.delenv("PREREG_780_INCLUDE", raising=False)
    return grade_mod


def _graded_line(out, market):
    sect = out.split(f"## nba {market}")[1].split("## ")[0]
    return next(line for line in sect.splitlines() if "GRADED:" in line and "ALL" not in line).strip()


# ---- the parser and the predicate -------------------------------------------------------------------------------

def test_parse_naive_is_utc_and_matches_z_and_offset(grade_mod):
    a, _ = grade_mod.parse_priced_window(["--priced-after", "2026-11-11T18:11:24"])
    z, _ = grade_mod.parse_priced_window(["--priced-after", "2026-11-11T18:11:24Z"])
    o, _ = grade_mod.parse_priced_window(["--priced-after", "2026-11-11T12:11:24-06:00"])
    assert a == z == o


def test_parse_off_is_none_none(grade_mod):
    assert grade_mod.parse_priced_window([]) == (None, None)


@pytest.mark.parametrize("argv", [["--priced-after", "yesterday"],
                                  ["--priced-after", "2026-11-12", "--priced-before", "2026-11-11"],
                                  ["--priced-after", "2026-11-12", "--priced-before", "2026-11-12"],
                                  ["/mnt/c/tmp/livegrade/espn"]])
def test_parse_refuses_bad_input(grade_mod, argv):
    with pytest.raises(SystemExit):
        grade_mod.parse_priced_window(argv)


def test_predicate_off_keeps_every_row_even_without_a_timestamp(grade_mod):
    assert grade_mod.priced_in_window({}, None, None)
    assert grade_mod.priced_in_window({"recorded_at": "garbage"}, None, None)


def test_predicate_bounds_are_half_open(grade_mod):
    after, before = grade_mod.parse_priced_window(["--priced-after", "2026-11-11T18:11:24Z",
                                                   "--priced-before", "2026-11-12T00:00:00Z"])
    f = grade_mod.priced_in_window
    assert f({"recorded_at": "2026-11-11T18:11:24+00:00"}, after, before)       # >= after
    assert not f({"recorded_at": "2026-11-11T18:11:23.999+00:00"}, after, before)
    assert f({"recorded_at": "2026-11-11T23:59:59+00:00"}, after, before)
    assert not f({"recorded_at": "2026-11-12T00:00:00+00:00"}, after, before)   # < before
    assert f({"recorded_at": "2026-11-11T12:30:00-06:00"}, after, before)       # an offset is converted


def test_predicate_on_drops_a_row_it_cannot_place(grade_mod):
    after, _ = grade_mod.parse_priced_window(["--priced-after", "2026-11-11T18:11:24Z"])
    assert not grade_mod.priced_in_window({}, after, None)
    assert not grade_mod.priced_in_window({"recorded_at": "not a time"}, after, None)


# ---- off != on through main() -----------------------------------------------------------------------------------

def test_off_grades_every_priced_row(nba_fleet, capsys):
    nba_fleet.main([])
    out = capsys.readouterr().out
    assert "priced window: off (every row)" in out
    for market in ("totals", "spreads", "h2h"):
        assert _graded_line(out, market) == "GRADED: 4 states / 1 games / 1 nights"
    # The row with no recorded_at is a priced state too; off keeps it, and the grade then drops it (no timestamps).
    tot = out.split("## nba totals")[1].split("## ")[0]
    assert "priced rows 5 on 1 ledger dates" in tot and "outside the priced window 0" in tot
    assert "no quote age / timestamps 1" in tot


def test_on_drops_rows_priced_before_the_bound_and_counts_them(nba_fleet, capsys):
    nba_fleet.main(["--priced-after", "2026-11-02T00:00:00Z"])
    out = capsys.readouterr().out
    assert "priced window: recorded_at in [2026-11-02T00:00:00Z, +inf)" in out
    for market in ("totals", "spreads", "h2h"):
        assert _graded_line(out, market) == "GRADED: 2 states / 1 games / 1 nights"
    tot = out.split("## nba totals")[1].split("## ")[0]
    assert "priced rows 2 on 1 ledger dates" in tot and "outside the priced window 3" in tot


def test_before_bound_keeps_only_the_earlier_rows(nba_fleet, capsys):
    nba_fleet.main(["--priced-before", "2026-11-02T00:00:00Z"])
    out = capsys.readouterr().out
    assert _graded_line(out, "totals") == "GRADED: 2 states / 1 games / 1 nights"


def test_a_bound_before_every_row_reads_the_same_grade_as_off(nba_fleet, capsys):
    nba_fleet.main([])
    off = capsys.readouterr().out
    nba_fleet.main(["--priced-after", "2000-01-01T00:00:00Z"])
    on = capsys.readouterr().out

    def body(s):  # the graded numbers, without the window header and the counts the window itself changes
        return [ln for ln in s.splitlines() if ln.strip() and not ln.startswith("priced window")
                and "COVERAGE" not in ln and "no quote age" not in ln]
    assert body(off) == body(on)


def test_the_grade_reads_the_served_numbers(nba_fleet, capsys):
    nba_fleet.main([])
    out = capsys.readouterr().out
    tot = out.split("## nba totals")[1].split("## ")[0]
    # model 0.70 over vs fair 0.50 on 200.5; final 210 -> every state wins: claimed +0.200, realised +0.500.
    assert "ALL GRADED: claimed +0.200, realised (hit - fair) +0.500" in tot
    assert "ONE BET PER GAME, first state |edge|>=10pp: 1 games, hit 1.000" in tot
    assert "ENGINE READ" in tot
    assert "ENGINE READ" not in out.split("## nba spreads")[1]
    # spreads: 0.62 on home margin > 5.5; final margin 10 -> hit. h2h: 0.75 home vs 0.60 -> home won.
    assert "realised (hit - fair) +0.500" in out.split("## nba spreads")[1].split("## ")[0]
    assert "realised (hit - fair) +0.400" in out.split("## nba h2h")[1]


# ---- the PREREG_780 window stays blind --------------------------------------------------------------------------

@pytest.fixture()
def ncaab_fleet(tmp_path, grade_mod, monkeypatch):
    data = tmp_path / "data"
    led = data / "ncaab_source" / "data" / "live_gameline_ledger"
    led.mkdir(parents=True)
    home, away = "Duke Blue Devils", "Kansas Jayhawks"
    rows = []
    for d, rec in (("2026-11-12", "2026-11-13T01:00:00+00:00"), ("2026-11-14", "2026-11-15T01:00:00+00:00")):
        for mk, ln in (("totals", 150.5), ("spreads", 3.5)):
            rows.append(_row("ncaab", d, mk, rec, rec, ln, 0.66, 0.50, home, away, event_id=f"ev-{d}"))
    for d in ("2026-11-12", "2026-11-14"):
        (led / f"live_gameline_ledger_{d}.jsonl").write_text(
            "\n".join(json.dumps(r) for r in rows if r["date"] == d) + "\n")
    cache = tmp_path / "espn"
    for day in ("20261112", "20261113", "20261114", "20261115"):
        payload = (_scoreboard(_team(home, "Duke", "Blue Devils"), _team(away, "Kansas", "Jayhawks"), 80, 75)
                   if day in ("20261112", "20261114") else {"events": []})
        _write_cache(cache, "ncaab", day, "50", payload)
    monkeypatch.setattr(grade_mod.g, "DATA", str(data))
    monkeypatch.setenv("ESPN_CACHE", str(cache))
    monkeypatch.setenv("SPORTS", "ncaab")
    monkeypatch.setenv("MARKETS", "totals,spreads")
    monkeypatch.delenv("PREREG_780_INCLUDE", raising=False)
    return grade_mod


def test_ncaab_totals_in_the_registered_window_are_held_out(ncaab_fleet, capsys):
    assert ncaab_fleet.g.PREREG_FROM == "2026-11-13"
    ncaab_fleet.main(["--priced-after", "2026-11-11T18:11:24Z"])
    out = capsys.readouterr().out
    tot = out.split("## ncaab totals")[1].split("## ")[0]
    spr = out.split("## ncaab spreads")[1]
    assert "held out (PREREG_780 window) 1" in tot and "GRADED: 1 states / 1 games / 1 nights" in tot
    assert "per date (states/games): 11-12 1/1" in tot
    assert "held out (PREREG_780 window) 0" in spr and "GRADED: 2 states / 2 games / 2 nights" in spr


def test_prereg_include_reads_the_window(ncaab_fleet, capsys, monkeypatch):
    monkeypatch.setenv("PREREG_780_INCLUDE", "1")
    ncaab_fleet.main([])
    tot = capsys.readouterr().out.split("## ncaab totals")[1].split("## ")[0]
    assert "held out (PREREG_780 window) 0" in tot and "GRADED: 2 states / 2 games / 2 nights" in tot


def test_importing_the_script_runs_nothing(monkeypatch, capsys):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.setattr(sys, "argv", ["pytest", "-q", "--whatever"])
    import live_gameline_age_grade as a
    importlib.reload(a)
    assert capsys.readouterr().out == ""

"""Most Likely (display only): ranking by chance, honest price columns, ladder dedupe, sim as cross-check only, off switch."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import json

import pytest

from syndicate.features.shared import most_likely as ml

NOW = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)
KICK = "2026-12-25T18:00:00Z"


def _cell(price, line, seen=30.0):
    return {"price": price, "line": line, "seen_age_seconds": seen, "stale": False}


def _row(player="Caleb Williams", market="Passing TDs", line=1.5, over=-190, under=160, books=("draftkings", "fanatics", "betmgm", "fanduel"),
         kind="prop", event="e1", sim_over=None, state="pregame", commence=KICK, only=None):
    cells = {}
    for b in books:
        cells[b] = {"over": _cell(over, line), "under": _cell(under, line)}
    row = {"sport": "nfl", "kind": kind, "event_id": event, "market": market, "player_name": player, "line": line,
           "home_team": "Chicago Bears", "away_team": "Green Bay Packers", "commence_time": commence,
           "sides": ["over", "under"], "books": list(books), "cells": cells, "game": {"state": state, "matchup": "GB @ CHI"}}
    if sim_over is not None:
        row["projection"] = {"model_prob_over": sim_over, "projected": 1.6, "sample_games": 11}
    return row


@pytest.fixture(autouse=True)
def _clear(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "root"))  # the ticket log must never write into the tracked data/ mirror
    ml._cache.clear()
    yield
    ml._cache.clear()


def _with_our(cands):
    for c in cands:
        c["our_p"] = c["p"]  # tests stand in a proven our-data chance equal to the market's
    return cands


def _run(rows, **kw):
    ml._cache[("nfl", "D")] = (1e18, _with_our(ml.build_candidates(rows, "nfl", now=NOW)))
    kw.setdefault("min_prob", 0.55)
    return ml.most_likely(sports=["nfl"], dates=["D"], **kw)


def test_ranked_by_chance_with_break_even_and_gap():
    out = _run([_row(over=-190, under=160), _row(player="B", over=-260, under=210, event="e2")])
    picks = out["picks"]
    assert [p["pick"] for p in picks][0].startswith("B over")
    assert picks[0]["p"] > picks[1]["p"]
    top = picks[0]
    assert top["dk_fanatics"]["break_even"] == pytest.approx(260 / 360, abs=1e-3)
    assert top["p"] < top["dk_fanatics"]["break_even"]  # the books' margin: the chance is below what the price needs


def test_sim_is_a_cross_check_not_the_ranking():
    base = _run([_row(sim_over=None)])["picks"][0]["p"]
    ml._cache.clear()
    with_sim = _run([_row(sim_over=0.30)])["picks"][0]
    assert with_sim["p"] == base  # the sim does not move the chance
    assert with_sim["sim_view"] == "lower" and with_sim["p_sim"] == pytest.approx(0.30)


def test_ladder_keeps_one_most_likely_rung():
    rows = [_row(line=0.5, over=-300, under=240), _row(line=1.5, over=-190, under=160), _row(line=2.5, over=120, under=-150)]
    out = _run(rows, min_prob=0.55, max_prob=0.88)
    over = [p for p in out["picks"] if p["side"] == "over" and p["player"] == "Caleb Williams"]
    assert len(over) <= 1
    assert out["picks"] and out["picks"][0]["rungs_in_ladder"] >= 1


def test_default_cap_drops_the_near_certain_rung():
    out = _run([_row(line=0.5, over=-2000, under=900)], min_prob=0.60, max_prob=0.88)
    assert all(p["side"] != "over" for p in out["picks"])
    out = _run([_row(line=0.5, over=-2000, under=900)], min_prob=0.60, max_prob=0.99)
    assert any(p["side"] == "over" for p in out["picks"])


def test_needs_a_fresh_two_sided_price_and_enough_books_and_pregame():
    assert _run([_row(books=("draftkings", "fanatics"))])["picks"] == []  # fewer than 3 books on a prop
    ml._cache.clear()
    assert _run([_row(state="live")])["picks"] == []
    ml._cache.clear()
    assert _run([_row(commence="2026-12-24T18:00:00Z")])["picks"] == []  # kicked off already


def test_dk_fanatics_filter_and_any_book():
    row = _row(books=("betmgm", "fanduel", "bovada", "betrivers"))
    assert _run([row], books="dk_fanatics")["picks"] == []
    ml._cache.clear()
    assert _run([row], books="any")["picks"]  # a leg with no DraftKings/Fanatics price is kept, flagged on the page


def test_history_band_attached():
    pick = _run([_row()])["picks"][0]
    assert pick["history"] is None or {"hit", "n", "roi_pct"} <= set(pick["history"])


def test_page_and_api_and_off_switch(monkeypatch):
    from syndicate.app import app

    client = app.test_client()
    page = client.get("/most-likely")
    assert page.status_code == 200 and b"Parlay builder" in page.data
    api = client.get("/api/most-likely?sport=nfl")
    assert api.status_code == 200 and "picks" in api.get_json()
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY", "off")
    assert client.get("/api/most-likely").get_json() == {"enabled": False, "picks": []}


def test_defaults_are_the_leg_range_and_payload_carries_the_accuracy_table():
    assert (ml.DEFAULT_MIN_PROB, ml.DEFAULT_MAX_PROB) == (0.50, 0.95)
    out = _run([_row()])
    assert out["reliability"] and all(b["n"] >= 100 for b in out["reliability"])
    assert {n["reading"] for n in out["pair_notes"]} <= {"move together", "fight each other", "cannot be told from independent"}


def _soon() -> str:
    """A kickoff that has not happened yet on the REAL clock (record_candidates drops started games using it); a fixed date went stale at its own kickoff."""
    return (datetime.now(timezone.utc) + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_worker_candidate_file_roundtrip_and_off(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_MOST_LIKELY_WORKER", raising=False)
    assert ml.record_candidates([_row(commence=_soon())], sport="nfl", date_str="2026-12-25") == {"enabled": False}  # default off
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY_WORKER", "on")
    res = ml.record_candidates([_row(commence=_soon())], sport="nfl", date_str="2026-12-25")
    assert res["enabled"] and res["candidates"] >= 1
    assert ml._read_candidates("nfl", "2026-12-25")
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY_WORKER", "off")
    assert ml.record_candidates([_row(commence=_soon())], sport="nfl", date_str="2026-12-26") == {"enabled": False}
    assert ml._read_candidates("nfl", "2026-12-26") is None


def test_sheet_source_gives_main_rows_and_estimated_alt_rungs():
    doc = {"generated_at": "2026-12-24T19:00:00Z", "rows": [
        {"event_id": "e1", "player": "A B", "team": "X", "opponent": "Y", "market": "player_points", "line": 20.5, "side": "over",
         "commence_time": "2026-12-26T01:00:00Z", "books_quoting": 3, "book_prices": {"draftkings": -250, "betmgm": -240},
         "projected": 22.0, "check": {"p_market": 0.71, "p_model": 0.60}}],
        "ladders": [{"event_id": "e1", "player": "A B", "team": "X", "opponent": "Y", "market": "player_points", "rungs": [
            {"rung": 14.5, "label": "15+", "main": False, "books": 3, "p_market": 0.9, "prices": {"fanatics": -900}, "best_price": -900,
             "best_book": "fanatics", "hits": 10, "games": 10}]}]}
    got = ml.sheet_candidates(doc, "nba", now=NOW)
    assert len(got) == 2
    main = next(c for c in got if not c["estimated"])
    alt = next(c for c in got if c["estimated"])
    assert main["p"] == 0.71 and main["sim_view"] == "lower" and main["dk_fanatics"]["book"] == "draftkings"
    assert alt["p"] == 0.9 and alt["dk_fanatics"]["book"] == "fanatics" and alt["sim_note"] == "hit 10 of last 10"


def _leg(event, player, p, book="draftkings", market="m", side="over", line=1.5, sport="nfl"):
    return {"sport": sport, "event_id": event, "player": player, "market": market, "side": side, "line": line, "p": p, "our_p": p, "books": 5,
            "matchup": event, "commence_time": KICK, "dk_fanatics": {"book": book, "price": -300, "break_even": 0.75}}


def test_recommend_no_repeats_and_one_leg_per_game_across_games():
    picks = [_leg("g1", "A", .90), _leg("g1", "A", .89, market="m2"), _leg("g1", "B", .88), _leg("g2", "C", .87), _leg("g3", None, .86)]
    multi = ml.recommend(picks, n_games=3)
    legs = multi[0]["legs"]
    assert [x["event_id"] for x in legs] == ["g1", "g2", "g3"]  # one per game, and A is not used twice
    single = ml.recommend([p for p in picks if p["event_id"] == "g1"], n_games=1)
    assert [x["player"] for x in single[0]["legs"]] == ["A", "B"]  # same game allowed, one leg per player


def test_combined_multiplies_and_prices_only_at_one_book():
    one = ml.combined([_leg("g1", "A", .8), _leg("g2", "B", .8)])
    assert one["chance"] == pytest.approx(.64) and one["price"]["book"] == "draftkings" and not one["estimate"]
    mixed = ml.combined([_leg("g1", "A", .8), _leg("g2", "B", .8, book="fanatics")])
    assert mixed["price"] is None
    same = ml.combined([_leg("g1", "A", .8), _leg("g1", "B", .8)])
    assert same["estimate"] and "differ" in same["price"]["note"]
    four = ml.combined([_leg(f"g{i}", f"P{i}", .8) for i in range(4)])
    assert round(four["chance"], 2) == 0.41


def test_live_phase_is_not_built_and_returns_nothing():
    out = ml.most_likely(sports=["nfl"], dates=["D"], phase="live")
    assert out["available"] is False and out["picks"] == []


def test_games_filter_and_game_list():
    ml._cache[("nfl", "D")] = (1e18, _with_our(ml.build_candidates([_row(event="e1"), _row(event="e2", player="Z")], "nfl", now=NOW)))
    out = ml.most_likely(sports=["nfl"], dates=["D"], min_prob=0.55, games=["e2"])
    assert {g["event_id"] for g in out["games"]} == {"e1", "e2"} and {p["event_id"] for p in out["picks"]} == {"e2"}


def _game(h2h_fav, spread_away_line, home="Philadelphia Eagles", away="Houston Texans"):
    """A grid game: sides are away/home, the row line is the AWAY side's number, as on the live grids."""
    def cells(a, h, la=None, lh=None):
        return {b: {"away": {**_cell(a, la), "line": la}, "home": {**_cell(h, lh), "line": lh}} for b in ("draftkings", "fanatics", "betmgm", "fanduel", "bovada")}
    fav_away = h2h_fav == "away"
    base = {"sport": "nfl", "kind": "game", "event_id": "g", "segment": "full", "player_name": None, "home_team": home, "away_team": away,
            "commence_time": KICK, "sides": ["away", "home"], "books": ["draftkings", "fanatics", "betmgm", "fanduel", "bovada"],
            "game": {"state": "pregame", "matchup": f"{away} @ {home}"}}
    ml_row = {**base, "market": "h2h", "line": None, "cells": cells(-300 if fav_away else 240, 240 if fav_away else -300)}
    sp_row = {**base, "market": "spreads", "line": spread_away_line,
              "cells": cells(-110, -110, spread_away_line, -spread_away_line)}
    return [ml_row, sp_row]


@pytest.mark.parametrize("fav", ["away", "home"])
def test_moneyline_favourite_and_spread_favourite_are_the_same_team(fav):
    # away favoured: away line is negative; home favoured: away line positive
    rows = _game(fav, -6.5 if fav == "away" else 6.5)
    cands = ml.build_candidates(rows, "nfl", now=NOW)
    ml_fav = max((c for c in cands if c["market"] == "h2h"), key=lambda c: c["p"])
    sp_fav = next(c for c in cands if c["market"] == "spreads" and c["pick"].split()[-1].startswith("-"))
    team = "Houston Texans" if fav == "away" else "Philadelphia Eagles"
    assert ml_fav["pick"] == f"{team} to win"
    assert sp_fav["pick"].startswith(team)  # the team laying points is the moneyline favourite
    dog = next(c for c in cands if c["market"] == "spreads" and c["pick"].split()[-1].startswith("+"))
    assert not dog["pick"].startswith(team) and dog["pick"].endswith("+6.5")


def test_spread_label_uses_the_cell_line_not_the_convention():
    rows = _game("away", -6.5)
    for r in rows:
        r.pop("line")  # no row line at all: the quote's own line still labels it
    rows[1]["line"] = None
    cands = ml.build_candidates(rows, "nfl", now=NOW)
    assert any(c["pick"] == "Houston Texans -6.5" for c in cands)


def test_a_game_line_is_never_suggested_on_both_sides_and_no_player_twice():
    rows = _game("away", -6.5)
    cands = _with_our(ml.build_candidates(rows, "nfl", now=NOW))
    for c in cands:
        c["history"] = None
    out = ml.recommend(cands, n_games=1)
    for rec in out:
        lines = [leg for leg in rec["legs"] if leg["market"] in ("h2h", "spreads")]
        assert len(lines) <= 1  # a spread and a moneyline in one game largely repeat; both sides never
    both = [c for c in cands if c["market"] == "spreads"]
    assert len(both) == 2 and ml._conflicts(both[0], both[1])  # the two sides of one line conflict


def test_every_leg_shows_book_and_price_age_or_says_it_has_none():
    rows = [_row(books=("betmgm", "fanduel", "bovada", "betrivers"))]
    out = _run(rows, books="any")
    assert out["picks"] and all(p["dk_fanatics"] is None for p in out["picks"])  # kept, flagged by the page, not dropped
    ml._cache.clear()
    leg = _run([_row()], books="any")["picks"][0]
    assert leg["dk_fanatics"]["age_seconds"] == 30.0


def _real_rows_invariant(rows, sport):
    """On real grid rows: each labelled spread leg carries the sign of its own quote line, and per game the moneyline favourite (higher
    chance) is the team laying points on the main spread."""
    cands = ml.build_candidates(rows, sport, now=datetime(2000, 1, 1, tzinfo=timezone.utc))
    by = {}
    for c in cands:
        if c["family"] == "game_main" and c["market"] in ("h2h", "spreads"):
            by.setdefault(c["event_id"], {"h2h": [], "spreads": []})[c["market"]].append(c)
    checked = 0
    for ev, d in by.items():
        if len(d["h2h"]) != 2 or not d["spreads"]:
            continue
        fav = max(d["h2h"], key=lambda c: c["p"])["pick"].replace(" to win", "")
        mains = [c for c in d["spreads"] if c["pick"].split()[-1][0] in "+-"]
        # the spread leg with the smallest |line| nearest a pick'em can flip; use the most negative (the favourite laying most)
        laid = [c for c in mains if c["pick"].rsplit(" ", 1)[1].startswith("-") and abs(float(c["pick"].rsplit(" ", 1)[1])) >= 3]
        if not laid:
            continue
        checked += 1
        assert any(c["pick"].startswith(fav) for c in laid), (ev, fav, [c["pick"] for c in laid][:4])
    return checked


def test_real_rows_if_present():
    import json
    import os

    base = os.environ.get("MOST_LIKELY_REAL_GRIDS")  # directory of fleet grids, optional (not in CI)
    if not base:
        pytest.skip("no real grids")
    n = 0
    for sport in ("nfl", "ncaaf", "nba", "nhl"):
        path = os.path.join(base, f"{sport}.json")
        if os.path.exists(path):
            n += _real_rows_invariant(json.load(open(path))["rows"], sport)
    assert n > 0


def _nba_sheet(values, projected=24.0, p_market=0.52):
    return {"generated_at": "2026-12-24T19:00:00Z", "games": [{"event_id": "e1", "matchup": "A @ B", "commence_time": "2026-12-26T01:00:00Z"}], "rows": [
        {"event_id": "e1", "player": "A B", "team": "X", "opponent": "Y", "market": "player_points", "line": 20.5, "side": "over",
         "commence_time": "2026-12-26T01:00:00Z", "books_quoting": 3, "book_prices": {}, "projected": projected,
         "vs_opponent": {"games": 4, "hits": 3, "same_line": True}, "check": {"p_market": p_market, "p_model": 0.5, "form10": {"values": values}}}]}


def test_our_chance_is_price_free_and_ranks_the_leg():
    strong = ml.sheet_candidates(_nba_sheet([25, 30, 22, 28, 24, 26, 21, 23, 27, 29]), "nba", now=NOW)[0]
    weak = ml.sheet_candidates(_nba_sheet([10, 12, 15, 9, 14, 11, 16, 13, 10, 12], projected=15.0), "nba", now=NOW)[0]
    assert strong["our_p"] > weak["our_p"]
    cheap = ml.sheet_candidates(_nba_sheet([25, 30, 22, 28, 24, 26, 21, 23, 27, 29], p_market=0.30), "nba", now=NOW)[0]
    assert cheap["our_p"] == strong["our_p"]  # the price does not enter our chance


def test_chance_is_the_books_no_vig_price_and_our_data_is_support_only():
    ml._cache[("nfl", "D")] = (1e18, ml.build_candidates([_row(books=("betmgm", "fanduel", "bovada", "betrivers"))], "nfl", now=NOW))
    out = ml.most_likely(sports=["nfl"], dates=["D"], min_prob=0.5)
    pick = out["picks"][0]
    assert pick["our_p"] == pick["p"] and pick["support"] == "none" and "no proven read" in pick["support_note"]


def test_support_labels():
    base = {"p": 0.7}
    assert ml.support_of(dict(base, data_p=0.6))[0] == "against"
    assert ml.support_of(dict(base, data_p=0.76))[0] == "supports"
    assert ml.support_of(dict(base, data_p=0.71))[0] == "neutral"
    assert ml.support_of(dict(base, data_p=None))[0] == "none"


def test_ticket_help_cost_per_leg_weakest_and_swap():
    legs = [_leg("g1", "A", .8), _leg("g2", "B", .7), _leg("g3", "C", .55)]
    spare = _leg("g4", "D", .75)
    h = ml.ticket_help(legs, legs + [spare], n_games=3)
    assert [round(s["chance"], 3) for s in h["cost_per_leg"]] == [0.8, 0.56, 0.308]
    assert h["swap"] and h["swap"]["chance"] == 0.75 and h["swap"]["new_ticket_chance"] == round(.8 * .7 * .75, 4)
    assert h["weakest_chance"] == 0.55


def test_ticket_log_writes_each_ticket_once_and_off_stops_it(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_MOST_LIKELY_TICKET_LOG", raising=False)
    recs = ml.recommend([_leg("g1", "A", .8), _leg("g2", "B", .7), _leg("g3", "C", .6)], n_games=3)
    assert ml.log_tickets(recs, now=NOW) >= 1
    assert ml.log_tickets(recs, now=NOW) == 0  # the same ticket is not written twice
    lines = ml.ticket_log_path("2026-12-25").read_text().splitlines()
    assert json.loads(lines[0])["legs"][0]["our_p"] is not None
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY_TICKET_LOG", "off")
    assert ml.log_tickets(recs, now=NOW) == 0


def test_grader_drops_dnp_and_push_legs_and_grades_the_rest(tmp_path):
    import csv
    import sys

    sys.path.insert(0, "scripts")
    import grade_tickets

    d = tmp_path / "nba_source" / "data" / "processed"
    d.mkdir(parents=True)
    with open(d / "recon_props_2026-12-25.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "game_id", "gameId", "player_id", "player_name", "team_abbr", "pts", "reb", "ast", "threes", "stl", "blk", "tov", "pra", "pr", "pa", "ra", "min", "source"])
        w.writerow(["2026-12-25", "g", "g", 1, "Ann One", "X", 25, 5, 5, 2, 0, 0, 0, 35, 30, 30, 10, 30, "espn"])
        w.writerow(["2026-12-25", "g", "g", 2, "Bob Two", "X", 20, 5, 5, 2, 0, 0, 0, 30, 25, 25, 10, 30, "espn"])
        w.writerow(["2026-12-25", "g", "g", 3, "Cy Three", "Y", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, "espn"])
    mdir = tmp_path / "most_likely"
    mdir.mkdir()
    leg = lambda who, line, price=-110: {"sport": "nba", "player": who, "market": "player_points", "side": "over", "line": line, "price": price,
                                         "commence_time": "2026-12-26T01:00:00Z"}
    t = {"id": "t1", "n_legs": 3, "same_game": True, "our_chance": .4, "market_chance": .3, "legs": [leg("Ann One", 20.5), leg("Bob Two", 20.0), leg("Cy Three", 10.5)]}
    (mdir / "tickets_2026-12-25.jsonl").write_text(json.dumps(t) + "\n")
    out = grade_tickets.grade(str(tmp_path))
    assert out["graded"] == 1 and out["tickets"][0]["hit"] is True and out["tickets"][0]["legs_graded"] == 1  # push and DNP legs dropped


def test_alternate_lines_are_off_unless_switched_on(monkeypatch):
    alt = {"sport": "nba", "family": "prop", "estimated": True, "our_p": 0.9, "p": 0.9, "event_id": "e", "player": "A", "market": "player_points",
           "side": "over", "line": 14.5, "dk_fanatics": None, "state": "pregame", "commence_time": KICK, "matchup": "A @ B"}
    main = dict(alt, estimated=False, line=22.5, our_p=0.55, p=0.52)
    monkeypatch.setattr(ml, "_load_sport", lambda sport, dates: [dict(alt), dict(main)])
    off = ml.most_likely(sports=["nba"], dates=["2026-12-25"], min_prob=0.5)
    on = ml.most_likely(sports=["nba"], dates=["2026-12-25"], min_prob=0.5, alt=True)
    assert [c["line"] for c in off["picks"]] == [22.5] and off["alt"] is False
    assert 14.5 in [c["line"] for c in on["picks"]]


def test_injury_flags_from_latest_snapshot_and_newly_listed(tmp_path, monkeypatch):
    root = tmp_path / "root"
    f = root / "nba_source" / "data" / "raw"
    f.mkdir(parents=True)
    (f / "injuries.csv").write_text("team,player,status,injury,date,source\n"
                                    "NYK,Miles McBride,QUESTIONABLE,Knee,2026-12-23,x\nNYK,Miles McBride,OUT,Knee,2026-12-24,x\n"
                                    "BOS,Jayson Tatum,OUT,Foot,2026-12-23,x\nBOS,Al Horford,DAY-TO-DAY,Rest,2026-12-24,x\n")
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(root))
    ml._INJ_CACHE.update({"t": 0.0, "map": {}})
    got = ml.nba_injury_map()
    assert got["miles mcbride"]["status"] == "Out" and got["miles mcbride"]["newly"] is True
    assert "jayson tatum" not in got  # not in the newest snapshot: no longer listed
    c = [{"sport": "nba", "player": "Miles McBride"}, {"sport": "nfl", "player": "Miles McBride"}]
    ml.attach_injuries(c)
    assert c[0]["injury"]["status"] == "Out" and "injury" not in c[1]
    ml._INJ_CACHE.update({"t": 0.0, "map": {}})


def test_placed_ticket_log_is_capped_and_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "root"))
    monkeypatch.setattr(ml, "PLACED_MAX_PER_DAY", 2)
    t = {"legs": [{"sport": "nba", "player": "A", "market": "m", "side": "over", "line": 1.5, "pick": "A over 1.5", "p": 0.6}], "american_price": "+450", "stake": "10"}
    assert ml.log_placed(t, now=NOW)["ok"] and ml.log_placed(t, now=NOW)["ok"]
    assert ml.log_placed(t, now=NOW)["error"] == "daily limit reached"
    assert ml.log_placed({"legs": []}, now=NOW)["ok"] is False
    files = list((tmp_path / "root").rglob("*"))
    assert all("most_likely" in str(f) for f in files if f.is_file())


def test_placed_endpoint_posts(tmp_path, monkeypatch):
    from flask import Flask
    from syndicate.blueprints.most_likely import most_likely_bp

    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "root"))
    app = Flask(__name__)
    app.register_blueprint(most_likely_bp)
    r = app.test_client().post("/api/most-likely/placed", json={"legs": [{"sport": "nba", "pick": "x", "p": 0.5}]})
    assert r.status_code == 200 and r.get_json()["ok"]


def test_missing_files_show_empty_and_never_read_a_grid(monkeypatch, tmp_path):
    from syndicate.features.shared import book_grid_artifact as bga

    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "root"))
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY_WEB_GRID", "on")  # even with the grid read switched on, a missing file must not be read
    called = []
    monkeypatch.setattr(bga, "read_book_grid_artifact", lambda *a, **k: called.append(a) or {"rows": []})
    out = ml.most_likely(sports=["nba"], dates=["2026-12-25"], min_prob=0.5)
    assert out["picks"] == [] and out["recommendations"] == [] and not called


def test_reasons_use_shared_tags_and_open_link_param():
    from syndicate.features.shared import most_likely as ml
    from syndicate.features.shared.factor_lines import TAGS
    g = ml.reasons_of({"sport": "nba", "data_p": 0.6, "injury": {"status": "Out"}})
    tags = {x["tag"] for grp in g for x in grp["lines"]}
    assert tags and tags <= set(TAGS) and tags == {"no effect beyond the line"}
    assert any(x["angle"] == "injuries" and x["on"] for grp in g for x in grp["lines"])
    assert not any(x["angle"] == "injuries" and x["on"] for grp in ml.reasons_of({"sport": "nba"}) for x in grp["lines"])
    html = open(ml.__file__.replace("features/shared/most_likely.py", "templates/most_likely.html")).read()
    assert "event_id" in html and "/scenario?sport=" in html


def test_refresh_script_writes_candidates_skips_when_fresh_or_low_memory(tmp_path, monkeypatch):
    import importlib.util, json, pathlib
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    spec = importlib.util.spec_from_file_location("rmc", pathlib.Path(__file__).resolve().parents[1] / "scripts" / "refresh_most_likely_candidates.py")
    rmc = importlib.util.module_from_spec(spec); spec.loader.exec_module(rmc)
    from syndicate.features.shared import most_likely as ml
    assert rmc.run_one("nba", "2026-12-26")["skipped"] == "no grid"
    gp = tmp_path / "nba_source" / "data" / "book_grid"; gp.mkdir(parents=True)
    (gp / "book_grid_2026-12-26.json").write_text(json.dumps({"rows": []}))
    assert "low memory" in rmc.run_one("nba", "2026-12-26", min_free_mb=1e12)["skipped"]
    out = rmc.run_one("nba", "2026-12-26", min_free_mb=0)
    assert out["candidates"] == 0 and "peak_mb" in out
    assert ml.candidates_path("nba", "2026-12-26").exists() and not list((tmp_path / "most_likely").glob("*.tmp"))
    assert "newer" in rmc.run_one("nba", "2026-12-26", min_free_mb=0)["skipped"]


def test_data_sources_report_stale_and_missing():
    from syndicate.features.shared import most_likely as ml
    ml._sources.clear()
    r = ml.data_sources(["nba"], ["2026-12-26"])
    assert r[0]["source"] == "none" and r[0]["stale"]
    ml._sources[("nba", "2026-12-26")] = {"source": "candidate file", "as_of": "2000-01-01T00:00:00+00:00"}
    assert ml.data_sources(["nba"], ["2026-12-26"])[0]["stale"]
    ml._sources.clear()


def test_qb_stack_raises_joint_and_nba_stays_independent():
    from syndicate.features.shared import most_likely as ml
    def leg(sport, market, player, p, team="KC", ev="1"):
        return {"sport": sport, "event_id": ev, "market": market, "player": player, "side": "over", "line": 1, "team": team,
                "our_p": p, "p": p, "pick": f"{player} over", "dk_fanatics": None}
    qb = leg("nfl", "Passing Yards", "QB", 0.55)
    wr = leg("nfl", "Receiving Yards", "WR", 0.55)
    c = ml.combined([qb, wr])
    assert c["stacks"] and c["chance"] > 0.55 * 0.55 + 0.03
    assert abs(ml.joint_two(0.5, 0.5, 0.0) - 0.25) < 1e-3
    other = dict(wr, team="BUF")
    assert not ml.combined([qb, other])["stacks"]
    a, b = leg("nba", "player_points", "A", 0.55), leg("nba", "player_assists", "B", 0.55)
    c2 = ml.combined([a, b])
    assert not c2["stacks"] and abs(c2["chance"] - 0.3025) < 1e-3


def test_scoreboard_is_read_only_and_optional(monkeypatch, tmp_path):
    from syndicate.features.shared import most_likely as ml
    monkeypatch.setattr(ml, "SCOREBOARD_PATH", tmp_path / "none.json")
    monkeypatch.setattr(ml, "_scoreboard", None)
    assert ml.scoreboard() == {}
    (tmp_path / "sb.json").write_text('{"rows": [], "legs": 0}')
    monkeypatch.setattr(ml, "SCOREBOARD_PATH", tmp_path / "sb.json")
    monkeypatch.setattr(ml, "_scoreboard", None)
    assert ml.scoreboard()["legs"] == 0


def test_boost_break_even_price_is_before_the_boost():
    # chance 31.8%, 25% boost: fair +214; the lowest price worth taking BEFORE the boost is fair profit / 1.25 = +172, not +272
    d = ml.boost_break_even_decimal(0.318, 0.25)
    assert ml.decimal_to_american_str(d) == "+172"
    # boosted at that price the ticket pays exactly 1/chance
    assert abs(ml.boosted_decimal(d, 0.25) - 1 / 0.318) < 1e-9
    # worked cases: (b) 28.6% -> +200, (c) 23.4% -> +262, (d) 26.7% -> +220
    assert ml.decimal_to_american_str(ml.boost_break_even_decimal(0.286, 0.25)) == "+200"
    assert ml.decimal_to_american_str(ml.boost_break_even_decimal(0.234, 0.25)) == "+262"
    assert ml.decimal_to_american_str(ml.boost_break_even_decimal(0.267, 0.25)) == "+220"
    # a +110 ticket boosted 25% shows +138
    assert ml.decimal_to_american_str(ml.boosted_decimal(2.10, 0.25)) == "+138"


def test_out_needs_two_sources_and_ignores_core_roster_flag():
    r = ml.resolve_out({"espn_injuries": {"Kaleb Johnson", "Jager Burton"}, "packers_report": {"Kaleb Johnson"},
                        "espn_core_roster_didNotPlay": {"Colston Loveland", "Kaleb Johnson"}})
    assert r[ml._player_key("Kaleb Johnson")] == "out"
    assert r[ml._player_key("Jager Burton")] == "unconfirmed"
    assert ml._player_key("Colston Loveland") not in r


def test_spread_candidate_line_is_the_picks_own_and_the_reader_agrees_with_old_and_new_files():
    from syndicate.features.scenario import ticket_sources as TS
    row = {"market": "spreads", "line": -9.5, "home_team": "Indianapolis Colts", "away_team": "Cincinnati Bengals", "sides": ["away", "home"]}
    assert ml._side_line(row, "away") == -9.5 and ml._side_line(row, "home") == 9.5
    new = [{"market": "spreads", "side": s, "line": ml._side_line(row, s), "pick": ml._pick_label(row, s), "matchup": "Cincinnati Bengals @ Indianapolis Colts", "event_id": "e"} for s in ("away", "home")]
    old = [dict(c, line=-9.5) for c in new]          # files written before the fix: the away number on both sides
    for cands in (new, old):
        offers = TS.offers_for({"event_id": "e", "home": "Indianapolis Colts", "away": "Cincinnati Bengals"}, cands)
        got = {o["side"]: o["line"] for o in offers if o["kind"] == "spread"}
        assert got == {"away": -9.5, "home": 9.5}
    assert [c["line"] for c in new] == [-9.5, 9.5]

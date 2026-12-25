"""Most Likely (display only): ranking by chance, honest price columns, ladder dedupe, sim as cross-check only, off switch."""
from __future__ import annotations

from datetime import datetime, timezone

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
def _clear():
    ml._cache.clear()
    yield
    ml._cache.clear()


def _run(rows, **kw):
    ml._cache[("nfl", "D")] = (1e18, ml.build_candidates(rows, "nfl", now=NOW))
    kw.setdefault("min_prob", 0.55)
    return ml.most_likely(sports=["nfl"], dates=["D"], **kw)


def test_ranked_by_chance_with_break_even_and_gap():
    out = _run([_row(over=-190, under=160), _row(player="B", over=-260, under=210, event="e2")])
    picks = out["picks"]
    assert [p["pick"] for p in picks][0].startswith("B over")
    assert picks[0]["p"] > picks[1]["p"]
    top = picks[0]
    assert top["dk_fanatics"]["break_even"] == pytest.approx(260 / 360, abs=1e-3)
    assert top["gap_pts"] < 0  # the books' margin: the chance is below what the price needs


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
    assert _run([row])["picks"] == []
    ml._cache.clear()
    assert _run([row], books="any")["picks"]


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
    assert (ml.DEFAULT_MIN_PROB, ml.DEFAULT_MAX_PROB) == (0.70, 0.95)
    out = _run([_row()])
    assert out["reliability"] and all(b["n"] >= 100 for b in out["reliability"])
    assert {n["reading"] for n in out["pair_notes"]} <= {"move together", "fight each other", "cannot be told from independent"}


def test_worker_candidate_file_roundtrip_and_off(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("SYNDICATE_MOST_LIKELY_WORKER", raising=False)
    assert ml.record_candidates([_row()], sport="nfl", date_str="2026-12-25") == {"enabled": False}  # default off
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY_WORKER", "on")
    res = ml.record_candidates([_row()], sport="nfl", date_str="2026-12-25")
    assert res["enabled"] and res["candidates"] >= 1
    assert ml._read_candidates("nfl", "2026-12-25")
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY_WORKER", "off")
    assert ml.record_candidates([_row()], sport="nfl", date_str="2026-12-26") == {"enabled": False}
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
    return {"sport": sport, "event_id": event, "player": player, "market": market, "side": side, "line": line, "p": p, "books": 5,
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
    ml._cache[("nfl", "D")] = (1e18, ml.build_candidates([_row(event="e1"), _row(event="e2", player="Z")], "nfl", now=NOW))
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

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
    assert page.status_code == 200 and b"Most likely to hit" in page.data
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
    res = ml.record_candidates([_row()], sport="nfl", date_str="2026-12-25")
    assert res["enabled"] and res["candidates"] >= 1
    assert ml._read_candidates("nfl", "2026-12-25")
    monkeypatch.setenv("SYNDICATE_MOST_LIKELY", "off")
    assert ml.record_candidates([_row()], sport="nfl", date_str="2026-12-26") == {"enabled": False}
    assert ml._read_candidates("nfl", "2026-12-26") is None

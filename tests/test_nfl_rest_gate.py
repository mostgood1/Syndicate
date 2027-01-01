"""NFL rest gate: display only, default off. Starters out on two sources label a game and withhold the model cross-check; never a number, price or rank."""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from syndicate.features.nfl import rest_gate as rg
from syndicate.features.shared import most_likely as ml

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_nfl_rest_context", ROOT / "scripts" / "build_nfl_rest_context.py")
brc = importlib.util.module_from_spec(spec)
sys.modules["build_nfl_rest_context"] = brc
spec.loader.exec_module(brc)

STARTERS = {"a one", "b two", "c three", "d four", "e five"}


def _inj(name, status="Out", confirmed=True, **kw):
    x = {"name": name.title(), "pos": "WR", "status": status, "list": "report", "confirmed": confirmed, "nflverse": status, "espn": status}
    x.update(kw)
    return x


def test_off_by_default_and_env_parse():
    assert rg.enabled({}) is False
    assert rg.enabled({rg.ENV: "0"}) is False
    assert rg.enabled({rg.ENV: "on"}) is True and rg.enabled({rg.ENV: "1"}) is True


def test_only_usual_starters_on_two_sources_count():
    entry = {"injuries": [
        _inj("A One"), _inj("B Two", "Doubtful"),
        _inj("C Three", confirmed=False),                              # one source only
        _inj("Z Bench"),                                               # not a usual starter
        _inj("D Four", "Questionable"),                                # questionable alone is not down
        _inj("E Five", "Questionable", inactive=True),                 # ESPN inactive + report lists him: down
        _inj("A One", active_per_inactives=True),                      # duplicate, and the inactive list says he plays
    ]}
    assert rg.unavailable_starters(entry, STARTERS) == ["a one", "b two", "e five"]
    entry["injuries"][0]["active_per_inactives"] = True
    assert "a one" not in rg.unavailable_starters(entry, STARTERS)


def test_threshold_and_locked_top_seed():
    four = {"injuries": [_inj(n) for n in ("A One", "B Two", "C Three", "D Four")]}
    three = {"injuries": [_inj(n) for n in ("A One", "B Two", "C Three")]}
    ctx = {"starters": sorted(STARTERS), "motivation": "alive"}
    assert rg.assess_team(four, ctx)["level"] == "confirmed"
    assert rg.assess_team(three, ctx)["level"] == "none"
    assert rg.assess_team(three, {**ctx, "motivation": "top_seed_locked"})["level"] == "likely"
    assert rg.assess_team(four, {**ctx, "motivation": "top_seed_locked"})["level"] == "confirmed"      # confirmed outranks likely
    assert rg.assess_team(None, None)["level"] == "none"                                                 # missing inputs never flag


def _cand(matchup="GB @ CHI", sim_view="lower"):
    return {"matchup": matchup, "p": 0.55, "p_market": 0.5, "sim_view": sim_view, "sim_note": "old note", "pick": "Over", "books": 5}


def _status(team_inj):
    return {"built": "2027-01-01T17:00Z", "abbr_map": {}, "games": {"GB @ CHI": {"teams": {"GB": {"injuries": team_inj}, "CHI": {"injuries": []}}}}}


def test_apply_flags_and_never_touches_numbers():
    ctx = {"teams": {"GB": {"starters": sorted(STARTERS), "motivation": "alive"}, "CHI": {"starters": [], "motivation": "top_seed_locked"}}}
    doc = _status([_inj(n) for n in ("A One", "B Two", "C Three", "D Four")])
    cs = [_cand(), _cand("SEA @ CAR")]
    before = json.loads(json.dumps(cs))
    n = rg.apply_to_candidates(cs, status_doc=doc, ctx=ctx, away_home_of=lambda c: tuple(c["matchup"].split(" @ ")))
    assert n == 1 and cs[1] == before[1]                                      # other game untouched
    assert cs[0]["rest_gate"]["level"] == "confirmed" and cs[0]["sim_view"] is None and "Starters resting" in cs[0]["sim_note"]
    for k in ("p", "p_market", "pick", "books"):
        assert cs[0][k] == before[0][k]
    # likely only: a note, the cross-check stays
    ctx2 = {"teams": {"GB": {"starters": [], "motivation": "alive"}, "CHI": {"starters": [], "motivation": "top_seed_locked"}}}
    c2 = [_cand()]
    rg.apply_to_candidates(c2, status_doc=_status([]), ctx=ctx2, away_home_of=lambda c: ("GB", "CHI"))
    assert c2[0]["rest_gate"]["level"] == "likely" and c2[0]["sim_view"] == "lower" and c2[0]["sim_note"] == "old note"
    assert rg.apply_to_candidates([_cand()], status_doc=None, ctx=ctx2, away_home_of=lambda c: ("GB", "CHI")) == 0


def _grid_row():
    cell = lambda pr: {"price": pr, "line": 1.5, "seen_age_seconds": 30.0, "stale": False}
    books = ("draftkings", "fanatics", "betmgm", "fanduel")
    return {"sport": "nfl", "kind": "prop", "event_id": "e1", "market": "Passing TDs", "player_name": "Caleb Williams", "line": 1.5,
            "home_team": "Chicago Bears", "away_team": "Green Bay Packers", "commence_time": "2099-12-25T18:00:00Z", "sides": ["over", "under"],
            "books": list(books), "cells": {b: {"over": cell(-190), "under": cell(160)} for b in books},
            "game": {"state": "pregame", "matchup": "GB @ CHI"}}


def test_seam_is_byte_identical_when_off_and_only_adds_a_label_when_on(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    now = datetime(2026, 12, 25, 1, 0, tzinfo=timezone.utc)
    monkeypatch.delenv(rg.ENV, raising=False)
    ml._cache.clear()
    off = ml.build_candidates([_grid_row()], "nfl", now=now)
    scen = tmp_path / "scenario"
    scen.mkdir(parents=True)
    fresh = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    (scen / "nfl_status.json").write_text(json.dumps({**_status([_inj(n) for n in ("A One", "B Two", "C Three", "D Four")]), "built": fresh}))
    (scen / "nfl_rest_context.json").write_text(json.dumps({"built": fresh, "teams": {"GB": {"starters": sorted(STARTERS), "motivation": "alive"}}}))
    assert ml.build_candidates([_grid_row()], "nfl", now=now) == off                 # env absent: files on disk change nothing
    monkeypatch.setenv(rg.ENV, "1")
    on = ml.build_candidates([_grid_row()], "nfl", now=now)
    assert len(on) == len(off) and all("rest_gate" in c for c in on)
    for a, b in zip(off, on):
        assert {k: v for k, v in b.items() if k not in ("rest_gate", "sim_view", "sim_note")} == {k: v for k, v in a.items() if k not in ("sim_view", "sim_note")}
    assert ml.build_candidates([_grid_row()], "nba", now=now) == ml.build_candidates([_grid_row()], "nba", now=now)  # other sports never read it


def test_usual_starters_rule():
    rows = []
    for wk in (1, 2, 3):
        rows += [{"game_type": "REG", "week": wk, "player": "Reg Starter", "team": "KC", "offense_pct": 0.9, "defense_pct": 0.0},
                 {"game_type": "REG", "week": wk, "player": "Was Hurt Jr.", "team": "KC", "offense_pct": 0.8 if wk < 3 else 0.0, "defense_pct": 0.0},
                 {"game_type": "REG", "week": wk, "player": "Bench Guy", "team": "KC", "offense_pct": 0.2, "defense_pct": 0.0}]
    assert brc.usual_starters(rows, "KC", 4) == ["reg starter"]                      # hurt last game: not a usual starter; bench never was
    assert brc.usual_starters(rows, "KC", 1) == []


def test_motivation_classes():
    afc = sorted(brc.AFC)
    nfc = ["ARI", "ATL", "CAR", "CHI", "DAL", "DET", "GB", "LA", "MIN", "NO", "NYG", "PHI", "SF", "SEA", "TB", "WAS"]
    wins = {t: 3 for t in afc + nfc}
    wins["KC"], wins["MIA"], wins["DET"] = 15, 0, 15
    games = []
    for t, w in wins.items():
        games += [{"week": k + 1, "home_team": t, "away_team": "ZZZ", "home_score": 10, "away_score": 3} for k in range(w)]
        games += [{"week": 17 + k, "home_team": t, "away_team": "ZZZ", "home_score": "", "away_score": ""} for k in range(2)]
    mot = brc.motivation(games, week=17)
    assert mot["KC"] == "top_seed_locked" and mot["DET"] == "top_seed_locked"
    assert mot["MIA"] == "eliminated"
    assert mot["BAL"] == "alive"
    assert set(mot.values()) <= {"eliminated", "top_seed_locked", "clinched_berth", "alive"}

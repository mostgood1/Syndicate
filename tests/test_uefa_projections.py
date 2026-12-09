"""Display-only UEFA projections (lane uefa-display-sims): off is a no-op, the maths, the card, the grader, and
the guarantee that nothing which prices, ranks or bets reads the projection files."""
from __future__ import annotations

import json
import math
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from syndicate.features.soccer import cards, uefa_projections as up  # noqa: E402

RATINGS = {
    "as_of": "2026-12-08", "generated_at": "2026-12-08T12:00:00+00:00",
    "mu": 0.1, "eta": 0.3, "beta": 1.7, "offsets": {}, "prior": {"A": -0.6, "D": -0.5},
    "clubs": [
        {"team_id": "1", "name": "Arsenal", "aliases": [], "kind": "in_scope", "A": 0.5, "D": 0.4},
        {"team_id": "2", "name": "Real Madrid", "aliases": ["Real Madrid CF"], "kind": "in_scope", "A": 0.45, "D": 0.3},
        {"team_id": "3", "name": "FC Bayern Munich", "aliases": [], "kind": "in_scope", "A": 0.6, "D": 0.35},
    ],
}
FIXTURE = {"event_id": "999", "date": "2026-12-09T20:00Z", "home_team": "Arsenal", "away_team": "Real Madrid",
           "status_state": "pre", "week": 6}


@pytest.fixture
def source_root(tmp_path, monkeypatch):
    model = tmp_path / up.MODEL_DIRNAME
    model.mkdir()
    (model / up.RATINGS_LATEST).write_text(json.dumps(RATINGS), encoding="utf-8")
    from syndicate.features.soccer import sources
    monkeypatch.setattr(sources, "_source_roots", lambda: [tmp_path])
    up._READ_CACHE.clear()
    return tmp_path


def _write_projection(root: Path) -> None:
    table = up.RatingsTable.load(root)
    payload = up.build_payload("ucl", "2026-12-09", [FIXTURE], table, generated_at="x")
    path = up.projection_path(root, "ucl", "2026-12-09")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(payload), encoding="utf-8")


# --------------------------------------------------------------------------- switch


def test_switch_absent_is_off(monkeypatch):
    monkeypatch.delenv(up.UEFA_PROJECTIONS_ENV, raising=False)
    assert up.uefa_projections_enabled() is False
    for value in ("0", "false", "off", "", "maybe"):
        monkeypatch.setenv(up.UEFA_PROJECTIONS_ENV, value)
        assert up.uefa_projections_enabled() is False
    monkeypatch.setenv(up.UEFA_PROJECTIONS_ENV, "1")
    assert up.uefa_projections_enabled() is True


def test_off_card_is_unchanged_even_with_a_file(source_root, monkeypatch):
    _write_projection(source_root)
    monkeypatch.delenv(up.UEFA_PROJECTIONS_ENV, raising=False)
    before = cards._unsimulated_game(dict(FIXTURE), league="ucl", week=6, season=2026)
    after = json.loads(json.dumps(before))
    cards._apply_uefa_projection(after, dict(FIXTURE), league="ucl")
    assert after == json.loads(json.dumps(before))
    assert before["panels"][0]["eyebrow"] == "No model for this competition"


def test_off_adds_no_refresh_step(monkeypatch):
    import argparse
    import refresh_odds_sources as ros
    monkeypatch.delenv(up.UEFA_PROJECTIONS_ENV, raising=False)
    monkeypatch.setattr(ros, "_soccer_live_scope", lambda date: {})
    args = argparse.Namespace(date="2026-12-08", soccer_leagues="ucl", soccer_date="", phase="pregame")
    names_off = [s.name for s in ros._build_soccer_steps(args)]
    assert "soccer_uefa_display_model" not in names_off
    monkeypatch.setenv(up.UEFA_PROJECTIONS_ENV, "1")
    names_on = [s.name for s in ros._build_soccer_steps(args)]
    assert names_on.count("soccer_uefa_display_model") == 1
    assert [n for n in names_on if n != "soccer_uefa_display_model"] == names_off


@pytest.mark.parametrize("script", ["build_uefa_projections.py", "grade_uefa_projections.py", "run_uefa_model_refresh.py"])
def test_scripts_are_noops_when_off(script, monkeypatch, capsys, tmp_path):
    import importlib
    monkeypatch.delenv(up.UEFA_PROJECTIONS_ENV, raising=False)
    module = importlib.import_module(script[:-3])
    assert module.main(["--source-root", str(tmp_path)]) == 0
    assert "_OFF" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []


# --------------------------------------------------------------------------- model


def test_project_rates_sums_and_matches_poisson():
    out = up.project_rates(1.6, 1.1)
    wp = out["win_probability"]
    assert abs(wp["home"] + wp["draw"] + wp["away"] - 1.0) < 1e-3
    assert wp["home"] > wp["away"]
    p0 = math.exp(-2.7)
    assert abs(out["totals"]["over_0.5"] - (1 - p0)) < 1e-3
    btts = (1 - math.exp(-1.6)) * (1 - math.exp(-1.1))
    assert abs(out["btts_yes"] - btts) < 1e-3


def test_rates_formula_and_neutral():
    h, a = up.rates((0.5, 0.4), (0.45, 0.3), mu=0.1, eta=0.3)
    assert abs(h - math.exp(0.1 + 0.3 + 0.5 - 0.3)) < 1e-12
    assert abs(a - math.exp(0.1 + 0.45 - 0.4)) < 1e-12
    hn, _ = up.rates((0.5, 0.4), (0.45, 0.3), mu=0.1, eta=0.3, neutral=True)
    assert abs(hn - math.exp(0.1 + 0.5 - 0.3)) < 1e-12


def test_ratings_name_matching_and_prior(source_root):
    table = up.RatingsTable.load(source_root)
    assert table.side("Real Madrid CF")[1] == "in_scope"
    assert table.side("Bayern Munich")[1] == "in_scope"  # unique containment
    assert table.side("Nobody FC") == ((-0.6, -0.5), "prior_unmatched")
    payload = up.build_payload("ucl", "2026-12-09", [dict(FIXTURE, away_team="Nobody FC")], table, generated_at="x")
    assert payload["unmatched_clubs"] == ["Nobody FC"]
    assert payload["display_only"] is True and payload["priced"] is False and payload["edge"] == "withheld"


# --------------------------------------------------------------------------- card


def test_on_card_shows_projection_and_stays_a_placeholder(source_root, monkeypatch):
    _write_projection(source_root)
    monkeypatch.setenv(up.UEFA_PROJECTIONS_ENV, "1")
    game = cards._unsimulated_game(dict(FIXTURE), league="ucl", week=6, season=2026)
    tiles_before = json.loads(json.dumps(game["market_tiles"]))
    cards._apply_uefa_projection(game, dict(FIXTURE), league="ucl")
    # The marker that keeps a card off the Layer 2 board and every candidate path is still set,
    # and nothing priced was added.
    assert game["is_unsimulated_placeholder"] is True
    assert game["market_tiles"] == tiles_before
    assert game["display_projection"]["priced"] is False and game["display_projection"]["edge"] == "withheld"
    assert {m["label"]: m["value"] for m in game["metrics"]}["Home win"].endswith("%")
    eyebrows = [p["eyebrow"] for p in game["panels"]]
    assert "No model for this competition" not in eyebrows
    assert "Model projection (display only)" in eyebrows
    assert "Not priced or bet" in game["summary"]


def test_card_projection_tries_the_central_slate_day(source_root, monkeypatch):
    _write_projection(source_root)  # filed under 2026-12-09
    monkeypatch.setenv(up.UEFA_PROJECTIONS_ENV, "1")
    # A 01:00Z kickoff on the 10th is the 9th in Central.
    assert up.card_projection("ucl", "2026-12-10T01:00Z", "999", source_root=source_root) is not None
    assert up.card_projection("ucl", "2026-12-09T20:00Z", "nope", source_root=source_root) is None


def test_domestic_league_card_is_never_touched(source_root, monkeypatch):
    monkeypatch.setenv(up.UEFA_PROJECTIONS_ENV, "1")
    game = {"panels": [], "metrics": []}
    cards._apply_uefa_projection(game, dict(FIXTURE), league="epl")
    assert game == {"panels": [], "metrics": []}


# --------------------------------------------------------------------------- nothing that bets reads it

#: The only modules allowed to name the projection files or import the module. A new reader must be added here
#: on purpose, and must not be a pricing, board, Kalshi/Polymarket, execution or recommendations module.
ALLOWED_READERS = {
    "syndicate/features/soccer/uefa_projections.py",
    "syndicate/features/soccer/cards.py",
    "scripts/build_uefa_projections.py",
    "scripts/build_uefa_ratings.py",
    "scripts/grade_uefa_projections.py",
    "scripts/run_uefa_model_refresh.py",
    "scripts/refresh_odds_sources.py",
    # The board chip's display-only fallback (2026-12-09, board owner yes): behind its own default-off key, the
    # block is labelled uefa_display / display_only / priced False; nothing that prices reads chip intervals.
    "syndicate/features/shared/game_chip_intervals.py",
    # The live poller's display-only live projection (2026-12-09): behind SYNDICATE_SOCCER_UEFA_LIVE_PROJECTIONS, it
    # writes the key `uefa_live_projection`, never the priced `projection` (tests/test_uefa_live_projections.py).
    "scripts/poll_soccer_live_state.py",
    # The hot-artifact allowlist: it names the paths so the mirror can carry them; it reads no content.
    "syndicate/features/shared/artifact_publisher.py",
}
PATTERN = re.compile(r"uefa_projections|uefa_model|api/projections|PROJECTIONS_DIRNAME")


def test_no_pricing_or_betting_module_reads_the_projections():
    offenders = []
    for base in ("syndicate", "pipeline", "scripts"):
        for path in (ROOT / base).rglob("*.py"):
            rel = path.relative_to(ROOT).as_posix()
            if rel in ALLOWED_READERS:
                continue
            if PATTERN.search(path.read_text(encoding="utf-8", errors="ignore")):
                offenders.append(rel)
    assert offenders == []


def test_refresh_odds_sources_only_launches_the_step():
    text = (ROOT / "scripts" / "refresh_odds_sources.py").read_text(encoding="utf-8")
    uses = [line.strip() for line in text.splitlines() if PATTERN.search(line)]
    allowed = ("import", "run_uefa_model_refresh", "soccer_uefa_projections_enabled()")
    assert all(any(a in u for a in allowed) or u.startswith("#") for u in uses), uses


# --------------------------------------------------------------------------- grader


def test_grader_scores_model_and_close(source_root, tmp_path):
    import grade_uefa_projections as g
    table = up.RatingsTable.load(source_root)
    match = up.build_payload("ucl", "2026-12-09", [FIXTURE], table, generated_at="x")["matches"][0]
    close = {"home": 0.43, "draw": 0.26, "away": 0.31, "over_2.5": 0.6}
    rows = {r["cell"]: r for r in g.score_match(match, (2, 1), close)}
    assert rows["1x2"]["y"] == "home"
    assert abs(rows["1x2"]["close_log_loss"] + math.log(0.43)) < 1e-9
    assert rows["over_2.5"]["y"] == 1.0 and "close_brier" in rows["over_2.5"]
    assert "close_log_loss" not in rows["over_1.5"]
    summary = g.summarise([{"league": "ucl", "cells": list(rows.values())}] * 3)
    assert summary["ucl"]["1x2"]["n"] == 3 and summary["all"]["1x2"]["n_with_close"] == 3


def test_grader_reads_the_last_pregame_close(tmp_path):
    import grade_uefa_projections as g
    pop = tmp_path / "pop"
    pop.mkdir()
    base = {"kind": "game", "gs": "pregame", "ht": "Arsenal", "at": "Real Madrid", "ct": "2026-12-09T20:00:00Z"}
    rows = []
    for t, fps in (("2026-12-08T10:00:00Z", (0.5, 0.25, 0.25)), ("2026-12-09T19:50:00Z", (0.44, 0.26, 0.30)),
                   ("2026-12-09T20:30:00Z", (0.9, 0.05, 0.05))):
        for side, fp in zip(("home", "draw", "away"), fps):
            rows.append(dict(base, k=f"abc|h2h||full|{side}|", fp=fp, t=t))
    rows.append(dict(base, k="abc|totals||full|over|2.5", fp=0.62, t="2026-12-09T19:50:00Z"))
    rows.append(dict(base, k="abc|totals||full|under|2.5", fp=0.38, t="2026-12-09T19:50:00Z"))
    (pop / "2026-12-09__soccer__part000.jsonl").write_text(
        "\n".join(json.dumps(r, separators=(",", ":")) for r in rows), encoding="utf-8")
    closes = g.market_closes(pop, ["2026-12-09"])
    close = closes[("arsenal", "real madrid", "2026-12-09")]
    assert abs(close["home"] - 0.44) < 1e-9 and abs(sum(close[k] for k in ("home", "draw", "away")) - 1) < 1e-9
    assert abs(close["over_2.5"] - 0.62) < 1e-9

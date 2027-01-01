"""The /nba page shows OUR projection, never the book's line passed off as the sim (2026-12-31, "one brain").

The bug: `sim.score` falls back to a score worked out from the book's total and spread when the sim payload has none
(NBA's `cards_sim_detail` carries no `score`), so a card showed "Sim score 108.8 - 99.8" for a -9 / 208.5 game. Held here:
`sim_display` is the shared smart-sim projection, or "No projection yet", and its numbers are never the line-implied
ones; `sim.score` and `betting` are unchanged because other code reads them.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from syndicate.features.nba import cards

DAY = "2026-12-31"
ROW = {
    "visitor_team": "San Antonio Spurs", "home_team": "Charlotte Hornets", "away_tri": "SAS", "home_tri": "CHA",
    "commence_time": "2026-12-31T18:10:00Z", "game_id": "g1", "home_spread": "9.0", "away_spread": "-9.0", "total": "208.5",
    "home_ml": "306", "away_ml": "-306", "pred_margin": "-6.95", "pred_total": "208.73",
}


class _Index:
    def __init__(self, entry):
        self._entry = entry

    def lookup(self, home, away, commence_time=None):
        return self._entry


def _entry(total_home=101.0, total_away=108.1, p=0.69):
    dist = {"segments": {"full": {"home_mean": total_home, "away_mean": total_away}}}
    return SimpleNamespace(dist=dist, p_home_win=p, sim_draws=500)


def _card(monkeypatch, index, row=None, props=None):
    cards._display_cache.clear()
    monkeypatch.setattr(cards, "_projection_index", lambda d: index)
    if props is not None:
        monkeypatch.setattr(cards, "_props_fallback_index", lambda d: props)
    return cards._game_from_row(dict(row or ROW), idx=1, selected_date=DAY, rec_index={}, sim_index={}, props_index={})


def test_real_projection_is_shown_and_matches_the_shared_source(monkeypatch):
    card = _card(monkeypatch, _Index(_entry()))
    sd = card["sim_display"]
    assert sd["available"] is True and sd["source"] == "smart_sim"
    assert round(sd["total_mean"], 1) == 209.1 and round(sd["margin_mean"], 1) == -7.1
    assert round(sd["home_mean"], 1) == 101.0 and round(sd["away_mean"], 1) == 108.1
    assert sd["p_home_win"] == 0.69 and round(sd["p_away_win"], 2) == 0.31


def test_no_projection_says_so_and_never_fills_from_the_line(monkeypatch):
    for index in (None, _Index(None), _Index(SimpleNamespace(dist=None, p_home_win=None, sim_draws=None))):
        card = _card(monkeypatch, index)
        sd = card["sim_display"]
        assert sd["available"] is False and sd["label"] == "No projection yet"
        for key in ("away_mean", "home_mean", "total_mean", "margin_mean", "p_home_win", "p_away_win"):
            assert sd[key] is None, (key, sd)


def test_a_sim_number_equal_to_the_line_implied_score_fails(monkeypatch):
    """The guard: with no sim payload the old fallback puts the market in `sim.score`; the DISPLAY block must not."""
    card = _card(monkeypatch, None)
    fallback = card["sim"]["score"]
    assert fallback["total_mean"] == 208.5 and fallback["home_mean"] == 99.75  # the fallback exists, as before
    shown = card["sim_display"]
    line_implied = {fallback["away_mean"], fallback["home_mean"], fallback["total_mean"], fallback["margin_mean"]}
    assert not ({shown["away_mean"], shown["home_mean"], shown["total_mean"], shown["margin_mean"]} & line_implied)
    # and with a real projection whose numbers differ from the line, none of them is the line either
    real = _card(monkeypatch, _Index(_entry()))["sim_display"]
    assert real["total_mean"] != 208.5 and real["margin_mean"] != -9.0


def test_betting_and_sim_score_are_unchanged(monkeypatch):
    on = _card(monkeypatch, _Index(_entry()))
    off = _card(monkeypatch, None)
    assert on["betting"] == off["betting"] and on["sim"]["score"] == off["sim"]["score"]
    assert on["betting"]["home_spread_ev"] == 0.0  # hard-coded zero; the page is told it is not an EV
    assert on["sim_display"]["ev_available"] is False


def test_props_fall_back_to_top_by_game_for_a_game_not_yet_started(monkeypatch):
    props = {("CHA", "SAS"): {"prop_recommendations": {"away": [{"player": "Naz Reid"}], "home": []}}}
    future = dict(ROW, commence_time="2099-01-01T00:00:00Z")
    card = _card(monkeypatch, None, row=future, props=props)
    assert card["prop_recommendations"]["away"] == [{"player": "Naz Reid"}] and card["props_source"] == "top_by_game"
    started = dict(ROW, commence_time="2020-01-01T00:00:00Z", in_progress="1")
    assert _card(monkeypatch, None, row=started, props=props)["prop_recommendations"] == {"away": [], "home": []}


def test_top_by_game_rows_become_prop_recommendations(monkeypatch, tmp_path):
    payload = {"data": [
        {"game_key": "SAS@CHA", "player": "Naz Reid", "team_tricode": "SAS", "opponent": "CHA", "tier": "High", "score": 3.0,
         "basketball_summary": "model 6 vs line 7.5",
         "top_play": {"market": "reb", "side": "UNDER", "line": 7.5, "price": -110, "edge": 0.1, "ev": 0.1, "ev_pct": 10.0,
                      "book": "fanduel", "p_win": 0.6}},
        {"game_key": "SAS@CHA", "player": "Brandon Miller", "team_tricode": "CHA", "opponent": "SAS", "top_play": {"market": "pts", "side": "OVER", "line": 20.5}},
        {"game_key": "bad", "player": "x", "top_play": {"market": "pts"}},
    ]}
    (tmp_path / f"props_recommendations_top_by_game_{DAY}.json").write_text(json.dumps(payload), encoding="utf-8")
    cards._display_cache.clear()
    monkeypatch.setattr(cards, "processed_path", lambda name: tmp_path / name)
    got = cards._props_fallback_index(DAY)[("CHA", "SAS")]["prop_recommendations"]
    assert [r["player"] for r in got["away"]] == ["Naz Reid"] and [r["player"] for r in got["home"]] == ["Brandon Miller"]
    assert got["away"][0]["market"] == "reb" and got["away"][0]["book"] == "fanduel" and got["away"][0]["side"] == "UNDER"


# ---- the page: the places that print a "sim" number read `sim_display`, never `sim.score`, and hide the cover chances

JS = (__import__("pathlib").Path(__file__).resolve().parents[1] / "syndicate" / "static" / "nba" / "cards_source.js").read_text(encoding="utf-8")


def _function(name: str) -> str:
    start = JS.index(f"  function {name}(")
    end = JS.index("\n  function ", start + 10)
    return JS[start:end]


@pytest.mark.parametrize("name", ["renderScoreboardItem"])
def test_strip_card_shows_our_projection_and_no_cover_chance(name):
    body = _function(name)
    assert "simDisplay(game)" in body
    assert "score.away_mean" not in body and "score.home_mean" not in body
    assert "betting.p_away_cover" not in body and "betting.p_home_cover" not in body and "betting.p_away_win" not in body


def test_game_card_header_and_tiles_show_our_projection_or_no_projection_yet():
    start = JS.index("const simScoreLabel")
    block = JS[start - 700: start + 5200]
    assert "NO_PROJECTION_LABEL" in block and "shownSim.total_mean" in block
    for needle in ("score.total_mean", "score.margin_mean", "score.away_mean", "betting.p_total_over", "betting.p_home_win"):
        assert needle not in block, needle


def test_probability_rows_drop_the_cover_and_total_chances_when_the_server_sends_sim_display():
    body = _function("probabilityRows")
    assert "hidden ? [] : [" in body and "simDisplay(game)" in body


def test_market_pick_ev_is_not_shown_when_no_ev_was_computed():
    body = _function("bestMarketPick")
    assert body.count("evOf(game, betting.") == 6 and "Number(betting.home_ml_ev)" not in body


def test_cards_source_js_parses():
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    path = __import__("pathlib").Path(__file__).resolve().parents[1] / "syndicate" / "static" / "nba" / "cards_source.js"
    assert subprocess.run([node, "--check", str(path)], capture_output=True).returncode == 0


def _entry_with_quarters():
    seg = {"home_mean": 25.0, "away_mean": 27.0}
    dist = {"segments": {"full": {"home_mean": 101.0, "away_mean": 108.1}, "q1": seg, "q2": seg, "q3": seg, "q4": seg}}
    return SimpleNamespace(dist=dist, p_home_win=0.31, sim_draws=500)


def test_quarters_are_never_the_book_total_and_margin_divided_by_four(monkeypatch):
    """No sim periods and no projection: the page's quarter blocks are empty, not 208.5 / 4 and 9 / 4."""
    card = _card(monkeypatch, None)
    assert card["sim"]["periods"]["q1"]["total_mean"] == 52.125  # the old fill still exists for other readers
    for q in ("q1", "q2", "q3", "q4"):
        shown = card["sim_display"]["periods"][q]
        assert shown["total_mean"] is None and shown["margin_mean"] is None
    quarter_fill = {card["sim"]["periods"][q]["total_mean"] for q in ("q1", "q2", "q3", "q4")}
    with_proj = _card(monkeypatch, _Index(_entry_with_quarters()))
    got = {with_proj["sim_display"]["periods"][q]["total_mean"] for q in ("q1", "q2", "q3", "q4")}
    assert got == {52.0} and not (got & quarter_fill)


def test_win_chance_is_not_the_books_no_vig_when_there_is_no_projection(monkeypatch):
    """Without pred_margin the card's `betting.p_home_win` is the book's no-vig price; the page must not show it."""
    row = {k: v for k, v in ROW.items() if k not in ("pred_margin", "pred_total")}
    card = _card(monkeypatch, None, row=row)
    assert 0.2 < card["betting"]["p_home_win"] < 0.3  # the book's no-vig for +306 / -306; unchanged, other code reads it
    assert card["sim_display"]["p_home_win"] is None and card["sim_display"]["label"] == "No projection yet"


def test_js_reads_quarters_from_the_display_block():
    src = open(cards.__file__.replace("features/nba/cards.py", "static/nba/cards_source.js")).read()
    assert "function periodsOf(game)" in src and src.count("const periods = periodsOf(game);") == 3
    assert "const periods = game?.sim?.periods || {};" not in src.replace("return game?.sim?.periods || {};", "")


# --- every tile and win bar on the page, rendered by the real JS in node -------------------------------------------

import re
import shutil
import subprocess
from pathlib import Path

_REPO = Path(cards.__file__).resolve().parents[3]
_HARNESS = _REPO / "tests" / "js" / "nba_cards_render_harness.js"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")


def _rendered_text(tmp_path, card):
    payload = tmp_path / "payload.json"
    payload.write_text(json.dumps({"games": [card]}))
    out = subprocess.run(
        ["node", str(_HARNESS), str(_REPO / "syndicate/static/nba/cards_source.js"),
         str(_REPO / "syndicate/static/shared/sport_cards_utils.js"), str(payload)],
        capture_output=True, text=True, timeout=60, check=True,
    ).stdout
    item = json.loads(out)[0]
    flat = lambda h: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", h))
    return flat(item["card"]), flat(item["strip"])


@needs_node
def test_no_projection_page_shows_no_line_number_as_ours_and_no_bet(monkeypatch, tmp_path):
    """Whole page, no projection: no BET tile, no market or edge without a price, nothing equal to the line-implied
    score, no 0% / 0.0% Sim stats, no UTC start time."""
    card = _card(monkeypatch, None, row={k: v for k, v in ROW.items() if k not in ("pred_margin", "pred_total")})
    for text in _rendered_text(tmp_path, card):
        assert not re.search(r"\bBET\b", text)
        for line_implied in ("108.8", "99.8", "Projected margin -9", "Projected margin +9", "Model margin -9", "Total 208.5 | Margin"):
            assert line_implied not in text, line_implied
        assert "Sim win 0%" not in text and "Sim EV 0.0%" not in text and "Market 0" not in text and "Market 50" not in text
        assert "Dec 31" not in text and " UTC" not in text and " EST" not in text
    assert "No projection yet" in _rendered_text(tmp_path, card)[0]


@needs_node
def test_real_projection_page_agrees_everywhere_and_never_says_bet(monkeypatch, tmp_path):
    card = _card(monkeypatch, _Index(_entry_with_quarters()))
    full, strip = _rendered_text(tmp_path, card)
    for text in (full, strip):
        assert not re.search(r"\bBET\b", text)
        assert "108.8" not in text and "99.8" not in text and "74.4" not in text
        assert "Market 0" not in text and "Market 50" not in text
    assert "SAS 108.1 - CHA 101.0" in full and "Total 209.1" in full and "SAS 69% · CHA 31%" in full
    assert "12:10 PM CT" in full and full.count("12:10 PM CT") == 1
    # game-line tiles: our number beside the line, "No pick", no edge figure, no Watch, the line labelled as old-able
    assert full.count("No pick") >= 3 and "average line, may be old" in full
    assert not re.search(r"\bWATCH\b|Edge [+-]|Best edge|ML edge|ATS edge|Total edge", full), re.findall(r"WATCH|Edge [+-][^ ]*|Best edge", full)
    # quarters: ours, with no market and so no ML tile
    assert "No market for this period" in full


@needs_node
def test_a_live_game_labels_the_pregame_block_and_shows_the_rail_live_read(monkeypatch, tmp_path):
    """Live game: the pregame sim block says "Before the game", the rail's live read (with its age) sits above it, the
    lens says which win chance is the page's estimate, a missing price is "-" (not 0.0%), and the board tile does not
    claim there is no board when only its pregame lines are absent."""
    import datetime as dt

    card = _card(monkeypatch, _Index(_entry_with_quarters()))
    asof = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
    card["gameLens"] = [{"key": "live", "source": "live_resim", "modelHomeWinProb": 0.35,
                         "projection": {"homeMargin": -3.0, "total": 201.4}, "liveStateAsOf": asof, "simsRun": 200}]
    card["market_tiles"] = [{"label": "Board pick", "title": "No board pick", "sub": "No pregame line on the board for this game"}]
    card["_test_live"] = {
        "liveState": {"in_progress": True, "final": False, "period": 1, "clock": "8:25", "home_pts": 8, "away_pts": 7,
                      "status": "Q1 8:25", "event_id": "e1"},
        "liveLines": {"lines": {"total": 203.5, "home_spread": 7.5, "home_ml": 250, "away_ml": -295}},
    }
    full, _ = _rendered_text(tmp_path, card)
    assert "Before the game: SAS 108.1 - 101.0 CHA" in full
    assert re.search(r"Live projection: SAS 65% win · total 201\.4 · margin -3\.0 \(2\ds old\)", full), full[:900]
    assert full.index("Live projection:") < full.index("Before the game:")
    assert "Page estimate" in full and "Rail (re-sim): SAS 65% win" in full
    assert "Market 0" not in full and "No pregame line" not in full and "Sim win 0%" not in full
    assert "Live rows are on the Betting Board" in full
    assert not re.search(r"\bBET\b", full.split("Game lens")[0])

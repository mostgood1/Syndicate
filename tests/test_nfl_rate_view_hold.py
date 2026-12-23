"""SYNDICATE_NFL_PROP_MODEL_HOLD on /nfl/props (2026-12-11): graded-losing markets show no rate edge or model prob."""

from __future__ import annotations

import pytest

import syndicate.features.nfl.props as nfl_props


def _inventory():
    return [
        {"entity": "A Receiver", "market": "receiving_yards", "side": "over", "line": 55.5, "odds": -110,
         "sim_projection": 0.80, "game_id": "Away|Home", "sim_source": "season", "projected_value": 70.0},
        {"entity": "B Back", "market": "rushing_attempts", "side": "over", "line": 14.5, "odds": -110,
         "sim_projection": 0.55, "game_id": "Away|Home", "sim_source": "season", "projected_value": 15.0},
    ]


@pytest.fixture(autouse=True)
def _label_off_for_the_hold_tests(monkeypatch):
    # The page label is ON when its key is absent; the original hold tests pin the hold alone. The label tests below
    # clear this key themselves.
    monkeypatch.setenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", "off")


@pytest.fixture()
def page(monkeypatch):
    monkeypatch.setattr(nfl_props, "nfl_props_rows_for_week", lambda season, week: ([], []))
    monkeypatch.setattr(nfl_props, "join_odds_to_sim", lambda odds, sim: _inventory())
    monkeypatch.setattr(nfl_props, "_rate_basis_label", lambda source: "season")
    return lambda: nfl_props.build_nfl_props_page_context(2026, 15)


def _cards(ctx):
    return ctx.get("rank_cards") or []


def test_off_is_unchanged(monkeypatch, page):
    monkeypatch.delenv("SYNDICATE_NFL_PROP_MODEL_HOLD", raising=False)
    cards = _cards(page())
    assert [c["badge"].startswith("Rate edge +") for c in cards] == [True, True]
    assert not any(c.get("rate_edge_held") for c in cards)


@pytest.mark.parametrize("value", ["graded", "1", "player_reception_yds"])
def test_on_holds_the_graded_market_and_sorts_it_last(monkeypatch, page, value):
    monkeypatch.setenv("SYNDICATE_NFL_PROP_MODEL_HOLD", value)
    cards = _cards(page())
    held = [c for c in cards if c.get("rate_edge_held")]
    assert len(held) == 1 and cards[-1] is held[0]
    card = held[0]
    assert card["badge"] == "Rate edge held"
    assert "%" not in card["badge"]
    assert all(m["label"] != "Real rate model" for m in card["metrics"])
    assert any(m["label"] == "Market implied" for m in card["metrics"])
    assert "80.0%" not in card["summary"]
    # an ungraded market keeps its edge
    assert cards[0]["badge"].startswith("Rate edge ") and not cards[0].get("rate_edge_held")


def test_a_market_list_that_names_another_market_holds_nothing_here(monkeypatch, page):
    monkeypatch.setenv("SYNDICATE_NFL_PROP_MODEL_HOLD", "player_pass_yds")
    assert not any(c.get("rate_edge_held") for c in _cards(page()))


# ---- page-only grade label (SYNDICATE_NFL_PROPS_PAGE_LABEL), lane nfl-props-owner 2026-12-23 ----
def test_page_label_helper_on_when_absent_off_with_key(monkeypatch):
    from syndicate.features.nfl import props

    monkeypatch.delenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", raising=False)
    monkeypatch.delenv("SYNDICATE_NFL_PROP_MODEL_HOLD", raising=False)
    monkeypatch.setenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", "off")
    assert props._rate_view_held_stats() == frozenset()
    monkeypatch.delenv("SYNDICATE_NFL_PROPS_PAGE_LABEL")
    held = props._rate_view_held_stats()
    assert {"receptions", "receiving_yards", "passing_attempts", "rushing_attempts"} <= held
    assert "anytime_td" not in held and "passing_tds" not in held


def test_page_label_off_vs_on_on_the_built_page(monkeypatch, page):
    monkeypatch.delenv("SYNDICATE_NFL_PROP_MODEL_HOLD", raising=False)
    monkeypatch.setenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", "off")
    off = _cards(page())
    assert not any(c.get("grade_label") or c.get("rate_edge_held") for c in off)
    monkeypatch.delenv("SYNDICATE_NFL_PROPS_PAGE_LABEL")
    on = _cards(page())
    assert len(on) == 2 and all(c["grade_label"] == "model_loses" for c in on)  # both fixture markets lose
    for c in on:
        assert c["badge"] == "Not a bet" and "%" not in c["badge"]
        assert any(m["label"] == "Our grade" and m["value"] == "Not a bet" for m in c["metrics"])
        assert "worse than the books" in c["list_items"][0]


def test_page_label_tags_unproven_markets_and_keeps_their_edge(monkeypatch, page):
    monkeypatch.delenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", raising=False)
    monkeypatch.setattr(nfl_props, "join_odds_to_sim", lambda odds, sim: [
        {"entity": "C Scorer", "market": "anytime_td", "side": "over", "line": None, "odds": 150,
         "sim_projection": 0.55, "game_id": "Away|Home", "sim_source": "season", "projected_value": 0.5}])
    card = _cards(nfl_props.build_nfl_props_page_context(2026, 15))[0]
    assert card["grade_label"] == "unproven" and card["badge"].endswith("· Not proven yet")
    assert card["badge"].startswith("Rate edge +")
    assert "Don't bet this on our number alone" in card["list_items"][0] and "not yet proven" in card["list_items"][0]


def test_nfl_props_route_renders_through_jinja_with_labels(monkeypatch):
    """The real /nfl/props route and shared/rank_board.html template, off and on (a template error took a page down 12-23)."""
    from syndicate.app import app

    monkeypatch.setattr(nfl_props, "nfl_props_rows_for_week", lambda season, week: ([], []))
    monkeypatch.setattr(nfl_props, "_rate_basis_label", lambda source: "season")
    monkeypatch.setattr(nfl_props, "join_odds_to_sim", lambda odds, sim: _inventory() + [
        {"entity": "C Scorer", "market": "anytime_td", "side": "over", "line": None, "odds": 150,
         "sim_projection": 0.55, "game_id": "Away|Home", "sim_source": "season", "projected_value": 0.5}])
    monkeypatch.delenv("SYNDICATE_NFL_PROP_MODEL_HOLD", raising=False)
    client = app.test_client()
    monkeypatch.setenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", "off")
    off = client.get("/nfl/props?season=2026&week=15")
    assert off.status_code == 200 and b"Not proven yet" not in off.data
    monkeypatch.delenv("SYNDICATE_NFL_PROPS_PAGE_LABEL")
    on = client.get("/nfl/props?season=2026&week=15")
    assert on.status_code == 200, on.data[:400]
    assert b"Not a bet" in on.data and b"Not proven yet" in on.data
    api = client.get("/nfl/api/props?season=2026&week=15")
    assert api.status_code == 200


def test_board_pick_cards_get_the_price_edge_line_without_touching_the_pick(monkeypatch):
    from syndicate.features.nfl import props

    ctx = {"rank_cards": [{"source": "board", "badge": "EV +5.2%", "list_items": ["Board pick: EV +5.2% at x +128.", "Market: Receptions"]},
                          {"source": "rate", "badge": "Rate edge +3.0%", "list_items": ["r"]}],
           "card_sections": [{"rank_cards": [{"source": "board", "badge": "EV +4.6%", "list_items": ["Board pick"]}]}]}
    props._label_board_pick_cards(ctx)
    pick = ctx["rank_cards"][0]
    assert pick["badge"] == "EV +5.2%" and pick["list_items"][0] == "Board pick: EV +5.2% at x +128."
    assert pick["list_items"][1].startswith("Price edge only") and "not based on our own numbers" in pick["list_items"][1]
    assert ctx["rank_cards"][1]["list_items"] == ["r"]
    assert ctx["card_sections"][0]["rank_cards"][0]["list_items"][1].startswith("Price edge only")
    props._label_board_pick_cards(ctx)  # idempotent
    assert pick["list_items"].count(props._BOARD_PRICE_EDGE_LINE) == 1


def test_not_a_bet_pill_is_red_one_line_class_in_the_rendered_page(monkeypatch):
    """Template + CSS: a held card's pill carries the red one-line modifier; other pills keep the plain class."""
    from pathlib import Path

    from syndicate.app import app

    monkeypatch.setattr(nfl_props, "nfl_props_rows_for_week", lambda season, week: ([], []))
    monkeypatch.setattr(nfl_props, "_rate_basis_label", lambda source: "season")
    monkeypatch.setattr(nfl_props, "join_odds_to_sim", lambda odds, sim: _inventory() + [
        {"entity": "C Scorer", "market": "anytime_td", "side": "over", "line": None, "odds": 150,
         "sim_projection": 0.55, "game_id": "Away|Home", "sim_source": "season", "projected_value": 0.5}])
    monkeypatch.delenv("SYNDICATE_NFL_PROPS_PAGE_LABEL", raising=False)
    monkeypatch.delenv("SYNDICATE_NFL_PROP_MODEL_HOLD", raising=False)
    html = app.test_client().get("/nfl/props?season=2026&week=15").get_data(as_text=True)
    assert 'class="status-pill status-pill--not-a-bet">Not a bet<' in html
    assert 'class="status-pill">Rate edge +' in html and "Not proven yet</span>" in html
    css = (Path(nfl_props.__file__).parents[2] / "static" / "shared" / "rank_board.css").read_text(encoding="utf-8")
    block = css.split(".status-pill--not-a-bet {", 1)[1].split("}", 1)[0]
    assert "white-space: nowrap" in block and "var(--red)" in block and "#" not in block
    from syndicate.features.shared import brand_kit

    assert f"--red: {brand_kit.color('red')};" in html  # the token is the brand JSON's, injected into the page

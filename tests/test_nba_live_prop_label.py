from syndicate.features.nba import props as nba_props
from syndicate.features.nba.live_prop_label import LABEL_ENV, live_prop_label
from syndicate.features.shared.cheat_sheets import nba_prop_trust_note


def test_markets(monkeypatch):
    monkeypatch.delenv(LABEL_ENV, raising=False)
    assert live_prop_label("pts")[0] == "Not a bet"
    assert live_prop_label("player_points_rebounds_assists")[0] == "Not a bet"
    assert live_prop_label("threes")[0] == "Not proven yet"
    assert live_prop_label("double_double") is None


def test_off_key(monkeypatch):
    monkeypatch.setenv(LABEL_ENV, "off")
    assert live_prop_label("pts") is None


def test_cheat_sheet_live_vs_pregame(monkeypatch):
    monkeypatch.delenv(LABEL_ENV, raising=False)
    monkeypatch.delenv("SYNDICATE_CHEATSHEET_NBA_PROP_LABEL", raising=False)
    live = nba_prop_trust_note({"sport": "nba", "market": "player_points", "game": {"state": "live"}})
    pre = nba_prop_trust_note({"sport": "nba", "market": "player_points", "game": {"state": "pregame"}})
    assert live.startswith("Not a bet") and pre.startswith("Not proven yet")
    monkeypatch.setenv(LABEL_ENV, "off")  # live label off -> falls back to the pregame note
    assert nba_prop_trust_note({"sport": "nba", "market": "player_points", "game": {"state": "live"}}).startswith("Not proven yet")


def _cards(monkeypatch):
    row = {"ev_side": "OVER", "player": "A B", "team_tri": "GSW", "stat": "pts", "line_live": 17.5, "live_projection": 8.5,
           "live_edge": -9.0, "price_over": -110, "book": "fanduel", "actual": 6}
    monkeypatch.setattr(nba_props, "build_live_player_lens_payload", lambda *a, **k: {"games": [{"rows": [row, {**row, "stat": "threes"}]}]})
    return nba_props._live_prop_cards("2026-12-23", {"GSW": {"event_id": "1", "opponent_tri": "DEN"}}, 12)


def test_props_page_live_cards(monkeypatch):
    monkeypatch.delenv(LABEL_ENV, raising=False)
    pts, threes = _cards(monkeypatch)
    assert pts["badge"] == "Not a bet"
    labels = [m["label"] for m in pts["metrics"]]
    assert "Live edge" not in labels and "Live proj" not in labels and "Price" in labels and "Our grade" in labels
    assert threes["badge"] == "Not proven yet" and "Live edge" in [m["label"] for m in threes["metrics"]]


def test_props_page_off_unchanged(monkeypatch):
    monkeypatch.setenv(LABEL_ENV, "off")
    pts, _ = _cards(monkeypatch)
    assert pts["badge"].startswith("Live edge") and "Our grade" not in [m["label"] for m in pts["metrics"]]

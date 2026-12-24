from syndicate.features.nba import props as nba_props
from syndicate.features.nba.live_prop_label import LABEL_ENV, live_prop_label


def test_markets(monkeypatch):
    monkeypatch.delenv(LABEL_ENV, raising=False)
    assert live_prop_label("pts")[0] == "Not a bet"
    assert live_prop_label("player_points_rebounds_assists")[0] == "Not a bet"
    assert live_prop_label("threes")[0] == "Not proven yet"
    assert live_prop_label("double_double") is None


def test_off_key(monkeypatch):
    monkeypatch.setenv(LABEL_ENV, "off")
    assert live_prop_label("pts") is None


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


def test_top_edges_sinks_not_a_bet_rows():
    from syndicate.blueprints.home import _top_edge_rank

    rows = [{"edge": "Not a bet", "trust_note": "x"}, {"edge": "+4.0%"}, {"edge": "-3.0%"}, {"edge": "+9.0%"}]
    ordered = sorted(rows, key=_top_edge_rank, reverse=True)
    assert [r["edge"] for r in ordered] == ["+9.0%", "+4.0%", "-3.0%", "Not a bet"]
    assert _top_edge_rank({"edge": "+2.0%", "trust_note": "Not proven yet."}) == 2.0  # threes keeps its rank


def test_home_live_lens_rows_carry_label(monkeypatch):
    from syndicate.blueprints import home

    monkeypatch.delenv(LABEL_ENV, raising=False)
    game = {"status": {"in_progress": True, "period": 2, "clock": "5:00"}, "away": {"abbr": "DEN"}, "home": {"abbr": "GSW"},
            "rows": [{"player": "A B", "team_tri": "GSW", "stat": "pts", "lean": "OVER", "line_live": 17.5,
                      "live_edge": 4.0, "win_prob": 0.7}, {"player": "C D", "team_tri": "GSW", "stat": "threes",
                      "lean": "OVER", "line_live": 2.5, "live_edge": 1.0, "win_prob": 0.6}]}
    out = home._prop_rows_from_nba_live_lens([game], sport_slug="nba")
    by = {r["player_name"]: r for r in out}
    assert by["A B"]["edge"] == "Not a bet" and by["A B"]["trust_note"]
    assert by["C D"]["edge"].endswith("(Not proven yet)") and by["C D"]["trust_note"]

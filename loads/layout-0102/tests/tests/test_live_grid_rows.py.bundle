from syndicate.features.shared.live_grid_rows import live_grid_rows


def row(**kw):
    base = {"kind": "game", "is_live": True, "market_state": "live", "event_id": "e1", "market": "totals", "segment": "full", "line": 51.5, "side": "over", "odds": -110, "live_total": 53.7, "book_age_seconds": 44, "quote": {"bookmaker": "draftkings", "fanatics_price": -112}}
    base.update(kw)
    return base


def test_fanatics_first_named_with_age_and_only_this_game():
    rows = [row(), row(event_id="other"), row(quote={"bookmaker": "betmgm"}, market="spreads", segment="1h", live_model_probability=0.27, line=-2.5)]
    got = live_grid_rows(rows, {"event_id": "e1"})
    assert len(got) == 2 and got[0]["book"] == "Fanatics" and got[0]["price"] == -112 and got[0]["ours"] == 53.7 and got[0]["changed_age_s"] == 44
    assert got[1]["book"] == "Betmgm" and got[1]["ours_kind"] == "win chance"

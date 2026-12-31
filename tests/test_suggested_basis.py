from syndicate.features.shared import layer2_board as l2


def _row(**kw):
    r = {"suggested": True}
    r.update(kw)
    return r


def test_price_only_when_no_model_edge():
    for pm in (None, 0.5, 0.505, 0.45):
        r = _row(sport="nba", market="player_points", model_probability=pm, quote={"fair_probability": 0.5}, projection={"model_skill": {"verdict_class": "beats_market"}})
        l2._stamp_suggested_basis(r)
        assert r["suggested_basis"] == "price_only"
        assert r["suggested_basis_label"] == "Better price only, no reason of ours"


def test_reason_when_model_edge_positive():
    r = _row(sport="nba", market="player_points", model_probability=0.56, quote={"fair_probability": 0.5}, projection={"model_skill": {"verdict_class": "beats_market"}})
    l2._stamp_suggested_basis(r)
    assert r["suggested_basis"] == "price_plus_reason"
    assert r["suggested_basis_label"] is None


def test_not_suggested_has_no_basis():
    r = {"suggested": False, "model_edge_pct": 5}
    l2._stamp_suggested_basis(r)
    assert r["suggested_basis"] is None


def test_stamp_does_not_change_suggested_flag():
    rows = [{"board_lane": "x", "ev_pct": 5.0}]
    l2._stamp_suggested(rows)
    assert rows[0]["suggested"] is False
    assert rows[0]["suggested_basis"] is None


def test_price_only_when_the_cell_only_tied_or_lost():
    for v in ("parity", "loses_to_market", None):
        r = _row(sport="nba", market="player_points", model_probability=0.60, quote={"fair_probability": 0.5},
                 projection={"model_skill": {"verdict_class": v}})
        l2._stamp_suggested_basis(r)
        assert r["suggested_basis"] == "price_only", v

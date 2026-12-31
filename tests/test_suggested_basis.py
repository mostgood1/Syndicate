from syndicate.features.shared import layer2_board as l2


def _row(**kw):
    r = {"suggested": True}
    r.update(kw)
    return r


def test_price_only_when_no_model_edge():
    for edge in (None, 0, -3.0):
        r = _row(model_edge_pct=edge)
        l2._stamp_suggested_basis(r)
        assert r["suggested_basis"] == "price_only"
        assert r["suggested_basis_label"] == "Better price only, no reason of ours"


def test_reason_when_model_edge_positive():
    r = _row(model_edge_pct=2.5)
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

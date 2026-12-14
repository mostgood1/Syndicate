import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "price_ev_calibration",
    Path(__file__).resolve().parents[1] / "scripts" / "evaluation_feeds" / "price_ev_calibration.py")
m = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(m)


def _orders(n_games, pnl):
    out = []
    for g in range(n_games):
        for i in range(2):
            out.append({"sport": "nfl", "market": "receptions", "venue": "kalshi", "event_id": f"e{g}",
                        "selected_date": f"2026-11-{(g % 9) + 10:02d}", "ev_pct": 5.0,
                        "fill_stake_dollars": 10.0, "pnl_dollars": pnl(g, i)})
    return out


def test_overstated_cell_flagged_and_haircut_zero():
    rows = m.rows_from_orders(_orders(60, lambda g, i: -10.0 if (g + i) % 3 else 9.0))
    cells = m.calibrate(rows)
    c = cells["nfl|receptions|kalshi"]
    assert c["overstated"] is True and c["haircut"] == 0.0 and c["gap_ci95"][1] < 0


def test_fair_cell_not_flagged():
    # half the games win both orders at +110%, half lose both: realised +5% = claimed
    rows = m.rows_from_orders(_orders(60, lambda g, i: 11.0 if g % 2 else -10.0))
    c = m.calibrate(rows)["nfl|receptions|kalshi"]
    assert c["overstated"] is False and c["haircut"] is not None and c["haircut"] > 0


def test_skips_unpriced_and_futures():
    rows = m.rows_from_orders([{"market": "none", "ev_pct": 1, "fill_stake_dollars": 1, "pnl_dollars": 1},
                               {"market": "h2h", "ev_pct": None, "fill_stake_dollars": 1, "pnl_dollars": 1}])
    assert rows == []


def test_family_grain_uses_gate_key_and_lists_floor_misses():
    from syndicate.features.shared.live_cell_gate import cell_of_order
    orders = _orders(60, lambda g, i: -10.0 if (g + i) % 3 else 9.0)
    small = [{"sport": "ncaaf", "market": "h2h", "venue": "kalshi", "event_id": f"f{g}", "selected_date": "2026-11-20",
              "ev_pct": 4.0, "fill_stake_dollars": 10.0, "pnl_dollars": -10.0} for g in range(10)]
    rows = m.rows_from_orders(orders + small)
    fam = m.calibrate(rows, key="gate_cell")
    big = cell_of_order(orders[0])
    assert big.startswith("kalshi|nfl|") and fam[big]["overstated"] is True
    floor = fam[cell_of_order(small[0])]
    assert floor["why"] == "below the size floor" and floor["orders"] == 10 and floor["overstated"] is None


def test_population_split_matches_gate():
    from syndicate.features.shared import live_cell_gate
    assert tuple(m.LIVE_VENUES) == tuple(live_cell_gate.LIVE_VENUES)
    assert m._population({"venue": "kalshi"}) == "live"
    assert m._population({"venue": "paper:kalshi"}) == "twin"
    assert m._population({"venue": "paper:polymarket:ladder"}) == "twin"
    assert m._population({"venue": "paper:kalshi:shadow"}) == "other"
    assert m._population({"venue": "novig"}) == "other"

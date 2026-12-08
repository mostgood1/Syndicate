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

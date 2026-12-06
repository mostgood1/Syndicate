"""`scripts/ev25_forward_read.py`: the §13 pre-registered read (bands, metric, gate, BH, no peeking below the gate)."""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load():
    for p in (str(ROOT), str(ROOT / "scripts")):
        if p not in sys.path:
            sys.path.insert(0, p)
    spec = importlib.util.spec_from_file_location("ev25_t", ROOT / "scripts" / "ev25_forward_read.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@dataclass
class B:
    event: str
    stake: float
    pnl: float
    fees: float
    ev_pct: float
    venue: str = "kalshi"
    submitted_at: str = "2026-12-04T00:00:00Z"


def test_bands_are_half_open_and_cover_everything():
    m = _load()
    assert [m.band_of(x) for x in (-0.1, 0.0, 1.99, 2.0, 4.99, 5.0, 10.0, 20.0, 55.0)] == \
        ["<0", "0-2", "0-2", "2-5", "2-5", "5-10", "10-20", ">=20", ">=20"]
    assert m.band_of(None) is None


def test_metric_is_net_return_minus_fee_net_claim():
    m = _load()
    # stake 10, won 8 after a 0.2 fee, claimed 4%: 0.8 - (0.04 - 0.02) = 0.78
    assert abs(m.g_of(B("e", 10.0, 8.0, 0.2, 4.0)) - 0.78) < 1e-12


def test_below_the_gate_only_counts_are_printed():
    m = _load()
    out = m.read_segment([B(f"e{i}", 1.0, -1.0, 0.0, 3.0) for i in range(399)], "all")
    assert out["look"] == 0 and "bands" not in out and out["counts"]["2-5"] == 399
    assert out["verdict"].startswith("NO LOOK")


def test_a_clearly_overstated_band_reads_overstated_at_look_1():
    m = _load()
    bets = [B(f"e{i}", 1.0, (0.9 if i % 3 == 0 else -1.0), 0.02, 4.0) for i in range(420)]
    out = m.read_segment(bets, "all")
    assert out["look"] == 1 and out["bands"]["2-5"]["hi"] < 0 and out["verdict"] == "OVERSTATED"


def test_bh_needs_the_target_inside_the_step_up_cutoff():
    m = _load()
    assert m.bh_pass({"2-5": 0.01, "0-2": 0.9}, "2-5")
    assert not m.bh_pass({"2-5": 0.09, "0-2": 0.9, "5-10": 0.8}, "2-5")

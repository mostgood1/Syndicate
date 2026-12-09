import importlib.util
import random
from pathlib import Path

_P = Path(__file__).resolve().parents[1] / "scripts" / "evaluation_feeds" / "onesided_fair_calibration.py"
_spec = importlib.util.spec_from_file_location("onesided_fair_calibration", _P)
of = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(of)


def _rows(fair, real, games=60, per=5, market="nhl|goals|x|full|over", d0=1):
    rng = random.Random(1)
    out = []
    for g in range(games):
        for _ in range(per):
            out.append({"game": f"g{g}", "date": f"2026-11-{d0 + g % 20:02d}", "b": market, "pm": fair,
                        "y": 1.0 if rng.random() < real else 0.0})
    return out


def test_band_edges():
    assert of.band(0.0) == 0 and of.band(0.019) == 0 and of.band(0.02) == 1 and of.band(0.99) == 7


def test_wanted_filters_to_one_sided_pregame_non_soccer_props():
    base = {"kind": "prop", "gs": "pregame", "fm": "book_margin_model", "sport": "nhl"}
    assert of.wanted(base)
    assert not of.wanted({**base, "sport": "soccer"})
    assert not of.wanted({**base, "fm": "consensus"})
    assert not of.wanted({**base, "gs": "live"})
    assert not of.wanted({**base, "kind": "game"})


def test_table_flags_fair_high_and_floors():
    t = of.table(_rows(0.30, 0.15))
    cell = t["nhl|goals"]["all"]
    assert cell["rows"] == 300 and cell["games"] == 60
    assert cell["verdict"] == "fair_high" and cell["ratio_ci95"][1] < 1
    small = of.table(_rows(0.30, 0.15, games=5))
    assert small["nhl|goals"]["all"]["verdict"] is None


def test_table_even_when_fair_is_right():
    t = of.table(_rows(0.30, 0.30, games=200))
    assert t["nhl|goals"]["all"]["verdict"] == "even"


def test_holdout_passes_when_fair_is_biased():
    h = of.holdout(_rows(0.30, 0.12, games=200))
    assert h["cut"] is not None
    assert h["markets"]["nhl|goals"]["passes"] is True

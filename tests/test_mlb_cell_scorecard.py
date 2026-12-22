import random

from scripts import mlb_cell_scorecard as sc


def _rows(market, n, informative, seed):
    rng = random.Random(seed)
    out = []
    for i in range(n):
        pb = rng.uniform(0.3, 0.7)
        truth = min(0.95, max(0.05, pb + rng.uniform(-0.15, 0.15)))
        y = 1 if rng.random() < truth else 0
        # informative: model sees the truth; noise: model is the book plus independent noise
        pm = truth if informative else min(0.95, max(0.05, pb + rng.uniform(-0.15, 0.15)))
        out.append({"game_pk": f"{market}{i}", "market": market, "line": 1.5, "p_model": pm, "p_book": pb, "y": y})
    return out


def test_w_star_zero_when_model_equals_book():
    rows = [{"game_pk": i, "market": "m", "p_model": 0.5, "p_book": 0.5, "y": i % 2} for i in range(10)]
    assert sc.w_star(rows) is None


def test_informative_cell_found_and_noise_cells_not_called_after_holm():
    rows = _rows("signal", 1500, True, 1)
    for k in range(8):
        rows += _rows(f"noise{k}", 600, False, 10 + k)
    rep = sc.score(rows, min_n=200, draws=300)
    assert rep["cells_tested_K"] == 9
    assert rep["cells"]["signal"]["verdict"] == "INFORMATIVE"
    assert all(rep["cells"][f"noise{k}"]["verdict"] != "INFORMATIVE" for k in range(8))
    assert rep["holm_survivors"] == 1


def test_thin_cells_excluded_from_k():
    rows = _rows("big", 300, False, 3) + _rows("thin", 20, True, 4)
    rep = sc.score(rows, min_n=200, draws=100)
    assert rep["cells_tested_K"] == 1 and rep["thin_cells_not_counted"][0]["cell"] == "thin"


def test_holm_monotone_and_capped():
    adj = sc.holm({"a": 0.001, "b": 0.02, "c": 0.5})
    assert adj["a"] == 0.003 and adj["b"] <= adj["c"] <= 1.0

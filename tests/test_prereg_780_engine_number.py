"""PREREG_780 selects on the engine's own number (amendments 1 and 2), the default mode on the served one."""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


def _load(monkeypatch, mode):
    if mode is None:
        monkeypatch.delenv("PREREG_780", raising=False)
    else:
        monkeypatch.setenv("PREREG_780", mode)
    import live_totals_grade as g
    return importlib.reload(g)


ROW = {"model_home_win_prob": 0.55, "model_home_win_prob_uncalibrated": 0.80}


def test_prereg_reads_uncalibrated_engine_number(monkeypatch):
    g = _load(monkeypatch, "count")
    assert g.model_prob(dict(ROW)) == 0.80


def test_prereg_prefers_unscaled_over_uncalibrated(monkeypatch):
    g = _load(monkeypatch, "count")
    assert g.model_prob(dict(ROW, model_home_win_prob_unscaled=0.90)) == 0.90


def test_prereg_falls_back_to_served_when_untransformed(monkeypatch):
    g = _load(monkeypatch, "grade")
    assert g.model_prob({"model_home_win_prob": 0.61}) == 0.61


def test_default_mode_reads_served(monkeypatch):
    g = _load(monkeypatch, None)
    assert g.model_prob(dict(ROW, model_home_win_prob_unscaled=0.90)) == 0.55


def test_off_differs_from_on(monkeypatch):
    on = _load(monkeypatch, "count").model_prob(dict(ROW))
    off = _load(monkeypatch, None).model_prob(dict(ROW))
    assert on != off

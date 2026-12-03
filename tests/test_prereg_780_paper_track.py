"""#780 paper track: the rule, the price and the outcome guard (lane college-basketball-owner, 2026-12-03)."""
from __future__ import annotations

import datetime as dt
import importlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))


@pytest.fixture
def pt(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    import prereg_780_paper_track as mod
    return importlib.reload(mod)


def _write(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")


def _row(t, pm, pf, qa=10.0, line=140.5, **kw):
    return {"market": "totals", "segment": "full", "priceable": True, "event_id": "E1", "recorded_at": t,
            "live_state_as_of": t, "line": line, "model_home_win_prob": pm, "market_fair_prob": pf,
            "quote_age_seconds": qa, "home_team": "H", "away_team": "A", **kw}


def test_engine_number_order(pt):
    assert pt.engine_prob({"model_home_win_prob": 0.5, "model_home_win_prob_uncalibrated": 0.8}) == 0.8
    assert pt.engine_prob({"model_home_win_prob": 0.5, "model_home_win_prob_uncalibrated": 0.8,
                           "model_home_win_prob_unscaled": 0.9}) == 0.9


def test_first_qualifying_state_and_best_captured_price(pt, tmp_path):
    led = tmp_path / "ncaab_source/data/live_gameline_ledger/live_gameline_ledger_2026-12-02.jsonl"
    _write(led, [_row("2026-12-02T20:00:00Z", 0.55, 0.50),                 # edge 5: not the cell
                 _row("2026-12-02T20:05:00Z", 0.20, 0.50, qa=45.0),        # quote too old
                 _row("2026-12-02T20:06:00Z", 0.20, 0.50),                 # FIRST qualifying: under
                 _row("2026-12-02T20:07:00Z", 0.10, 0.50)])
    q = tmp_path / "ncaab_source/tracking/book_quotes/2026-12-02.jsonl"
    base = {"event_id": "E1", "market": "totals", "segment": "full", "selection": "under", "line": 140.5}
    _write(q, [{**base, "bookmaker": "dk", "captured_at": "2026-12-02T20:05:30Z", "price": -115},
               {**base, "bookmaker": "fd", "captured_at": "2026-12-02T20:05:50Z", "price": -105},
               {**base, "bookmaker": "mgm", "captured_at": "2026-12-02T20:01:00Z", "price": +100},   # > 120 s old
               {**base, "bookmaker": "cz", "captured_at": "2026-12-02T20:06:30Z", "price": +110}])   # after the state
    picks = pt.attach_prices(pt.first_states())
    assert len(picks) == 1
    p = picks[0]
    assert p["t"] == "2026-12-02T20:06:00Z" and p["side"] == "under"
    assert p["books"] == 2 and p["best_price"] == -105


def test_grade_refuses_before_the_r1_r2_window_closes(pt, monkeypatch):
    class D(dt.date):
        @classmethod
        def today(cls):
            return cls(2026, 12, 10)
    monkeypatch.setattr(pt.dt, "date", D)
    monkeypatch.delenv("PAPER_780_GRADE_EARLY", raising=False)
    monkeypatch.setattr(sys, "argv", ["x", "grade"])
    with pytest.raises(SystemExit, match="refuses before"):
        pt.main()


def test_payout(pt):
    assert pt.payout(-110) == pytest.approx(100 / 110)
    assert pt.payout(150) == 1.5

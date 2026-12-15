"""nhl_period_grade + the pregame freeze (lane `nhl-period-lines`): frames, refusals, verdict (no network)."""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import nhl_period_grade as pg  # noqa: E402

COMMENCE = "2026-12-05T00:00:00Z"
PMFS = {
    "p1": {"total": {0: 0.3, 1: 0.4, 2: 0.3}, "margin": {-1: 0.2, 0: 0.4, 1: 0.4}},
    "p2": {"total": {0: 0.2, 1: 0.4, 2: 0.4}, "margin": {-1: 0.3, 0: 0.3, 1: 0.4}},
    "p3": {"total": {0: 0.2, 1: 0.3, 2: 0.5}, "margin": {-2: 0.1, -1: 0.2, 0: 0.3, 1: 0.3, 2: 0.1}},
}


def _q(book, market, segment, selection, line, price, captured="2026-12-04T23:00:00Z"):
    return {"kind": "game", "event_id": "e1", "commence_time": COMMENCE, "home_team": "Boston Bruins",
            "away_team": "Toronto Maple Leafs", "bookmaker": book, "market": market, "segment": segment,
            "selection": selection, "line": line, "price": price, "captured_at": captured}


class _Finals:
    def __init__(self, periods):
        self.periods = periods

    def period(self, home, away, commence, period):
        pair = self.periods.get(period)
        return (pair, None) if pair else (None, "linescore_missing")


def test_market_lines_devig_main_line_and_spread_frame():
    quotes = [
        _q("dk", "spreads", "p3", "home", -0.5, 120), _q("dk", "spreads", "p3", "away", 0.5, -140),
        _q("fd", "spreads", "p3", "home", -0.5, 115), _q("fd", "spreads", "p3", "away", 0.5, -135),
        _q("mgm", "spreads", "p3", "home", 0.5, -200), _q("mgm", "spreads", "p3", "away", -0.5, 170),
        # after puck drop: ignored
        _q("dk", "spreads", "p3", "home", -0.5, 400, captured="2026-12-05T00:30:00Z"),
    ]
    lines = pg.market_lines(quotes)
    m = lines[("e1", "p3", "spreads")]
    assert m["threshold"] == 0.5 and m["books"] == 2  # home -0.5 covers when margin > 0.5
    assert 0.4 < m["fair"] < 0.5


def test_model_prob_frames():
    assert pg.model_prob(PMFS, "p1", "h2h", None, flipped=False) == pytest.approx(0.4 / 0.6)
    assert pg.model_prob(PMFS, "p1", "h2h", None, flipped=True) == pytest.approx(0.2 / 0.6)
    assert pg.model_prob(PMFS, "p2", "totals", 1.5, flipped=False) == pytest.approx(0.4)
    assert pg.model_prob(PMFS, "p3", "spreads", 0.5, flipped=False) == pytest.approx(0.4)
    assert pg.model_prob(PMFS, "p3", "spreads", 0.5, flipped=True) == pytest.approx(0.3)


def test_outcome_pushes():
    assert pg.outcome("h2h", None, 1, 1) is None
    assert pg.outcome("h2h", None, 2, 1) == 1
    assert pg.outcome("totals", 1.5, 1, 0) == 0
    assert pg.outcome("spreads", 0.5, 2, 0) == 1


def test_grade_date_refuses_a_model_frozen_after_puck_drop():
    quotes = [_q("dk", "totals", "p2", "over", 1.5, -110), _q("dk", "totals", "p2", "under", 1.5, -110)]
    finals = _Finals({"p2": (1.0, 1.0)})
    good = {("bostonbruins", "torontomapleleafs"): {"frozen_at": pg._ts("2026-12-04T15:00:00Z"), "period_pmfs": PMFS}}
    late = {("bostonbruins", "torontomapleleafs"): {"frozen_at": pg._ts("2026-12-05T01:00:00Z"), "period_pmfs": PMFS}}
    refusals = {}
    rows = pg.grade_date(quotes, good, finals, refusals)
    assert [(r["market"], r["y"], round(r["p_model"], 3), round(r["p_fair"], 3)) for r in rows] == [("totals", 1, 0.4, 0.5)]
    refusals = {}
    assert pg.grade_date(quotes, late, finals, refusals) == [] and refusals == {"frozen_after_puck_drop": 1}


def test_prereg_verdict():
    assert pg.prereg_verdict(-0.001, -0.004, 0.002, 79) == "INSUFFICIENT"
    assert pg.prereg_verdict(0.004, 0.001, 0.008, 100) == "LOSES_TO_MARKET"
    assert pg.prereg_verdict(-0.001, -0.004, 0.004, 100) == "NOT_LOSING"
    assert pg.prereg_verdict(0.001, -0.004, 0.006, 100) == "NOT_PROVEN"


def test_freeze_keeps_the_first_write_only(tmp_path):
    from syndicate.features.nhl.sim_engine.hockeysim.artifacts import freeze_period_predictions, period_freeze_path

    path = tmp_path / "predictions_2026-12-04.csv"
    first = [{"home": "Boston Bruins", "away": "Toronto Maple Leafs", "p_home_ml": "0.55", "period_pmfs": "{\"p1\":{}}"},
             {"home": "Utah Mammoth", "away": "Winnipeg Jets", "p_home_ml": "0.5", "period_pmfs": ""}]
    assert freeze_period_predictions(path, first, now="2026-12-04T15:00:00+00:00") == 1
    later = [{"home": "Boston Bruins", "away": "Toronto Maple Leafs", "p_home_ml": "0.40", "period_pmfs": "{\"p1\":{}}"},
             {"home": "Utah Mammoth", "away": "Winnipeg Jets", "p_home_ml": "0.5", "period_pmfs": "{\"p1\":{}}"}]
    assert freeze_period_predictions(path, later, now="2026-12-05T04:00:00+00:00") == 1
    with period_freeze_path(path).open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [(r["home"], r["p_home_ml"], r["frozen_at"]) for r in rows] == [
        ("Boston Bruins", "0.55", "2026-12-04T15:00:00+00:00"),
        ("Utah Mammoth", "0.5", "2026-12-05T04:00:00+00:00"),
    ]
    # off: nothing carries period_pmfs -> no file
    other = tmp_path / "predictions_2026-12-05.csv"
    assert freeze_period_predictions(other, [{"home": "a", "away": "b", "period_pmfs": ""}]) == 0
    assert not period_freeze_path(other).exists()


def test_read_jsonl_reads_gzipped_day_and_flags_missing(tmp_path):
    import gzip
    import importlib.util
    from pathlib import Path as _P

    spec = importlib.util.spec_from_file_location(
        "nhl_period_grade_gz", _P(__file__).resolve().parents[1] / "scripts" / "nhl_period_grade.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    plain = tmp_path / "2026-12-08.jsonl"
    with gzip.open(tmp_path / "2026-12-08.jsonl.gz", "wt", encoding="utf-8") as fh:
        fh.write('{"a": 1}\n{"a": 2}\n')
    assert mod._read_jsonl(plain) == [{"a": 1}, {"a": 2}]
    assert mod._read_jsonl(tmp_path / "2026-12-09.jsonl") is None


def test_period_scale_shadow_arm_is_reachable_and_paired():
    import importlib.util
    from pathlib import Path as _P

    spec = importlib.util.spec_from_file_location(
        "nhl_period_grade_arm", _P(__file__).resolve().parents[1] / "scripts" / "nhl_period_grade.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    row = {"date": "2026-12-08", "home": "A", "away": "B"}
    for i, (h, a) in enumerate(((0.9, 0.8), (1.05, 1.0), (1.1, 1.0)), start=1):
        row[f"period{i}_home_proj"], row[f"period{i}_away_proj"] = h, a

    def p1_mean(pm):
        return sum(k * v for k, v in pm["p1"]["total"].items())

    base = mod.resim_period_pmfs(row, (1.0, 1.0, 1.0), n_sims=4000)
    again = mod.resim_period_pmfs(row, (1.0, 1.0, 1.0), n_sims=4000)
    up = mod.resim_period_pmfs(row, (1.2, 1.0, 1.0), n_sims=4000)
    assert base == again  # fixed seed: the 1,1,1 run is a paired baseline
    assert p1_mean(up) > p1_mean(base) + 0.15  # off != on
    assert mod.resim_period_pmfs({"date": "x"}, (1.0, 1.0, 1.0)) is None


def test_prediction_history_off_writes_nothing_and_on_records_changes(tmp_path, monkeypatch):
    from syndicate.features.nhl.sim_engine.hockeysim import artifacts as A

    path = tmp_path / "predictions_2026-12-20.csv"
    row = {"home": "Boston Bruins", "away": "Detroit Red Wings", "p_home_ml": 0.55, "anchor_state": "no_market"}
    monkeypatch.delenv(A.ENV_PREDICTIONS_HISTORY, raising=False)
    assert A.record_prediction_history(path, [row]) == 0
    assert not A.prediction_history_path(path).exists()
    monkeypatch.setenv(A.ENV_PREDICTIONS_HISTORY, "1")
    assert A.record_prediction_history(path, [row], now="2026-12-18T12:00:00+00:00") == 1
    assert A.record_prediction_history(path, [dict(row)], now="2026-12-18T13:00:00+00:00") == 0  # unchanged
    moved = {**row, "p_home_ml": 0.58, "anchor_state": "anchored"}
    assert A.record_prediction_history(path, [moved], now="2026-12-20T20:00:00+00:00") == 1
    import csv as _csv
    rows = list(_csv.DictReader(A.prediction_history_path(path).open(encoding="utf-8")))
    assert [r["anchor_state"] for r in rows] == ["no_market", "anchored"]
    assert rows[-1]["written_at"] == "2026-12-20T20:00:00+00:00"

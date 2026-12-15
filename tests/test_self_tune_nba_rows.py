"""scripts/self_tune/nba_rows.py: the NBA anchor-weight rows export and its predict hook (lane nba-self-tune-anchor)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts.self_tune import nba_rows, run


def _write_game(proc: Path, d: str, home: str, away: str, as_of: str, raw_t=230.0, mkt_t=220.0, raw_m=-4.0, spread=2.5):
    rec = {"market_anchor": {"model_total_raw": raw_t, "market_total": mkt_t, "model_margin_raw": raw_m,
                             "market_spread": spread, "market_line_as_of": as_of}}
    (proc / f"smart_sim_{d}_{home}_{away}.json").write_text(json.dumps(rec), encoding="utf-8")


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    proc = tmp_path / "nba_source" / "data" / "processed"
    proc.mkdir(parents=True)
    sched = [{"date_est": "2026-12-10", "home_tricode": "BOS", "away_tricode": "NYK", "datetime_utc": "2026-12-11T00:30:00Z"},
             {"date_est": "2026-12-10", "home_tricode": "LAL", "away_tricode": "DEN", "datetime_utc": "2026-12-11T03:30:00Z"}]
    (proc / "schedule_2026_27.json").write_text(json.dumps(sched), encoding="utf-8")
    (proc / "recon_games_2026-12-10.csv").write_text(
        "date,home_tri,away_tri,home_pts,visitor_pts\n2026-12-10,BOS,NYK,110,104\n2026-12-10,LAL,DEN,100,120\n"
        "2026-12-10,MIA,ORL,99,98\n", encoding="utf-8")
    _write_game(proc, "2026-12-10", "BOS", "NYK", "2026-12-10T22:00:00+00:00")       # pregame: kept
    _write_game(proc, "2026-12-10", "LAL", "DEN", "2026-12-11T04:00:00+00:00")       # after the tip: refused
    return tmp_path                                                                   # MIA_ORL: no sim


def test_export_rows_and_refusals(root: Path, tmp_path: Path):
    out = tmp_path / "out"
    res = nba_rows.export(root, "2026-10-21", "2026-12-14", out)
    assert res["refusals"] == {"line_at_or_after_tip": 1, "no_sim": 1}
    total = [json.loads(x) for x in (out / "nba_total_anchor.jsonl").read_text().splitlines()]
    margin = [json.loads(x) for x in (out / "nba_margin_anchor.jsonl").read_text().splitlines()]
    assert total == [{"game": "2026-12-10|NYK@BOS", "date": "2026-12-10", "y": 214.0, "raw": 230.0, "market": 220.0}]
    # the home margin is minus the home spread
    assert margin == [{"game": "2026-12-10|NYK@BOS", "date": "2026-12-10", "y": 6.0, "raw": -4.0, "market": -2.5}]


def test_predict_is_the_anchor_blend():
    rows = [{"raw": 230.0, "market": 220.0}]
    assert nba_rows.predict_anchor(rows, 0.0) == [230.0]
    assert nba_rows.predict_anchor(rows, 1.0) == [220.0]
    assert nba_rows.predict_anchor(rows, 0.7) == [pytest.approx(223.0)]


def test_declarations_validate():
    decls = run.load_declarations("basketball")
    assert {d["id"] for d in decls} == {"basketball.nba_total_anchor_w", "basketball.nba_margin_anchor_w"}
    for d in decls:
        assert run.validate(d) == []
        assert d["data"]["predict"] == "scripts.self_tune.nba_rows:predict_anchor"

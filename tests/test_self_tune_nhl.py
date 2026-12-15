"""NHL self-tune declaration: valid, the hook is exact at a = 0 and a = a0, the exporter writes graded freeze rows."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from scripts.self_tune import adapters, run
from scripts.self_tune import nhl_rows


def test_declaration_valid_and_targets_the_read_key():
    decls = [d for d in run.load_declarations("nhl")]
    assert [d["id"] for d in decls] == ["nhl.market_anchor_weight"]
    d = decls[0]
    assert run.validate(d) == []
    assert d["impact"] == "betting"
    assert d["target"]["env_key"] == "SYNDICATE_NHL_MARKET_ANCHOR_WEIGHT"
    from syndicate.features.nhl.sim_engine.hockeysim import market_anchoring
    assert market_anchoring.ENV_ANCHOR_WEIGHT == d["target"]["env_key"]  # reachability: the engine reads it


def test_predict_hook_exact_points():
    rows = [{"raw": 0.60, "served": 0.55, "a0": 0.35}]
    assert abs(nhl_rows.predict_anchor(rows, 0.0)[0] - 0.60) < 1e-12
    assert abs(nhl_rows.predict_anchor(rows, 0.35)[0] - 0.55) < 1e-12
    assert nhl_rows.predict_anchor(rows, 0.2)[0] != nhl_rows.predict_anchor(rows, 0.35)[0]


class _Finals:
    def final(self, home, away, commence):
        return (3.0, 1.0)


def test_export_rows_feed_the_adapter(tmp_path: Path):
    d = "2026-12-09"
    proc = tmp_path / "nhl_source" / "data" / "processed"
    proc.mkdir(parents=True)
    with (proc / f"predictions_{d}.period_freeze.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["home", "away", "anchor_state", "p_home_ml", "p_home_ml_raw",
                                           "anchor_weight", "home_ml_odds", "away_ml_odds", "frozen_at"])
        w.writeheader()
        w.writerow({"home": "Boston Bruins", "away": "Detroit Red Wings", "anchor_state": "anchored",
                    "p_home_ml": 0.58, "p_home_ml_raw": 0.62, "anchor_weight": 0.35, "home_ml_odds": -140,
                    "away_ml_odds": 120, "frozen_at": "2026-12-09T15:00:00Z"})
    q = tmp_path / "nhl_source" / "tracking" / "book_quotes"
    q.mkdir(parents=True)
    (q / f"{d}.jsonl").write_text(json.dumps({"home_team": "Boston Bruins", "away_team": "Detroit Red Wings",
                                              "commence_time": "2026-12-10T00:00:00Z"}) + "\n", encoding="utf-8")
    res = nhl_rows.export(tmp_path, d, d, _Finals())
    assert res["rows"] == 1
    games = adapters.rows_jsonl_games(Path(res["path"]), {"predict": "scripts.self_tune.nhl_rows:predict_anchor"})
    assert len(games) == 1 and games[0]["date"] == d
    assert abs(games[0]["loss"](0.35) - (0.58 - 1) ** 2) < 1e-12


def test_pregame_rows_prefers_history_last_write_before_puck_drop(tmp_path: Path):
    from scripts.nhl_anchor_weight_grade import pregame_rows

    d = "2026-12-20"
    with (tmp_path / f"predictions_{d}.history.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["home", "away", "anchor_state", "p_home_ml", "written_at"])
        w.writeheader()
        w.writerow({"home": "Boston Bruins", "away": "Detroit Red Wings", "anchor_state": "no_market",
                    "p_home_ml": 0.60, "written_at": "2026-12-18T12:00:00Z"})
        w.writerow({"home": "Boston Bruins", "away": "Detroit Red Wings", "anchor_state": "anchored",
                    "p_home_ml": 0.57, "written_at": "2026-12-20T23:00:00Z"})
        w.writerow({"home": "Boston Bruins", "away": "Detroit Red Wings", "anchor_state": "anchored",
                    "p_home_ml": 0.80, "written_at": "2026-12-21T01:30:00Z"})  # in-play rewrite
    from scripts.nhl_period_grade import _norm
    starts = {(_norm("Boston Bruins"), _norm("Detroit Red Wings")): "2026-12-21T00:00:00Z"}
    rows = pregame_rows(tmp_path, d, starts)
    assert len(rows) == 1 and rows[0]["anchor_state"] == "anchored" and float(rows[0]["p_home_ml"]) == 0.57
    assert rows[0]["frozen_at"] == "2026-12-20T23:00:00Z"

"""Football self-tune declarations: valid, hooks exact at a = 0 and a = 1, exporter writes graded rows."""
from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path

from scripts.self_tune import adapters, run
from scripts.self_tune import ncaaf_rows


def test_declarations_valid_and_target_the_read_keys():
    decls = run.load_declarations("football")
    assert [d["id"] for d in decls] == ["football.ncaaf_total_close_anchor", "football.ncaaf_margin_close_anchor"]
    for d in decls:
        assert run.validate(d) == []
        assert d["impact"] == "betting"
    from syndicate.features.ncaaf import total_anchor
    assert decls[0]["target"]["env_key"] == total_anchor.ENV
    assert decls[1]["target"]["env_key"] == total_anchor.MARGIN_ENV


def test_predict_exact_points():
    rows = [{"total_mean": 50.0, "total_stdev": 14.0, "close_total": 58.0,
             "margin_mean": 3.0, "margin_stdev": 16.0, "close_margin": 10.0}]
    assert ncaaf_rows.predict_anchor(rows, 1.0)[0] == 0.5
    assert ncaaf_rows.predict_margin_anchor(rows, 1.0)[0] == 0.5
    assert ncaaf_rows.predict_anchor(rows, 0.0)[0] < 0.5  # sim below the close -> under favoured
    assert ncaaf_rows.predict_margin_anchor(rows, 0.0)[0] < 0.5
    assert ncaaf_rows.predict_anchor(rows, 0.5)[0] > ncaaf_rows.predict_anchor(rows, 0.0)[0]


def test_export_on_fake_root(tmp_path: Path, monkeypatch):
    from syndicate.features.ncaaf import oddsapi_lines
    monkeypatch.setattr(oddsapi_lines, "resolve_team", lambda n: str(n).split()[0])
    src = tmp_path / "ncaaf_source"
    (src / "historical_truth").mkdir(parents=True)
    (src / "data").mkdir()
    (src / "tracking" / "book_quotes").mkdir(parents=True)
    games = [{"id": 1, "season": 2026, "seasonType": "regular", "startDate": "2026-10-03T23:00:00.000Z",
              "completed": True, "homeTeam": "Delaware", "awayTeam": "Liberty", "homePoints": 30, "awayPoints": 20}]
    with gzip.open(src / "historical_truth" / "games_2026.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(games, fh)
    with (src / "data" / "smartsim2_projections_2026_wk5.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["game_id", "home_team", "away_team", "margin_mean", "total_mean",
                                           "margin_stdev", "total_stdev", "generated_at"])
        w.writeheader()
        w.writerow({"game_id": 1, "home_team": "Delaware", "away_team": "Liberty", "margin_mean": 4.0,
                    "total_mean": 52.0, "margin_stdev": 16.0, "total_stdev": 14.0,
                    "generated_at": "2026-10-02T10:00:00+00:00"})
    def q(market, sel, line, price):
        return {"captured_at": "2026-10-03T20:00:00+00:00", "kind": "game", "event_id": "e1",
                "commence_time": "2026-10-03T23:00:00Z", "home_team": "Delaware Blue Hens",
                "away_team": "Liberty Flames", "bookmaker": "fanduel", "market": market, "segment": "full",
                "selection": sel, "line": line, "price": price}
    quotes = [q("totals", "over", 48.5, -110), q("totals", "under", 48.5, -110),
              q("spreads", "home", -7.5, -110), q("spreads", "away", 7.5, -110)]
    (src / "tracking" / "book_quotes" / "2026-10-03.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in quotes), encoding="utf-8")
    res = ncaaf_rows.export(tmp_path, "2026-10-03", "2026-10-03")
    assert res["total"]["rows"] == 1 and res["margin"]["rows"] == 1, res
    games_t = adapters.rows_jsonl_games(Path(res["total"]["path"]), {"predict": "scripts.self_tune.ncaaf_rows:predict_anchor"})
    assert len(games_t) == 1 and games_t[0]["date"] == "2026-10-03"
    assert abs(games_t[0]["loss"](1.0) - 0.25) < 1e-12  # a = 1 -> p = 0.5; y = 1 (50 > 48.5)
    row = json.loads(Path(res["margin"]["path"]).read_text().splitlines()[0])
    assert row["close_margin"] == 7.5 and row["y"] == 1  # home won by 10 > 7.5

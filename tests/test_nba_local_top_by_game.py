"""`props_recommendations_top_by_game_<D>.json` on a run whose outputs already live in processed_root (the fleet),
behind SYNDICATE_NBA_LOCAL_TOP_BY_GAME (absent = off). Basketball owner, lane `nba-live-projection`, 2026-12-09.

/nba/props reads only that file. `_materialize_artifact_bundle` builds it inside `if not reuse_local_processed:`,
and on the fleet the recommendations CSV's folder IS processed_root, so the fleet had no such file after 2026-06-10
while props_recommendations_<D>.csv was written daily. The OFF arm must leave the file absent; the ON arm builds it
through the real materialize path from real-format CSVs.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from scripts import refresh_nba_oddsapi_props as nba

DATE = "2026-12-08"
ENV = "SYNDICATE_NBA_LOCAL_TOP_BY_GAME"


def _write_inputs(processed: Path) -> Path:
    processed.mkdir(parents=True, exist_ok=True)
    with (processed / f"game_cards_{DATE}.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["game_id", "home_tri", "away_tri", "home_team", "visitor_team"])
        w.writeheader()
        w.writerow({"game_id": "0022600301", "home_tri": "MEM", "away_tri": "SAS",
                    "home_team": "Memphis Grizzlies", "visitor_team": "San Antonio Spurs"})
    recs = processed / f"props_recommendations_{DATE}.csv"
    with recs.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["player", "team", "model", "top_play", "top_play_reasons", "top_play_explain"])
        w.writeheader()
        for i, (player, team, ev) in enumerate((("Ja Morant", "MEM", 6.1), ("Victor Wembanyama", "SAS", 4.2))):
            w.writerow({
                "player": player, "team": team, "model": json.dumps({"pts": 24.0 + i}),
                "top_play": json.dumps({"market": "player_points", "side": "OVER", "line": 22.5, "price": -110,
                                        "ev_pct": ev, "p_win": 0.55}),
                "top_play_reasons": json.dumps(["minutes up"]), "top_play_explain": "test",
            })
    return recs


@pytest.fixture
def fleet_layout(tmp_path, monkeypatch):
    """artifact_root whose data/processed already holds the run's outputs (source dir == processed_root)."""
    artifact_root = tmp_path / "nba_source"
    processed = artifact_root / "data" / "processed"
    recs = _write_inputs(processed)
    # the side exports at the end of the function read history files this test does not need
    monkeypatch.setattr(nba, "_refresh_boxscores_history_artifact", lambda **_k: None)
    monkeypatch.setattr(nba, "_export_team_advanced_stats_artifacts", lambda **_k: None)
    monkeypatch.setattr(nba, "_export_live_snapshot_artifacts", lambda **_k: {})
    state = {"date": DATE, "recs_path": str(recs), "reused_existing_outputs": True}
    return artifact_root, processed, state


def _run(artifact_root: Path, state: dict) -> dict:
    return nba._materialize_artifact_bundle(state=dict(state), artifact_root=artifact_root, source_root=artifact_root)


def test_off_leaves_no_top_by_game(fleet_layout, monkeypatch):
    artifact_root, processed, state = fleet_layout
    monkeypatch.delenv(ENV, raising=False)
    copied = _run(artifact_root, state)
    assert "top_by_game_path" not in copied
    assert not (processed / f"props_recommendations_top_by_game_{DATE}.json").exists()


@pytest.mark.parametrize("value", ["off", "0", "", "shadow"])
def test_non_on_values_are_off(fleet_layout, monkeypatch, value):
    artifact_root, processed, state = fleet_layout
    monkeypatch.setenv(ENV, value)
    _run(artifact_root, state)
    assert not (processed / f"props_recommendations_top_by_game_{DATE}.json").exists()


def test_on_builds_top_by_game_through_materialize(fleet_layout, monkeypatch):
    artifact_root, processed, state = fleet_layout
    monkeypatch.setenv(ENV, "on")
    copied = _run(artifact_root, state)
    out = processed / f"props_recommendations_top_by_game_{DATE}.json"
    assert copied.get("top_by_game_path") == str(out)
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["date"] == DATE
    assert [r["player"] for r in doc["data"]] == ["Ja Morant", "Victor Wembanyama"]  # ranked by ev_pct
    assert {r["game_key"] for r in doc["data"]} == {"SAS@MEM"}


def test_on_rebuilds_when_the_csv_is_newer(fleet_layout, monkeypatch):
    artifact_root, processed, state = fleet_layout
    monkeypatch.setenv(ENV, "on")
    _run(artifact_root, state)
    out = processed / f"props_recommendations_top_by_game_{DATE}.json"
    first = json.loads(out.read_text(encoding="utf-8"))
    import os, time
    old = time.time() - 600
    os.utime(out, (old, old))
    recs = processed / f"props_recommendations_{DATE}.csv"
    rows = list(csv.DictReader(recs.open(encoding="utf-8")))
    rows[1]["top_play"] = json.dumps({"market": "player_points", "side": "OVER", "line": 22.5, "price": -110,
                                      "ev_pct": 9.0, "p_win": 0.6})
    with recs.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    _run(artifact_root, state)
    second = json.loads(out.read_text(encoding="utf-8"))
    assert [r["player"] for r in first["data"]][0] == "Ja Morant"
    assert [r["player"] for r in second["data"]][0] == "Victor Wembanyama"


def test_page_reads_the_built_file(fleet_layout, monkeypatch):
    """The reader the page uses finds rows once ON has built the file (and none with it OFF)."""
    from syndicate.features.nba import props as nba_props
    artifact_root, processed, state = fleet_layout
    monkeypatch.setattr(nba_props, "processed_path", lambda name: processed / name)
    monkeypatch.setattr(nba_props, "_live_team_context", lambda _d: {})
    monkeypatch.delenv(ENV, raising=False)
    _run(artifact_root, state)
    off_rows = nba_props._summary_rows(nba_props.load_json(processed / f"props_recommendations_top_by_game_{DATE}.json") or {})
    monkeypatch.setenv(ENV, "on")
    _run(artifact_root, state)
    on_rows = nba_props._summary_rows(nba_props.load_json(processed / f"props_recommendations_top_by_game_{DATE}.json") or {})
    assert off_rows == [] and len(on_rows) == 2

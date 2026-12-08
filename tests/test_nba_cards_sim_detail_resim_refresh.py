"""`cards_sim_detail_<D>.json` takes a game's newer PRE-TIP re-sim (basketball owner, lane `nba-live-projection`,
2026-12-08), behind SYNDICATE_NBA_CARDS_SIM_DETAIL_REFRESH (absent = off).

The file is written once (~06:00Z) and #778 only adds missing games, so the board's NBA prop join priced every game
from the day's first sim: DEN@DET 11-30 kept Murray / Braun / Gordon at 30-38 minutes after the injury report ruled
them out. Each behaviour has an OFF arm that must differ.
"""
from __future__ import annotations

import csv
import json
import os
import time
from pathlib import Path

import pytest

from scripts import refresh_nba_oddsapi_props as nba
from syndicate.features.shared import nba_projections

DATE = "2026-11-30"
ENV = "SYNDICATE_NBA_CARDS_SIM_DETAIL_REFRESH"


def _sim(home: str, away: str, players: dict[str, float]) -> dict:
    return {
        "home": home,
        "away": away,
        "date": DATE,
        "n_sims": 100,
        "players": {
            "home": [{"player_name": n, "min_mean": m, "team": home} for n, m in players.items() if n.startswith("H ")],
            "away": [{"player_name": n, "min_mean": m, "team": away} for n, m in players.items() if n.startswith("A ")],
        },
    }


def _write_sim(processed: Path, home: str, away: str, players: dict[str, float], mtime: float) -> None:
    path = processed / f"smart_sim_{DATE}_{home}_{away}.json"
    path.write_text(json.dumps(_sim(home, away, players)), encoding="utf-8")
    os.utime(path, (mtime, mtime))


def _schedule(processed: Path, tips: dict[tuple[str, str], str]) -> None:
    with (processed / "schedule_2026-27.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["date_est", "home_tricode", "away_tricode", "datetime_utc"])
        writer.writeheader()
        for (home, away), tip in tips.items():
            writer.writerow({"date_est": DATE, "home_tricode": home, "away_tricode": away, "datetime_utc": tip})


T0 = time.time() - 10 * 3600  # the morning build
TIP_FUTURE = "2099-01-01T00:10:00Z"


@pytest.fixture()
def roots(tmp_path: Path, monkeypatch) -> tuple[Path, Path]:
    monkeypatch.delenv(ENV, raising=False)
    processed = tmp_path / "data" / "processed"
    processed.mkdir(parents=True)
    return tmp_path, processed


def _export(source_root: Path, processed: Path, log_file: Path | None = None) -> None:
    nba._export_cards_sim_detail_snapshot(source_root=source_root, date_str=DATE, processed_root=processed, log_file=log_file)


def _cards(processed: Path) -> Path:
    return processed / f"cards_sim_detail_{DATE}.json"


def _names(processed: Path) -> dict[str, list[str]]:
    games = json.loads(_cards(processed).read_text(encoding="utf-8"))["games"]
    return {f"{g['away_tri']}@{g['home_tri']}": sorted(p["player_name"] for s in ("home", "away") for p in g["sim"]["players"][s])
            for g in games}


def _morning_then_injury_report(source_root: Path, processed: Path, tip: str = TIP_FUTURE) -> None:
    """06:00Z: DEN@DET simmed with Murray and exported. Afternoon: the report rules Murray out and the game re-sims."""
    _schedule(processed, {("DET", "DEN"): tip})
    _write_sim(processed, "DET", "DEN", {"H Cade": 34.0, "A Murray": 38.0, "A Jokic": 35.0}, T0)
    _export(source_root, processed)
    os.utime(_cards(processed), (T0 + 60, T0 + 60))
    _write_sim(processed, "DET", "DEN", {"H Cade": 34.0, "A Jokic": 36.0, "A Strawther": 24.0}, T0 + 3 * 3600)


def test_absent_is_off_and_the_entry_stays_the_first_sim(roots) -> None:
    source_root, processed = roots
    _morning_then_injury_report(source_root, processed)
    before = _cards(processed).read_bytes()

    _export(source_root, processed)

    assert _cards(processed).read_bytes() == before
    assert "A Murray" in _names(processed)["DEN@DET"]


def test_on_takes_the_newer_pre_tip_sim(roots, monkeypatch) -> None:
    source_root, processed = roots
    _morning_then_injury_report(source_root, processed)
    monkeypatch.setenv(ENV, "on")

    _export(source_root, processed)

    assert _names(processed)["DEN@DET"] == ["A Jokic", "A Strawther", "H Cade"]
    game = json.loads(_cards(processed).read_text(encoding="utf-8"))["games"][0]
    assert game["sim_source_mtime"] == pytest.approx(T0 + 3 * 3600)
    built = nba._build_cards_sim_detail_from_local_smart_sim(processed_root=processed, date_str=DATE)[0]
    assert {k: v for k, v in game.items() if k != "sim_source_mtime"} == built


def test_on_reaches_the_board_prop_index(roots, monkeypatch) -> None:
    """Reachability: the pregame prop join (`load_nba_prop_projections`) sees the re-sim's pool, off != on."""
    source_root, processed = roots
    _morning_then_injury_report(source_root, processed)
    monkeypatch.setattr(nba_projections, "nba_processed_file", lambda name: processed / name if (processed / name).exists() else None)

    off = set(nba_projections.load_nba_prop_projections(DATE).by_player)
    monkeypatch.setenv(ENV, "on")
    _export(source_root, processed)
    on = set(nba_projections.load_nba_prop_projections(DATE).by_player)

    assert off != on
    assert any("murray" in k for k in off) and not any("murray" in k for k in on)
    assert any("strawther" in k for k in on)


def test_shadow_logs_and_writes_nothing(roots, monkeypatch) -> None:
    source_root, processed = roots
    _morning_then_injury_report(source_root, processed)
    monkeypatch.setenv(ENV, "shadow")
    before = _cards(processed).read_bytes()
    log = source_root / "run.log"

    _export(source_root, processed, log)

    assert _cards(processed).read_bytes() == before
    assert "CARDS_SIM_DETAIL_RESIM_REFRESH date=2026-11-30 mode=shadow would_replace=1 games=['DEN@DET']" in log.read_text(encoding="utf-8")


def test_a_sim_written_after_tip_is_never_taken(roots, monkeypatch) -> None:
    source_root, processed = roots
    tip = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 + 2 * 3600))  # the re-sim lands an hour after tip
    _morning_then_injury_report(source_root, processed, tip=tip)
    monkeypatch.setenv(ENV, "on")
    before = _cards(processed).read_bytes()
    log = source_root / "run.log"

    _export(source_root, processed, log)

    assert _cards(processed).read_bytes() == before
    assert "after_tip_skipped=['DEN@DET']" in log.read_text(encoding="utf-8")


def test_an_older_or_same_sim_rewrites_nothing(roots, monkeypatch) -> None:
    source_root, processed = roots
    _schedule(processed, {("DET", "DEN"): TIP_FUTURE})
    _write_sim(processed, "DET", "DEN", {"H Cade": 34.0, "A Murray": 38.0}, T0)
    _export(source_root, processed)
    os.utime(_cards(processed), (T0 + 60, T0 + 60))
    monkeypatch.setenv(ENV, "on")
    data, stamp = _cards(processed).read_bytes(), _cards(processed).stat().st_mtime_ns

    _export(source_root, processed)

    assert _cards(processed).read_bytes() == data
    assert _cards(processed).stat().st_mtime_ns == stamp


def test_a_second_resim_replaces_again_by_its_stamp(roots, monkeypatch) -> None:
    source_root, processed = roots
    _morning_then_injury_report(source_root, processed)
    monkeypatch.setenv(ENV, "on")
    _export(source_root, processed)
    _write_sim(processed, "DET", "DEN", {"H Cade": 34.0, "A Jokic": 37.0, "A Braun": 30.0}, T0 + 5 * 3600)

    _export(source_root, processed)

    assert _names(processed)["DEN@DET"] == ["A Braun", "A Jokic", "H Cade"]


def test_a_failed_refresh_leaves_the_file_and_is_logged(roots, monkeypatch) -> None:
    source_root, processed = roots
    _morning_then_injury_report(source_root, processed)
    monkeypatch.setenv(ENV, "on")
    before = _cards(processed).read_bytes()

    def _boom(**_):
        raise OSError("disk full")

    monkeypatch.setattr(nba, "_refresh_resimmed_cards_sim_detail_games", _boom)
    log = source_root / "run.log"
    _export(source_root, processed, log)

    assert _cards(processed).read_bytes() == before
    assert "CARDS_SIM_DETAIL_RESIM_REFRESH_FAILED date=2026-11-30 error=OSError('disk full')" in log.read_text(encoding="utf-8")


@pytest.mark.parametrize("raw,expected", [(None, "off"), ("", "off"), ("off", "off"), ("0", "off"), ("bogus", "off"),
                                          ("shadow", "shadow"), ("on", "on"), ("1", "on"), ("TRUE", "on")])
def test_mode_parsing(monkeypatch, raw, expected) -> None:
    if raw is None:
        monkeypatch.delenv(ENV, raising=False)
    else:
        monkeypatch.setenv(ENV, raw)
    assert nba._cards_sim_detail_refresh_mode() == expected

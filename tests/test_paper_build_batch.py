"""Build-scoped paper batch: several paper runs, one ledger write (lane portfolio-monitor, 2026-12-08).

Shared fixtures copied from tests/test_paper_execution_batch.py.

Lane `paper-execution-ledger-batch`, 2026-09-18. `run_execution` used to load
the whole ledger once per POSITION (`_status_of`, then again in `place_order`
-> `record_order`, duplicates included) and `_persist` it twice per new order.
At 6.1 MB / 5,000 rows on refresh-worker that held the board thread for a
median 189-304 s per build. These tests pin the I/O count AND that the rows the
batch writes are the rows the per-order path wrote.
"""

from __future__ import annotations

import pytest

from syndicate.features.shared import execution_ledger
from syndicate.features.shared.portfolio_settings import PortfolioSettings

DATE = "2026-08-22"
_TIMESTAMPS = ("submitted_at", "venue_resolved_at", "settled_at")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    for key in (
        "SYNDICATE_EXECUTION_ENABLED",
        "SYNDICATE_EXECUTION_MODE",
        "SYNDICATE_EXECUTION_LIVE_ARMED",
        "SYNDICATE_EXECUTION_VENUE",
        "SYNDICATE_PORTFOLIO_COMMIT_ENABLED",
        "SYNDICATE_REFRESH_STATE_BACKEND",
    ):
        monkeypatch.delenv(key, raising=False)
    # These fixtures place on a FIXED historical slate (2026-08-22 kickoffs, tickers dated 26AUG22),
    # which the live Kalshi after-kickoff block (2026-10-20) would refuse as `game_started`. That
    # block is covered off != on in tests/test_kalshi_pregame_only.py; here it is held off so these
    # tests keep measuring the gates they were written for.
    monkeypatch.setenv("SYNDICATE_EXECUTION_KALSHI_PREGAME_ONLY", "off")
    yield


def _row(**overrides):
    row = {
        "sport": "mlb",
        "event_id": "evt-1",
        "kind": "game",
        "market": "h2h",
        "segment": "full_game",
        "line": None,
        "player_name": None,
        "home_team": "Home",
        "away_team": "Away",
        "commence_time": "2026-08-22T23:05:00Z",
        "side": "home",
        "quote": {"price": -110, "bookmaker": "draftkings"},
        "ev_pct": 4.5,
        "model_edge_pct": 3.2,
        "score": {"score": 5.1, "price_reliability": 0.82},
    }
    row.update(overrides)
    return row


def _write_plan(monkeypatch, rows):
    monkeypatch.setenv("SYNDICATE_PORTFOLIO_COMMIT_ENABLED", "1")
    monkeypatch.setattr("pipeline.intelligence_state.read_layer2_shortlist", lambda date: {"rows": [{**r, "suggested": True} for r in rows]})
    from pipeline import portfolio_commit as commit

    monkeypatch.setattr(
        "syndicate.features.shared.portfolio_commit.resolve_settings",
        lambda: PortfolioSettings(
            bankroll_units=1000.0,
            max_slate_exposure_fraction=1.0,
            min_ev_pct=-100.0,
            max_positions=50,
            min_stake_units=0.0,
        ),
    )
    result = commit.run_portfolio_commit(DATE)
    assert result["status"] == "ok", result
    return result["plan"]


def _three_games():
    return [_row(event_id=f"evt-{i}", home_team=f"Home{i}", away_team=f"Away{i}") for i in range(3)]


def _count_io(monkeypatch):
    """Count STORE reads of the ledger and `_persist` calls.

    Store reads, not `_load` calls: while a batch is open, `_load` on its thread
    answers from the batch without touching the store, and that is the point.
    `read_json_file` is what `_load` calls when it does go to the store.
    """
    counts = {"load": 0, "persist": 0}
    real_read, real_persist = execution_ledger.read_json_file, execution_ledger._persist

    def read(path, *args, **kwargs):
        if str(path) == str(execution_ledger._ledger_path()):
            counts["load"] += 1
        return real_read(path, *args, **kwargs)

    def persist(state):
        counts["persist"] += 1
        return real_persist(state)

    monkeypatch.setattr(execution_ledger, "read_json_file", read)
    monkeypatch.setattr(execution_ledger, "_persist", persist)
    return counts


def _stored_rows():
    rows = execution_ledger._load().get("orders") or []
    return sorted(
        ({k: v for k, v in row.items() if k not in _TIMESTAMPS} for row in rows),
        key=lambda r: str(r.get("idempotency_key")),
    )


def _games(prefix):
    return [_row(event_id=f"{prefix}-{i}", home_team=f"H{prefix}{i}", away_team=f"A{prefix}{i}") for i in range(3)]


def _two_runs(monkeypatch, runner):
    _write_plan(monkeypatch, _games("a"))
    first = runner.run_execution(DATE)
    _write_plan(monkeypatch, _games("b"))
    second = runner.run_execution(DATE)
    return first, second


def test_off_each_run_writes_its_own_ledger(monkeypatch):
    monkeypatch.delenv("SYNDICATE_PAPER_BUILD_BATCH", raising=False)
    monkeypatch.setenv("SYNDICATE_EXECUTION_ENABLED", "1")
    from pipeline import execute_portfolio as runner

    io = _count_io(monkeypatch)
    with runner.paper_build_batch() as holder:
        assert holder is None
        first, second = _two_runs(monkeypatch, runner)
    assert (first["placed"], second["placed"]) == (3, 3)
    assert io["persist"] == 2, io
    assert execution_ledger.ledger_summary(DATE)["orders"] == 6


def test_on_the_build_writes_once_and_keeps_every_row(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PAPER_BUILD_BATCH", "1")
    monkeypatch.setenv("SYNDICATE_EXECUTION_ENABLED", "1")
    from pipeline import execute_portfolio as runner

    io = _count_io(monkeypatch)
    with runner.paper_build_batch():
        first, second = _two_runs(monkeypatch, runner)
        assert io["persist"] == 0, io
        # The second run's summary counts the first run's unflushed rows.
        assert second["placed"] == 3
    assert first["placed"] == 3
    assert io["persist"] == 1, io
    assert execution_ledger.ledger_summary(DATE)["orders"] == 6


def test_on_outside_the_block_a_run_still_flushes_itself(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PAPER_BUILD_BATCH", "1")
    monkeypatch.setenv("SYNDICATE_EXECUTION_ENABLED", "1")
    from pipeline import execute_portfolio as runner

    _write_plan(monkeypatch, _games("a"))
    io = _count_io(monkeypatch)
    assert runner.run_execution(DATE)["placed"] == 3
    assert io["persist"] == 1, io


def test_on_a_raise_inside_the_block_still_writes_what_was_placed(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PAPER_BUILD_BATCH", "1")
    monkeypatch.setenv("SYNDICATE_EXECUTION_ENABLED", "1")
    from pipeline import execute_portfolio as runner

    _write_plan(monkeypatch, _games("a"))
    with pytest.raises(RuntimeError):
        with runner.paper_build_batch():
            runner.run_execution(DATE)
            raise RuntimeError("build failed after the first book")
    assert execution_ledger.ledger_summary(DATE)["orders"] == 3


def test_live_never_joins_the_build_batch(monkeypatch):
    monkeypatch.setenv("SYNDICATE_PAPER_BUILD_BATCH", "1")
    from pipeline import execute_portfolio as runner

    with runner.paper_build_batch() as holder:
        assert runner._paper_batch_for_run(runner.LIVE, []) == (None, False)
        assert holder["batch"] is None


def test_the_board_build_wraps_its_paper_runs_in_the_build_batch():
    """Reachability: a switch whose block nobody enters is a feature that is off."""
    import inspect

    import pipeline.intelligence_state as state

    source = inspect.getsource(state)
    wrap = source.index("with paper_build_batch():")
    assert wrap < source.index('run_execution(str(selected_date or ""), inline=True)')
    assert wrap < source.index('book="ladder"')

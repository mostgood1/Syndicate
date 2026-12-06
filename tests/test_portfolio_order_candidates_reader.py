"""Order-candidates reader in portfolio_commit: off by default, named refusals, dedupe, suggested gate intact."""

from __future__ import annotations

from datetime import datetime, timezone

from pipeline import portfolio_commit as pc

DAY = "2026-12-06"
NOW = datetime(2026, 12, 6, 23, 0, tzinfo=timezone.utc).timestamp()


def _row(player, line, side="over", suggested=True, kind="prop", sport="nba"):
    return {"sport": sport, "kind": kind, "event_id": "e1", "market": "player_points", "segment": "full",
            "player_name": player, "line": line, "side": side, "suggested": suggested}


def _payload(rows, *, date=DAY, generated_at="2026-12-06T22:30:00Z"):
    return {"version": 1, "date": date, "generated_at": generated_at, "rows": rows}


def test_absent_flag_is_off_and_never_reads(monkeypatch):
    monkeypatch.delenv(pc.ORDER_CANDIDATES_READER_ENV, raising=False)
    rows = [_row("A", 20.5)]

    def _boom(_):
        raise AssertionError("must not read when off")

    out, report = pc.merge_order_candidates(rows, DAY, read=_boom)
    assert out is rows and report == {"enabled": False}


def test_on_adds_only_new_prop_rows_and_marks_them(monkeypatch):
    monkeypatch.setenv(pc.ORDER_CANDIDATES_READER_ENV, "on")
    shortlist = [_row("A", 20.5)]
    cands = [_row("A", 20.5), _row("B", 15.5), _row("B", 15.5, side="under", suggested=False),
             _row("C", 0, kind="game")]
    out, report = pc.merge_order_candidates(shortlist, DAY, read=lambda d: _payload(cands), now=NOW)
    assert report["status"] == "merged" and report["added"] == 2 and report["already_on_shortlist"] == 1
    assert [r["player_name"] for r in out] == ["A", "B", "B"]
    assert all(r.get("order_candidate") for r in out[1:]) and "order_candidate" not in out[0]
    kept, gate = pc.suggested_rows(out)
    assert [r["player_name"] for r in kept] == ["A", "B"] and gate["not_suggested"] == 1


def test_named_refusals_leave_rows_unchanged():
    rows = [_row("A", 20.5)]
    cases = {
        "artifact_absent": lambda d: None,
        "date_mismatch": lambda d: _payload([_row("B", 1.5)], date="2026-12-05"),
        "stale": lambda d: _payload([_row("B", 1.5)], generated_at="2026-12-06T18:00:00Z"),
    }
    for reason, read in cases.items():
        out, report = pc.merge_order_candidates(rows, DAY, read=read, enabled=True, now=NOW)
        assert out == rows and report["status"] == reason, reason


def test_module_absent_is_named(monkeypatch):
    import builtins

    real = builtins.__import__

    def _no_module(name, *a, **k):
        if name.endswith("layer2_order_candidates"):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", _no_module)
    out, report = pc.merge_order_candidates([], DAY, enabled=True, now=NOW)
    assert out == [] and report["status"] == "module_absent"


def test_join_rows_see_the_candidates_only_when_on(monkeypatch):
    import pipeline.intelligence_state as ist

    monkeypatch.setattr(ist, "read_layer2_shortlist", lambda d: {"rows": [_row("A", 20.5)]})
    monkeypatch.setattr(pc, "merge_order_candidates",
                        lambda rows, d, **k: (rows + [_row("B", 15.5)], {"status": "merged"})
                        if pc.order_candidates_reader_enabled() else (rows, {"enabled": False}))
    monkeypatch.delenv(pc.ORDER_CANDIDATES_READER_ENV, raising=False)
    assert len(pc._board_rows_for_join(DAY)) == 1
    monkeypatch.setenv(pc.ORDER_CANDIDATES_READER_ENV, "1")
    assert len(pc._board_rows_for_join(DAY)) == 2

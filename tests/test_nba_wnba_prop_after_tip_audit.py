from __future__ import annotations

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("aud", Path(__file__).resolve().parents[1] / "scripts" / "nba_wnba_prop_after_tip_audit.py")
aud = importlib.util.module_from_spec(spec)
spec.loader.exec_module(aud)


def r(key, mode, sub, view="neutral", sport="nba", market="player_points", date="2026-12-22", pnl=-1.0):
    return {"idempotency_key": key, "mode": mode, "sport": sport, "market": market, "selected_date": date,
            "commence_time": "2026-12-22T00:10:00Z", "submitted_at": sub, "sim_view": view, "fill_stake_dollars": 2.0, "pnl_dollars": pnl}


def _dedup(rows):
    import json, tempfile
    f = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8'); json.dump(rows, f); f.close()
    return aud.load(None, f.name)


def test_groups_live_paper_pregame_and_after_tip_by_view():
    rows = [r("a", "live", "2026-12-21T23:00:00Z"), r("b", "live", "2026-12-22T00:20:00Z"),
            r("c", "paper", "2026-12-22T00:40:00Z", view="live_agrees"), r("d", "paper", "2026-12-22T00:40:00Z", view="neutral"),
            r("e", "paper", "2026-12-22T00:40:00Z", sport="nhl"), r("f", "paper", "2026-12-22T00:40:00Z", market="totals")]
    out = aud.audit(rows, "2026-12-22")
    assert set(out) == {"live/pregame_order", "live/after_tip/pregame_view", "paper/after_tip/in_play_lens", "paper/after_tip/pregame_view"}
    assert out["paper/after_tip/pregame_view"]["n"] == 1 and out["paper/after_tip/pregame_view"]["median_min_after_tip"] == 30
    assert out["live/after_tip/pregame_view"]["n"] == 1 and out["paper/after_tip/in_play_lens"]["n"] == 1


def test_since_submitted_floor_and_dedupe():
    rows = [r("a", "paper", "2026-12-22T00:20:00Z"), r("b", "paper", "2026-12-22T09:00:00Z")]
    assert aud.audit(rows, "2026-12-22", "2026-12-22T08:38:00Z")["paper/after_tip/pregame_view"]["n"] == 1


def test_a_rewrite_after_tip_of_a_pregame_position_is_not_a_late_order():
    rows = [r("k", "paper", "2026-12-22T00:40:00Z"), r("k", "paper", "2026-12-21T23:00:00Z")]  # same key: first write pregame
    out = aud.audit(_dedup(rows), "2026-12-22")
    assert set(out) == {"paper/pregame_order"} and out["paper/pregame_order"]["n"] == 1

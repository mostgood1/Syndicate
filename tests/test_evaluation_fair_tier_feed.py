"""`scripts/evaluation_feeds/fair_tier_feed.py`: scheduled by the supervisor, pure helpers behave."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name, rel):
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location(name, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod  # dataclasses resolve their module by name
    spec.loader.exec_module(mod)
    return mod


def test_job_is_scheduled_and_points_at_the_script():
    lp = _load("lp_t", "scripts/local_production.py")
    job = {j.name: j for j in lp.SCHEDULED_JOBS}["evaluation-fair-tier"]
    assert (job.hour, job.minute) == (13, 50) and (ROOT / job.argv[0]).is_file()


def test_pregame_game_line_and_summary():
    m = _load("ftf_t", "scripts/evaluation_feeds/fair_tier_feed.py")
    o = {"market": "spreads", "submitted_at": "2026-12-01T00:00:00Z", "commence_time": "2026-12-01T01:00:00Z"}
    assert m.is_pregame_game_line(o)
    assert not m.is_pregame_game_line({**o, "submitted_at": "2026-12-01T02:00:00Z"})
    assert not m.is_pregame_game_line({**o, "market": "player_points"})
    rows = [{"event_id": f"e{i}", "fill_stake_dollars": 1.0, "pnl_dollars": 1.0 if i % 2 else -1.0,
             "fees_dollars": 0.02, "ev_pct": 4.0} for i in range(10)]
    s = m.summarise(rows)
    assert s["bets"] == 10 and s["roi"] == 0.0 and s["claimed_ev_pct"] == 4.0 and s["lo"] is not None

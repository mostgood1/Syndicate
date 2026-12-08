"""cell_tournament: BH discovery, forward-only confirmation (lane syndicate-decision-engine)."""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import cell_tournament as ct  # noqa: E402


def _row(i, day, value, sport="nba", rule="LIVE_as_placed"):
    return {"rule": rule, "date": day, "event": f"e{i}", "sport": sport, "market": "totals",
            "phase": "pregame", "venue": "kalshi", "ev_band": "ev2-3", "value": value}


def test_bh_controls_the_rejection_count():
    p = [("a", 0.001), ("b", 0.02), ("c", 0.04), ("d", 0.5)]
    assert ct.bh(p, 0.10) == {"a", "b", "c"}
    assert ct.bh(p, 0.01) == {"a"}


def test_a_losing_cell_survives_discovery_and_confirms_only_on_later_slates():
    old = [_row(i, "2026-11-01", -2.0 - (i % 3) * 0.5) for i in range(40)]
    noise = [_row(100 + i, "2026-11-01", (1.0 if i % 2 else -1.0), sport="nhl") for i in range(40)]
    res = ct.run(old + noise, {}, dt.date(2026, 11, 20))
    cells = {(s["rule"], s["cell"]) for s in res["survivors"]["loses"]}
    assert ("LIVE_as_placed", "sport=nba") in cells
    assert not any(c.startswith("sport=nhl") for _r, c in cells)
    key = "loses::LIVE_as_placed::sport=nba"
    assert res["tracked"][key]["status"] == "confirming"
    # The discovery rows themselves never count forward.
    assert res["tracked"][key]["forward"]["n"] == 0
    fwd = [_row(200 + i, "2026-11-25", -2.0 - (i % 3) * 0.5) for i in range(100)]
    res2 = ct.run(old + noise + fwd, {"tracked": res["tracked"]}, dt.date(2026, 11, 28))
    assert res2["tracked"][key]["status"] == "CONFIRMED"


def test_a_tracked_pair_drops_after_28_days_without_confirmation():
    old = [_row(i, "2026-11-01", -2.0 - (i % 3) * 0.5) for i in range(40)]
    res = ct.run(old, {}, dt.date(2026, 11, 20))
    res2 = ct.run(old, {"tracked": res["tracked"]}, dt.date(2026, 12, 20))
    assert res2["tracked"]["loses::LIVE_as_placed::sport=nba"]["status"] == "DROPPED"

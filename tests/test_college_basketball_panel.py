import importlib.util
import json
from pathlib import Path

_P = Path(__file__).resolve().parents[1] / "scripts" / "owner_watch" / "college_basketball_panel.py"
_spec = importlib.util.spec_from_file_location("college_basketball_panel", _P)
panel = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(panel)


def _f(**kw):
    base = {"sport": "ncaab", "family": "spread", "segment": "full", "date": "2026-12-12", "edge_pp": 12.0,
            "quote_age_seconds": 10.0, "state_period": 2, "event_id": "e1",
            "recorded_at": "2026-12-12T20:00:30+00:00", "live_state_as_of": "2026-12-12T20:00:00+00:00"}
    base.update(kw)
    return json.dumps(base)


def test_counts_follow_the_registered_rules():
    lines = [
        _f(),                                                  # S1-S4
        _f(event_id="e2", state_period=1),                     # S2/S4 only
        _f(event_id="e3", live_state_as_of="2026-12-12T20:00:25+00:00"),  # state newer than quote: S1/S2 only
        _f(event_id="e4", quote_age_seconds=31),               # stale: none
        _f(event_id="e5", edge_pp=-15),                        # |edge| counts
        _f(event_id="e6", date="2026-12-22"),                  # outside the window
        _f(event_id="w1", sport="wncaab", family="total", date="2026-12-10", state_period=3),
        _f(event_id="w2", sport="wncaab", family="total", date="2026-12-09"),  # before W1's window
    ]
    got = {c["rule"][:2]: c["games"] for c in panel.prereg_counts(lines)}
    assert got == {"S1": 3, "S2": 4, "S3": 2, "S4": 3, "W1": 1}

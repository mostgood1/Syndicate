"""Lane layer2-rail-monitor: the probe's independent flag verdict against the page's.

Measured 2026-12-01: the probe counted 77 "missed" flags. 47 were rows the rail's stale-state hold suppresses by design
(`live_stale_hold`, lane live-state-freshness-guard), and 30 were rows aged 180-300 s that the page stopped flagging on
11-30 when its max age now went 300 -> 180 s while the probe kept 300. Replayed over 11-30 and 12-01 with this verdict:
0 missed on both days.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import layer2_rail_monitor_probe as probe  # noqa: E402

FLAGGABLE = dict(gap=6.0, priced=40.0, age_now=150.0)


def test_held_row_that_would_flag_is_held_not_missed():
    assert probe.row_verdict(held=True, shown=False, **FLAGGABLE) == {"held"}


def test_unheld_row_that_would_flag_and_is_not_shown_is_missed():
    assert probe.row_verdict(held=False, shown=False, **FLAGGABLE) == {"missed"}


def test_held_row_the_page_shows_is_a_false_flag():
    # The page must never flag a held row (intelligence.html liveRowFreshEdge returns null first).
    assert probe.row_verdict(held=True, shown=True, **FLAGGABLE) == {"false"}


def test_shown_qualifying_row_is_clean():
    assert probe.row_verdict(held=False, shown=True, **FLAGGABLE) == set()


def test_quote_older_than_the_pages_180s_limit_is_dark_not_missed():
    # 12-01: 30 rows at 180-300 s were counted missed under the probe's old 300 s limit.
    assert probe.row_verdict(gap=6.0, priced=40.0, age_now=200.0, held=False, shown=False) == {"dark"}
    assert probe.row_verdict(gap=6.0, priced=40.0, age_now=180.0, held=False, shown=False) == {"missed"}


def test_off_differs_from_on_for_the_hold():
    # Reachability: the hold input changes the verdict (off != on).
    assert probe.row_verdict(held=False, shown=False, **FLAGGABLE) != probe.row_verdict(held=True, shown=False, **FLAGGABLE)


def test_small_gap_or_stale_pricing_never_counts():
    assert probe.row_verdict(gap=2.9, priced=40.0, age_now=150.0, held=False, shown=False) == set()
    assert probe.row_verdict(gap=6.0, priced=121.0, age_now=150.0, held=True, shown=False) == set()


def test_constant_drift_reports_differences_and_unread_limits():
    same = dict(probe.PROBE_CONSTANTS)
    assert probe.constant_drift(same) == []
    drifted = dict(same, LIVE_EDGE_MAX_AGE_NOW_SECONDS=300)
    assert probe.constant_drift(drifted) == [("LIVE_EDGE_MAX_AGE_NOW_SECONDS", 180.0, 300)]
    # An unread limit is reported, never taken as matching.
    assert {d[0] for d in probe.constant_drift({})} == set(probe.PROBE_CONSTANTS)
    assert {d[0] for d in probe.constant_drift(None)} == set(probe.PROBE_CONSTANTS)
    assert all(d[2] is None for d in probe.constant_drift(None))


def test_probe_limits_match_the_page_template():
    # A page change to a flag limit fails here, at the change, instead of surfacing nights later as missed flags.
    html = (ROOT / "syndicate" / "templates" / "intelligence.html").read_text(encoding="utf-8")
    page = {}
    for name in probe.PROBE_CONSTANTS:
        m = re.search(rf"const {name} = ([0-9.]+);", html)
        assert m, f"{name} not found in intelligence.html (the runner reads it with the same pattern)"
        page[name] = float(m.group(1))
    assert probe.constant_drift(page) == []


def test_runner_passes_the_hold_and_the_page_limits_through():
    src = (ROOT / "scripts" / "layer2_rail_monitor_run.mjs").read_text(encoding="utf-8")
    assert "live_stale_hold: r.live_stale_hold" in src
    for name in probe.PROBE_CONSTANTS:
        assert f"pageConst('{name}')" in src

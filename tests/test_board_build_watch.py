import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import board_build_watch as bw

NOW = dt.datetime(2026, 12, 19, 18, tzinfo=dt.timezone.utc)
LINES = [
    "2026-12-19T17:23:32.259Z [intelligence_state] BOARD_BUILD_TIMING wall_s=1058.6 cpu_s=344.9 off_cpu_pct=67.4 ok=True",
    "2026-12-19T16:00:00.000Z [intelligence_state] BOARD_BUILD_TIMING wall_s=300.0 cpu_s=1 off_cpu_pct=1 ok=True",
    "2026-12-19T15:00:00.000Z [intelligence_state] BOARD_BUILD_TIMING wall_s=200.0 cpu_s=1 off_cpu_pct=1 ok=False",
    "2026-12-18T01:00:00.000Z [intelligence_state] BOARD_BUILD_TIMING wall_s=9999 cpu_s=1 off_cpu_pct=1 ok=True",
    "noise line",
]


def test_parse_window_and_breaches():
    builds = bw.parse(LINES, NOW, 6)
    assert [b["wall_s"] for b in builds] == [1058.6, 300.0, 200.0]
    assert [b["wall_s"] for b in bw.breaches(builds, 600)] == [1058.6, 200.0]


def test_email_once_per_newest(tmp_path):
    st = tmp_path / "s.json"
    bad = [{"at": "2026-12-19T17:23:32Z"}]
    assert bw.should_email(bad, st) is True
    assert bw.should_email(bad, st) is False
    assert bw.should_email([{"at": "2026-12-19T18:23:32Z"}], st) is True

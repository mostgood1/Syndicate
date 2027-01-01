from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def test_the_alarm_goes_red_on_a_missing_file_and_green_on_the_tracked_ones(monkeypatch, tmp_path):
    import check_calibration_profiles as alarm

    monkeypatch.setenv("SYNDICATE_CALIBRATION_PROFILE_DIR", str(tmp_path / "empty"))
    assert alarm.main(["--expect", "nfl"]) == 1
    monkeypatch.setenv("SYNDICATE_CALIBRATION_PROFILE_DIR", str(ROOT / "data" / "calibration"))
    if (ROOT / "data" / "calibration" / "nfl_profile.json").exists():
        assert alarm.main(["--expect", "nfl,ncaaf"]) == 0


def test_live_root_mode_finds_a_file_in_the_checkout_or_the_data_root(tmp_path):
    import check_calibration_profiles as alarm

    live, root = tmp_path / "live", tmp_path / "root"
    assert alarm.main(["--expect", "nfl", "--live-root", str(live), "--data-root", str(root)]) == 1
    (root / "calibration").mkdir(parents=True)
    (root / "calibration" / "nfl_profile.json").write_text("{}")
    rows = alarm.check(("nfl",), live_root=live, data_root=root)
    assert rows[0]["exists"] is True

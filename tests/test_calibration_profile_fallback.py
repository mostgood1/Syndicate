from __future__ import annotations

import json
import sys
from pathlib import Path

from syndicate.features.shared import calibration_profile_paths as cpp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))


def _fake_checkout(monkeypatch, tmp_path):
    monkeypatch.delenv("SYNDICATE_CALIBRATION_PROFILE_DIR", raising=False)
    monkeypatch.delenv("SYNDICATE_CALIBRATION_PROFILE_PATH_NFL", raising=False)
    checkout = tmp_path / "checkout"
    import os

    monkeypatch.setattr(
        cpp, "calibration_profile_dir",
        lambda: Path(os.environ.get("SYNDICATE_CALIBRATION_PROFILE_DIR") or checkout / "data" / "calibration"),
    )
    root = tmp_path / "dataroot"
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(root))
    return checkout / "data" / "calibration", root / "calibration"


def test_nothing_placed_anywhere_gives_the_checkout_path_as_before(monkeypatch, tmp_path):
    checkout_dir, _ = _fake_checkout(monkeypatch, tmp_path)
    assert cpp.calibration_profile_path("nfl") == checkout_dir / "nfl_profile.json"


def test_a_profile_in_the_data_root_is_found_when_the_checkout_has_none(monkeypatch, tmp_path):
    checkout_dir, root_dir = _fake_checkout(monkeypatch, tmp_path)
    root_dir.mkdir(parents=True)
    (root_dir / "nfl_profile.json").write_text("{}")
    assert cpp.calibration_profile_path("nfl") == root_dir / "nfl_profile.json"
    assert cpp.calibration_profile_path("ncaaf") == checkout_dir / "ncaaf_profile.json"


def test_the_checkout_copy_wins_over_the_data_root(monkeypatch, tmp_path):
    checkout_dir, root_dir = _fake_checkout(monkeypatch, tmp_path)
    for d in (checkout_dir, root_dir):
        d.mkdir(parents=True)
        (d / "nfl_profile.json").write_text("{}")
    assert cpp.calibration_profile_path("nfl") == checkout_dir / "nfl_profile.json"


def test_an_explicit_directory_switch_is_never_second_guessed(monkeypatch, tmp_path):
    _, root_dir = _fake_checkout(monkeypatch, tmp_path)
    root_dir.mkdir(parents=True)
    (root_dir / "nfl_profile.json").write_text("{}")
    pinned = tmp_path / "pinned"
    monkeypatch.setenv("SYNDICATE_CALIBRATION_PROFILE_DIR", str(pinned))
    assert cpp.calibration_profile_path("nfl") == pinned / "nfl_profile.json"


def test_the_alarm_goes_red_on_a_missing_file_and_green_on_the_tracked_ones(monkeypatch, tmp_path):
    import check_calibration_profiles as alarm

    monkeypatch.setenv("SYNDICATE_CALIBRATION_PROFILE_DIR", str(tmp_path / "empty"))
    assert alarm.main(["--expect", "nfl"]) == 1
    monkeypatch.setenv("SYNDICATE_CALIBRATION_PROFILE_DIR", str(ROOT / "data" / "calibration"))
    if (ROOT / "data" / "calibration" / "nfl_profile.json").exists():
        assert alarm.main(["--expect", "nfl,ncaaf"]) == 0

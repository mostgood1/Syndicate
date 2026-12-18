import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import local_production as lp


def test_default_off():
    assert lp.backup_c_free_refusal({}) is None
    assert lp.backup_c_free_refusal({"SYNDICATE_BACKUP_MIN_C_FREE_GB": "0"}) is None


def test_refuses_under_floor_and_allows_over(tmp_path):
    env = {"SYNDICATE_BACKUP_MIN_C_FREE_GB": "999999"}
    assert "REFUSING" in lp.backup_c_free_refusal(env, str(tmp_path))
    assert lp.backup_c_free_refusal({"SYNDICATE_BACKUP_MIN_C_FREE_GB": "0.000001"}, str(tmp_path)) is None


def test_unreadable_mount_is_not_a_refusal():
    assert lp.backup_c_free_refusal({"SYNDICATE_BACKUP_MIN_C_FREE_GB": "60"}, "/no/such/mount") is None

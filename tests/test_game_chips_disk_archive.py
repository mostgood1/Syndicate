"""Game-chips disk archive (todo #871, 2026-12-03): a past date older than the keyvalue TTL is still served from
an artifact, not rebuilt inline; a date whose keyvalue copy exists reads exactly as before."""

from __future__ import annotations

import json

import pytest

from pipeline import intelligence_state as st
from syndicate.features.shared import refresh_state_store as rs


class _FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, ex=None):
        self.data[key] = value


@pytest.fixture
def keyvalue(monkeypatch, tmp_path):
    fake = _FakeRedis()
    monkeypatch.setenv("SYNDICATE_REPORTS_ROOT", str(tmp_path))
    monkeypatch.setattr(rs, "_state_backend_kind", lambda: "keyvalue")
    monkeypatch.setattr(rs, "_execute_keyvalue_operation", lambda op: op(fake))
    monkeypatch.setattr(rs, "_record_refresh_status_history", lambda path: None)
    monkeypatch.setattr(st, "reports_root", lambda: tmp_path)
    monkeypatch.delenv(st.GAME_CHIPS_DISK_ARCHIVE_ENV, raising=False)
    return fake, tmp_path


CHIPS = [{"sport": "nba", "game_key": "a", "state": "final"}]


def test_the_archive_is_on_disk_and_the_live_copy_stays_keyvalue(keyvalue):
    fake, root = keyvalue
    st.write_game_chips("2026-11-22", CHIPS)
    archive = root / "intelligence" / "game_chips_archive" / "game_chips_2026_11_22.json"
    assert json.loads(archive.read_text())["chips"] == CHIPS
    assert not (root / "intelligence" / "game_chips_2026_11_22.json").exists()
    assert any("game_chips_2026_11_22" in key and "game_chips_archive" not in key for key in fake.data)


def test_ttl_expiry_falls_back_to_the_archive(keyvalue):
    fake, _ = keyvalue
    st.write_game_chips("2026-11-22", CHIPS)
    fake.data.clear()  # the 10-day TTL
    assert st.read_game_chips("2026-11-22")["chips"] == CHIPS


def test_the_keyvalue_copy_wins_while_it_exists(keyvalue):
    fake, _ = keyvalue
    st.write_game_chips("2026-11-22", CHIPS)
    newer = [{"sport": "nba", "game_key": "a", "state": "final", "x": 1}]
    rs.write_json_file(st._game_chips_path("2026-11-22"), {"chips": newer})
    assert st.read_game_chips("2026-11-22")["chips"] == newer


def test_off_is_the_old_behaviour(keyvalue, monkeypatch):
    fake, root = keyvalue
    monkeypatch.setenv(st.GAME_CHIPS_DISK_ARCHIVE_ENV, "off")
    st.write_game_chips("2026-11-22", CHIPS)
    assert not (root / "intelligence" / "game_chips_archive").exists()
    fake.data.clear()
    assert st.read_game_chips("2026-11-22") is None
    monkeypatch.delenv(st.GAME_CHIPS_DISK_ARCHIVE_ENV)
    assert st.read_game_chips("2026-11-22") is None  # nothing was archived while off


def test_backfill_copies_only_what_is_missing(keyvalue, monkeypatch, capsys):
    import importlib.util
    from pathlib import Path

    fake, root = keyvalue
    monkeypatch.setattr("syndicate.features.shared.timezone.central_today_iso", lambda: "2026-12-03")
    rs.write_json_file(st._game_chips_path("2026-12-01"), {"chips": CHIPS, "chip_count": 1})
    st.write_game_chips("2026-12-02", CHIPS)
    spec = importlib.util.spec_from_file_location(
        "bf", Path(__file__).resolve().parents[1] / "scripts" / "game_chips_archive_backfill.py")
    bf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bf)
    bf.main(["--days", "3"])
    assert not (root / "intelligence" / "game_chips_archive" / "game_chips_2026_12_01.json").exists()  # dry run
    bf.main(["--days", "3", "--apply"])
    out = capsys.readouterr().out
    assert "2026-12-01 copied" in out and "2026-12-02 archive_present" in out and "2026-11-30 keyvalue_absent" in out
    fake.data.clear()
    assert st.read_game_chips("2026-12-01")["chips"] == CHIPS

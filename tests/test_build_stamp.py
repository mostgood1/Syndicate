"""Build stamp on Bet slip picks and live rail rows (`SYNDICATE_BUILD_STAMP`, default off; lane fleet-ops-owner 2026-12-08).

Reachability first: off must leave both writers' rows byte-identical, on must add exactly the `build` field.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from syndicate.features.shared import build_stamp


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    build_stamp._reset_for_tests()
    monkeypatch.delenv(build_stamp.ENV_SWITCH, raising=False)
    yield
    build_stamp._reset_for_tests()


def test_off_by_default_leaves_record_untouched():
    rec = {"a": 1}
    assert build_stamp.apply(rec) == {"a": 1}


@pytest.mark.parametrize("value", ["1", "on", "TRUE", " yes "])
def test_on_values(monkeypatch, value):
    monkeypatch.setenv(build_stamp.ENV_SWITCH, value)
    assert build_stamp.enabled()


@pytest.mark.parametrize("value", ["0", "off", "shadow", ""])
def test_other_values_are_off(monkeypatch, value):
    monkeypatch.setenv(build_stamp.ENV_SWITCH, value)
    assert not build_stamp.enabled()


def test_on_adds_stamp_without_overwriting(monkeypatch):
    monkeypatch.setenv(build_stamp.ENV_SWITCH, "on")
    monkeypatch.setenv("SYNDICATE_GIT_COMMIT", "0123456789abcdef0123")
    rec = build_stamp.apply({"a": 1})
    s = rec["build"]
    assert set(s) <= {"code", "env", "up"} and len(s["env"]) == 16
    assert s["up"] == "0123456789ab"
    kept = build_stamp.apply({"build": "theirs"})
    assert kept["build"] == "theirs"


def test_env_hash_ignores_volatile_markers_and_non_syndicate_keys():
    base = {"SYNDICATE_X": "1", "PATH": "/a"}
    h = build_stamp.env_hash(base)
    assert build_stamp.env_hash({**base, "SYNDICATE_INSTANCE_ID": "i-1", "SYNDICATE_GIT_COMMIT": "c", "HOME": "/h"}) == h
    assert build_stamp.env_hash({**base, "SYNDICATE_X": "2"}) != h


def test_head_commit_reads_loose_packed_and_worktree(tmp_path: Path):
    repo = tmp_path / "repo"
    gd = repo / ".git"
    (gd / "refs" / "heads").mkdir(parents=True)
    (gd / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (gd / "refs" / "heads" / "main").write_text("a" * 40 + "\n", encoding="utf-8")
    assert build_stamp.head_commit(repo) == "a" * 40
    (gd / "refs" / "heads" / "main").unlink()
    (gd / "packed-refs").write_text("# pack-refs\n" + "b" * 40 + " refs/heads/main\n", encoding="utf-8")
    assert build_stamp.head_commit(repo) == "b" * 40
    (gd / "HEAD").write_text("c" * 40 + "\n", encoding="utf-8")
    assert build_stamp.head_commit(repo) == "c" * 40
    wt = tmp_path / "wt"
    wgd = gd / "worktrees" / "wt"
    wgd.mkdir(parents=True)
    wt.mkdir()
    (wt / ".git").write_text(f"gitdir: {wgd}\n", encoding="utf-8")
    (wgd / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (wgd / "commondir").write_text("../..\n", encoding="utf-8")
    assert build_stamp.head_commit(wt) == "b" * 40
    assert build_stamp.head_commit(tmp_path / "nothing") is None


def test_ledger_writer_off_vs_on(tmp_path: Path, monkeypatch):
    from syndicate.features.shared import live_gameline_ledger as lgl

    monkeypatch.setattr(lgl, "_enabled", lambda: True)
    monkeypatch.setattr(lgl, "record_key", lambda r: (r["k"],))
    rec = {"k": 1, "model_home_win_prob": 0.5, "market_fair_prob": 0.5, "edge_pp": 0.0, "priceable": True}
    off = tmp_path / "off.jsonl"
    lgl.append_records(off, [dict(rec)])
    assert json.loads(off.read_text(encoding="utf-8")) == rec
    monkeypatch.setenv(build_stamp.ENV_SWITCH, "on")
    on = tmp_path / "on.jsonl"
    lgl.append_records(on, [dict(rec)])
    row = json.loads(on.read_text(encoding="utf-8"))
    assert {k: v for k, v in row.items() if k != "build"} == rec and "env" in row["build"]
    # the stamp never makes an unchanged row look moved
    out = lgl.append_records(on, [dict(rec)])
    assert out["written"] == 0 and out["skipped_unchanged"] == 1


def test_bet_slip_pick_log_off_vs_on(tmp_path: Path, monkeypatch):
    from syndicate.features.shared import bet_slip

    monkeypatch.setattr(bet_slip, "picks_path", lambda sport, d: tmp_path / f"picks_{sport}_{d}.jsonl")
    pick = {"pick_id": "2026-12-08|nba|x", "price": -110}
    assert bet_slip._log_new_picks("nba", "2026-12-08", [dict(pick)]) == 1
    assert json.loads((tmp_path / "picks_nba_2026-12-08.jsonl").read_text(encoding="utf-8")) == pick
    monkeypatch.setenv(build_stamp.ENV_SWITCH, "on")
    shown = [{"pick_id": "2026-12-08|nba|y", "price": 120}]
    assert bet_slip._log_new_picks("nba", "2026-12-08", shown) == 1
    rows = [json.loads(x) for x in (tmp_path / "picks_nba_2026-12-08.jsonl").read_text(encoding="utf-8").splitlines()]
    assert "build" not in rows[0] and "build" in rows[1]
    assert "build" not in shown[0]  # the shown pick is not mutated

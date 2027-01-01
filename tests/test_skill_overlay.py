"""`skill_overlay` -- the auto-updated scoring table (USER DECISION 2026-09-17 "Auto-update measured skill").

The guardrails are the tests: validated verdicts only, the sample floors, the loss scale,
expiry, the bucket cap, and the kill switch. And reachability: a validated overlay loss
CHANGES `bucket_factor` with the switch on and does not with it off (off != on).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

import syndicate.features.shared.measured_bucket_skill as mbs
from syndicate.features.shared import skill_overlay as so

NOW = datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)
VIEW = {"sport": "mlb", "market": "totals", "segment": "full", "phase": "live", "model_edge_pct": 12.0,
        "fair_probability": 0.5, "book_age_seconds": 60.0, "books_quoting": 8.0, "fair_method": "consensus"}
LOSS_ID = "mlb|totals|full|live|disagreement=10+"


def _payload(**overrides):
    payload = {
        "source": "model_scorecard/1",
        "generated_at": NOW.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "expires_at": (NOW + timedelta(hours=72)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "buckets": {LOSS_ID: {"verdict": "skill_loss", "games": 80, "dates": 6, "established_loss_rel": 0.2}},
    }
    payload.update(overrides)
    return payload


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    so.reset_cache()
    monkeypatch.delenv(so.ENV_SWITCH, raising=False)
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    yield
    so.reset_cache()


def test_a_valid_payload_becomes_the_table():
    table, reason = so.validate(_payload(), now=NOW)
    assert reason == "ok" and set(table) == {LOSS_ID}


@pytest.mark.parametrize("mutate, reason", [
    (lambda p: p.update(expires_at=(NOW - timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ")), "expired"),
    (lambda p: p.pop("expires_at"), "no_expiry"),
    (lambda p: p.update(source="hand_written"), "unknown_source"),
    (lambda p: p["buckets"][LOSS_ID].update(verdict="parity"), "unvalidated_verdict"),
    (lambda p: p["buckets"][LOSS_ID].update(games=59), "below_sample_floor"),
    (lambda p: p["buckets"][LOSS_ID].update(dates=4), "below_sample_floor"),
    (lambda p: p["buckets"][LOSS_ID].update(established_loss_rel=-0.1), "malformed_loss_scale"),
    (lambda p: p["buckets"].update({"mlb|totals|full|live": {"verdict": "skill_loss"}}), "malformed_bucket"),
    (lambda p: p.update(buckets={f"mlb|totals|full|live|x={i}": {"verdict": "skill_pocket", "games": 90, "dates": 9}
                                 for i in range(so.MAX_BUCKETS + 1)}), "too_many_buckets"),
])
def test_every_guardrail_refuses_the_whole_file(mutate, reason):
    payload = _payload()
    mutate(payload)
    assert so.validate(payload, now=NOW) == (None, reason)


def test_reachability_the_overlay_moves_bucket_factor_and_the_switch_takes_it_away(tmp_path, monkeypatch):
    path = tmp_path / "overlay.json"
    path.write_text(json.dumps(_payload()), encoding="utf-8")
    monkeypatch.setattr(so, "_overlay_file", lambda: path)
    monkeypatch.setattr(so, "datetime", _FrozenDatetime)
    on = mbs.bucket_factor(VIEW)
    assert on == pytest.approx(max(mbs.SKILL_FLOOR if hasattr(mbs, "SKILL_FLOOR") else 0.0, 1 - mbs.SKILL_GAIN * 0.2))
    assert so.status()["source"] == "overlay"
    so.reset_cache()
    monkeypatch.setenv(so.ENV_SWITCH, "off")
    assert mbs.bucket_factor(VIEW) is None, "the static table is empty, so the switch removes the factor"
    assert so.status() == {"source": "static", "reason": "switch_off", "buckets": 0}


def test_an_absent_or_expired_file_falls_back_to_the_static_table(tmp_path, monkeypatch):
    static = {"x": {"verdict": "skill_pocket"}}
    assert so.active_table(static, path=tmp_path / "missing.json", now=NOW, pull=False) is static
    assert so.status()["reason"] == "overlay_absent"
    expired = tmp_path / "expired.json"
    expired.write_text(json.dumps(_payload()), encoding="utf-8")
    assert so.active_table(static, path=expired, now=NOW + timedelta(days=4), pull=False) is static
    assert so.status()["reason"] == "expired"


def test_a_corrupt_file_never_raises(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    static = {}
    assert so.active_table(static, path=bad, now=NOW, pull=False) is static
    assert so.status()["source"] == "static" and so.status()["reason"].startswith("error:")


def test_without_a_token_a_missing_file_starts_no_pull(tmp_path, monkeypatch):
    """Count only THIS module's pull thread. `so.threading` is the process-wide module, so a blanket replacement also caught any
    other thread another test's background loop started meanwhile (CI, xdist: `[1] == []`, 2027-01-01)."""
    started = []
    real = so.threading.Thread

    def fake(*a, **k):
        if k.get("name") == "skill-overlay-pull":
            started.append(1)
            return type("NoStart", (), {"start": lambda self: None})()
        return real(*a, **k)

    monkeypatch.setattr(so.threading, "Thread", fake)
    so.active_table({}, path=tmp_path / "missing.json", now=NOW)
    assert started == []


class _FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW if tz else NOW.replace(tzinfo=None)


def test_a_freshly_booted_host_reads_the_overlay_and_may_pull(tmp_path, monkeypatch):
    """`time.monotonic()` counts from BOOT. "Never checked" / "never pulled" used to be
    0.0, so on a host up for less than CHECK_INTERVAL_SECONDS (600s) the first read
    looked FRESH and returned the static table, and for PULL_INTERVAL_SECONDS (1800s)
    no pull could start -- the reachability test above failed on every CI runner
    booted under 10 minutes before it ran (2026-09-28)."""
    path = tmp_path / "overlay.json"
    path.write_text(json.dumps(_payload()), encoding="utf-8")
    monkeypatch.setattr(so, "_overlay_file", lambda: path)
    monkeypatch.setattr(so, "datetime", _FrozenDatetime)
    monkeypatch.setattr(so.time, "monotonic", lambda: 5.0)  # five seconds after boot
    assert set(so.active_table({})) == {LOSS_ID}
    assert so.status()["source"] == "overlay"

    monkeypatch.setenv("ADMIN_TOKEN", "t")
    from syndicate.features.shared import artifact_publisher as ap

    monkeypatch.setattr(ap, "_export_url", lambda **_: "https://web.example/export")
    # `so.threading` IS the process-wide `threading` module, so patching `Thread` also
    # catches any OTHER thread another part of the process starts inside this window
    # (CI 2026-12-26, run 52005169997: `[1, 1]` on a runner with leftover background
    # code). Count only the pull's own thread, by the name `_pull_in_background` gives it.
    names = []
    monkeypatch.setattr(
        so.threading,
        "Thread",
        lambda *a, **k: type("T", (), {"start": lambda self, n=k.get("name"): names.append(n)})(),
    )
    so.reset_cache()
    so.active_table({}, path=tmp_path / "missing.json")
    started = [n for n in names if n == "skill-overlay-pull"]
    assert started == ["skill-overlay-pull"], "a missing overlay on a fresh host must be allowed to start its pull"

"""The phone sign-up in shared/alerts.js: every failure says what happened and leaves the button; success only on the server's ok (node, fake browser)."""
import json
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _run():
    out = subprocess.run(["node", str(ROOT / "tests/desk_fixtures/alerts_push_harness.js"), str(ROOT / "syndicate/static/shared/alerts.js")], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return {j["name"]: j for j in (json.loads(l) for l in out.stdout.splitlines() if l.startswith("{"))}


@pytest.fixture(scope="module")
def r():
    return _run()


def test_success_only_after_the_server_says_ok(r):
    assert r["granted_ok"]["msg"] == "Phone alerts are on for this phone." and r["granted_ok"]["posts"] == 1
    for k in ("server_says_not_ok", "server_500"):
        assert r[k]["msg"].startswith("Sign-up failed: the server answered") and r[k]["buttonAfter"]


def test_blocked_dismissed_and_failed_each_say_so_and_keep_the_button(r):
    assert "blocked" in r["blocked"]["msg"] and "Allow" in r["blocked"]["msg"] and r["blocked"]["buttonAfter"] and r["blocked"]["posts"] == 0
    assert "closed the permission question" in r["dismissed"]["msg"] and r["dismissed"]["buttonAfter"]
    assert r["subscribe_fails_twice"]["msg"].startswith("Sign-up failed: push service error") and r["subscribe_fails_twice"]["subscribeCalls"] == 2 and r["subscribe_fails_twice"]["buttonAfter"]


def test_one_retry_waiting_for_the_worker_and_the_not_now_link(r):
    assert r["subscribe_fails_once_then_ok"]["msg"].startswith("Phone alerts are on") and r["subscribe_fails_once_then_ok"]["subscribeCalls"] == 2
    assert r["worker_not_active_yet"]["msg"].startswith("Phone alerts are on")
    assert not r["not_now_then_link"]["buttonBefore"] and r["not_now_then_link"]["linkBefore"]
    a = r["already_subscribed"]
    assert a["msg"].startswith("Phone alerts are on") and a["posts"] == 1 and a["subscribeCalls"] == 0

"""/ops console Fleet Status (2026-12-14): default-off web reader + the Windows collector's pure parts."""
from __future__ import annotations

import json
import os
from types import SimpleNamespace

import pytest

from scripts.ops_status import collect
from syndicate.app import app
from syndicate.blueprints import ops_dashboards as hub


def _gate(monkeypatch, tmp_path, *, signed_in):
    monkeypatch.setattr(hub, "_data_root", lambda: tmp_path)
    monkeypatch.setattr(hub.auth, "auth_mode", lambda: "required")
    monkeypatch.setattr(hub.auth, "credentials", lambda: SimpleNamespace(configured=True))
    monkeypatch.setattr(hub.auth, "request_has_admin_token", lambda request, config=None: False)
    monkeypatch.setattr(hub.auth, "current_user", lambda request: "amyn" if signed_in else None)


def _built(tmp_path):
    out = tmp_path / "reports" / "ops_status"
    out.mkdir(parents=True)
    (out / "index.html").write_text("<p>status page</p>", encoding="utf-8")
    (out / "status.json").write_text('{"collected_at": "x"}', encoding="utf-8")


@pytest.mark.parametrize("path", ["/ops", "/ops/status", "/ops/status.json"])
def test_off_is_404_even_signed_in(monkeypatch, tmp_path, path):
    monkeypatch.delenv("SYNDICATE_OPS_STATUS", raising=False)
    _gate(monkeypatch, tmp_path, signed_in=True)
    _built(tmp_path)
    assert app.test_client().get(path).status_code == 404


@pytest.mark.parametrize("path", ["/ops", "/ops/status", "/ops/status.json"])
def test_on_requires_sign_in_on_every_route(monkeypatch, tmp_path, path):
    monkeypatch.setenv("SYNDICATE_OPS_STATUS", "1")
    _gate(monkeypatch, tmp_path, signed_in=False)
    _built(tmp_path)
    resp = app.test_client().get(path)
    assert resp.status_code == 302 and "/portfolio/login" in resp.headers["Location"]


def test_on_and_signed_in_serves_the_files(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_OPS_STATUS", "1")
    _gate(monkeypatch, tmp_path, signed_in=True)
    _built(tmp_path)
    client = app.test_client()
    page = client.get("/ops/status")
    assert page.status_code == 200 and b"status page" in page.data
    assert "no-store" in page.headers["Cache-Control"]
    assert client.get("/ops/status.json").get_json() == {"collected_at": "x"}
    assert client.get("/ops").headers["Location"].endswith("/ops/dashboards#status")


def test_missing_file_is_a_404_panel_not_a_build(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_OPS_STATUS", "1")
    _gate(monkeypatch, tmp_path, signed_in=True)
    resp = app.test_client().get("/ops/status")
    assert resp.status_code == 404 and b"not been built yet" in resp.data


def test_tail_reads_only_the_end(tmp_path):
    path = tmp_path / "log"
    path.write_text("".join(f"line {i}\n" for i in range(1000)), encoding="utf-8")
    lines = collect.tail_lines(path, 100)
    assert lines[-1] == "line 999" and len(lines) < 20 and all(l.startswith("line ") for l in lines)


def test_redis_refuses_anything_but_the_three_commands():
    for parts in (("KEYS", "*"), ("SCAN", "0"), ("INFO",), ("GET", "x")):
        with pytest.raises(ValueError):
            collect.redis_command(*parts)


def test_a_broken_source_is_an_error_not_a_crash():
    sec = collect.section(lambda: 1 / 0)
    assert "ZeroDivisionError" in sec["error"] and "read_at" in sec


def test_missing_sims_counts_non_final_without_a_sim_and_caches_by_published_at(tmp_path, monkeypatch):
    payload = {"published_at": "P1", "date": "2026-12-14", "chips": [
        {"sport": "soccer", "state": "pregame", "matchup": "A v B", "intervals": None},
        {"sport": "soccer", "state": "final", "matchup": "C v D"},
        {"sport": "nba", "state": "pregame", "matchup": "E @ F", "intervals": {"final": {"total": 220}}}]}
    calls = {"n": 0}

    class _Resp:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            calls["n"] += 1
            return json.dumps(self.body).encode()

    seen = {}

    def _urlopen(req, timeout):
        seen["token"] = req.get_header("X-admin-token")      # the site sign-in answers 401 without it
        return _Resp(payload)

    monkeypatch.setenv("ADMIN_TOKEN", "tok-for-test")
    monkeypatch.setattr(collect.urllib.request, "urlopen", _urlopen)
    cache = tmp_path / "cache.json"
    first = collect.read_missing_sims("http://x", cache)
    assert seen["token"] == "tok-for-test"
    assert first["missing_total"] == 1 and first["per_sport"]["soccer"] == {"games": 2, "not_final": 1, "no_sim": 1}
    payload["chips"].append({"sport": "nhl", "state": "pregame", "matchup": "G @ H"})
    assert collect.read_missing_sims("http://x", cache)["missing_total"] == 1  # same published_at: cached
    payload["published_at"] = "P2"
    assert collect.read_missing_sims("http://x", cache)["missing_total"] == 2


def test_render_shows_errors_and_escapes(tmp_path):
    status = {"collected_at": "t", "elapsed_s": 1.0, "sections": {
        "fleet": {"read_at": "t", "error": "OSError: <boom>"},
        "roles": {"read_at": "t", "data": {}}, "redis": {"read_at": "t", "error": "x"},
        "host": {"read_at": "t", "error": "x"}, "builds": {"read_at": "t", "data": {"stages": []}},
        "missing_sims": {"read_at": "t", "error": "x"}, "tasks": {"read_at": "t", "data": {"rows": [], "stale": True}},
        "alerts": {"read_at": "t", "error": "x"}, "surfaces": {"read_at": "t", "data": []}}}
    page = collect.render(status)
    assert "Unavailable: OSError: &lt;boom&gt;" in page and "<boom>" not in page


def test_tasks_cached_between_refreshes_and_stale_on_failure(tmp_path):
    cache = tmp_path / "tasks.json"
    calls = {"n": 0}

    def ok():
        calls["n"] += 1
        return [{"name": "Syndicate x", "ok": True}]

    def boom():
        raise TimeoutError("slow")

    first = collect.read_tasks(cache, now=1000.0, query=ok)
    assert first["rows"][0]["name"] == "Syndicate x" and not first["stale"] and calls["n"] == 1
    assert collect.read_tasks(cache, now=1000.0 + 60, query=boom)["stale"] is False  # inside the refresh window
    late = collect.read_tasks(cache, now=1000.0 + collect.TASKS_REFRESH_S + 1, query=boom)
    assert late["stale"] is True and late["rows"][0]["name"] == "Syndicate x"
    with pytest.raises(TimeoutError):
        collect.read_tasks(tmp_path / "none.json", now=0.0, query=boom)


def test_systemd_time_parsing():
    assert collect._systemd_time("Tue 2026-12-22 17:20:00 UTC") == "2026-12-22T17:20:00"
    assert collect._systemd_time("Tue 2026-12-22 11:20:00 CST") == "2026-12-22T11:20:00 CST"
    assert collect._systemd_time("") is None and collect._systemd_time("n/a") is None


def test_linux_task_rows_from_systemctl(monkeypatch):
    timers = "syndicate-ops-status.timer enabled enabled\nsyndicate-surface-consistency.timer enabled enabled\n"
    tshow = ("Id=syndicate-ops-status.timer\nActiveState=active\nNextElapseUSecRealtime=Tue 2026-12-22 17:25:00 UTC\n"
             "LastTriggerUSec=Tue 2026-12-22 17:20:00 UTC\n\n"
             "Id=syndicate-surface-consistency.timer\nActiveState=active\nNextElapseUSecRealtime=Tue 2026-12-22 23:15:00 UTC\n"
             "LastTriggerUSec=n/a\n")
    sshow = ("Id=syndicate-ops-status.service\nActiveState=inactive\nResult=success\nExecMainStatus=0\n\n"
             "Id=syndicate-surface-consistency.service\nActiveState=failed\nResult=exit-code\nExecMainStatus=1\n")

    def run(argv, **kwargs):
        if "list-unit-files" in argv:
            out = timers
        elif any(a.endswith(".timer") for a in argv[4:]):
            out = tshow
        else:
            out = sshow
        return type("R", (), {"stdout": out})()

    monkeypatch.setattr(collect.subprocess, "run", run)
    rows = {r["name"]: r for r in collect._query_tasks_linux()}
    assert rows["syndicate-ops-status"]["ok"] and rows["syndicate-ops-status"]["last_run"] == "2026-12-22T17:20:00"
    assert rows["syndicate-ops-status"]["state"] == "Ready" and rows["syndicate-ops-status"]["next_run"] == "2026-12-22T17:25:00"
    bad = rows["syndicate-surface-consistency"]
    assert not bad["ok"] and bad["last_result"] == 1 and bad["last_run"] is None
    assert [r["name"] for r in collect._query_tasks_linux()][0] == "syndicate-surface-consistency"  # failures sort first


@pytest.mark.skipif(not os.path.exists("/proc/meminfo"), reason="Linux only")
def test_linux_host_reading_shape():
    host = collect._read_host_linux()
    assert set(host) == {"memory_load_pct", "ram_free_gb", "ram_total_gb", "commit_free_gb", "commit_total_gb", "c_free_gb"}
    assert host["ram_total_gb"] > 0

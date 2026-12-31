"""The shared opener sends the ops token to loopback only (2026-12-31: scheduled reads were refused by the site sign-in)."""
import urllib.request

from syndicate.features.shared import http_compression as hc


def _req(url, **headers):
    return urllib.request.Request(url, headers=headers)


def _run(request):
    return hc._OpsTokenHandler().http_request(request)


def test_loopback_gets_the_token_from_env(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    assert _run(_req("http://127.0.0.1:10000/api/x")).get_header("X-admin-token") == "t0k"


def test_never_off_the_box(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    assert _run(_req("http://example.com/api/x")).get_header("X-admin-token") is None


def test_a_callers_own_token_wins(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    assert _run(_req("http://127.0.0.1:10000/", **{"X-Admin-Token": "mine"})).get_header("X-admin-token") == "mine"


def test_reads_the_fleet_env_file_when_env_is_empty(monkeypatch, tmp_path):
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("SYNDICATE_ADMIN_TOKEN", raising=False)
    f = tmp_path / "local_production.env"
    f.write_text("OTHER=1\nADMIN_TOKEN=\"filetok\"\n")
    monkeypatch.setenv("SYNDICATE_FLEET_ENV_FILE", str(f))
    hc._TOKEN_CACHE.update(value="", read_at=0.0)
    assert _run(_req("http://localhost:10000/")).get_header("X-admin-token") == "filetok"


def test_switch_off_and_no_token(monkeypatch, tmp_path):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    monkeypatch.setenv("SYNDICATE_LOOPBACK_OPS_TOKEN", "off")
    assert _run(_req("http://127.0.0.1/")).get_header("X-admin-token") is None
    monkeypatch.setenv("SYNDICATE_LOOPBACK_OPS_TOKEN", "on")
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("SYNDICATE_FLEET_ENV_FILE", str(tmp_path / "missing.env"))
    hc._TOKEN_CACHE.update(value="", read_at=0.0)
    assert _run(_req("http://127.0.0.1/")).get_header("X-admin-token") is None


def test_the_installed_opener_carries_the_handler():
    hc._reset_for_tests()
    hc.install_http_compression()
    opener_handlers = [type(h).__name__ for h in urllib.request._opener.handlers]
    assert "_OpsTokenHandler" in opener_handlers
    hc._reset_for_tests()

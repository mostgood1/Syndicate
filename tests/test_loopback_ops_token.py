"""The shared opener sends the ops token to loopback only (2026-12-31: scheduled reads were refused by the site sign-in)."""
import urllib.request

from syndicate.features.shared import http_compression as hc


def _req(url, **headers):
    return urllib.request.Request(url, headers=headers)


import http.server
import threading


def _serve(handler_cls):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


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
    assert _run(_req("http://127.0.0.1:10000/")).get_header("X-admin-token") is None
    monkeypatch.setenv("SYNDICATE_LOOPBACK_OPS_TOKEN", "on")
    monkeypatch.delenv("ADMIN_TOKEN", raising=False)
    monkeypatch.setenv("SYNDICATE_FLEET_ENV_FILE", str(tmp_path / "missing.env"))
    hc._TOKEN_CACHE.update(value="", read_at=0.0)
    assert _run(_req("http://127.0.0.1:10000/")).get_header("X-admin-token") is None


def test_the_installed_opener_carries_the_handler():
    hc._reset_for_tests()
    hc.install_http_compression()
    opener_handlers = [type(h).__name__ for h in urllib.request._opener.handlers]
    assert "_OpsTokenHandler" in opener_handlers
    hc._reset_for_tests()


def test_another_local_port_never_gets_the_token(monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    monkeypatch.delenv("SYNDICATE_LOCAL_PORT", raising=False)
    monkeypatch.delenv("SYNDICATE_BASE_URL", raising=False)
    assert _run(_req("http://127.0.0.1:8080/api/x")).get_header("X-admin-token") is None
    assert _run(_req("http://127.0.0.1:10000/api/x")).get_header("X-admin-token") == "t0k"
    monkeypatch.setenv("SYNDICATE_LOCAL_PORT", "10001")
    assert _run(_req("http://127.0.0.1:10000/api/x")).get_header("X-admin-token") is None
    assert _run(_req("http://127.0.0.1:10001/api/x")).get_header("X-admin-token") == "t0k"


def test_a_redirect_to_another_origin_does_not_carry_the_header(monkeypatch):
    seen = {}

    class Other(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen["token"] = self.headers.get("X-Admin-Token")
            self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")

        def log_message(self, *a):
            pass

    other = _serve(Other)

    class App(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(302); self.send_header("Location", f"http://127.0.0.1:{other.server_port}/x")
            self.send_header("Content-Length", "0"); self.end_headers()

        def log_message(self, *a):
            pass

    app = _serve(App)
    monkeypatch.setenv("ADMIN_TOKEN", "t0k")
    monkeypatch.setenv("SYNDICATE_LOCAL_PORT", str(app.server_port))
    opener = urllib.request.build_opener(hc._OpsTokenHandler())
    with opener.open(f"http://127.0.0.1:{app.server_port}/start", timeout=10) as r:
        assert r.read() == b"ok"
    assert seen["token"] is None
    app.shutdown(); other.shutdown()

"""Whole-site sign-in (`site_auth`), lane public-web-login. Default off; closed when misconfigured."""
from __future__ import annotations

import re

import pytest
from werkzeug.security import generate_password_hash

from syndicate.features.shared import site_auth as sa

OWNER_PW = "correct horse battery staple"
SAME = {"Sec-Fetch-Site": "same-origin"}


@pytest.fixture()
def make_app(monkeypatch, tmp_path):
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path))
    for k in ("SYNDICATE_PORTFOLIO_USERNAME", "SYNDICATE_PORTFOLIO_PASSWORD", "SYNDICATE_PORTFOLIO_PASSWORD_HASH",
              "SYNDICATE_SITE_OWNER_USERNAME", "SYNDICATE_SITE_OWNER_PASSWORD_HASH", "SYNDICATE_SITE_SESSION_SECRET",
              "SYNDICATE_SITE_ALLOWED_HOSTS", "SYNDICATE_SITE_GUEST_EXTRA_GET", "ADMIN_TOKEN", "SYNDICATE_ADMIN_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    sa.reset_throttle()
    sa.reset_config_cache()

    def build(mode="required", owner=True):
        if mode:
            monkeypatch.setenv("SYNDICATE_SITE_AUTH", mode)
        else:
            monkeypatch.delenv("SYNDICATE_SITE_AUTH", raising=False)
        if owner:
            monkeypatch.setenv("SYNDICATE_SITE_OWNER_USERNAME", "amyn")
            monkeypatch.setenv("SYNDICATE_SITE_OWNER_PASSWORD_HASH", generate_password_hash(OWNER_PW))
        from syndicate.app import create_app
        app = create_app()
        app.config["TESTING"] = True
        return app

    return build


def _form_token(client, path):
    html = client.get(path).get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def _login(client, user="amyn", pw=OWNER_PW):
    return client.post("/site/login", data={"username": user, "password": pw, "csrf": _form_token(client, "/site/login")})


def test_default_off_changes_nothing(make_app):
    c = make_app(mode=None, owner=False).test_client()
    assert c.get("/healthz").status_code == 200
    assert c.get("/site/login").status_code == 404


def test_anonymous_is_sent_to_login_and_apis_get_401(make_app):
    c = make_app().test_client()
    r = c.get("/mlb")
    assert r.status_code == 302 and r.headers["Location"].startswith("/site/login?next=")
    assert c.get("/api/portfolio/live").status_code == 401
    assert c.post("/api/ask/talk", json={}, headers=SAME).status_code == 401
    assert c.get("/healthz").status_code == 200


def test_misconfigured_is_closed_not_open(make_app, monkeypatch):
    c = make_app(owner=False).test_client()
    assert c.get("/mlb").status_code == 503
    assert c.get("/healthz").status_code == 200
    monkeypatch.setenv("SYNDICATE_SITE_OWNER_USERNAME", "amyn")
    monkeypatch.setenv("SYNDICATE_SITE_OWNER_PASSWORD_HASH", "hunter2plaintext")  # pasted password, not a hash
    assert make_app(owner=False).test_client().get("/mlb").status_code == 503
    monkeypatch.setenv("SYNDICATE_SITE_OWNER_PASSWORD_HASH", generate_password_hash(OWNER_PW))
    monkeypatch.setenv("SYNDICATE_SITE_SESSION_SECRET", "short")
    assert make_app(owner=False).test_client().get("/mlb").status_code == 503


def test_owner_login_cookie_flags_and_wrong_password(make_app):
    c = make_app().test_client()
    assert _login(c, pw="nope").status_code == 401
    r = _login(c)
    assert r.status_code == 303
    cookie = r.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie
    c2 = c.application.test_client()
    r2 = c2.post("/site/login", data={"username": "amyn", "password": OWNER_PW, "csrf": _form_token(c2, "/site/login")},
                 headers={"X-Forwarded-Proto": "https"})
    assert "Secure" in r2.headers["Set-Cookie"]
    assert c.get("/site/admin").status_code == 200


def test_login_form_needs_its_token(make_app):
    c = make_app().test_client()
    r = c.post("/site/login", data={"username": "amyn", "password": OWNER_PW})
    assert r.status_code == 400 and "syndicate_site" not in r.headers.get("Set-Cookie", "")


def test_password_guessing_is_throttled(make_app):
    c = make_app().test_client()
    for _ in range(sa.MAX_FAILURES_PER_CLIENT):
        assert _login(c, pw="bad").status_code == 401
    r = _login(c)  # the RIGHT password is now refused too
    assert r.status_code == 429 and r.headers["Retry-After"]


def test_cross_site_post_is_refused_for_a_signed_in_owner(make_app):
    c = make_app().test_client()
    _login(c)
    assert c.post("/api/bet-slip/placed", json={}, headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert c.post("/api/bet-slip/placed", json={}, headers={"Origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/bet-slip/placed", json={}).status_code == 403  # no proof of origin at all
    ok = c.post("/api/bet-slip/placed", json={}, headers={"Origin": "http://localhost"})
    assert ok.status_code != 403  # reached the handler (it answers 404/400 on its own)


def test_invite_flow_and_guest_boundaries(make_app):
    app = make_app()
    owner = app.test_client()
    _login(owner)
    admin = owner.get("/site/admin")
    csrf = re.search(r'name="csrf" value="([^"]+)"', admin.get_data(as_text=True)).group(1)
    page = owner.post("/site/admin", data={"action": "invite", "note": "bob", "csrf": csrf}, headers=SAME).get_data(as_text=True)
    path = re.search(r"/site/invite/[A-Za-z0-9_-]+", page).group(0)

    guest = app.test_client()
    assert guest.post(path, data={"username": "bob", "password": "short", "csrf": _form_token(guest, path)}).status_code == 400
    r = guest.post(path, data={"username": "bob", "password": "a long enough pass", "csrf": _form_token(guest, path)})
    assert r.status_code == 303
    # one-time
    assert app.test_client().get(path).status_code == 404

    assert guest.get("/mlb").status_code != 403
    for p in ("/portfolio", "/api/portfolio/live", "/ops/status", "/api/ops/status", "/bet-slip", "/site/admin",
              "/ask", "/intelligence/run", "/api/ask/card"):
        assert guest.get(p).status_code == 403, p
    for p in ("/api/ask/talk", "/api/bet-slip/placed", "/api/cheatsheets/posted", "/api/intelligence/query"):
        assert guest.post(p, json={}, headers=SAME).status_code == 403, p

    # revoking takes effect on the next request
    csrf = re.search(r'name="csrf" value="([^"]+)"', owner.get("/site/admin").get_data(as_text=True)).group(1)
    owner.post("/site/admin", data={"action": "revoke_user", "username": "bob", "csrf": csrf}, headers=SAME)
    assert guest.get("/mlb").status_code == 302


def test_expired_invite_is_refused(make_app):
    make_app()
    tok = sa.create_invite("x", now=1000.0)
    assert sa.accept_invite(tok, "carol", "a long enough pass", now=1000.0 + sa.INVITE_TTL_SECONDS + 1)


def test_owner_session_passes_the_portfolio_gate_and_token_header_works(make_app, monkeypatch):
    monkeypatch.setenv("ADMIN_TOKEN", "tok-123")
    app = make_app()
    c = app.test_client()
    _login(c)
    assert c.get("/portfolio").status_code != 302  # not bounced to /portfolio/login
    t = app.test_client()
    assert t.get("/api/ops/status", headers={"X-Admin-Token": "tok-123"}).status_code != 401
    assert t.get("/api/ops/status?admin_token=tok-123", headers={"X-Forwarded-For": "1.2.3.4"}).status_code == 400


def test_unknown_host_refused_when_hosts_are_pinned(make_app, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SITE_ALLOWED_HOSTS", "syndicate.example.com")
    c = make_app().test_client()
    assert c.get("/healthz", headers={"Host": "evil.example"}).status_code == 421
    assert c.get("/healthz", headers={"Host": "syndicate.example.com"}).status_code == 200


def test_no_route_is_reachable_signed_out_and_no_write_route_is_a_guest_route(make_app):
    """The audit as a test: every rule in the app, anonymous and guest."""
    app = make_app()
    c = app.test_client()
    for rule in app.url_map.iter_rules():
        path = re.sub(r"<[^>]+>", "x", str(rule))
        methods = rule.methods - {"HEAD", "OPTIONS"}
        for m in methods:
            if sa.is_open_path(path):
                continue
            assert sa.decide(None, m, path) == "login", (m, path)
            if m != "GET":
                assert sa.decide("guest", m, path) == "deny", (m, path)
    # and the real gate agrees for a sample of every method
    for path in ("/ops/odds-refresh/run", "/api/ask/funnel/log", "/api/most-likely/placed", "/intelligence/run"):
        assert c.open(path, method="POST", headers=SAME).status_code in (401, 302)


def test_file_config_switches_the_gate_without_env(make_app, tmp_path):
    import json
    app = make_app(mode=None, owner=False)
    c = app.test_client()
    assert c.get("/mlb").status_code != 302            # off: the site is open as before
    cfg = tmp_path / "site_auth"
    cfg.mkdir(exist_ok=True)
    (cfg / "config.json").write_text(json.dumps({
        "SYNDICATE_SITE_AUTH": "required", "SYNDICATE_SITE_OWNER_USERNAME": "amyn",
        "SYNDICATE_SITE_OWNER_PASSWORD_HASH": generate_password_hash(OWNER_PW)}))
    sa.reset_config_cache()
    assert c.get("/mlb").status_code == 302            # on, same process, no restart
    assert _login(c).status_code == 303
    (cfg / "config.json").write_text(json.dumps({"SYNDICATE_SITE_AUTH": "off"}))
    sa.reset_config_cache()
    assert c.get("/site/login").status_code == 404     # rollback is one file write


def test_off_costs_nothing_and_adds_no_headers(make_app):
    r = make_app(mode=None, owner=False).test_client().get("/healthz")
    assert "Strict-Transport-Security" not in r.headers and "X-Frame-Options" not in r.headers

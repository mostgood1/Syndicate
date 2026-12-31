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
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(tmp_path / "data"))
    for k in ("SYNDICATE_PORTFOLIO_USERNAME", "SYNDICATE_PORTFOLIO_PASSWORD", "SYNDICATE_PORTFOLIO_PASSWORD_HASH",
              "SYNDICATE_SITE_OWNER_USERNAME", "SYNDICATE_SITE_OWNER_PASSWORD_HASH", "SYNDICATE_SITE_SESSION_SECRET",
              "SYNDICATE_SITE_ALLOWED_HOSTS", "SYNDICATE_SITE_GUEST_EXTRA_GET", "ADMIN_TOKEN", "SYNDICATE_ADMIN_TOKEN", "SYNDICATE_SITE_TRUST_CF"):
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


def _login(client, user="amyn", pw=OWNER_PW, headers=None):
    return client.post("/site/login", data={"username": user, "password": pw, "csrf": _form_token(client, "/site/login")},
                       headers={**SAME, **(headers or {})})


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
                 headers={**SAME, "X-Forwarded-Proto": "https"})
    assert "Secure" in r2.headers["Set-Cookie"]
    assert c.get("/site/admin").status_code == 200


def test_login_form_needs_its_token(make_app):
    c = make_app().test_client()
    r = c.post("/site/login", data={"username": "amyn", "password": OWNER_PW}, headers=SAME)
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
    assert guest.post(path, data={"username": "bob", "password": "short", "csrf": _form_token(guest, path)}, headers=SAME).status_code == 400
    r = guest.post(path, data={"username": "bob", "password": "a long enough pass", "csrf": _form_token(guest, path)}, headers=SAME)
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
    cfg = tmp_path / "data" / "site_auth"
    cfg.mkdir(parents=True, exist_ok=True)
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


# ---- findings from the independent review (F1-F9) ----------------------------------------------------------------

def test_f1_cross_site_get_cannot_start_a_run_even_with_the_owner_cookie(make_app, monkeypatch):
    c = make_app().test_client()
    _login(c)
    started = []
    import syndicate.blueprints.intelligence as bp
    monkeypatch.setattr(bp, "launch_refresh_run", lambda **k: started.append(k) or {})
    for hdrs in ({"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}, {"Sec-Fetch-Site": "same-site"}, {}):
        assert c.get("/intelligence/run", headers=hdrs).status_code == 403
    assert not started
    assert c.get("/api/home", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}).status_code == 403
    assert c.get("/mlb", headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}).status_code != 403  # a link INTO a page is fine


def test_f2_sign_out_everywhere_ends_every_owner_cookie(make_app):
    app = make_app()
    a, b = app.test_client(), app.test_client()
    _login(a); _login(b)
    assert b.get("/site/admin").status_code == 200
    csrf = re.search(r'name="csrf" value="([^"]+)"', a.get("/site/admin").get_data(as_text=True)).group(1)
    a.post("/site/admin", data={"action": "logout_all", "csrf": csrf}, headers=SAME)
    assert b.get("/site/admin").status_code == 302          # the other device is out
    assert a.get("/site/admin").status_code == 302


def test_f2_changing_the_owner_password_ends_old_cookies(make_app, monkeypatch):
    app = make_app()
    c = app.test_client()
    _login(c)
    assert c.get("/site/admin").status_code == 200
    monkeypatch.setenv("SYNDICATE_SITE_OWNER_PASSWORD_HASH", generate_password_hash("a different password entirely"))
    assert c.get("/site/admin").status_code == 302


def test_f3_cookie_cannot_be_forged_from_the_password_hash(make_app, monkeypatch):
    import hashlib
    from itsdangerous import URLSafeTimedSerializer
    app = make_app()
    h = __import__("os").environ["SYNDICATE_SITE_OWNER_PASSWORD_HASH"]
    old_key = hashlib.sha256(f"site-auth|amyn|{h}".encode()).hexdigest()
    forged = URLSafeTimedSerializer(old_key, salt=sa._SALT).dumps({"u": "amyn", "r": "owner", "v": "x", "c": "y"})
    c = app.test_client()
    c.set_cookie("syndicate_site", forged)
    assert c.get("/site/admin").status_code == 302
    import os, stat
    key = sa._store_path().with_name("secret.key")
    assert key.exists() and stat.S_IMODE(os.stat(key).st_mode) == 0o600


def test_f4_padded_and_cased_usernames_share_one_throttle(make_app, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SITE_TRUST_CF", "1")
    c = make_app().test_client()
    for i in range(sa.MAX_FAILURES_PER_USER):
        r = c.post("/site/login", data={"username": " AMYN" + " " * i, "password": "bad", "csrf": _form_token(c, "/site/login")},
                   headers={**SAME, "CF-Connecting-IP": f"9.9.9.{i}"})
        assert r.status_code == 401
    r = c.post("/site/login", data={"username": "amyn  ", "password": OWNER_PW, "csrf": _form_token(c, "/site/login")},
               headers={**SAME, "CF-Connecting-IP": "9.9.9.200"})
    assert r.status_code == 429


def test_f4_unlock_file_lets_the_owner_back_in(make_app, tmp_path):
    import os, time
    c = make_app().test_client()
    for _ in range(sa.MAX_FAILURES_PER_CLIENT):
        _login(c, pw="bad")
    assert _login(c).status_code == 429
    f = tmp_path / "data" / "site_auth" / "unlock"
    f.write_text("x"); os.utime(f, (time.time() + 5, time.time() + 5))
    assert _login(c).status_code == 303


def test_f5_cross_site_login_post_is_refused(make_app):
    c = make_app().test_client()
    tok = _form_token(c, "/site/login")
    r = c.post("/site/login", data={"username": "amyn", "password": OWNER_PW, "csrf": tok}, headers={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403 and "syndicate_site" not in r.headers.get("Set-Cookie", "")


def test_f6_cookie_is_secure_on_the_public_https_host(make_app, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SITE_PUBLIC_URL", "https://syndicate.example.com")
    c = make_app().test_client()
    r = c.post("/site/login", data={"username": "amyn", "password": OWNER_PW, "csrf": _form_token(c, "/site/login")},
               headers={**SAME, "Host": "syndicate.example.com"})
    assert "Secure" in r.headers["Set-Cookie"]


def test_f8_guests_are_rate_limited(make_app, monkeypatch):
    monkeypatch.setattr(sa, "GUEST_REQUESTS_PER_MINUTE", 5)
    app = make_app()
    tok = sa.create_invite("g")
    assert sa.accept_invite(tok, "gina", "a long enough pass") is None
    g = app.test_client()
    _login(g, "gina", "a long enough pass")
    codes = [g.get("/mlb").status_code for _ in range(8)]
    assert 429 in codes


def test_f9_a_broken_config_file_closes_the_site_rather_than_opening_it(make_app, tmp_path):
    app = make_app(mode=None, owner=False)
    cfg = tmp_path / "data" / "site_auth"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "config.json").write_text("{ this is not json")
    sa.reset_config_cache()
    c = app.test_client()
    assert c.get("/mlb").status_code == 503
    assert c.get("/healthz").status_code == 200
    (cfg / "config.json").unlink()
    sa.reset_config_cache()
    assert c.get("/mlb").status_code != 503      # file gone entirely = off, as shipped


def test_a_device_that_signed_in_before_is_not_locked_out_by_strangers(make_app, monkeypatch):
    monkeypatch.setenv("SYNDICATE_SITE_TRUST_CF", "1")
    app = make_app()
    mine = app.test_client()
    assert _login(mine).status_code == 303          # the owner's own laptop: gets the device cookie
    mine.get("/site/logout")
    attacker = app.test_client()
    for i in range(sa.MAX_FAILURES_PER_USER):
        attacker.post("/site/login", data={"username": "amyn", "password": "bad", "csrf": _form_token(attacker, "/site/login")},
                      headers={**SAME, "CF-Connecting-IP": f"7.7.7.{i}"})
    stranger = app.test_client()
    r = stranger.post("/site/login", data={"username": "amyn", "password": OWNER_PW, "csrf": _form_token(stranger, "/site/login")},
                      headers={**SAME, "CF-Connecting-IP": "7.7.7.99"})
    assert r.status_code == 429                      # an unknown device is slowed down...
    mine2 = mine.application.test_client()
    mine2.set_cookie("syndicate_dev", mine.get_cookie("syndicate_dev").value)
    r = mine2.post("/site/login", data={"username": "amyn", "password": OWNER_PW, "csrf": _form_token(mine2, "/site/login")},
                   headers={**SAME, "CF-Connecting-IP": "8.8.8.8"})
    assert r.status_code == 303                      # ...the owner's own device is not


def test_second_review_cf_header_is_not_trusted_unless_cloudflare_fronts_the_site(make_app):
    c = make_app().test_client()
    hits = []
    for i in range(sa.MAX_FAILURES_PER_CLIENT):
        hits.append(c.post("/site/login", data={"username": f"nobody{i}", "password": "bad", "csrf": _form_token(c, "/site/login")},
                           headers={**SAME, "CF-Connecting-IP": f"5.5.5.{i}"}).status_code)
    assert hits == [401] * sa.MAX_FAILURES_PER_CLIENT
    r = c.post("/site/login", data={"username": "nobody99", "password": "bad", "csrf": _form_token(c, "/site/login")},
               headers={**SAME, "CF-Connecting-IP": "5.5.5.200"})
    assert r.status_code == 429            # rotating the header bought nothing: one real address, one budget


def test_second_review_a_known_device_has_its_own_budget_not_an_unlimited_one(make_app):
    app = make_app()
    mine = app.test_client()
    _login(mine)
    cookie = mine.get_cookie("syndicate_dev").value
    thief = app.test_client()
    thief.set_cookie("syndicate_dev", cookie)
    codes = [thief.post("/site/login", data={"username": "amyn", "password": "bad", "csrf": _form_token(thief, "/site/login")},
                        headers=SAME).status_code for _ in range(sa.DEVICE_MAX_FAILURES + 2)]
    assert codes[:sa.DEVICE_MAX_FAILURES] == [401] * sa.DEVICE_MAX_FAILURES and codes[-1] == 429


def test_second_review_sign_out_everywhere_also_retires_device_cookies(make_app):
    app = make_app()
    a = app.test_client()
    _login(a)
    old = a.get_cookie("syndicate_dev").value
    csrf = re.search(r'name="csrf" value="([^"]+)"', a.get("/site/admin").get_data(as_text=True)).group(1)
    a.post("/site/admin", data={"action": "logout_all", "csrf": csrf}, headers=SAME)
    b = app.test_client()
    b.set_cookie("syndicate_dev", old)
    with app.test_request_context("/", headers={"Cookie": f"syndicate_dev={old}"}):
        from flask import request
        assert sa.known_device(request, "amyn") is None


def test_second_review_deleting_the_config_while_armed_closes_the_site(make_app, tmp_path):
    import json, shutil
    app = make_app(mode=None, owner=False)
    cfg = tmp_path / "data" / "site_auth"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "config.json").write_text(json.dumps({
        "SYNDICATE_SITE_AUTH": "required", "SYNDICATE_SITE_OWNER_USERNAME": "amyn",
        "SYNDICATE_SITE_OWNER_PASSWORD_HASH": generate_password_hash(OWNER_PW)}))
    (tmp_path / ".site_auth_armed").write_text("armed")
    sa.reset_config_cache()
    c = app.test_client()
    assert c.get("/mlb").status_code == 302
    shutil.rmtree(cfg)
    sa.reset_config_cache()
    assert c.get("/mlb").status_code == 503 and c.get("/healthz").status_code == 200
    (tmp_path / ".site_auth_armed").unlink()
    sa.reset_config_cache()
    assert c.get("/mlb").status_code != 503      # disarmed (rollback) and no file = off again


def test_second_review_a_malformed_users_file_is_never_overwritten_by_a_login(make_app, tmp_path):
    app = make_app()
    tok = sa.create_invite("x")
    assert sa.accept_invite(tok, "dave", "a long enough pass") is None
    store = tmp_path / "data" / "site_auth" / "users.json"
    store.write_text("{ garbage")
    c = app.test_client()
    with pytest.raises(Exception):
        sa.create_invite("y")
    assert store.read_text() == "{ garbage"      # still there to repair by hand; nothing was wiped


def test_every_get_that_queues_or_launches_is_protected(make_app):
    """Page GETs that launch a run or queue a recompute must be in SIDE_EFFECT_GETS (cross-site refused even with the owner's
    cookie). /api GETs are covered by the general cross-site rule. Scans each GET-only handler and its same-module helpers."""
    import inspect, sys
    effects = re.compile(r"\b(launch_refresh_run|_safe_queue_intelligence_state_refresh|queue_intelligence_state_refresh|queue_board_state_refresh)\(")
    app = make_app()
    def src(fn):
        try:
            return inspect.getsource(fn)
        except (OSError, TypeError):
            return ""
    missing = []
    for rule in app.url_map.iter_rules():
        if rule.methods - {"HEAD", "OPTIONS"} != {"GET"}:
            continue
        path = str(rule)
        if path.startswith("/api/") or path in sa.SIDE_EFFECT_GETS or "/api/" in path:
            continue
        fn = app.view_functions[rule.endpoint]
        text = src(fn)
        mod = sys.modules.get(fn.__module__)
        for name in set(re.findall(r"\b([a-z_][a-z0-9_]+)\(", text)):
            f = getattr(mod, name, None)
            if inspect.isfunction(f) and f.__module__ == fn.__module__:
                text += src(f)
        if effects.search(text):
            missing.append(path)
    assert not missing, f"GET pages that queue or launch work but are not in SIDE_EFFECT_GETS: {missing}"


def test_intelligence_pages_that_queue_work_refuse_a_cross_site_link(make_app):
    c = make_app().test_client()
    _login(c)
    for p in ("/intelligence", "/intelligence/status", "/intelligence/run"):
        assert c.get(p, headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"}).status_code == 403, p


def test_guests_together_are_capped_so_they_cannot_slow_the_betting_machine(make_app, monkeypatch):
    monkeypatch.setattr(sa, "GUEST_ALL_REQUESTS_PER_MINUTE", 6)
    app = make_app()
    for name in ("gina", "hal"):
        assert sa.accept_invite(sa.create_invite(name[0]), name, "a long enough pass") is None
    gina, hal = app.test_client(), app.test_client()
    _login(gina, "gina", "a long enough pass"); _login(hal, "hal", "a long enough pass")
    codes = [c.get("/mlb").status_code for _ in range(5) for c in (gina, hal)]
    assert 429 in codes


def test_funnel_style_requests_throttle_on_the_last_forwarded_hop_not_a_spoofed_one(make_app):
    c = make_app().test_client()                         # Funnel sets X-Forwarded-For to the visitor; Cloudflare header is not trusted
    for i in range(sa.MAX_FAILURES_PER_CLIENT):
        r = _login(c, pw="bad", headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.9", "CF-Connecting-IP": f"1.1.1.{i}"})
        assert r.status_code == 401
    r = _login(c, headers={"X-Forwarded-For": "198.51.100.1, 203.0.113.9"})
    assert r.status_code == 429


def test_the_file_config_cache_never_leaks_across_data_roots(make_app, tmp_path, monkeypatch):
    make_app().test_client().get("/site/login")            # primes the cache with a "required" config under one data root
    assert sa.enabled()
    other = tmp_path / "other_root"; other.mkdir()
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(other))
    monkeypatch.delenv("SYNDICATE_SITE_AUTH", raising=False)
    assert not sa.enabled()                                 # a different root has no config file: off, at once, not after 2 s

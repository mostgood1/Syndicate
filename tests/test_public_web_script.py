"""`deploy/public_web/public_web.template.sh` end to end, with stand-in `tailscale`, `cloudflared`, `sudo`, `systemctl`, `pgrep`
and `pkill`, a temporary HOME and a real in-process copy of the app. Nothing here touches the machine's own Tailscale or
Cloudflare. Covers: sitting, the armed marker, expose (Funnel and Cloudflare), rollback, and a failure part-way through each."""
from __future__ import annotations

import hashlib
import http.server
import json
import os
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from werkzeug.serving import make_server

REPO = Path(__file__).resolve().parents[1]
TEMPLATE = REPO / "deploy" / "public_web" / "public_web.template.sh"
PW = "longenoughpassword1"
STUBS = {
    # tailscale: state file `funnel` holds on/off; `funnel_stuck` makes off/reset do nothing
    "tailscale": '''#!/bin/bash
S=$STUB_STATE
case "$1 $2" in
  "funnel status") [ "$(cat $S/funnel 2>/dev/null)" = on ] && echo "https://h.ts.net (Funnel on)" || echo "https://h.ts.net (tailnet only)"; exit 0;;
esac
if [ "$1 $2 $3" = "serve status --json" ]; then
  [ -s $S/serve ] && printf '{"Web":{"h.ts.net:443":{"Handlers":{"/":{"Proxy": "%s"}}}}}\\n' "$(cat $S/serve)" || echo "{}"; exit 0
fi
if [ "$1 $2" = "serve --bg" ]; then echo "$3" > $S/serve; echo "$3" > $S/serve_restored; exit 0; fi
if [ "$1" = funnel ]; then
  case "$*" in
    *"--bg"*) [ -f $S/funnel_fails ] && { : > $S/serve; exit 1; }; echo on > $S/funnel; exit 0;;
    *"reset"*) [ -f $S/funnel_stuck ] || echo off > $S/funnel; : > $S/serve; exit 0;;   # reset wipes the shared serve config
    *"off"*) [ -f $S/funnel_stuck ] || echo off > $S/funnel; exit 0;;
  esac
fi
exit 0
''',
    "cloudflared": '''#!/bin/bash
[ "$1" = "--version" ] && { echo "cloudflared version 2025.11.1 (built stub)"; exit 0; }
[ "$1 $2" = "service install" ] && { echo on > $STUB_STATE/cf; echo "$3" > $STUB_STATE/cf_token_seen; exit 0; }
exit 0
''',
    "sudo": '#!/bin/bash\nexec "$@"\n',
    "systemctl": '''#!/bin/bash
case "$*" in
  *"is-active"*cloudflared*) [ "$(cat $STUB_STATE/cf 2>/dev/null)" = on ] && exit 0 || exit 3;;
  *enable*cloudflared*) echo on > $STUB_STATE/cf; exit 0;;
  *stop*cloudflared*|*disable*cloudflared*) echo off > $STUB_STATE/cf; exit 0;;
esac
exit 0
''',
    "pgrep": '''#!/bin/bash
if [ "$1 $2" = "-x cloudflared" ]; then [ "$(cat $STUB_STATE/cf 2>/dev/null)" = on ] && exit 0 || exit 1; fi
exec /usr/bin/pgrep "$@"
''',
    "pkill": '#!/bin/bash\n[ "$1 $2" = "-x cloudflared" ] && echo off > $STUB_STATE/cf\nexit 0\n',
}


class _Always200(http.server.BaseHTTPRequestHandler):
    def _ok(self):
        code = 404 if self.path.startswith("/site/login") and not getattr(self.server, "armed", False) else 200
        self.send_response(code); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")
    do_GET = do_POST = do_HEAD = _ok
    def log_message(self, *a): pass


@pytest.fixture()
def world(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("SYNDICATE_DATA_ROOT", str(data))
    for k in ("SYNDICATE_SITE_AUTH", "SYNDICATE_PORTFOLIO_USERNAME", "SYNDICATE_PORTFOLIO_PASSWORD_HASH", "ADMIN_TOKEN",
              "SYNDICATE_SITE_OWNER_USERNAME", "SYNDICATE_SITE_OWNER_PASSWORD_HASH", "SYNDICATE_SITE_SESSION_SECRET"):
        monkeypatch.delenv(k, raising=False)
    from syndicate.features.shared import site_auth as sa
    sa.reset_throttle(); sa.reset_config_cache()
    from syndicate.app import create_app
    app = create_app()
    server = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    bad = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Always200)   # answers 200 to everything: a "gate that is open"
    threading.Thread(target=bad.serve_forever, daemon=True).start()
    home = tmp_path / "home"
    (home / "bin").mkdir(parents=True)
    (home / "Syndicate").symlink_to(REPO)
    (home / "bin" / "syndicate-load2").write_text("#!/bin/true\n")
    stubdir = tmp_path / "stubs"; stubdir.mkdir()
    for name, body in STUBS.items():
        f = stubdir / name; f.write_text(body); f.chmod(f.stat().st_mode | stat.S_IEXEC)
    state = tmp_path / "state"; state.mkdir()
    (state / "serve").write_text("http://127.0.0.1:10000")      # the daily tailnet-only mapping
    site_auth_sha = hashlib.sha256((REPO / "syndicate/features/shared/site_auth.py").read_bytes()).hexdigest()
    tool_sha = hashlib.sha256((home / "bin" / "syndicate-load2").read_bytes()).hexdigest()
    text = (TEMPLATE.read_text().replace("@@MERGE@@", "0000000").replace("@@BUNDLE@@", "test").replace("@@SHA_SITE_AUTH@@", site_auth_sha)
            .replace("@@SHA_ALERTS@@", hashlib.sha256((REPO / "syndicate/features/scenario/blowout_alerts.py").read_bytes()).hexdigest())
            .replace("@@TOOL_COMMIT@@", "0000000").replace("@@TOOL_SHA@@", "0"))
    import re as _re
    text = _re.sub(r"^TOOL_SHA=[0-9a-f]*", f"TOOL_SHA={tool_sha}", text, flags=_re.M)
    script = tmp_path / "pw.sh"; script.write_text(text); script.chmod(0o755)

    class W:
        pass
    w = W()
    w.tmp, w.data, w.home, w.state, w.script = tmp_path, data, home, state, script
    w.cfg = data / "site_auth" / "config.json"
    w.armed = tmp_path / ".site_auth_armed"
    w.base = f"http://127.0.0.1:{server.server_port}"
    w.bad = f"http://127.0.0.1:{bad.server_port}"

    def run(*args, stdin="", base=None, test=True, extra_env=None, timeout=240):
        env = {"PATH": f"{stubdir}:{os.environ['PATH']}", "HOME": str(home), "STUB_STATE": str(state),
               "SIT_CF_UNIT": str(w.tmp / "cloudflared.service"), "SIT_CF_TOKEN": str(w.tmp / "etc" / "syndicate.token"),
               "SIT_BASE": base or w.base, "SIT_DATA": str(data), "SIT_PY": sys.executable}
        if test:
            env["SIT_TEST"] = "1"
        env.update(extra_env or {})
        return subprocess.run(["bash", str(script), *args], input=stdin, capture_output=True, text=True, env=env, timeout=timeout)

    w.run = run
    w.config = lambda: json.loads(w.cfg.read_text())
    w.funnel = lambda: (state / "funnel").read_text().strip() if (state / "funnel").exists() else "off"
    w.cf = lambda: (state / "cf").read_text().strip() if (state / "cf").exists() else "off"
    yield w
    server.shutdown(); bad.shutdown()


SITTING_IN = f"alice\n{PW}\n{PW}\nSIGN IN ON\n"


def test_sitting_happy_path_arms_and_checks(world):
    r = world.run("sitting", stdin=SITTING_IN)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "RESULT: sign-in is ON" in r.stdout
    cfg = world.config()
    assert cfg["SYNDICATE_SITE_AUTH"] == "required" and cfg["SYNDICATE_SITE_OWNER_USERNAME"] == "alice"
    assert cfg["SYNDICATE_SITE_OWNER_PASSWORD_HASH"].startswith(("scrypt", "pbkdf2"))
    assert world.armed.exists()
    assert PW not in r.stdout + r.stderr and cfg["SYNDICATE_SITE_OWNER_PASSWORD_HASH"] not in r.stdout   # nothing secret printed
    assert oct(world.cfg.stat().st_mode & 0o777) == "0o600"


def test_sitting_refuses_when_the_public_address_is_up(world):
    (world.state / "funnel").write_text("on")
    r = world.run("sitting", stdin=SITTING_IN)
    assert r.returncode != 0 and "public address is UP" in r.stdout
    assert not world.cfg.exists() and not world.armed.exists()


def test_sitting_stops_when_the_ops_token_is_missing(world):
    r = world.run("sitting", stdin=SITTING_IN, test=False)           # the real token check, not the test shortcut
    assert r.returncode != 0 and "ops token" in r.stdout
    assert not world.cfg.exists() and not world.armed.exists()


def test_sitting_wrong_confirmation_or_password_changes_nothing(world):
    r = world.run("sitting", stdin=f"alice\n{PW}\n{PW}\nno thanks\n")
    assert r.returncode == 0 and "left off, nothing changed" in r.stdout and not world.cfg.exists()
    r = world.run("sitting", stdin=f"alice\n{PW}\nsomething else\n")
    assert r.returncode != 0 and not world.cfg.exists() and not world.armed.exists()
    r = world.run("sitting", stdin="alice\nshort\nshort\n")
    assert r.returncode != 0 and not world.cfg.exists()


def test_sitting_failed_check_part_way_switches_the_gate_back_off_and_disarms(world):
    r = world.run("sitting", stdin=SITTING_IN, base=world.bad)       # an app whose pages are open to strangers
    assert r.returncode != 0 and "ROLLED BACK" in r.stdout
    assert world.config()["SYNDICATE_SITE_AUTH"] == "off" and not world.armed.exists()


def _sit(world):
    r = world.run("sitting", stdin=SITTING_IN)
    assert r.returncode == 0, r.stdout


def test_expose_funnel_happy_path_then_rollback(world):
    _sit(world)
    r = world.run("expose", "funnel", stdin="GO PUBLIC\n", extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.base})
    assert r.returncode == 0, r.stdout + r.stderr
    assert world.funnel() == "on" and "PUBLIC at" in r.stdout
    cfg = world.config()
    assert cfg["SYNDICATE_SITE_TRUST_CF"] == "0" and cfg["SYNDICATE_SITE_PUBLIC_URL"].startswith("https://")
    r = world.run("rollback")
    assert r.returncode == 0, r.stdout + r.stderr
    assert world.funnel() == "off" and world.config()["SYNDICATE_SITE_AUTH"] == "off" and not world.armed.exists()
    assert world.run("rollback").returncode == 0                      # safe to run twice


def test_expose_needs_the_typed_phrase(world):
    _sit(world)
    r = world.run("expose", "funnel", stdin="yes please\n", extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.base})
    assert "not exposed, nothing changed" in r.stdout and world.funnel() == "off"
    assert "SYNDICATE_SITE_PUBLIC_URL" not in world.config()


def test_expose_refuses_when_the_gate_is_not_on(world):
    r = world.run("expose", "funnel", stdin="GO PUBLIC\n")
    assert r.returncode != 0 and world.funnel() == "off"


def test_expose_failed_public_check_takes_the_address_down(world):
    _sit(world)
    r = world.run("expose", "funnel", stdin="GO PUBLIC\n", extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.bad})
    assert r.returncode != 0 and "taking the address down" in r.stdout
    assert world.funnel() == "off"                                    # the public address is down again
    assert world.config()["SYNDICATE_SITE_AUTH"] in ("off", "required")
    assert not (world.config()["SYNDICATE_SITE_AUTH"] == "off" and world.funnel() == "on")   # never gate-off with the address up


def test_expose_cloudflare_then_rollback_stops_the_tunnel(world):
    _sit(world)
    r = world.run("expose", "cloudflare", "syn.example.com", stdin="GO PUBLIC\nTOKEN-ABC\n",
                  extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.base})
    assert r.returncode == 0, r.stdout + r.stderr
    assert world.cf() == "on" and world.config()["SYNDICATE_SITE_TRUST_CF"] == "1"
    assert "TOKEN-ABC" not in r.stdout + r.stderr                     # the tunnel token is never echoed or logged
    tok, unit = world.tmp / "etc" / "syndicate.token", world.tmp / "cloudflared.service"
    assert tok.read_text().strip() == "TOKEN-ABC" and oct(tok.stat().st_mode & 0o777) == "0o600"
    assert "TOKEN-ABC" not in unit.read_text() and "--token-file" in unit.read_text()   # never in the unit, so never in ps
    assert world.run("rollback").returncode == 0
    assert world.cf() == "off" and world.config()["SYNDICATE_SITE_AUTH"] == "off"
    assert not tok.exists() and not unit.exists()                     # rollback removes the token and our service file


def test_cloudflare_expose_refuses_to_overwrite_a_service_that_is_not_ours(world):
    _sit(world)
    (world.tmp / "cloudflared.service").write_text("[Service]\nExecStart=/somebody/elses/tunnel\n")
    r = world.run("expose", "cloudflare", "syn.example.com", stdin="GO PUBLIC\nTOKEN-XYZ\n", extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.base})
    assert r.returncode != 0 and world.cf() == "off" and "not ours" in r.stdout
    assert "somebody" in (world.tmp / "cloudflared.service").read_text()


def test_cloudflare_expose_without_a_hostname_or_cloudflared_exposes_nothing(world):
    _sit(world)
    assert world.run("expose", "cloudflare", stdin="GO PUBLIC\nT\n").returncode != 0
    assert world.cf() == "off"


def test_rollback_leaves_the_sign_in_ON_when_the_address_will_not_go_down(world):
    _sit(world)
    world.run("expose", "funnel", stdin="GO PUBLIC\n", extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.base})
    assert world.funnel() == "on"
    (world.state / "funnel_stuck").write_text("1")                    # tailscale ignores `off` and `reset`
    r = world.run("rollback")
    assert r.returncode != 0 and "sign-in was LEFT ON" in r.stdout
    assert world.config()["SYNDICATE_SITE_AUTH"] == "required" and world.armed.exists()


def test_unlock_clears_the_attempt_counters_file(world):
    r = world.run("unlock")
    assert r.returncode == 0 and (world.data / "site_auth" / "unlock").exists()


def test_a_running_tunnel_with_the_sign_in_off_stops_every_step_but_rollback(world):
    (world.state / "cf").write_text("on")                         # someone ran Cloudflare's own install command
    for args in (("sitting",), ("expose", "cloudflare", "x.example.com"), ("check", "https://x.example.com")):
        r = world.run(*args, stdin="SIGN IN ON\n")
        assert r.returncode != 0 and "cloudflared is RUNNING while the sign-in is off" in r.stdout + r.stderr
    r = world.run("rollback")
    assert world.cf() == "off"


def _serve(world): 
    return (world.state / "serve").read_text().strip() if (world.state / "serve").exists() else ""


def test_rollback_and_a_failed_expose_leave_the_tailnet_mapping_as_it_was(world):
    (world.state / "serve").write_text("http://127.0.0.1:10000")
    _sit(world)
    world.run("expose", "funnel", stdin="GO PUBLIC\n", extra_env={"SIT_PUBLIC_URL_OVERRIDE": world.base})
    assert world.funnel() == "on"
    (world.state / "funnel_stuck").write_text("1")                    # `off` does nothing; only `reset` could help, and it wipes serve
    world.run("rollback")
    (world.state / "funnel_stuck").unlink()
    world.run("rollback")
    assert world.funnel() == "off" and _serve(world) == "http://127.0.0.1:10000"      # reset wiped it, the script put it back


def test_a_failed_funnel_start_restores_the_mapping_and_exposes_nothing(world):
    (world.state / "serve").write_text("http://127.0.0.1:10000")
    _sit(world)
    (world.state / "funnel_fails").write_text("1")
    r = world.run("expose", "funnel", stdin="GO PUBLIC\n")
    assert r.returncode != 0 and world.funnel() == "off"
    assert _serve(world) == "http://127.0.0.1:10000"


def test_sitting_refuses_when_the_alerts_load_is_not_on_the_laptop_yet(world):
    world.script.write_text(world.script.read_text().replace("SHA_ALERTS=", "SHA_ALERTS=deadbeef", 1))
    r = world.run("sitting", stdin=SITTING_IN)
    assert r.returncode != 0 and "alerts load (ask-fix-1229h) is not on this laptop yet" in r.stdout
    assert not world.cfg.exists() and not world.armed.exists()

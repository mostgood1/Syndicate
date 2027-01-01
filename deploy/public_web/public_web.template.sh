#!/bin/bash
# Syndicate public web: sign-in first, then (a separate, typed step) the public address.
#   public_web.sh sitting            1) load the code bundle, 2) set YOUR sign-in and switch it on, 3) check it. Still Tailscale-only. Nothing public.
#   public_web.sh expose funnel      the public step, Tailscale Funnel (free, address syndicate-box.tailf03b55.ts.net). Typed prompt GO PUBLIC.
#   public_web.sh expose cloudflare <hostname>   the public step through Cloudflare Tunnel on your own domain. Typed prompt GO PUBLIC.
#   public_web.sh check <https-url>  the checks from outside (run it from a phone-hotspot machine, or anywhere that is not this laptop). Changes nothing.
#   public_web.sh unlock             clears the sign-in attempt counters (a stranger failing on purpose can lock you out for 10 minutes; this is the way back in)
#   public_web.sh rollback           takes the public address DOWN first, then puts the earlier sign-in settings back. Safe to run twice.
# Everything printed is also saved to ~/syndicate-prod/logs/publicweb_<time>.log (Claude can read it). Nothing here restarts a worker or touches a bet:
# the web reload is the same rolling reload every page load uses. The sign-in is a file switch (no restart): ~/syndicate-prod/data/site_auth/config.json
set -uo pipefail
MERGE=@@MERGE@@            # main commit that adds loads/@@BUNDLE@@ (filled in when main is green)
BUNDLE=@@BUNDLE@@
SHA_SITE_AUTH=@@SHA_SITE_AUTH@@     # syndicate/features/shared/site_auth.py at MERGE
SHA_ALERTS=@@SHA_ALERTS@@           # syndicate/features/scenario/blowout_alerts.py: the alerts load (ask-fix-1229h) must be on the laptop first
TOOL_COMMIT=@@TOOL_COMMIT@@         # main commit whose scripts/laptop_load_manifest.py sends the ops token and fails a redirect to sign-in
TOOL_SHA=@@TOOL_SHA@@
INSTALLED=$HOME/bin/syndicate-load2
LOADER=${SIT_LOADER:-$INSTALLED}
BASE=${SIT_BASE:-http://127.0.0.1:10000}
TAILNET_HOST=syndicate-box.tailf03b55.ts.net
DATA=${SIT_DATA:-$HOME/syndicate-prod/data}
CFG=$DATA/site_auth/config.json
PY=${SIT_PY:-$HOME/venv/bin/python}
CF_UNIT=${SIT_CF_UNIT:-/etc/systemd/system/cloudflared.service}
CF_TOKEN=${SIT_CF_TOKEN:-/etc/cloudflared/syndicate.token}
LOGDIR=$HOME/syndicate-prod/logs; mkdir -p "$LOGDIR"
exec > >(tee -a "$LOGDIR/publicweb_$(date -u +%Y%m%dT%H%M%SZ).log") 2>&1
die() { echo "STOP: $*"; exit 1; }
note() { echo "  - $*"; }
typed() { local want=$1 ans; read -r -p "$2" ans; [ "$(printf '%s' "$ans" | tr -cd 'A-Za-z' | tr 'a-z' 'A-Z')" = "$want" ]; }

# --- config file helpers: merge keys, back up first, atomic, mode 600 ---------------------------------------------
cfg_set() {   # usage: cfg_set KEY VALUE [KEY VALUE ...]
  mkdir -p "$DATA/site_auth" && chmod 700 "$DATA/site_auth"
  [ -f "$CFG" ] && cp -p "$CFG" "$CFG.bak-$(date -u +%Y%m%dT%H%M%SZ)-$$"
  # key/value pairs go in on stdin, NUL-separated: a hash never appears in `ps` or /proc/<pid>/cmdline
  printf '%s\0' "$@" | "$PY" -I -c '
import json, os, sys
path = sys.argv[1]
kv = [x.decode() for x in sys.stdin.buffer.read().split(b"\0")[:-1]]
try: cur = json.load(open(path))
except Exception: cur = {}
for i in range(0, len(kv), 2): cur[kv[i]] = kv[i + 1]
tmp = path + ".new"
fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
with os.fdopen(fd, "w") as fh: json.dump(cur, fh, indent=1)
os.replace(tmp, path)
' "$CFG"
}
ARMED=$(dirname "$DATA")/.site_auth_armed
SERVE_SAVED=$(dirname "$DATA")/.serve_target_before_funnel
serve_proxy() {   # the target of the tailnet-only mapping for "/", from `tailscale serve status --json`
  tailscale serve status --json 2>/dev/null | grep -o '"Proxy": *"[^"]*"' | head -1 | sed 's/.*: *"\(.*\)"/\1/'
}
serve_restore() {   # `funnel reset` shares ONE config with `serve`; put the tailnet mapping back exactly as it was
  command -v tailscale >/dev/null && [ -s "$SERVE_SAVED" ] || return 0
  want=$(cat "$SERVE_SAVED"); have=$(serve_proxy)
  if [ "$have" != "$want" ]; then
    note "the tailnet-only mapping changed ($have), restoring $want"
    tailscale serve --bg "$want" >/dev/null 2>&1 || true; have=$(serve_proxy)
  fi
  if [ "$have" = "$want" ]; then
    note "tailnet address maps to $want as before"
    if [ -z "${SIT_TEST:-}" ]; then c=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "https://$TAILNET_HOST/healthz" || true); [ "$c" = 200 ] && note "tailnet address answers 200" || note "WARNING: the tailnet address answered $c; run: tailscale serve --bg $want"; fi
    rm -f "$SERVE_SAVED"
  else
    note "WARNING: could not restore the tailnet mapping. Run: tailscale serve --bg $want   (saved in $SERVE_SAVED)"
  fi
}
exposed() {   # is the public address up right now? (Funnel on any port, or cloudflared running in any way)
  tailscale funnel status 2>/dev/null | grep -q 'Funnel on' && return 0
  pgrep -x cloudflared >/dev/null 2>&1 && return 0
  return 1
}
pages_code() { curl -s -m 15 -o /dev/null -w '%{http_code}' "$@"; }

local_checks() {   # the gate must be closed to a stranger and open to the owner; run against the app on this laptop
  local fails=0 c
  expect() { local want=$1 got=$2 what=$3; if [ "$got" = "$want" ]; then note "OK   $what ($got)"; else note "FAIL $what: wanted $want, got $got"; fails=$((fails+1)); fi; }
  expect 200 "$(pages_code "$BASE/healthz")" "healthz open"
  expect 302 "$(pages_code "$BASE/mlb")" "a page, signed out, goes to sign-in"
  expect 401 "$(pages_code "$BASE/api/portfolio/live")" "portfolio API, signed out"
  expect 401 "$(pages_code -X POST -H 'Sec-Fetch-Site: same-origin' -H 'Content-Type: application/json' -d '{}' "$BASE/api/bet-slip/placed")" "place-a-bet record, signed out"
  expect 401 "$(pages_code -X POST -H 'Sec-Fetch-Site: same-origin' -H 'Content-Type: application/json' -d '{}' "$BASE/api/ask/talk")" "Ask, signed out"
  expect 302 "$(pages_code "$BASE/intelligence/run")" "the refresh trigger, signed out"
  c=$(pages_code "$BASE/api/ops/status"); [ "$c" != 200 ] && note "OK   ops status, signed out ($c)" || { note "FAIL ops status answered 200"; fails=$((fails+1)); }
  expect 200 "$(pages_code "$BASE/site/login")" "sign-in page"
  return $fails
}

token_present() {   # present/missing ONLY, never the value. Reads the running process's own environment.
  local pat=$1 pid; pid=$(pgrep -u "$(id -u)" -f "$pat" | head -1)
  [ -n "$pid" ] || { echo "not-running"; return; }
  local n; n=$(tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null | grep -cE '^(ADMIN_TOKEN|SYNDICATE_ADMIN_TOKEN)=.+' || true)
  if [ "${n:-0}" -gt 0 ]; then echo present; else echo missing; fi
}
tokens_ok() {   # scripts and workers prove themselves to the web with the ops token once the sign-in is on
  local bad=0 r
  for pair in "web:gunicorn wsgi:application" "refresh-worker:run_refresh_worker.py" "live-odds-worker:run_live_odds_refresh_worker.py"; do
    r=$(token_present "${pair#*:}"); note "ops token in ${pair%%:*}: $r"; [ "$r" = present ] || bad=1
  done
  return $bad
}

# A tunnel that is already running while the sign-in is OFF would publish the site open. Refuse everything but the undo.
case "${1:-}" in rollback|unlock) ;; *)
  if pgrep -x cloudflared >/dev/null 2>&1 && ! grep -q '"required"' "$CFG" 2>/dev/null; then
    die "cloudflared is RUNNING while the sign-in is off, so the site may be public and open. Run '$0 rollback' now (it stops the tunnel)."
  fi ;;
esac
install_cloudflared() {   # Cloudflare's own apt repository; apt checks every package against the signed-by key
  echo "Installing cloudflared from pkg.cloudflare.com (apt verifies the package signatures against Cloudflare's key)."
  sudo mkdir -p --mode=0755 /usr/share/keyrings || return 1
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null || return 1
  echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' | sudo tee /etc/apt/sources.list.d/cloudflared.list >/dev/null || return 1
  sudo apt-get update -q && sudo apt-get install -y cloudflared
}
cf_version_ok() {   # --token-file needs 2025.4.0 or newer
  v=$(cloudflared --version 2>/dev/null | grep -oE '[0-9]{4}\.[0-9]+\.[0-9]+' | head -1); [ -n "$v" ] || return 1
  [ "$(printf '%s\n' 2025.4.0 "$v" | sort -V | head -1)" = 2025.4.0 ]
}
case "${1:-}" in
sitting)
  exposed && die "the public address is UP. Run '$0 rollback' first; this step must never run with the address up"
  echo "=== STEP 1: loader check ==="
  if ! echo "$TOOL_SHA  $INSTALLED" | sha256sum -c - >/dev/null 2>&1; then
    ( cd "$HOME/load_repo" && git fetch -q origin main && git show "$TOOL_COMMIT:scripts/laptop_load_manifest.py" > "$HOME/bin/.load2.new" ) || die "could not fetch the loader"
    echo "$TOOL_SHA  $HOME/bin/.load2.new" | sha256sum -c - >/dev/null 2>&1 || { rm -f "$HOME/bin/.load2.new"; die "the loader's hash did not match; nothing installed"; }
    chmod +x "$HOME/bin/.load2.new" && mv "$HOME/bin/.load2.new" "$INSTALLED"
  fi
  note "loader hash OK"
  if ! echo "$SHA_ALERTS  $HOME/Syndicate/syndicate/features/scenario/blowout_alerts.py" | sha256sum -c - >/dev/null 2>&1; then
    die "the alerts load (ask-fix-1229h) is not on this laptop yet. Run that one first, then this. Nothing was changed."
  fi
  note "the alerts load is in place"
  echo; echo "=== STEP 2: code bundle $BUNDLE ($MERGE) ==="
  if echo "$SHA_SITE_AUTH  $HOME/Syndicate/syndicate/features/shared/site_auth.py" | sha256sum -c - >/dev/null 2>&1; then
    note "the sign-in code is already loaded (hash matches), skipped"
  else
    out=$("$LOADER" plan "$MERGE" </dev/null 2>&1); rc=$?; echo "$out"
    if grep -qE 'is still running|found: .*running|no CI jobs at all' <<<"$out"; then note "its checks are still running, NOT loaded; run this again later"; exit 0; fi
    { [ $rc -ne 0 ] || grep -q 'REFUSED' <<<"$out"; } && die "the plan was refused (see above). Nothing was changed"
    echo; echo ">>> It will ask twice. Type the first 8 characters ${MERGE:0:8}, Enter; then LOAD YES, Enter."
    "$LOADER" load "$MERGE" || die "the load did not finish (it restores its files if it fails)"
    echo "$SHA_SITE_AUTH  $HOME/Syndicate/syndicate/features/shared/site_auth.py" | sha256sum -c - >/dev/null 2>&1 || die "loaded, but site_auth.py is not the reviewed one. Tell Claude"
  fi
  [ "$(pages_code "$BASE/healthz")" = 200 ] || die "the app does not answer /healthz"
  [ "$(pages_code "$BASE/site/login")" = 404 ] || [ -f "$CFG" ] || die "the sign-in answers before it was switched on. Tell Claude"
  note "code loaded; the sign-in is still OFF, so the site behaves as before"
  echo; echo "=== STEP 3: your sign-in ==="
  echo "This is the OWNER login: it sees everything. Guests you invite later see boards and sheets only."
  read -r -p "Username [amyn]: " OWNER; OWNER=${OWNER:-amyn}
  read -r -s -p "Password (14+ characters, not used anywhere else): " PW1; echo; read -r -s -p "Again: " PW2; echo
  [ "$PW1" = "$PW2" ] || die "the two passwords differ; nothing changed"
  [ ${#PW1} -ge 14 ] || die "use at least 14 characters; nothing changed"
  HASH=$(printf '%s\n' "$PW1" | "$PY" -I -c 'import sys;from werkzeug.security import generate_password_hash as g;print(g(sys.stdin.readline().rstrip("\n")))') || die "could not hash the password"
  echo; echo "=== STEP 3b: the ops token must be in the web and both workers ==="
  { [ -n "${SIT_TEST:-}" ] || tokens_ok; } || die "the ops token is missing in a running role (see above), so scripts and the workers could not reach the site once the sign-in is on. Nothing was switched on. Tell Claude"
  echo "Settings now: $( [ -f "$CFG" ] && "$PY" -I -c 'import json,sys;print({k:("<set>" if any(w in k.upper() for w in ("HASH","SECRET","TOKEN","KEY")) else v) for k,v in json.load(open(sys.argv[1])).items()})' "$CFG" || echo none)"
  typed SIGNINON "Type SIGN IN ON to switch the sign-in on for the Tailscale address too (anything else leaves it off): " || { echo "RESULT: left off, nothing changed."; exit 0; }
  cfg_set SYNDICATE_SITE_OWNER_USERNAME "$OWNER" SYNDICATE_SITE_OWNER_PASSWORD_HASH "$HASH" SYNDICATE_SITE_ALLOWED_HOSTS "$TAILNET_HOST,127.0.0.1,localhost" SYNDICATE_SITE_AUTH required || die "could not write the settings"
  # A marker OUTSIDE site_auth/: if the settings file is ever deleted while this is present, the site answers 503, not open.
  touch "$ARMED" || die "could not write the armed marker"
  sleep 4
  echo; echo "=== STEP 4: checks (this laptop) ==="
  if ! local_checks; then
    echo "A check failed: switching the sign-in back OFF."; cfg_set SYNDICATE_SITE_AUTH off; rm -f "$ARMED"; echo "RESULT: ROLLED BACK (sign-in off, site as before). Tell Claude with the log $LOGDIR"; exit 1
  fi
  printf '%s\n%s\n%s\n' "$OWNER" "$PW1" "$BASE" | "$PY" -I -c '
import re,sys,urllib.request,urllib.parse,http.cookiejar
u,p,b=[l.rstrip("\n") for l in sys.stdin]
cj=http.cookiejar.CookieJar();o=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
page=o.open(b+"/site/login",timeout=20).read().decode()
csrf=re.search(r"name=\"csrf\" value=\"([^\"]+)\"",page).group(1)
r=o.open(urllib.request.Request(b+"/site/login",urllib.parse.urlencode({"username":u,"password":p,"csrf":csrf,"next":"/mlb"}).encode(),headers={"Origin":b}),timeout=30)
print("  - owner sign-in then /mlb:",r.status,"cookie" if any(c.name=="syndicate_site" for c in cj) else "NO COOKIE")
sys.exit(0 if r.status==200 and any(c.name=="syndicate_site" for c in cj) else 1)' || { echo "Owner sign-in check failed: switching OFF."; cfg_set SYNDICATE_SITE_AUTH off; rm -f "$ARMED"; echo "RESULT: ROLLED BACK"; exit 1; }
  echo "RESULT: sign-in is ON for the Tailscale address. Open https://$TAILNET_HOST/ and sign in with the username and password you just typed."
  echo "Note: the WNBA live-box capture cannot send the sign-in token until the 01-05 worker restart; WNBA is out of season, so nothing is lost now."
  echo "UNDO (one line): $0 rollback    (or by hand: edit $CFG and set \"SYNDICATE_SITE_AUTH\": \"off\")"
  ;;
expose)
  MODE=${2:-}; HOST=${3:-}
  grep -q '"required"' "$CFG" 2>/dev/null || die "the sign-in is not switched on. Run: $0 sitting"
  local_checks >/dev/null || die "the local sign-in checks fail right now; nothing exposed. Run $0 sitting again or tell Claude"
  case "$MODE" in
    funnel) TRUSTCF=0; HOST=$TAILNET_HOST; PLAN="Tailscale Funnel: anyone on the internet can reach https://$HOST/ (the sign-in page). Needs Funnel enabled for this machine in the Tailscale admin console (Access controls; the command prints the link if it is not)." ;;
    cloudflare) TRUSTCF=1; [ -n "$HOST" ] || die "usage: $0 expose cloudflare <hostname, e.g. syndicate.yourdomain.com>"; if ! command -v cloudflared >/dev/null; then install_cloudflared || die "cloudflared did not install; nothing exposed"; fi
      cf_version_ok || die "cloudflared is older than 2025.4.0 (needed for --token-file); run: sudo apt-get install --only-upgrade cloudflared"
      PLAN="Cloudflare Tunnel: https://$HOST/ reaches the sign-in page through Cloudflare. In Cloudflare's dashboard the tunnel's public hostname must point to http://localhost:10000." ;;
    *) die "usage: $0 expose funnel   |   $0 expose cloudflare <hostname>" ;;
  esac
  echo "$PLAN"; echo "Sign-in: ON. Guests: none yet. Undo: $0 rollback"
  typed GOPUBLIC "Type GO PUBLIC and press Enter (anything else changes nothing): " || { echo "RESULT: not exposed, nothing changed."; exit 0; }
  cfg_set SYNDICATE_SITE_ALLOWED_HOSTS "$TAILNET_HOST,$HOST,127.0.0.1,localhost" SYNDICATE_SITE_PUBLIC_URL "https://$HOST" SYNDICATE_SITE_TRUST_CF "$TRUSTCF" || die "could not write the settings"
  if [ "$MODE" = funnel ]; then
    if [ ! -s "$SERVE_SAVED" ]; then
      sp=$(serve_proxy); [ -n "$sp" ] || die "no tailnet-only Serve mapping found to protect (tailscale serve status); nothing exposed. Tell Claude"
      printf '%s\n' "$sp" > "$SERVE_SAVED"
    fi
    if ! tailscale funnel --bg "$(cat "$SERVE_SAVED")"; then
      serve_restore
      echo "Funnel did not start; nothing is public. If it says 'Access denied: serve config denied', run ONCE: sudo tailscale set --operator=\$USER   (then run this again). If Tailscale printed a link, open it. Otherwise, in the Tailscale admin console (login.tailscale.com/admin):"
      echo "  1. DNS page: make sure 'HTTPS Certificates' is enabled."
      echo "  2. Access controls page: the policy file needs a 'nodeAttrs' entry giving this machine the 'funnel' attribute (the page's template has one; the default for a personal tailnet usually already allows it)."
      echo "  Then run this again. The sign-in stays on, nothing was exposed."
      exit 1
    fi
  else
    read -r -s -p "Paste the Cloudflare tunnel token (kept only in a root-only file, never on a command line): " TOKEN; echo
    [ -n "$TOKEN" ] || die "no token; nothing exposed"
    [ -e "$CF_UNIT" ] && ! grep -q '^# syndicate-public-web' "$CF_UNIT" && die "$CF_UNIT already exists and is not ours; nothing changed"
    # The token goes to a 0600 file and the service reads it with --token-file (cloudflared 2025.4.0 or newer), so it never
    # appears in `ps`, the unit file or this log.
    sudo mkdir -p "$(dirname "$CF_TOKEN")" && ( umask 077; printf '%s\n' "$TOKEN" | sudo tee "$CF_TOKEN" >/dev/null ) && sudo chmod 600 "$CF_TOKEN" || { echo "could not store the token; nothing is public."; exit 1; }
    unset TOKEN
    CFBIN=$(command -v cloudflared)
    printf '%s\n' "# syndicate-public-web" "[Unit]" "Description=Cloudflare Tunnel for Syndicate" "After=network-online.target" "Wants=network-online.target" \
      "[Service]" "Type=simple" "ExecStart=$CFBIN --no-autoupdate tunnel run --token-file $CF_TOKEN" "Restart=always" "RestartSec=5" "Nice=10" \
      "[Install]" "WantedBy=multi-user.target" | sudo tee "$CF_UNIT" >/dev/null || { echo "could not write the service; nothing is public."; exit 1; }
    sudo systemctl daemon-reload && sudo systemctl enable --now cloudflared || { echo "the tunnel service did not start; taking it down."; "$0" rollback; exit 1; }
  fi
  sleep 8
  echo "=== check from this laptop's own route to the public address ==="
  CHECKURL=https://$HOST; [ -n "${SIT_TEST:-}" ] && [ -n "${SIT_PUBLIC_URL_OVERRIDE:-}" ] && CHECKURL=$SIT_PUBLIC_URL_OVERRIDE
  "$0" check "$CHECKURL" || { echo "A public check FAILED: taking the address down."; "$0" rollback; exit 1; }
  [ "$MODE" = funnel ] && echo "NOTE: this laptop reaches $HOST over Tailscale, so the check above proves the SIGN-IN, not that Funnel is on. Test from a phone with Wi-Fi OFF and the Tailscale app DISCONNECTED (with Tailscale on, the phone reaches the site over the tailnet and the test proves nothing)."
  echo "RESULT: PUBLIC at https://$HOST/ . Now run '$0 check https://$HOST' from another network too: a phone with Wi-Fi OFF and the Tailscale app DISCONNECTED (with Tailscale on, the phone reaches the site over the tailnet and the test proves nothing)."
  ;;
check)
  URL=${2:-}; case "$URL" in https://*) ;; http://127.0.0.1:*) [ -n "${SIT_TEST:-}" ] || die "https only";; *) die "usage: $0 check https://<address>   (https only)";; esac
  fails=0; ok() { note "OK   $1"; }; bad() { note "FAIL $1"; fails=$((fails+1)); }
  [ "$(pages_code "$URL/healthz")" = 200 ] && ok "healthz answers" || bad "healthz does not answer"
  c=$(pages_code "$URL/mlb"); [ "$c" = 302 ] && ok "a page needs sign-in (302)" || bad "/mlb signed out answered $c, wanted 302"
  r=$(curl -s -m 15 -o /dev/null -w '%{redirect_url}' "$URL/mlb")
  if [ "$r" = "${URL}/site/login?next=/mlb" ]; then ok "redirects to sign-in"; elif grep -q 'cloudflareaccess.com' <<<"$r"; then ok "redirects to the Cloudflare Access sign-in (the app's own sign-in is behind it)"; else bad "redirect target unexpected: $r"; fi
  for p in /portfolio /api/portfolio/live /api/portfolio/settings /bet-slip /ask /ops/status /ops/odds-refresh /api/ops/status /api/ops/artifacts/export /intelligence/run /api/home /api/board/live-rail; do
    c=$(pages_code "$URL$p"); case "$c" in 200) bad "$p is OPEN signed out ($c)";; *) ok "$p closed signed out ($c)";; esac
  done
  for p in /api/bet-slip/placed /api/ask/talk /api/most-likely/placed /api/cheatsheets/posted /api/ask/funnel/log /api/intelligence/query /ops/odds-refresh/run; do
    c=$(pages_code -X POST -H 'Content-Type: application/json' -H "Origin: $URL" -d '{}' "$URL$p"); case "$c" in 200|201|204) bad "POST $p answered $c signed out";; *) ok "POST $p refused signed out ($c)";; esac
  done
  c=$(pages_code "$URL/api/ops/status?admin_token=x"); [ "$c" != 200 ] && ok "token in a query string gets nowhere ($c)" || bad "ops answered 200 to a query token"
  h=$(curl -s -m 15 -D - -o /dev/null "$URL/site/login"); if [ -n "${SIT_TEST:-}" ]; then ok "HSTS skipped (test over http)"; else grep -qi 'strict-transport-security' <<<"$h" && ok "HSTS header" || bad "no HSTS header"; fi
  grep -qi 'cache-control: .*no-store' <<<"$h" && ok "sign-in page not cacheable" || bad "sign-in page cacheable"
  p=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "http://${URL#https://}/healthz"); note "plain http answered: $p (a refusal or a redirect to https is right; Cloudflare/Funnel do that)"
  echo "CHECKS FAILED: $fails"; [ $fails -eq 0 ] && echo "RESULT: the public address shows nothing without signing in." || echo "RESULT: NOT SAFE, run: $0 rollback"
  exit $fails
  ;;
unlock)
  mkdir -p "$DATA/site_auth" && touch "$DATA/site_auth/unlock" && echo "RESULT: attempt counters cleared (takes effect within a few seconds)."
  ;;
rollback)
  echo "=== 1. take the public address down FIRST ==="
  PUB=$("$PY" -I -c 'import json,sys;print(json.load(open(sys.argv[1])).get("SYNDICATE_SITE_PUBLIC_URL",""))' "$CFG" 2>/dev/null || true)
  if command -v tailscale >/dev/null; then
    tailscale funnel --https=443 off >/dev/null 2>&1 || true
    tailscale funnel status 2>&1 | grep -q 'Funnel on' && tailscale funnel reset >/dev/null 2>&1 || true   # any port, any leftover
    exposed || serve_restore
  fi
  if systemctl is-active --quiet cloudflared 2>/dev/null; then sudo systemctl stop cloudflared; sudo systemctl disable cloudflared >/dev/null 2>&1; fi
  pgrep -x cloudflared >/dev/null 2>&1 && { sudo pkill -x cloudflared || true; sleep 2; }
  if ! pgrep -x cloudflared >/dev/null 2>&1; then
    [ -f "$CF_UNIT" ] && grep -q '^# syndicate-public-web' "$CF_UNIT" && { sudo rm -f "$CF_UNIT"; sudo systemctl daemon-reload; note "removed the tunnel service"; }
    [ -f "$CF_TOKEN" ] && { sudo rm -f "$CF_TOKEN"; note "removed the stored tunnel token"; }
  fi
  down=1
  exposed && { down=0; note "something is STILL exposing the site (Funnel or cloudflared)"; } || note "Funnel and cloudflared are off"
  if [ -n "$PUB" ] && [ "${PUB#https://}" != "$TAILNET_HOST" ]; then
    c=$(curl -s -m 15 -o /dev/null -w '%{http_code}' "$PUB/healthz" || true)
    [ "$c" = 200 ] && { down=0; note "$PUB still answers 200"; } || note "$PUB does not answer 200 any more ($c)"
  elif [ -n "$PUB" ]; then
    # This laptop reaches its own Tailscale name over the tailnet, so it can never see whether Funnel is off from here.
    note "cannot tell from this machine whether $PUB is still public: open it on a phone with Wi-Fi OFF and the Tailscale app DISCONNECTED (with Tailscale on, the phone reaches the site over the tailnet and the test proves nothing); it should not load"
  fi
  [ $down = 1 ] || die "the public address is still up, so the sign-in was LEFT ON. Fix the line above first"
  echo "=== 2. then the sign-in settings ==="
  last=$(ls -1t "$CFG".bak-* 2>/dev/null | tail -1)   # the OLDEST backup = the settings before this whole project, if there were any
  if [ -n "$last" ] && ! grep -q '"required"' "$last"; then cp -p "$last" "$CFG" && note "restored $last"; else cfg_set SYNDICATE_SITE_AUTH off; note "sign-in switched off (nothing earlier to restore)"; fi
  grep -q '"required"' "$CFG" 2>/dev/null || { rm -f "$ARMED"; note "armed marker removed"; }
  sleep 4; echo "healthz: $(pages_code "$BASE/healthz")   sign-in page: $(pages_code "$BASE/site/login") (404 = off)"
  echo "RESULT: rolled back. The code stays loaded but inert."
  ;;
*) sed -n 2,9p "$0"; exit 2 ;;
esac

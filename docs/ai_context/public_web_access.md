# Public web access (lane `public-web-login`, 2026-12-30)

Goal: Syndicate opens from any browser at a public address, with a login, without Tailscale. Audience (Amyn, 12-30): **Amyn plus people Amyn invites**. Amyn's bets, balances and controls stay owner-only.

## Health when this was written (read-only, 2026-12-30 ~05:00Z)
Web `/healthz` 200 locally and over the Tailscale address; refresh-worker (up 5 d 20 h) and live-odds worker (restarted 3 min before the read, a job running) both alive; Redis up; web bound to 127.0.0.1:10000 only. Box: up 8 d, `sleep.target` masked, `Linger=yes` for the service user, `tailscaled` enabled at boot, Funnel off ("tailnet only"). Load average ~5.7 with the recorders running.

## 1. Route audit (`scripts/route_exposure_audit.py`, table: `public_web_route_audit.md`)
456 method/route pairs. Today, with site auth off, protection is:
- `/portfolio*`, `/api/portfolio/*`, `/ops/dashboards*`, `/ops/status*`: portfolio login (required when hosted). Good.
- `/api/ops/*`, `/ops/odds-refresh*`: ops token. Good, but the token is also accepted in the query string.
- **13 routes that change something or spend credits have NO login today** (safe only because the address is tailnet-only): POST `/api/bet-slip/placed`, `/api/most-likely/placed`, `/api/cheatsheets/posted`, `/api/cheatsheets/cards`, `/api/ask/funnel/log` (all write the manual bet ledger or posted record), POST `/api/ask/talk`, `/api/ask/route`, `/api/ask/funnel/stages`, `/api/scenario/ask`, `/api/syndicate/query`, `/api/intelligence/query`, `/api/intelligence/portfolio-event`, and **GET `/intelligence/run`, which launches a refresh run (worker job and odds credits) from a plain link**.
- Read-only pages that show bets: `/bet-slip`, `/api/bet-slip`. All sport pages and boards are read-only artifact views (spot-checked live-rail and home JSON for stake/position/balance fields: none).
With site auth on (below) every one of these needs a session; guests are refused on all of them (403), and the test `test_no_route_is_reachable_signed_out_and_no_write_route_is_a_guest_route` fails if a new route ever slips through.

## 2. The login (`syndicate/features/shared/site_auth.py`, default off, 14 tests)
- Off unless `SYNDICATE_SITE_AUTH=required`, **set by env or by `<data root>/site_auth/config.json`** (read per request, no restart; the fleet only builds env at a drained down/up, which kills jobs and comes back live). Rollback is one file write.
- Roles: owner (all) and guest (read-only boards, sheets, scorecard, parlay builder, cheat sheets; no Ask, no slip, no portfolio, no ops, no POST). Enforced on the server by an allowlist; a new route is closed to guests by default.
- Sessions: signed cookie, HttpOnly, SameSite=Lax, Secure over https; role looked up on every request so removing a guest works at once.
- CSRF: every non-GET must prove same-origin (Sec-Fetch-Site or Origin==Host), refused otherwise; own forms carry tokens.
- Guessing: 8 failures per address, 8 per username, 60 overall per 10 min -> 429; scrypt hashes; wrong user costs the same as wrong password.
- Closed when misconfigured: required but no owner hash, a pasted plain password instead of a hash, or a short secret -> 503 everywhere but `/healthz`.
- Invites: owner opens `/site/admin`, makes a one-time 72 h link, the guest picks their own username and password (12+ chars). Remove a guest or cancel an invite there.
- Tailscale keeps working, but with the same login (no header trust: a header can be forged through a tunnel).
- Hosts: `SYNDICATE_SITE_ALLOWED_HOSTS` pins the names the site answers to.
- Not done: password reset by email, 2-factor. Cloudflare Access (below) adds a second factor in front for free.

## 2b. Independent review (fresh reviewer, code only) and what changed
No bypass found: no header, Host, path or token trick made a stranger owner, guest or "local". Fixed from its findings (24 tests):
- F1 a cross-site link could start `/intelligence/run` with the owner's cookie (SameSite=Lax rides GET navigations). Now `/intelligence/run` needs Sec-Fetch-Site same-origin/none, and any cross-site request except a plain page navigation is refused.
- F2 sessions could not be ended. Owner cookies now carry a server-side version plus a password fingerprint: "Sign out of every device" on `/site/admin`, and a new owner password ends old cookies.
- F3 the default signing key came from the password hash. It is now a random 0600 file `site_auth/secret.key` (or `SYNDICATE_SITE_SESSION_SECRET`).
- F4 username padding evaded the throttle; names are now normalised once. A stranger can lock the owner out for 10 minutes by failing on purpose; `public_web.sh unlock` is the way back.
- F5 login and invite POSTs now also need same-origin. F6 the cookie is Secure on the public https host. F7 generic "can't be used" for taken names. F8 guests limited to 240 requests a minute.
- F9 a malformed or unreadable `config.json` now answers 503 instead of switching the gate off. A missing file is "off".
**Local scripts: no exemption.** The reviewer ranked: no exemption with the token (C) first, a second listening port (B) second, header-based loopback exemption (A) never. Every public tunnel arrives from loopback, so anything that trusts "looks local" opens the site if a header goes missing or Host is rewritten. Under (C) a script sends `X-Admin-Token` (header only; a query token is refused when proxy headers are present). Known tokenless callers that break while the gate is on: `scripts/capture_wnba_live_player_box.py` (fixed here: sends the token if the worker has one; research capture, WNBA is off-season), `syndicate/features/shared/live_lens_loop.py` calls it, plus the operator scripts `local_audit_sweep.py`, `live_lens` history sync and the smoke scripts. They fail closed (302/401), they do not place bets. (B) stays available later if a caller cannot send a header; it needs a second `--bind` on the same gunicorn, which means a drained `up`.

**Lockout (coordinator ask).** The per-username and everyone-together limits now apply only to a device that has not signed in as that user before (signed `syndicate_dev` cookie, 400 days). The per-address limit always applies, using `CF-Connecting-IP` when present, else the last `X-Forwarded-For` hop. A stranger failing on purpose slows unknown devices, never the owner's own laptop or phone; `public_web.sh unlock` remains as the last resort.
**Page checks with the gate on.** `curl -L` and urllib follow a redirect to `/site/login` and end in 200, so a broken page would pass. `scripts/laptop_load_manifest.py` (the shared loader) now sends the ops token and fails a page that ends at the sign-in page. Sittings that still use their own `pages_ok` (`curl -sL ... == 200`) must do the same before the gate goes on: send `-H "X-Admin-Token: $TOK"` and fail when `%{url_effective}` contains `/site/login`. The sitting also refuses to switch the gate on unless the ops token is present in the web, refresh-worker and live-odds-worker environments (present/missing only, never the value).
**Guest routes that reach upstream (traced 2026-12-30).** No guest-readable route calls the odds provider or spends credits. Two free upstreams exist at request time: the WNBA logo route `/wnba/api/source/team-logo/<id>` (cdn.wnba.com, 10 s timeout) and the MLB live feed in `home.py` (statsapi.mlb.com, 5 s timeout, cached). The 240-requests-a-minute guest limit bounds both.

**Second review (of the fixes) and what changed.** `CF-Connecting-IP` is trusted only when `SYNDICATE_SITE_TRUST_CF=1` (the script sets it for Cloudflare, not for Funnel). A known device now gets its OWN budget (20 failures per 10 min, keyed on a device id in the cookie) instead of skipping limits, and its cookie dies with "sign out of every device", a new owner password, or removing the guest. A missing `config.json` is "off" only when the box is not ARMED: the sitting touches `~/syndicate-prod/.site_auth_armed` (outside `site_auth/`), and a missing file while armed answers 503. `sitting` refuses to run while Funnel or cloudflared is up. `rollback` drops Funnel (any port, then `funnel reset`) and cloudflared, checks the public URL no longer answers 200, and only then restores settings; it removes the armed marker only when the gate is left off. Passwords and hashes never go through argv. Store writers refuse to rewrite a malformed `users.json`. Not re-tested live: after auto mode blocked piping a fake typed approval and running rollback against this machine's real Tailscale/cloudflared, the script's `rollback` and the armed `sitting` path were checked by `bash -n` and review only; the earlier version's sitting/check/rollback ran against a scratch server. Other GET routes that change state are not audited beyond `/intelligence/run`; the guest allowlist and the cross-site rule limit the exposure.

## 3. Ways in
| | Tailscale Funnel | Cloudflare Tunnel + own domain (recommended) | Separate display-only copy |
|---|---|---|---|
| Cost | $0 | domain about $10-12 a year (Cloudflare Registrar sells at cost); tunnel, TLS, DDoS cover, rate limits, Access for up to 50 users $0 | $0 to ~$7 a month host, plus the work to export data |
| Address | `syndicate-box.tailf03b55.ts.net` (fixed, not nice) | `syndicate.<yourdomain>` | any |
| Router ports | none | none (outbound only) | none |
| Setup for Amyn | enable Funnel for this machine in the Tailscale admin console, one command | buy/own a domain on Cloudflare, create a tunnel, paste a token, point hostname to `http://localhost:10000` | build and run a second app; needs data push |
| Traffic vs live betting | every visitor's request reaches the box; Tailscale limits bandwidth (unpublished, "non-configurable") and offers no rate limiting | edge blocks floods and can cache static files; only signed-in or login traffic reaches the box | zero effect on the box |
| Laptop sleeps / reboots / loses internet | site is down and shows an error; sleep is masked, `tailscaled` and the fleet start at boot (linger) | same; the tunnel reconnects by itself after a reboot or outage | stays up and shows stale data |
| Keys / money | the login is the only gate in front of the live app | same, plus a second gate possible | holds no keys, shows nothing of Amyn's |

**Recommendation: Cloudflare Tunnel on your own domain, with the app login, and Cloudflare Access (free) in front of `/site/admin` only if you want it.** It needs no open port, hides the laptop's address, absorbs floods before they reach the box that places bets, and the same login code works unchanged. Funnel is an acceptable same-day stopgap (the script supports it with `expose funnel`) but cannot rate-limit and its bandwidth ceiling is unknown. A display-only copy is the right *later* step if guests grow past a handful or you want the public site to survive the laptop being off; it needs a data export job and is not needed to start.

What Amyn needs for Cloudflare: a domain (buy one at Cloudflare, about $10-12/yr, or move one), a free Cloudflare account, and `cloudflared` on the laptop (free, `sudo` once). I have not bought or signed up for anything.

## 4. Load and rollback (`deploy/public_web/public_web.template.sh`, same style as the sittings)
`sitting` (loads the code bundle through the existing loader, sets the owner login, switches sign-in on for the Tailscale address, checks it, auto-rolls back on a failed check) -> `expose funnel|cloudflare <host>` (typed `GO PUBLIC`) -> `check <https url>` from another network -> `rollback` (takes the public address down FIRST, then restores the sign-in settings; it refuses to leave the gate off while the address is up). Tested end to end against a scratch server on a scratch data root (sitting, rollback, check).

## 5. Odds provider terms (The Odds API; read 2026-12-30, terms dated 2026-08-31)
Showing its data in a website or app, including commercial, is allowed "provided our data is not the primary product being sold or redistributed"; reselling or re-serving it as a raw feed or your own API is prohibited; attribution not required. Key sharing is not mentioned, but the key must be kept private, and quota drained by others can lead to revocation. So invited guests viewing boards is within the terms as read; the guest allowlist exposes pages and `/api/<sport>` JSON, which are our derived boards, and a guest could script those JSON routes: keep invites to people you know, and do not charge for access. Kalshi and Polymarket terms were not read here. The terms say to contact team@the-odds-api.com if unsure; worth one email before inviting strangers.

## Open items
- Guest API routes can trigger no work today (reads only), but read-heavy ones are uncached: Cloudflare caching rules for `/static` and a per-IP rate limit are worth adding at the edge.
- `syndicate/app.py`, `ops_dashboards.py`, `portfolio_auth.py` are claimed by other lanes; the edits are 4 to 6 additive lines each (owner session passes the existing portfolio gate; the hook install). Owners should be told before merge.

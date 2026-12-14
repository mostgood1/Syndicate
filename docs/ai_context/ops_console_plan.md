# /ops console: plan (surfaces owner, 2026-12-14, for the user's review before any build)

Goal (user, 12-14 "yes do it"): one in-app page, behind a password, that shows what owners and the user now ask a
Claude session to look up. It costs no LLM calls, adds no betting change, and stays default-off until the user says
load it.

## What it shows (v1)

| Tab | Source today | How it reaches the page |
|---|---|---|
| Hub: Engine, Portfolio, Rail, Owners | `C:\SyndicateProd\dashboards\index.html` (4.5 MB, rebuilt every 5 min by `SyndicateDashboardHub`) | the hub task copies its finished file into the data root (below) |
| Fleet | supervisor state, role pids/uptime/RSS, last restart, loaded commit, Redis `PING`/`dbsize`/memory | new collector, every 5 min |
| Host | Windows free RAM, commit charge, WSL memory, C: free | same collector |
| Builds | board build start/end/duration (last 24), sim jobs from `run/scheduled_jobs.json` | same collector, read from role logs |
| Tasks | every `Syndicate*` Windows task: last run, result, next run (the scripts converted today included) | same collector (`Get-ScheduledTaskInfo`) |
| Missing sims | today's games per sport with no sim artifact | same collector, reads the per-sport artifacts the board already reads |
| Alerts | last 50 lines of `alert_mailer.log` + queued outbox subjects (never the config) | same collector |
| Surfaces | latest `surface_consistency` reading + 14-day history | same collector |

## How it is built (follows the web/worker rule: web only reads files)

1. **Collector**: `scripts/ops_console/collect.py`, a plain Windows task `Syndicate ops console collect` every 5 min,
   Idle priority, no Claude. It writes `{data_root}/ops_console/status.json` atomically (WSL path via `\\wsl$`), and
   the hub task copies `index.html` to `{data_root}/ops_console/hub.html`. Each section has its own `read_at` and
   `error`, so one broken source shows as stale, not as a blank page.
2. **Web**: a new blueprint `ops_console` with `/ops` (page), `/ops/hub` (the hub HTML), `/ops/api/status` (the
   JSON). Off unless `SYNDICATE_OPS_CONSOLE=1`; off means 404. The page renders the JSON client-side and shows each
   section's age.
3. **Auth on every route**: a `/ops/login` form checks a password against `SYNDICATE_OPS_PASSWORD_HASH`
   (a hash, set by the user in `local_production.env`; no password ever in a URL, log or repo). Success sets a signed,
   HttpOnly, SameSite=Strict session cookie (12 h). Wrong password: 401, and five failures from one address lock it
   for 15 minutes. The existing `/api/ops/*` admin token is not reused because it travels in query strings.
4. **Secrets**: the collector writes allowlisted fields only (no env values, no tokens, no mailer config).

## Reach

The fleet is reachable today on this machine and over the LAN/Tailscale forward. No public tunnel is configured
(`CLOUDFLARED_TUNNEL_TOKEN` is unset), so "anywhere" means anywhere on Tailscale. A public URL would be a separate
decision.

## Load and cost

- Web change plus two Windows tasks; no worker code, no betting change. It lands default-off.
- Loading needs one env line (`SYNDICATE_OPS_CONSOLE=1`) plus the password hash, at a drained `up` or the next window.
- Effort: about a day of routine work (Sonnet-class). Fleet ops reviews the collector's sources before it is registered.

## Questions for the user

1. Is Tailscale/LAN reach enough, or do you want a public URL (Cloudflare tunnel) too?
2. Is one shared password fine, or do you want a username too?

## Fleet ops conditions for the collector (12-14, before it is registered)

1. Never wake WSL: check `wsl -l --running` first. If it is down, read Windows-side sources only, mark the fleet
   "down/compacting", and skip the data-root write (Thursday's 3:45 AM compact needs WSL off).
2. Read supervisor files directly (`run/*.json`, `run/scheduled_jobs.json`, tail of `fleet_events.jsonl`); never
   `local_production.py status`.
3. Role logs: seek-from-end tails only, about 2 MB.
4. Redis: `PING`, `DBSIZE`, `INFO memory` only; never `KEYS` or `SCAN`.
5. Write a temp file, then `os.replace` in the same directory.
6. Missing-sims cached by artifact mtime.
7. Never read secret values (`fleet_env/*.json`, `local_production.env`, the mailer config).
8. Idle priority, IgnoreNew, a 4-minute limit; log any run over 60 s.
9. Sets no `SYNDICATE_` service marker.

Fleet ops runs the register script and verifies it.

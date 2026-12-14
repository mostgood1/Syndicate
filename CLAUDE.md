# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Syndicate is a unified multi-sport analytics, simulation, and betting-intelligence platform (MLB, NBA, WNBA, NHL, NFL, NCAAF, NCAAB, soccer) that is progressively replacing separate sport-specific frontends. It is not "seven apps in one UI" — it is one Flask app with seven feature modules that must converge on the same board contract, artifact manifest, and intelligence layer.

The phased migration plan lives in `docs/syndicate_world_class_implementation_plan.md`. Read `README.md` for the full (long) operational reference — this file only covers what isn't obvious from the code.

## Outstanding work — read this first

**`docs/ai_context/todo.md` is the canonical cross-session TODO list.** Read it
before starting work and update it before finishing; don't keep a parallel list in
session-local task tools without reconciling it back. Closed items are archived to
`docs/ai_context/todo_closed.md` — that file is a record only, so read `todo.md`
first and treat its "Operational notes" as the place lessons live. Item IDs are
stable and never reused; check both files before taking a number, and before
finishing run the #71 check that shipped work actually reached one of them. It carries the current
priority order, what has been *validated* against production versus merely
believed, and a set of operational facts that are expensive to rediscover — among
them: **production is the local WSL fleet, not Render, since 2026-09-30** (see
below), **restarting refresh-worker kills an in-flight MLB sim**, and `logger.info`
never reached Render's log collector, so keep using `print(..., flush=True)` for
anything you need to read back from a role log.

### Production is the WSL fleet, not Render `[since 2026-09-30]`

Render billing-suspended all three services (web, refresh-worker,
live-odds-worker) at 2026-09-30 06:37:51Z. Production now runs on this Windows
machine's WSL as **the fleet**: `scripts/local_production.py up` supervises web,
both workers and a local Redis on ONE shared disk (`~/syndicate-prod/data`). **It
has traded live money since 2026-10-19, and every restart comes back LIVE.**
Runbook: `docs/ai_context/local_production_runbook.md`. Verified current state:
`.syndicate/state_worker.md` `[local-production-host]`.

**Nothing needs Render: not the fleet, not a deploy, not any tool in this repo**
`[2026-11-15, user: "render shouldnt be needed"]`. Do not call the Render API, use an
`onrender.com` URL, or add a Render default; target `http://127.0.0.1:10000`. The
Render-only scripts were deleted and every fallback was repointed at the fleet
(`docs/ai_context/render_retirement.md`). Nothing in the repo reads Render any more
(the last reader, `check_blueprint_drift.py`, was retired 2026-11-16, todo `#766`). The
Render account and its suspended services are dormant: leave them alone.
**Never ask the user anything about Render** `[2026-11-29, user: "we need to stop asking to
reconnect render, that just needs to stop in general"]`: no reconnect, disconnect, revoke-key,
GitHub-integration or account item in any question, open-items list, decision queue or recap.
There is nothing owed on Render; drop any such item you are carrying.

- **Pushing to `main` ships nothing until someone fast-forwards the fleet, and then
  it ships ALL of `main`.** The fleet checkout is `~/Syndicate`, and its GitHub
  remote is `github`, not `origin`. A fleet deploy is an exact-SHA
  `git merge --ff-only <sha>`, followed by one of:
  - `local_production.py reload-web` for web (a rolling HUP);
  - a role TERM for a worker (the supervisor restarts it);
  - a drained full `down` + `Start-ScheduledTask SyndicateLocalProduction` for an
    env change.

  An ff alone reaches web at its next worker recycle. So land a behaviour change
  only when you are ready to measure it (learnings 2026-10-03).
- **Fleet env is layered:** `scripts/fleet_role_spec.json` →
  `~/syndicate-prod/fleet_env/<role>.json` (the 2026-10-01 Render snapshot, moved out of
  `render_env/` on 2026-11-17) → `~/syndicate-prod/local_production.env` → forced keys.
  A later layer wins. **The launcher reads neither `render.yaml` nor `render_env/` from
  `ac2cbc2fc` on** `[2026-11-17, lane render-config-retirement]`, and `up` refuses a role
  whose `fleet_env/` file is missing. (The fleet picks this up at its next `up` on a
  checkout that carries it; the env it builds was measured byte-identical to the old one.) **Neither secrets file is in the DATA backup** (it
  copies the data root only); they have their OWN encrypted backup,
  `scripts/fleet_secrets_backup.py` (OneDrive `SyndicateBackup/secrets`; passphrase in
  the user's password manager; restore steps in the runbook's "Fleet secrets backup").
  - **Editing `render.yaml` changes NOTHING on the fleet.** It is not read; the role
    spec was frozen from it, and every declared key is shadowed by the snapshot anyway
    (measured 2026-11-08: 0 of 48 / 77 / 72).
  - To change env, edit `local_production.env` (global, or `ROLE__KEY` for one
    role), then run a drained full `down`/`up`. Env is built only at `up`, and a role
    restart reuses the old env.
- **A `render.yaml` push is REFUSED by the deploy guard** `[2026-11-16]`: it changes
  nothing on the fleet, and its only possible effect is `blueprint_sync` against the
  suspended services. With a user decision, set `SYNDICATE_ALLOW_RENDER_YAML_PUSH="<reason>"`
  (a bare `1` is refused); it still needs claims and preflight on all three services.
- **Absent ≠ off. Check the code's default for any key you add or remove.**
  `_evaluation_settlement_auto_refresh_enabled` treats absent as **False**;
  `_mlb_refresh_tick_owner_here` defaults **True**. The same edit is a no-op in one
  case and a behaviour change in the other.
- **The code branches on service markers.** `local_production.py` sets
  `SYNDICATE_HOSTED=true`, `SYNDICATE_SERVICE_NAME`/`_ID=local-<role>`,
  `SYNDICATE_INSTANCE_ID` and `SYNDICATE_GIT_COMMIT` on every role. Every reader asks
  `service_identity.service_marker("SYNDICATE_X")`, and a test fails on any other read.
  **The `RENDER*` names are gone** `[2026-11-17, lane render-config-retirement, user "go
  ahead with step 3" / "drop the RENDER names too"]`: no role carries them since the drained
  `up` at `91d865fd5` (21:53Z), and no code reads them since step 3b. Without the markers:
  - web starts its own board builder (`syndicate/app.py _start_background_loops`);
  - the request-path guard switches off;
  - the two workers count each other's jobs.

  Do not strip them; a child env that must not look hosted scrubs
  `service_identity.SERVICE_MARKERS`. Take any drained `down`/`up`'s before/after env
  reading with `scripts/fleet_role_env_reading.py snapshot` (before `down`) and `compare`
  (after `up`). Each reader and its default:
  `.syndicate/findings_2026-11-17_render_config_retirement.md`.

History (`#284`): on Render, `autoDeploy = no` held for code. But `blueprint_sync`
applied any pushed `render.yaml` to every service. Measured 2026-08-08: an unordered
sync rewrote env on two live services and 502'd every route for ~2 minutes.

## Production is the source of truth — `data/**` in git is a lossy mirror

**This applies to every task in this repo: analysis, modelling, backtests, and
debugging alike. Read it before drawing any conclusion from a file under
`data/`.**

The daily pipeline does **not** run off git. Workers write artifacts to
production's disk, and web reads them from there (see the worker-split rule
below). That disk was Render's until 2026-09-30. Since then it is the fleet's
shared `~/syndicate-prod/data`. The git-tracked `data/<sport>_source/` trees are a
**cold-start safety net** — periodically refreshed by
`scripts/refresh_<sport>_source_mirror.ps1` or pulled back over HTTP by the
backup workflow via `/api/ops/artifacts/export`. They are not a snapshot of
what production computed.

**The specific trap** (measured 2026-08-05, MLB): each artifact family is
synced on its own schedule, so their date windows do not line up. Any analysis
that needs to *join across families* silently collapses to the intersection:

| family | git-tracked dates | window |
|---|---|---|
| hitter/pitcher odds snapshots | 46 | broad |
| `daily_summary_*.json` | 33 | 05-28..07-12, **gaps 06-15..06-20, 06-22..06-28** |
| `roster_objs/` (v4, carries `batters_faced`) | 26 | 06-15..07-12 |
| `raw/statsapi/feed_live/` (actual outcomes) | 11 | 06-14..06-25 |

All four together: **one usable date.** A backtest built on these without
checking coverage will look like it ran on months of data and actually be
running on whatever the narrowest family happens to cover — or, worse, quietly
mix git-tracked and untracked on-disk files.

**How to apply:**
- Before any backtest or model evaluation, print the per-family date coverage
  and the intersection. Report the number of dates the result actually rests on.
- `git ls-files` vs. what is on disk is a real distinction here: much of
  `data/` on a dev machine is untracked mirror output of unknown vintage. Say
  which you used.
- Don't diagnose "missing data" from the local checkout. Check production first:
  the fleet's `/api/ops/...` or the per-sport JSON APIs, at `http://127.0.0.1:10000`
  (`scripts/_base_url.py` resolves both the URL and the token). The repo `.env` holds
  the old Render-era token, which the fleet rejects.
- Fixing thin coverage means refreshing the mirror from production or widening
  `HOT_ARTIFACT_PATTERNS` — not quietly falling back to whatever is on disk.

## Model engines — a mandatory standard

**Any work on a sim/model engine must follow
`docs/ai_context/model_engine_standard.md`.** It is short, and it exists because
a 2026-08-18 audit of the platform's MOST MATURE engine found **26 input fields
the simulation reads and nothing feeds** — every one silent, with passing tests
and no log line. A neutral default (`.get(key, 1.0)`) makes an unfed field
indistinguishable from a working feature at every level except the data.

Non-negotiable for every engine, current and future:

- **A gating input checklist** (`scripts/sim_input_checklist.py` is the reference)
  that cross-references *is this field CONSUMED* against *is it POPULATED*, over
  `dataclasses.fields()` — **never a name grep** — and exits non-zero.
- **A documented pipeline trace**, file:line at each hop, including what it writes.
- **Every input disk-backed** via `SYNDICATE_DATA_ROOT` and **allowlisted** in
  `HOT_ARTIFACT_PATTERNS`. A cache outside `SYNDICATE_DATA_ROOT` never reaches
  production: the fleet's roles read `~/syndicate-prod/data`, not a checkout.
- **Publishing is not sufficient** — MLB's `--use-roster-artifacts` defaults to
  `on`, so a new input needs a roster REBUILD or it is silently ignored.
- **Reachability test before correctness tests** (`off != on`) for anything behind
  a flag. Four inert features in one session were caught by that and nothing else.
- **Mechanism vs estimator:** adding a MECHANISM to a calibrated engine requires
  re-fitting the rates that were absorbing it. Measured: two mechanisms together
  produced a NEGATIVE interaction in 4 of 4 markets.

MLB's worked example: `docs/ai_context/mlb_sim_engine_reference.md`.

## Commands

Run the app locally:
```powershell
py -3 -m pip install -r requirements.txt
py -3 app.py
```

Run tests (pytest is used day-to-day; CI only runs the archive suite via unittest):
```powershell
python -m pytest tests/                          # full suite
python -m pytest tests/test_intelligence.py       # single file
python -m pytest tests/test_intelligence.py::test_name -v   # single test
python -m unittest tests.test_archives            # what CI actually runs
```

Full migration/regression gate (audit + module tracker + archive suite + browser parity smoke, one pass/fail result):
```powershell
python .\scripts\migration_gate.py
python .\scripts\migration_gate.py --base-url http://127.0.0.1:5000 --write-dir .\reports\migration_gate\latest
```

Refresh local per-sport artifact mirrors then gate in one shot (the normal pre-push loop):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\refresh_and_gate.ps1 -Date 2026-05-18
```

Browser parity smoke only (needs `requirements-dev.txt` + `playwright install chromium`):
```powershell
python .\scripts\browser_parity_smoke.py
python .\scripts\browser_parity_smoke.py --base-url http://127.0.0.1:5000
```

Migration audit (finds source-shell routes / hub-shell / empty-state gaps):
```powershell
python .\scripts\audit_migration.py --format json
```

Central odds refresh orchestrator (reuses each sport's real fetch entrypoints, then mirrors):
```powershell
python .\scripts\refresh_odds_sources.py --date 2026-05-18 --phase live --sports mlb,nba --json
```

Per-sport mirror refresh (populates `data/<sport>_source/`):
```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\refresh_mlb_source_mirror.ps1 -Date 2026-05-15
powershell -ExecutionPolicy Bypass -File .\scripts\refresh_nba_source_mirror.ps1 -Date 2026-05-17 -UseExistingMirrorArtifacts
```

There's also a `run-syndicate` Claude Code skill that launches the app and drives it headlessly to prove pages actually render — prefer it over guessing for UI verification.

## Architecture

### Web vs. worker split — the load-bearing rule

This is the single most important architectural constraint in the repo (see `docs/ai_context/runtime_execution_model.md` and `worker_architecture.md`):

- **The web service does no heavy computation.** It only reads precomputed artifacts, hydrates responses, and does light transformation for display.
- **All simulation, artifact generation, enrichment, and evaluation happens in background workers** (`refresh-worker`, `live-odds-worker`) or offline scripts — never synchronously inside a Flask route handler.
- Workers write artifacts → web reads artifacts. There is no path where a request handler recomputes a simulation or rebuilds a full game context from scratch.
- If data is missing at request time, the correct behavior is a degraded/empty UI state, not an on-request backfill.
- Shared mutable state (refresh manifests, run history, logs) goes through `syndicate/features/shared/refresh_state_store.py` with `SYNDICATE_REFRESH_STATE_BACKEND=keyvalue` (the fleet's local Redis), not the filesystem. On Render this was forced, because each service had its own disk. The fleet's roles share one disk (`SYNDICATE_WEB_PUBLISH_URL` is unset, so publishing is a no-op), but the code still assumes the keyvalue store, so the rule stands.

When debugging a "missing data" symptom, work backward through the pipeline and find the first stage that's zero — don't start at the UI:
```
Odds sources -> candidate generation -> artifact generation -> artifact storage -> artifact read -> API response -> UI
```
Do not spend time on readers/hydration/endpoints/UI until candidate and artifact counts at the earlier stages are known. Production artifact/telemetry counts outrank unit-test success when triaging an incident.

### Layered system

1. **Artifact layer** — per-sport data ingestion, storage, manifests (`data/<sport>_source/`, `syndicate/features/shared/artifact_manifests.py`, `manifest.py`)
2. **Sim engine** — Monte Carlo predictions/edges/recommendations (`syndicate/features/simulation_engine.py`, per-sport `syndicate/features/<sport>/`)
3. **Intelligence layer** — query/reasoning over artifacts + sim output (`syndicate/features/intelligence*.py`, `pipeline/intelligence_*.py`)
4. **Evaluation layer** — accuracy, calibration, CLV, ROI (`syndicate/features/shared/intelligence_evaluation.py`)
5. **Experimentation layer** — policy comparison/selection/promotion (early stage)

`run_intelligence_query()` is worker-owned, not a free request-path primitive — routes should prefer cached intelligence state and let the background loop (`pipeline/intelligence_state.py`, `start_intelligence_state_background_loop`) own recomputation, so only one owner ever recomputes state concurrently.

### Directory map

- `app.py` — thin entrypoint (`from syndicate.app import app`)
- `syndicate/app.py` — Flask app factory: registers all sport blueprints, starts the live-refresh and intelligence-state background loops, has hosted bootstrap-on-start logic (`_bootstrap_hosted_data`, a seed-only copy of the checkout mirror onto the data root) guarded by `SYNDICATE_BOOTSTRAP_ON_START`
- `syndicate/blueprints/` — one Flask blueprint per sport (`mlb.py`, `nba.py`, ...) plus `home.py`, `intelligence.py`, `ops.py`, `sports.py`, and the `ask_the_syndicate*` LLM-briefing blueprint family
- `syndicate/features/<sport>/` — per-sport feature logic (cards, game detail, picks, props, live-lens, archive) — MLB is the reference implementation other sports converge toward
- `syndicate/features/shared/` — cross-sport contracts and services: board contract (`game_board_contract.py`), live-lens contract/loop, odds framework/lifecycle/refresh-tracking, rank board, props pipeline (`basketball_props_*.py`), refresh state store
- `pipeline/` — the intelligence pipeline proper: entrypoint, models, evidence builder, formatter, performance aggregator, state loop
- `scripts/` — operational tooling: mirror refreshers (`refresh_<sport>_source_mirror.ps1`), the odds orchestrator, migration gate/audit, daily-update wrappers, browser smoke
- `data/<sport>_source/` — mirrored per-sport artifact bundles the app reads at runtime (git-tracked; can be swapped for a `SYNDICATE_ARTIFACT_ROOT_<SPORT>` published bundle)
- `reports/` — generated state: refresh manifests, migration gate reports, daily-update run manifests, intelligence state snapshots — mostly regenerated output, not hand-edited
- `vendor/` — vendored sibling-repo code pulled in directly. **Which upstream each tree came from is recorded nowhere else** — there is no `.gitmodules`, no `.git` under `vendor/`, and no packaging metadata in the trees — so: `nhl_betting_repo` (→ `mostgood1/NHL-Betting`, **default branch `master`**) was **deleted 2026-10-20** too, and with it `vendor/` is EMPTY and the vendor-sync tooling is retired. `nba_betting_repo` (→ `mostgood1/NBA-Betting`) and `wnba_betting_repo` (→ `mostgood1/WNBA-Betting`) were **deleted 2026-10-20**: its ports are frozen into `syndicate/features/{basketball_engine,nba}/` and maintained there (`syndicate/features/basketball_engine/FROZEN_FROM_VENDOR.md`). `mlb_bettingv2` (→ `mostgood1/MLB-BettingV2`) was **deleted 2026-10-19**: its code is frozen into `syndicate/features/mlb/` and maintained there (`syndicate/features/mlb/FROZEN_FROM_VENDOR.md`), and nothing is pulled from that upstream any more. **The copies have DIVERGED from upstream** — measured 2026-09-06, the same duplicate definitions sat at lines `[10669, 13150]` upstream and `[10677, 13158]` here — so re-derive a fix against each tree instead of porting a diff, and note that **a fix landed only in `vendor/` is reverted by the next re-pull**: send it upstream as well (precedent: the since-deleted `vendor/mlb_bettingv2/.../build_season_betting_cards_manifest.py` 2026-08-31, and PRs `NBA-Betting#1` / `WNBA-Betting#1` / `NHL-Betting#1` 2026-09-06).
- `tests/` — ~200 files; pytest-style tests with fixtures in `conftest.py` (note the autouse fixture that clears wall-clock-TTL `lru_cache`s in WNBA cards between tests — a pattern to follow if you add similarly time-keyed caches)

### Module maturity (informs where to be careful vs. where active migration work happens)

MLB is the reference module (phase-1 complete, first fully local runtime contract — no source-app fallback). NBA, NHL, WNBA, NCAAF, NCAAB are active artifact-backed migrations at varying completeness. NFL is the next near-complete module-family candidate. New sport work should match the MLB `game_board_v1` contract (data parity, presentation parity, service parity) rather than inventing a new shape — see the "Shared integration contract" section of `README.md` before adding a new board surface.

### Coding conventions specific to this repo

- Prefer explicit data contracts (schemas/dataclasses/typed dicts) over ad-hoc dicts passed between layers.
- Keep orchestration (planners, state handlers) separate from domain logic (sim math, evaluation scoring).
- Avoid adding new source-app fallback dependencies — the direction is toward fully local, Syndicate-owned artifact generation per sport.
- Preserve existing script entrypoints as compatibility shims when refactoring the daily-update root rather than deleting them outright.
- When touching the daily-update system, distinguish refresh vs. sim vs. artifact vs. manifest vs. evaluation work explicitly — it's moving from a time-driven wrapper toward a state-aware execution controller with run modes (full/incremental/sim_only/manifest_only/etc.).

---

# Syndicate — Session Protocol

> This block is loaded into every Claude Code session in this repo.
> It is short on purpose. The detail lives in `.syndicate/`.

## The rule

`.syndicate/` is the source of truth for what is true about this system,
what is being worked on, and what we have already learned the hard way.
Your context window is not. If a fact only exists in this conversation,
it does not exist.

## Start of every session

1. Read `.syndicate/state.md` — current, verified system state. **It is now an
   INDEX plus the cross-cutting subjects** `[split 2026-09-03]`: the
   `[subject-index]` table at the bottom lists every subject and which
   `state_<domain>.md` part holds its body (mlb, soccer, football, basketball,
   venues, polymarket, kalshi, board, ui, layer2, portfolio, worker, model,
   ledger). Read this file,
   then open only the part your work touches. One subject, one section is GLOBAL across those
   files — `scripts/state_key_check.py` is what enforces it across all of them.
2. Read `.syndicate/lanes.md` — what other sessions are holding.
3. Read `.syndicate/learnings.md` — the rules that came from past mistakes.

Do not begin work until you have done this. If the user's request
contradicts `state.md`, say so before proceeding.

## Before touching code

- **Find your area's owner first** `[2026-11-29, user decision: "Yes, as drawn"]`.
  `.syndicate/owners.md` splits the app into areas (each sport, board, live rail,
  execution, decision engine, intelligence, cheat sheets, evaluation, surfaces,
  fleet ops, ledger), each with exactly ONE owner LANE. The owner is a lane, not a
  session, so it survives a session being archived. If you are not your task's
  owner, send it a lead (`/lead area:<slug> ...`) or open a child lane with
  `lane_open.py --area <slug>`. `scripts/check_area_owners.py` reports drift at
  session start (warn-only until 2026-12-07).
  **Standing merge yes** `[2026-12-14, user Amyn, cmsg_01JycxHQqWUEqfm81EsgUmRTR6wbr7dotWMQ1sekVE9aDo; confirmed in cmsg_01JycxHQqWUEqfm81EsgUmRTLJeb757PbRtowB7XMb3Ruf]`: an owner merges its own test, ledger, display-only and default-off PRs once checks are green. Loading a betting change and every fleet event still need Amyn's yes; see `owners.md`.
- Claim a lane: `/lane open <slug> "<goal>"`.
- **Work in YOUR OWN worktree** `[2026-08-18, user decision]`:

      python scripts/session_worktree.py adopt --lane <slug>   # FIRST, see below
      python scripts/session_worktree.py open  --lane <slug>
      python scripts/session_worktree.py land  --lane <slug>   # rebase + push

  Sessions used to share one working tree and one git index, so `git add` was a
  global mutation. That produced 4,993 staged deletions sitting in the index
  while the tree matched HEAD, the staged deletion of the only copy of a ledger
  archive, and — on 2026-08-18 — a `todo.md` that would have dropped five open
  items to zero copies. A worktree has its own index; those become impossible
  rather than caught by review. Full reasoning:
  `docs/ai_context/session_isolation_protocol.md`.

  **`adopt` FIRST if your lane already has uncommitted work in the primary
  tree** — a fresh worktree does not carry it, and there were 48 modified and
  104 untracked paths there at adoption. `adopt` cannot see untracked files or
  work your lane never declared in `Files:`, so read `git status --porcelain`
  yourself too.

  `data/` is excluded by default (34,690 of 37,745 tracked files, and a lossy
  mirror that is never evidence about production). `--with-data` if you truly
  need it.
- If another OPEN lane lists a file you need, stop and surface the
  conflict. Do not edit across lanes.
- If the task is diagnostic, write the hypothesis into the lane
  **before** testing it, and record the result — including exoneration.

## Before any deploy

**Deploys are yours to run, behind two locks you take yourself**
`[2026-08-18, user decision — this REPLACES the coordinator-session role]`.
On the fleet, a "deploy" is any of: an ff of `~/Syndicate`, `reload-web`, a role
TERM, or `down`/`up` (see "Production is the WSL fleet" above). `deploy-guard.py`
gates each of them. A `render.yaml` push is gated too, on all three services.

```bash
python scripts/deploy_claim.py acquire --service <svc> --holder <lane>
python scripts/deploy_preflight.py --service <svc> --holder <lane> --target-commit <sha> \
    --expect "<field>=<value>" --baseline "<field>=<value>" --baseline-read-at <UTC>
```

Both must pass before `.claude/hooks/deploy-guard.py` will let a deploy
through: an unexpired claim held by YOUR lane, plus a preflight that returned
`CLEAR` within 15 minutes **for the exact SHA you are deploying**. Preflight reads
only the fleet (its Render path was removed 2026-11-15): the loaded commit, a `ps`
snapshot of each worker's jobs, and the board build in the fleet log. **Run it from
a worktree at `origin/main`.** An old checkout's copy may still try the suspended
Render API and return UNKNOWN or HTTP 503. For a restart,
`check_deploy_safety.py` (fleet only) names what is in flight. Preflight
also returns `NO_EXPECTATION` (exit 6) unless the deploy states its prediction
(`--expect`) and a baseline read within 15 minutes for every field it names
(`--baseline`, `--baseline-read-at`). A prediction carried from an earlier
reading was wrong on 2026-09-15, and a baseline missing one field left that
field unmeasurable. For a revert or an env re-inject, pass
`--no-expectation "<reason>"` instead; it is recorded on the receipt.

**DEPLOY A COMMIT THAT IS ON `origin/main`** `[2026-08-18, user decision]`.
Preflight returns `OFF_MAIN` (exit 4) for anything else. Services used to run
deploy branches cut from the LIVE SHA — 170 `origin/deploy/*` branches exist and
the sampled tips are all off main — and two such deploys do not contain each
other, so the second silently reverts the first. Measured 2026-08-15: a verified
refresh-worker fix went live at 21:36:59Z and was gone by 21:45:20Z. Both
deploys succeeded and the claim correctly serialised them. **Serialisation is not
composition** — the claim orders deploys, it cannot make them cumulative; being
on `main` does. Escape hatch `--allow-off-main`, and say why in `deploys.md`. A `render.yaml` push needs all three services locked,
because `blueprint_sync`'s blast radius is all three. The guard prints the exact
command that clears it, so nothing ever waits on another session.

Afterwards: record the MEASUREMENT in `.syndicate/deploys.md`, then
`deploy_claim.py release --service <svc>`. `verify:` is the field that matters —
name the READING that proves it worked, not the thing you will watch.

**Every deploys.md entry that loads code or env says `- betting change: yes|no`**
`[2026-11-16, user: "Any betting change"]`. A betting change is anything that changes
which live bets are placed, sized, held or exited; it restarts the scale-up gate's
800-event count. For `yes`, also run `python scripts/betting_change.py add --kind yes
--loaded-at <UTC the ROLE picked it up> ...`; for an ff-only deploy that has not loaded,
use `--pending <roles>`, then `resolve` it at the load. While a `yes` is pending, the
gate counts 0. `betting_change.py candidates` lists unclassified loads
(`.syndicate/betting_changes.md`).

**Betting changes load ONLY in a betting-change window** `[2026-11-18, user: "batch the
betting changes into rare windows"]`. The windows are every second Tuesday, 2-7 AM CST,
listed in `.syndicate/betting_change_windows.md`; `python scripts/betting_change.py window`
says whether one is open now. Every preflight declares `--betting-change yes|no`. A `yes`
outside a window returns `OUTSIDE_WINDOW` (exit 8) unless `--outside-window "<revert | risk
reduction | broken money path: why>"`, and `betting_change.py add`/`resolve` refuses the same.
Between windows a betting change queues. It lands on main **default-off** or stays on its
branch, because an ff ships ALL of main and would load it early. Why: seven changes loaded in
32 hours on 11-17/18, each restarting the gate's count. At about 24 graded games a day the
gate needs about 5 change-free weeks, so a window may load nothing and the count goes on.

**Why the coordinator role was retired.** One session owned every deploy. A
session can be archived, and that one was — with two requests queued into it and
`deploy/grants/` empty, while the guard gated on `session_id in coordinator.id`.
That predicate had no true value any more, so the guard stopped being a throttle
and became a total block on all deploys, silently. The locks it wrapped
(`deploy_claim.py`, atomic `O_CREAT|O_EXCL` with a 45-min expiry) already
enforced the same invariant and cannot be archived. `deploy_claim.py`'s own
docstring had said so all along: *"Coordination by MESSAGE cannot fix either: a
cross-session message waits for the target's current turn to end, while firing a
deploy takes seconds."*

If a claim is held by a session that is gone: `acquire ... --force`, and say so
in `deploys.md`. Off switch for the guard: `SYNDICATE_DEPLOY_GUARD=off`.

## End of every session (or every ~30 min of real work)

Run `/checkpoint`. If the session ends without a checkpoint, the work
is considered lost — the next session will not trust it.

## Escalate to the systems engineer

Use the `syndicate-engineer` subagent for anything that needs a survey
of the repo or the ledger rather than a single edit:
"is this safe to change", "what do we already know about X",
"what should I pick up", "did we try this before". It reads wide and
reports narrow, so it does not burn this session's context.

## Non-negotiables

- Never claim a fix works without a measurement written to
  `.syndicate/deploys.md`.
- Never revert or re-enable something that `learnings.md` marks
  EXONERATED or FORBIDDEN without an explicit user override,
  logged.
- One change per deploy when diagnosing. Staggered, measured, logged.

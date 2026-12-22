"""#324 -- is it safe to deploy this service right now?

WHY THIS EXISTS, and it is a specific failure rather than a general worry.

2026-08-10 15:54:50Z I deployed refresh-worker after a hand-rolled check that
probed three tokens in the logs -- `build_soccer_artifacts`,
`SOCCER_UNIT_LAUNCHED`, `run_refresh_odds_job` -- and printed one line:

    PREFLIGHT: CLEAR TO DEPLOY

It was not clear. `generate_smartsim2_nfl_preseason_projections.py --season 2026
--week 2` (pid 427) had started at 15:53:49Z, **61 seconds earlier**, and a
sibling lane had explicitly named NFL smartsim and MLB `daily_update.py` as
kill-risk. I caught it after triggering and canceled mid-`update_in_progress`.

**The cancel did NOT save the child, and believing it did was a second error.**
Measured afterwards: cancelling a deploy that has already passed `build_ended`
and entered the update phase does not avoid a restart -- it CAUSES one.

    15:43:16  MALLOC_ARENA_INIT pid=39      <- the 87cdd3e1 boot
    15:55:10  deploy_started
    15:57:50  build_ended (succeeded)
    15:58:43  deploy_ended (canceled)       <- my cancel
    15:59:12  MALLOC_ARENA_INIT pid=38      <- a SECOND process start, 29s later

Child pids reset from ~297 to ~75 across that boundary, so the pid namespace
changed: a container restart. The NFL child died anyway; the one I saw a minute
later and called a survivor was a fresh launch. **There is no safe abort once
the update phase starts -- the only cheap moment is BEFORE triggering, which is
what this script is for.**

**The bug was not the missing token. It was the shape of the check.** A probe
list can only find hazards you already remembered, and printing a single global
verdict over a partial list makes absence-of-evidence read as coverage. So this
script does the opposite: it ENUMERATES every process the service is running and
makes you look at the list. `ALL_PROCESS_MEMORY` already carries every child with
its cmdline, pid and rss -- the data was in a payload I was already fetching.

Three rules it enforces, each from a thing that went wrong that night:

1. **Unknown is not clear.** No fresh process sample -> exit 2, never exit 0.
   A guard that maps "I could not tell" onto its permissive branch is worse than
   no guard (see todo.md, `#324` and the `unknown must not default permissive`
   note).
2. **Re-read the live commit.** My deploy was ALSO redundant: `87cdd3e1` had
   landed at 15:42:48Z already carrying my fix, and I acted on a commit I read
   43 minutes earlier. With `--target-commit` this says so before you spend a
   reboot.
3. **Sort log timestamps yourself.** The Render logs API returns the newest N
   presented OLDEST-FIRST, with or without `direction=backward` (measured; see
   `#324`). `rows[0]` is not the newest and reading it as such produced a
   four-hour error in exactly the direction that says "safe to deploy".

Read-only. Performs GETs against the Render API and never writes.

    py -3 scripts/deploy_preflight.py --service refresh-worker
    py -3 scripts/deploy_preflight.py --service refresh-worker --target-commit f1bba90c
    py -3 scripts/deploy_preflight.py --service refresh-worker --json
    py -3 scripts/deploy_preflight.py --service web --target-commit e4552e27 --reinject-env
    py -3 scripts/deploy_preflight.py --service web --target-commit da268e07 \
        --expect served_rows=3060 --baseline served_rows=3060 --baseline-read-at 2026-09-15T15:29:24Z
    py -3 scripts/deploy_preflight.py --service web --target-commit c4f45fee --no-expectation "revert of b6a0e346"

Exit codes:  0 = CLEAR (only infrastructure running)
             1 = HOLD (a job would be killed, or the deploy is redundant)
             2 = UNKNOWN (no fresh evidence -- treat as HOLD)
             3 = CLAIMED (another holder owns this service's deploy claim)
             4 = OFF_MAIN (the target SHA is not contained in origin/main)
             5 = TOO_SOON (deployed again inside this service's minimum spacing)
             6 = NO_EXPECTATION (no stated prediction with a fresh baseline for its fields)
             7 = OUTCOME_GATE (--reinject-env changes a *_LIVE_MECHANISMS value with no
                 fresh outcome-scored receipt for that exact transition; todo #784)
             8 = OUTSIDE_WINDOW (--betting-change yes outside every betting-change window,
                 with no --outside-window exception; user 2026-11-18, lane betting-change-windows)
             9 = NO_FULL_BASELINE (no green FULL pytest baseline on this exact commit; run it
                 with `gh workflow run ci.yml --ref main`, or --no-full-baseline "<reason>"
                 for a revert; CI-minutes proposal, PR 345)

THE THREE PROPERTIES, because they are independent and each was learned
separately -- a deploy needs all three and no two of them imply the third:

    CLAIMED    serialisation   two deploys must not overlap
    OFF_MAIN   composition     the second must contain the first
    TOO_SOON   spacing         the service must have time to produce something

`#563`: fifteen refresh-worker deploys in 6h15m were perfectly serialised and
perfectly composed, and left the board frozen all evening anyway, because the
median instance was SIGTERMed 1202 s into a 21-minute boot-to-first-publish
cycle. Serialisation is not spacing.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

# `#647`. THE CRON SERVICES, ADDED 2026-09-08, AND THEY ARE NOT THREE MORE ROWS.
# Until now every service here was long-running, and this file's central
# question -- "is something running that a deploy would kill" -- was answered
# from an `ALL_PROCESS_MEMORY` log sample. A cron emits NONE: it has no resident
# process, only a container that exists for the length of a run.
#
# MEASURED 2026-09-08 over one 3h window that contained a live 40-minute
# `ci-suite` run -- cron `ALL_PROCESS_MEMORY` lines: 0. refresh-worker: 20.
#
# So adding the ids ALONE would have been worse than the gap it closes. Rule 1
# says unknown is not clear, `stale` would be permanently True, and every cron
# preflight would return UNKNOWN (exit 2) forever. A gate that can never clear
# is a gate that gets removed -- and then the crons are unguarded again, with
# the tooling now claiming to cover them. On Render a cron's run EVENTS answered it
# (`cron_run_in_flight`, retired with Render 2026-11-15). On the fleet these are
# supervisor SCHEDULED_JOBS that load code when they fire, so a cron preflight reads
# UNKNOWN by design -- there is nothing to deploy. The ids are kept as LABELS only
# (receipts and `deploy_claim.py` service names); nothing here calls Render with them.
CRON_SERVICE_IDS = {
    "sim-input-reports": "crn-dafj4ie7bikc738q9ol0",
    "ci-suite": "crn-dafg4h0u01pc73aavs6g",
    "mlb-season-artifacts": "crn-dafffnn40ujc73b349pg",
    "model-scorecard": "crn-dam0ao942hec73cge0rg",  # lane model-scorecard-cron, created 2026-09-17
}

SERVICE_IDS = {
    "syndicate": "srv-d88ahvrbc2fs73eodu30",
    "web": "srv-d88ahvrbc2fs73eodu30",
    "refresh-worker": "srv-d91dpertqb8s73co8ls0",
    "live-odds-worker": "srv-d91dpertqb8s73co8lt0",
    **CRON_SERVICE_IDS,
}

#: Services whose in-flight question is answered by run EVENTS, not a process
#: sample. Keyed by name because that is what `--service` takes.
CRON_SERVICES = frozenset(CRON_SERVICE_IDS)


# A process sample older than this tells you about a world that may no longer
# exist. The worker emits ALL_PROCESS_MEMORY every few seconds, so anything
# beyond a couple of minutes means the emitter is wedged or the service is down
# -- either way, not evidence of an idle service.
DEFAULT_MAX_SAMPLE_AGE_SECONDS = 180

EXIT_CLEAR, EXIT_HOLD, EXIT_UNKNOWN = 0, 1, 2
# 3 = another session holds the deploy claim for this service. Separate from
# HOLD because the remedy is different: HOLD means "wait for a lull", CLAIMED
# means "this is not yours to deploy". Added 2026-08-15 after web took five
# deploys in 21 minutes from four sessions -- one cancelled a peer's build
# mid-flight, and a verified refresh-worker fix was silently reverted 8 minutes
# after going live by a peer cutting from a stale live SHA. Anything already
# treating non-zero as "do not deploy" keeps working unchanged.
EXIT_CLAIMED = 3
# 4 = the target commit is not contained in `origin/main`. Separate from HOLD
# because the remedy is different again: HOLD means "wait", CLAIMED means "not
# yours", OFF_MAIN means "this SHA cannot compose with anyone else's".
#
# WHY, and it is a specific incident. Services have historically run deploy
# branches cut from the LIVE SHA rather than from main -- 170 `origin/deploy/*`
# branches exist and the sampled tips are all off main. Two such deploys do not
# contain each other, so the second silently reverts the first. Measured
# 2026-08-15: a verified refresh-worker fix went live at 21:36:59Z and was gone
# by 21:45:20Z because a peer cut from an earlier live SHA. Both deploys
# "succeeded"; the deploy claim correctly serialised them; nothing warned.
#
# SERIALISATION IS NOT COMPOSITION. The claim orders deploys and cannot make
# them cumulative. Requiring the target to be an ancestor of `origin/main` makes
# every later main commit contain every earlier one, by construction, which is
# the property the claim cannot provide.
EXIT_OFF_MAIN = 4
# 5 = this service was deployed too recently. Separate from HOLD again, and the
# distinction is the whole reason this exists: HOLD means "something is running
# right now, wait for a lull", TOO_SOON means "nothing is running BECAUSE you
# just restarted it, and it has not had time to produce anything yet".
#
# WHY, measured 2026-08-25/26 (`#563`, and `deploys.md` carries the working).
# A user reported the Layer 2 board and the compact scoreboard frozen for ~20
# minutes. Every reader was healthy; the PRODUCER was being restarted faster
# than it could produce:
#
#     15 deploys 19:26:55Z -> 01:13:38Z, all trigger=api
#     15 WORKER_SHUTDOWN, all SIGTERM
#     median instance uptime  1202 s = 20.0 min   (5 of 15 under 8 minutes)
#     boot-to-first-publish   20 min 41 s         (instance -fzb6v)
#
# The median instance died within a minute of its first publish and five
# published nothing at all. Every chips-publish gap contained at least one
# deploy; the 54-minute gap contained five.
#
# THE CLAIM CANNOT PREVENT THIS AND WAS NEVER MEANT TO. `deploy_claim.py`
# SERIALISES deploys -- it stops two landing at once, and its own docstring is
# careful that serialisation is not composition (which is what `OFF_MAIN`
# added). This is the third property, and it is not implied by either:
# serialisation is not SPACING. Fifteen deploys can be perfectly ordered,
# perfectly composed, each correctly claimed and released, and still leave the
# board frozen all evening -- which is exactly what happened.
EXIT_TOO_SOON = 5
# 6 = the deploy states no prediction, or its baseline is stale or incomplete.
# Separate from HOLD for the reason every code above is: the remedy differs.
# HOLD means "wait"; this means "write down what you expect to see, and read
# what it says NOW".
#
# WHY, measured 2026-09-15 (lane `combined-board-state-rows-lost`, `deploys.md`
# 14:03:51Z). A web deploy went out predicting "`computed_at` will not move", a
# prediction derived nine hours earlier in a different regime; it moved. The
# baseline taken before it omitted the served row count, so whether the change
# displaced Layer 2 cards is PERMANENTLY unmeasurable. Every lock passed.
# Nothing asked for the prediction or the baseline at the moment of deploying,
# which is the only moment either is cheap.
#
# THE RULE IS GENERAL, NOT "A ROW COUNT". Each `--expect FIELD` needs a
# `--baseline FIELD` read within EXPECTATION_BASELINE_MAX_AGE_SECONDS. A row
# count means nothing for a worker env deploy; a fresh baseline for the field
# you predict always does.
EXIT_NO_EXPECTATION = 6
# 7 = an env re-inject changes a `SYNDICATE_<LEAGUE>_LIVE_MECHANISMS` value and no
# fresh receipt from `scripts/live_mechanism_outcome_gate.py` scores THAT
# transition against outcomes (or its WORSE cells were not explicitly accepted).
# Separate from NO_EXPECTATION because the remedy is a replay, not two lines.
#
# WHY, measured 2026-11-10/11 (todo #765 step 3h, #784; learnings 2026-11-11).
# NCAAB's RC46 passed a gate that scored the margin's MEAN, while live spreads
# and moneylines price off the margin's DISTRIBUTION from the tip on. It went
# live at 07:49:46Z with every lock passing. Scored on 240 games of the current
# season, win Brier was worse beyond 1.96 SE at 20 m and 36 m; it was reverted
# six minutes before the slate's first live game. Its registered post-load
# reading (an effect ratio) came back NOT FALSIFIED: no step asked the outcome
# question. The gate is a CHECK because a rule had already been written down
# beside the gap ("the harness has no distribution to score") and the load
# went out anyway.
#
# WHAT IT READS: each role's env as `up` will build it (`local_production.py env`,
# the SAME loader -- learnings 2026-09-21) against that role's running
# /proc/<pid>/environ, `*_LIVE_MECHANISMS` keys only. So the env file must be
# edited BEFORE this preflight (env is built only at `up`, so editing early is
# inert); an edit made after the CLEAR is not seen, and the guard does not
# re-read it.
EXIT_OUTCOME_GATE = 7

# User 2026-11-18: "batch the betting changes into rare windows" (lane betting-change-windows,
# .syndicate/betting_change_windows.md). A deploy that DECLARES a live-betting change (--betting-change yes) is
# refused outside a window unless --outside-window names the exception (revert, risk reduction, broken money path).
# The declaration is the deployer's: an undeclared deploy is not checked, and the protocol (CLAUDE.md) requires it.
EXIT_OUTSIDE_WINDOW = 8

# A deploy ships ALL of main, and CI now runs the full pytest baseline once a day plus on demand
# (not on every push). So a commit may only go to the fleet if a FULL baseline passed on that exact
# SHA: a `full-baseline` job (daily or `workflow_dispatch`), or, while push runs still carry it, a
# `pytest-baseline` job. A PR's own run is on a different SHA (squash merge), so it does not count.
EXIT_NO_FULL_BASELINE = 9
FULL_BASELINE_JOBS = ("full-baseline", "pytest-baseline")


def full_baseline_problem(target_sha: str, waiver: str, fetch_runs=None) -> tuple[str | None, dict]:
    """(problem or None, detail). `fetch_runs(sha)` returns the ci.yml jobs for that SHA as
    [{"name", "conclusion", "run_id"}] or raises. Pure apart from that call; injected for tests.
    FAIL CLOSED: unreadable evidence is a problem, not a pass."""
    detail = {"target": target_sha, "waiver": waiver or None}
    if waiver:
        return None, detail
    if not target_sha:
        # Like OFF_MAIN, this gate speaks only about a named commit; deploy-guard requires one.
        detail["skipped"] = "no --target-commit"
        return None, detail
    try:
        jobs = (fetch_runs or _ci_jobs_for_sha)(target_sha)
    except Exception as exc:  # noqa: BLE001
        detail["error"] = f"{type(exc).__name__}: {exc}"
        return f"could not read CI for {target_sha[:8]} ({detail['error']})", detail
    green = [j for j in jobs if j.get("name") in FULL_BASELINE_JOBS and j.get("conclusion") == "success"]
    detail["green_jobs"] = [{"name": j["name"], "run_id": j.get("run_id")} for j in green]
    if green:
        return None, detail
    return (f"no green full baseline on {target_sha[:8]} (jobs seen: "
            f"{sorted({j.get('name') for j in jobs}) or 'none'})"), detail


def _ci_jobs_for_sha(sha: str) -> list[dict]:
    import json as _json
    import subprocess as _sp
    repo = os.environ.get("GITHUB_REPOSITORY", "mostgood1/Syndicate")
    runs = _json.loads(_sp.run(
        ["gh", "api", f"repos/{repo}/actions/workflows/ci.yml/runs?head_sha={sha}&per_page=20"],
        capture_output=True, text=True, check=True, timeout=60).stdout).get("workflow_runs", [])
    out: list[dict] = []
    for run in runs:
        jobs = _json.loads(_sp.run(
            ["gh", "api", f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=50"],
            capture_output=True, text=True, check=True, timeout=60).stdout).get("jobs", [])
        out += [{"name": j["name"], "conclusion": j.get("conclusion"), "run_id": run["id"]} for j in jobs]
    return out


def betting_window_problem(betting_change: str, outside_reason: str, now: datetime,
                           windows_path: Path | None = None) -> tuple[str | None, dict]:
    """(problem or None, detail) for OUTSIDE_WINDOW. Pure apart from reading the schedule file."""
    if (betting_change or "").strip().lower() != "yes":
        return None, {"betting_change": betting_change or "undeclared"}
    import importlib.util

    name = "betting_change_for_preflight"
    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / "betting_change.py")
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    windows = module.load_windows(windows_path)
    inside = module.window_at(now, windows)
    detail = {"betting_change": "yes", "in_window": bool(inside),
              "outside_window_reason": (outside_reason or "").strip() or None}
    return module.window_refusal(now, windows, outside_reason, module.load_effective(windows_path)), detail

# Equal to deploy-guard.py's PREFLIGHT_TTL_SECONDS: a baseline older than the
# CLEAR it rides on describes a world the deploy will not land in.
EXPECTATION_BASELINE_MAX_AGE_SECONDS = 15 * 60
# A baseline stamped ahead of this clock is unreadable evidence, not fresh evidence.
EXPECTATION_BASELINE_MAX_FUTURE_SKEW_SECONDS = 120

# THE MINIMUM SPACING, PER SERVICE, IN SECONDS. 0 disables the check.
#
# ONLY refresh-worker's NUMBER IS MEASURED, and the other two are 0 for that
# reason rather than because they are known to be safe. Stating an unmeasured
# number here would be inventing the exact kind of threshold this repo keeps
# paying for; the verdict line prints "not rate-limited" for a 0 so the absence
# is VISIBLE rather than implied.
#
#   refresh-worker  1500 s (25 min). Boot-to-first-publish measured at 20 min
#                   41 s, so anything under ~21 minutes guarantees a board that
#                   never publishes. 25 gives the cycle its measured length plus
#                   margin for a slower slate.
#   live-odds-worker  UNMEASURED. It has no `WORKER_SHUTDOWN` handler, so the
#                   uptime figure that made refresh-worker's case does not exist
#                   for it. Measure its boot-to-first-publish before setting one.
#   web             DELIBERATELY 0, and this is a judgement not a gap. A web
#                   deploy loses no cycle -- web only reads artifacts. Its cost
#                   is ~2 minutes of 502s, which is a different problem, and one
#                   the deploy claim already serialises.
#
# Override per service with SYNDICATE_DEPLOY_MIN_INTERVAL_SECONDS_<SERVICE>
# (dashes as underscores, upper case), or all of them with
# SYNDICATE_DEPLOY_MIN_INTERVAL_SECONDS.
DEFAULT_MIN_DEPLOY_INTERVAL_SECONDS = {
    "refresh-worker": 1500,
    "live-odds-worker": 0,
    "web": 0,
    "syndicate": 0,
}


# RENDER IS RETIRED `[2026-11-15, lane render-retirement]`. This file read the Render
# API (deploys, events, logs, web's memory endpoint) whenever `--target render` was
# passed or `auto` resolved away from the fleet; all of that is gone and the fleet is
# the only production. These two NAMES survive only as refusals, because
# `tests/test_live_mechanism_outcome_gate.py` -- claimed by OPEN lane
# `gate-smooth-family` -- patches them to prove the fleet path never calls Render.
# Delete both once that lane releases the file and drops the two patches.
def _api_key() -> str:
    raise SystemExit("the Render API was retired 2026-11-15 (lane render-retirement); production is the fleet")


def _get(url: str, key: str):
    raise SystemExit("the Render API was retired 2026-11-15 (lane render-retirement); production is the fleet")


def _age_seconds(stamp: str, now: datetime) -> float | None:
    """Seconds between an RFC3339 stamp and `now`, or None if unreadable.

    DELIBERATELY NOT CLAMPED AT ZERO. A negative age means the clocks disagree,
    and the sample-age call site already treats that as "a receipt nobody should
    trust the rest of" -- clamping would hide it. For the deploy-spacing caller a
    negative reads as "very recent", which refuses, which is the safe direction.
    """
    text = str(stamp or "").strip()
    if not text:
        return None
    try:
        return (now - datetime.fromisoformat(text.replace("Z", "+00:00"))).total_seconds()
    except (TypeError, ValueError):
        return None


INFRASTRUCTURE_CMDLINE_MARKERS = (
    "graceful-shell-command.sh",
    "run_refresh_worker.py",
    "run_live_odds_refresh_worker.py",
    "gunicorn",          # web: master AND its forked workers are the service
    "wsgi:app",
)


def is_defunct(proc: dict) -> bool:
    """A reaped-pending (zombie) child, which a deploy cannot harm -- it is already dead.

    `#324`. Measured on refresh-worker 2026-08-10: pid 1457 sat in 108 of 342
    samples across 15 minutes and made this script return UNKNOWN forever,
    which would have made the whole check useless on the one service it was
    built for. Diagnosed from fields the payload already carries:

        name='python'   -> /proc/<pid>/status IS readable (Name:, PPid: parsed)
        rss_mb=None     -> no VmRSS: line, i.e. no memory maps
        cmdline=''      -> /proc/<pid>/cmdline is empty
        PROCESS_ENUM_DEBUG errors: only `psutil_unavailable`, no procfs failure

    Readable status + no maps + no cmdline is state Z and nothing else. The
    distinction that matters: a process we cannot read AT ALL (no name either)
    is genuinely unknown and must still block, because it might be live work.
    """
    return (
        not (proc.get("cmdline") or [])
        and proc.get("rss_mb") is None
        and bool(str(proc.get("name") or "").strip())
    )


BOARD_BUILD_HOLD_SERVICE = "refresh-worker"


def _safety_module():
    """`check_deploy_safety`, loaded BY PATH from this script's own directory.

    This file is run as `py -3 scripts/deploy_preflight.py` from the repo root,
    from a session worktree, and imported by tests, and only the path is the
    same in all three.
    """
    import importlib.util

    module_path = Path(__file__).resolve().parent / "check_deploy_safety.py"
    spec = importlib.util.spec_from_file_location("deploy_preflight_board_build", module_path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def read_board_build_state(base_url: str | None = None) -> tuple[bool | None, dict]:
    """(in_flight, facts) from `check_deploy_safety.board_build_state()`.

    `base_url` on the fleet reads the fleet refresh-worker log; None reads
    Render's logs API as before. Any failure returns UNKNOWN, never "idle".
    """
    try:
        module = _safety_module()
        return module.board_build_state(base_url) if base_url else module.board_build_state()
    except Exception as exc:  # noqa: BLE001 -- unreadable is UNKNOWN, which blocks
        return None, {"reason": f"{type(exc).__name__}: {exc}"}


# THE FLEET PATH `[2026-10-25, lane preflight-fleet-path]`. All three Render
# services have been billing-suspended since 2026-09-30 and production runs on
# the WSL fleet (`local_production.py up`), yet every read below main() went to
# the Render API: on 2026-10-24 23:35Z a web preflight died on `/v1/logs` HTTP
# 503 and the deploy was gated by hand instead. A preflight that cannot run is a
# preflight nobody runs. The Render reads were REMOVED 2026-11-15 (lane
# render-retirement); the fleet path below is the only one.
#
# Each Render instrument has a fleet equivalent, and each keeps its rule:
#   live commit  -> `local_production.py status` `code=` per role (what the role
#                   LOADED, not the checkout's HEAD -- a ff without a restart
#                   changes HEAD and nothing that runs);
#   jobs         -> the worker's live descendants from one `ps` snapshot
#                   (`check_deploy_safety.fleet_worker_children`); unreadable
#                   is UNKNOWN, never "none";
#   board build  -> the fleet refresh-worker log (`board_build_state(fleet)`);
#   spacing      -> the worker process's age = time since its last restart.
# Web on the fleet loads code by `reload-web` (gunicorn HUP: rolling, the
# listener is kept, nothing in flight is killed -- state_worker
# `[WEB RELOADS BY HUP]`), so web has no job set to HOLD on.
FLEET_ROLE = {"web": "web", "syndicate": "web",
              "refresh-worker": "refresh-worker", "live-odds-worker": "live-odds-worker"}
FLEET_CHECKOUT_DEFAULT = "~/Syndicate"
FLEET_HOME_DEFAULT = "~/syndicate-prod"
FLEET_PYTHON_DEFAULT = "~/.venvs/syndicate/bin/python"
FLEET_BASE_URL = "http://127.0.0.1:10000"  # any local host routes check_deploy_safety to the fleet readers
WEB_RELOAD_NOTE = "fleet web loads code by reload-web (rolling gunicorn HUP); nothing in flight is killed"


def laptop_ssh_args() -> list[str]:
    """`SYNDICATE_FLEET_SSH` split into ssh arguments, [] when unset (the old fleet, read through WSL)."""
    import shlex

    raw = str(os.environ.get("SYNDICATE_FLEET_SSH") or "").strip()
    return shlex.split(raw) if raw else []


# NAMED EXEMPTION (12-22; execution owner's sign-off recorded in deploys.md). `kalshi-lip-pilot` runs about 58 minutes of
# every hour, so without this no restart could ever pass the laptop job gate. It is exempt ONLY while BOTH the env
# (`SYNDICATE_KALSHI_LIP_PILOT` in the refresh-worker's running environment) and its own `state.json` read exactly `shadow`;
# live, any other value, or unreadable keeps it blocking. Nothing else is exempt.
LAPTOP_RESTART_SAFE_JOBS = frozenset({"kalshi-lip-pilot"})
_LIP_SHADOW_PY = r"""
import json, os, sys
home = os.path.expanduser(sys.argv[1])
out = {"env": None, "state": None}
try:
    pid = [p for p in os.listdir("/proc") if p.isdigit() and b"run_refresh_worker.py" in open("/proc/%s/cmdline" % p, "rb").read()][0]
    for item in open("/proc/%s/environ" % pid, "rb").read().split(b"\0"):
        if item.startswith(b"SYNDICATE_KALSHI_LIP_PILOT="):
            out["env"] = item.split(b"=", 1)[1].decode()
except Exception as exc:
    out["env_error"] = type(exc).__name__
try:
    for root, _dirs, files in os.walk(os.path.join(home, "data", "reports", "intelligence", "kalshi_lip_pilot")):
        if "state.json" in files:
            out["state"] = json.load(open(os.path.join(root, "state.json"))).get("mode")
            break
except Exception as exc:
    out["state_error"] = type(exc).__name__
print(json.dumps(out))
"""


def laptop_shadow_proven() -> bool:
    """True only when the pilot's env AND state.json both read `shadow`. Any failure, mismatch or other value: False."""
    home = os.environ.get("SYNDICATE_LOCAL_HOME") or FLEET_HOME_DEFAULT
    python = os.environ.get("SYNDICATE_FLEET_PYTHON") or FLEET_PYTHON_DEFAULT
    script = f"{python} - {home} <<'LIP_SHADOW_PY'\n{_LIP_SHADOW_PY}\nLIP_SHADOW_PY\n"
    try:
        doc = json.loads(_fleet_shell(script, timeout=60).strip().splitlines()[-1])
    except Exception:  # noqa: BLE001 -- unreadable never exempts
        return False
    return isinstance(doc, dict) and doc.get("env") == "shadow" and doc.get("state") == "shadow"


def laptop_jobs_verdict(service: str, jobs: tuple[list[dict] | None, str] | None) -> tuple[str, int, str] | None:
    """LAPTOP MODE ONLY. Running scheduled jobs HOLD, unreadable jobs are UNKNOWN, for every service but web.

    WHY: on the laptop the supervisor is ONE systemd unit, so any restart (`systemctl --user restart syndicate-prod`,
    the only way env changes load) kills every scheduled job in flight, not just the role named. 12-22 16:20Z: a restart
    cut `kalshi-lip-pilot` off mid-run, and preflight had no way to say so (it could not read the laptop at all). `web`
    is exempt: `reload-web` is a rolling HUP that kills no job. Returns None outside laptop mode (behaviour unchanged).
    """
    if not laptop_ssh_args() or str(service or "").strip() == "web":
        return None
    if jobs is None or jobs[0] is None:
        err = "" if jobs is None else jobs[1]
        return ("UNKNOWN", EXIT_UNKNOWN,
                f"cannot read the laptop's running scheduled jobs ({err or 'not read'}), so a restart's damage is unknown")
    running = jobs[0]
    if any(str(j.get("name")) in LAPTOP_RESTART_SAFE_JOBS for j in running):
        proven = laptop_shadow_proven()
        running = [j for j in running if str(j.get("name")) not in LAPTOP_RESTART_SAFE_JOBS or not proven]
    if running:
        names = ", ".join(f"{j.get('name')} pid {j.get('pid')} since {j.get('started_at')}" for j in running)
        return ("HOLD", EXIT_HOLD, f"{len(running)} scheduled job(s) running on the laptop ({names}); a restart kills them")
    return None


def _fleet_shell(script: str, timeout: int = 120) -> str:
    """Run a bash snippet on the fleet host (through `wsl` from Windows).

    The script goes on STDIN, never as a `-c` argument: `wsl -- bash -lc "<s>"`
    re-splits the joined command line, so bash got `cd` alone and the rest ran
    in the CALLER's directory (measured 2026-10-25: PWD=/mnt/c/tmp/...worktree,
    HEAD empty) -- a status read of the wrong checkout that still looked valid.
    """
    command = ["bash", "-ls"]
    ssh_target = laptop_ssh_args()
    if ssh_target:
        # LAPTOP MODE (12-22): the fleet is a remote host (`SYNDICATE_FLEET_SSH="-i KEY user@host"`), not this
        # machine's WSL. The script still goes on STDIN. Any failure -- unreachable host, auth, a nonzero rc --
        # raises below, which every caller turns into UNKNOWN, never into "nothing is running".
        command = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=20"] + ssh_target + command
    elif sys.platform.startswith("win"):
        command = ["wsl", "--"] + command
    done = subprocess.run(command, input=script.encode("utf-8"), capture_output=True, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(f"fleet shell rc={done.returncode}: "
                           f"{done.stderr.decode('utf-8', 'replace').strip()[:200]}")
    return done.stdout.decode("utf-8", errors="replace")


_STATUS_ROLE_RE = re.compile(
    r"^\s+(web|refresh-worker|live-odds-worker)\s+pid=(\S+)\s+(up|DOWN)\b"
    r"(?:.*?\brestarts=(\d+))?(?:.*?\bcode=([0-9a-f]{7,40}))?")


def parse_fleet_status(text: str) -> dict[str, dict]:
    """`local_production.py status` role lines -> {role: {pid, up, restarts, live_commit}}."""
    out: dict[str, dict] = {}
    for line in text.splitlines():
        match = _STATUS_ROLE_RE.match(line)
        if match:
            role, pid, state, restarts, code = match.groups()
            out[role] = {"pid": pid, "up": state == "up",
                         "restarts": int(restarts) if restarts else None,
                         "live_commit": code[:8] if code else None}
    return out


def fleet_status() -> tuple[str, dict[str, dict]]:
    """(checkout HEAD, per-role status) read on the fleet host."""
    checkout = os.environ.get("SYNDICATE_FLEET_CHECKOUT") or FLEET_CHECKOUT_DEFAULT
    home = os.environ.get("SYNDICATE_LOCAL_HOME") or FLEET_HOME_DEFAULT
    python = os.environ.get("SYNDICATE_FLEET_PYTHON") or FLEET_PYTHON_DEFAULT
    text = _fleet_shell(
        f"cd {checkout} && echo HEAD=$(git rev-parse HEAD 2>/dev/null || cat .deployed_commit 2>/dev/null) && "
        f"{python} scripts/local_production.py --home {home} status --lines 0")
    head = ""
    for line in text.splitlines():
        if line.startswith("HEAD="):
            head = line[5:].strip()
    return head, parse_fleet_status(text)


_MECHANISM_LINE_RE = re.compile(r"^([A-Z0-9_]+_LIVE_MECHANISMS)=(.*)$")


def _outcome_gate_module():
    """`scripts/live_mechanism_outcome_gate.py`, loaded by path: ONE source for the value hash, the receipt name
    and the receipt predicate, so preflight cannot accept a receipt the gate would not have written."""
    import importlib.util

    name = "live_mechanism_outcome_gate_for_preflight"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / "live_mechanism_outcome_gate.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def parse_mechanism_sections(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """`fleet_mechanism_values`' shell output -> (running, derived). Raises unless both sections were read."""
    running: dict[str, str] = {}
    derived: dict[str, str] = {}
    section = None
    env_rc = proc = None
    for line in text.splitlines():
        if line in ("@@DERIVED", "@@RUNNING"):
            section = line
        elif line.startswith("@@ENVRC="):
            env_rc = line.split("=", 1)[1].strip()
        elif line.startswith("@@PROC="):
            proc = line.split("=", 1)[1].strip()
        else:
            match = _MECHANISM_LINE_RE.match(line)
            if match and section == "@@DERIVED":
                derived[match.group(1)] = match.group(2)
            elif match and section == "@@RUNNING":
                running[match.group(1)] = match.group(2)
    if env_rc != "0":
        raise RuntimeError(f"`local_production.py env` rc={env_rc}")
    if proc != "ok":
        raise RuntimeError(f"the role's /proc environ is {proc or 'unread'}")
    return running, derived


def fleet_mechanism_values(role: str, pid) -> tuple[dict[str, str], dict[str, str]]:
    """(running, derived) `*_LIVE_MECHANISMS` values for one fleet role.

    derived = what `up` would inject NOW (`local_production.py env --role`, the loader `up` uses; masked output, and
    `*_LIVE_MECHANISMS` matches none of its SECRET_HINTS, so nothing is unmasked); running = the role process's own
    /proc environ. Only matching keys leave the fleet shell. Raises when either side cannot be read."""
    if not str(pid or "").isdigit():
        raise RuntimeError(f"no running pid for {role} ({pid!r})")
    checkout = os.environ.get("SYNDICATE_FLEET_CHECKOUT") or FLEET_CHECKOUT_DEFAULT
    home = os.environ.get("SYNDICATE_LOCAL_HOME") or FLEET_HOME_DEFAULT
    python = os.environ.get("SYNDICATE_FLEET_PYTHON") or FLEET_PYTHON_DEFAULT
    pattern = "'^[A-Z0-9_]+_LIVE_MECHANISMS='"
    text = _fleet_shell(
        f"cd {checkout} || exit 3\n"
        "echo @@DERIVED\n"
        f"{python} scripts/local_production.py --home {home} env --role {role} 2>/dev/null | grep -E {pattern}\n"
        'echo "@@ENVRC=${PIPESTATUS[0]}"\n'
        "echo @@RUNNING\n"
        f"if [ -r /proc/{int(pid)}/environ ]; then tr '\\0' '\\n' < /proc/{int(pid)}/environ | grep -E {pattern}; "
        "echo @@PROC=ok; else echo @@PROC=unreadable; fi\n")
    return parse_mechanism_sections(text)


def mechanism_changes(running: dict[str, str], derived: dict[str, str]) -> list[dict]:
    """Keys whose value `up` would change, absent counting as '' (unset). Hashes only: values never leave here."""
    gate = _outcome_gate_module()
    changes = []
    for key in sorted(set(running) | set(derived)):
        current, candidate = running.get(key, ""), derived.get(key, "")
        current_hash, candidate_hash = gate.value_hash(current), gate.value_hash(candidate)
        if current_hash != candidate_hash:
            changes.append({"key": key, "league": gate.league_of_key(key) or "?",
                            "current_hash": current_hash, "candidate_hash": candidate_hash,
                            "current_set": bool(gate.canonical_value(current)),
                            "candidate_set": bool(gate.canonical_value(candidate))})
    return changes


def outcome_gate_problem(changes, read_error, required, directory, now_epoch, waiver="", accept_regression=""):
    """(problem or None, detail) for `OUTCOME_GATE`. Pure apart from reading receipt files: `main()` owns the verdict.

    `required` is --reinject-env: only a deploy that declares it re-injects env gets a verdict from this, and for it
    an UNREADABLE env is a problem (rule 1: unknown is not clear). The waiver is checked first and recorded."""
    detail: dict = {"changes": [{k: (v[:12] if k.endswith("_hash") else v) for k, v in c.items()} for c in changes],
                    "read_error": read_error or None, "receipts": [], "waived": None}
    reason = str(waiver or "").strip()
    if reason:
        detail["waived"] = reason
        return None, detail
    if not required:
        return None, detail
    if read_error:
        return (f"cannot read the role's *_LIVE_MECHANISMS values ({read_error}), so whether this env re-inject "
                f"changes one is unknown"), detail
    gate = _outcome_gate_module()
    for change in changes:
        problem, receipt = gate.check_receipt(Path(directory), change["league"], change["candidate_hash"],
                                              change["current_hash"], now_epoch, accept_regression)
        detail["receipts"].append(receipt)
        if problem:
            return f"{change['key']} changes: {problem}", detail
    return None, detail


def _outcome_gate_clear_note(detail: dict) -> str:
    """What a CLEAR carried through the outcome gate, so the reason line says it rather than implying 'nothing'."""
    if not detail:
        return ""
    if detail.get("waived"):
        return "; OUTCOME GATE WAIVED: " + str(detail["waived"])
    receipts = detail.get("receipts") or []
    if not receipts:
        return "; outcome gate: no *_LIVE_MECHANISMS change"
    parts = []
    for receipt in receipts:
        text = f"{Path(str(receipt.get('receipt') or '?')).name} ({receipt.get('games')} games)"
        if receipt.get("accepted_regression"):
            text += f" WORSE {receipt.get('worse')} ACCEPTED: {receipt['accepted_regression']}"
        parts.append(text)
    return "; outcome gate: " + ", ".join(parts)


def fleet_live_commits_from(status: dict[str, dict]) -> dict[str, dict]:
    """`fleet_live_commits`' shape from the fleet status, so the D5 block prints the same."""
    out: dict[str, dict] = {}
    for name in FLEET:
        row = status.get(name)
        if row is None:
            out[name] = {"service_id": SERVICE_IDS[name], "live_commit": None, "finished_at": None,
                         "error": "role not in `local_production.py status`"}
        else:
            out[name] = {"service_id": SERVICE_IDS[name], "live_commit": row.get("live_commit"),
                         "finished_at": None, "source": "fleet",
                         **({} if row.get("up") else {"error": "role DOWN"})}
    return out


def fleet_role_processes(role: str, now: datetime) -> tuple[list[dict] | None, dict, dict]:
    """(jobs, sample facts, last_deploy) for a fleet WORKER from one `ps` snapshot.

    jobs None = UNKNOWN. last_deploy is shaped like a Render deploy row so the
    spacing code reads it unchanged: the worker root's start is its restart.
    """
    module = _safety_module()
    rows = module._fleet_process_table()
    script = module._FLEET_WORKER_SCRIPTS[role]
    root, children = module._worker_children(rows, script)
    if root is None:
        return None, {"reason": f"no {role} process under the supervisor"}, {}
    age_s = next((age for pid, _ppid, age, _args in rows if pid == root), None)
    last: dict = {}
    if age_s is not None:
        started = datetime.fromtimestamp(now.timestamp() - float(age_s), tz=timezone.utc)
        last = {"id": f"fleet pid {root}", "status": "live", "trigger": "fleet role start",
                "createdAt": started.isoformat().replace("+00:00", "Z")}
    # The worker's own long-lived servers (`check_deploy_safety.is_service_child`: the college live re-sim pool) start
    # and die with it, so a restart kills them either way. Counted as jobs they held live-odds-worker HOLD for the
    # worker's whole life (2026-11-08). They are recorded, never counted. Lane ncaab-blowout-off-load.
    as_proc = lambda c: {"pid": c["pid"], "ppid": c["ppid"], "rss_mb": None, "cmdline": str(c["args"]).split()}
    jobs = [as_proc(c) for c in children if not module.is_service_child(c["args"])]
    servers = [as_proc(c) for c in children if module.is_service_child(c["args"])]
    facts = {"worker_pid": root, "worker_age_seconds": age_s}
    if servers:
        facts["service_children"] = [{"pid": s["pid"], "cmdline": " ".join(s["cmdline"])} for s in servers]
    return jobs, facts, last


# SUPERVISOR JOBS (lane down-kills-supervisor-jobs, 2026-12-09; lead from layer2-rail-monitor 11-29). The fleet's
# scheduled jobs (ci-suite, data-backup, the evaluation feeds...) are children of the SUPERVISOR, not of a worker, so
# the process enumeration never shows them. A role TERM leaves them running; a full `down` kills them, and the next
# `up` reruns each killed daily job KILLED_RERUN_DELAY_S after it starts (local_production.run_due_jobs, a475c6761).
# So this is REPORTED, never a HOLD: `down` deliberately does not refuse either (a window batch's down may land inside
# ci-suite by design). Read on the refresh-worker preflight, the claim a `down` is taken under.
SUPERVISOR_JOBS_SERVICE = "refresh-worker"
_SUPERVISOR_JOBS_PY = r"""
import json, os, sys
path = os.path.join(os.path.expanduser(sys.argv[1]), "run", "scheduled_jobs.json")
try:
    state = json.load(open(path, encoding="utf-8")) or {}
except (OSError, ValueError) as exc:
    print(json.dumps({"error": type(exc).__name__})); sys.exit(0)
out = []
for name, row in sorted(state.items()):
    if not isinstance(row, dict) or not row.get("started_at") or row.get("finished_at"):
        continue
    try:
        stat = open("/proc/%d/stat" % int(row.get("pid"))).read()
    except (OSError, TypeError, ValueError):
        continue
    if stat.rsplit(")", 1)[-1].split()[0] == "Z":
        continue
    out.append({"name": name, "pid": row.get("pid"), "started_at": row.get("started_at")})
print(json.dumps({"running": out}))
"""


def read_supervisor_jobs() -> tuple[list[dict] | None, str]:
    """(running supervisor jobs, error). None = unreadable. Never raises."""
    home = os.environ.get("SYNDICATE_LOCAL_HOME") or FLEET_HOME_DEFAULT
    python = os.environ.get("SYNDICATE_FLEET_PYTHON") or FLEET_PYTHON_DEFAULT
    script = f"{python} - {home} <<'SUPERVISOR_JOBS_PY'\n{_SUPERVISOR_JOBS_PY}\nSUPERVISOR_JOBS_PY\n"
    try:
        text = _fleet_shell(script, timeout=60)
        doc = json.loads(text.strip().splitlines()[-1])
    except Exception as exc:  # noqa: BLE001 - a report line is never worth a failed preflight
        return None, f"{type(exc).__name__}: {str(exc)[:120]}"
    if not isinstance(doc, dict):
        return None, "unexpected output"
    if "error" in doc:
        return None, f"scheduled_jobs.json unreadable ({doc['error']})"
    return list(doc.get("running") or []), ""


def supervisor_jobs_line(jobs: list[dict] | None, error: str) -> str:
    if jobs is None:
        return f"supervisor jobs UNREADABLE ({error}) -- read run/scheduled_jobs.json before a `down`"
    if not jobs:
        return "supervisor jobs none running (a `down` kills nothing scheduled)"
    names = ", ".join(f"{j.get('name')} pid {j.get('pid')} since {j.get('started_at')}" for j in jobs)
    return (f"supervisor jobs RUNNING: {names} -- a role TERM leaves them; a `down` kills them and the next `up` "
            "reruns each about 20 min after it starts")


def board_build_verdict(service: str, allow_mid_build: bool, state: tuple[bool | None, dict]) -> tuple[str, int, str] | None:
    """HOLD while a board build is in flight, UNKNOWN when that is unreadable.

    WHY THIS EXISTS. `preflight` reads the PROCESS TABLE, and refresh-worker's
    board build is a THREAD inside the long-lived `run_refresh_worker.py`
    process -- so a build has no child process and the preflight was blind to
    exactly the most expensive thing a deploy can destroy. MEASURED 2026-09-19:
    a CLEAR at 16:04:54Z, a deploy fired on it, and the SIGTERM at ~16:09Z threw
    away a today board that had written its shortlist at 16:05:23Z but not yet
    published. The board then sat 45 minutes stale during a live NCAAF slate,
    which is the complaint the user opened this work with.

    UNREADABLE BLOCKS, deliberately, and the asymmetry is `deploy_drain`'s:
    the cost of a wrong "idle" is a destroyed 23-minute build; the cost of a
    wrong "busy" is a wait. Only the deployer's side is decided here.

    NOT A GATE ON EVERY SERVICE: web and live-odds-worker build no board, so
    this returns None for them and their verdicts are unchanged.
    """
    if str(service or "").strip() != BOARD_BUILD_HOLD_SERVICE:
        return None
    in_flight, facts = state
    if allow_mid_build:
        return None
    window = (" The natural window is the ~4 min after a `BOARD_BUILD_TIMING` line and before the next"
              " `BUILD_SPAN_ENTER`; `check_deploy_safety.py --drain` is the other way, and it is for quiet"
              " windows because it pauses new builds. For a revert or an outage, --allow-mid-build and say"
              " why in deploys.md.")
    if in_flight is None:
        return ("UNKNOWN", EXIT_UNKNOWN,
                "cannot tell whether a board build is in flight ("
                + str(facts.get("reason") or "unknown")
                + "), and an unreadable log is not evidence of a quiet worker" + window)
    if in_flight:
        age = facts.get("build_age_seconds")
        left = facts.get("estimated_seconds_remaining")
        detail = f" started {facts.get('newest_build_start')}"
        if age is not None:
            detail += f", {int(age)}s ago"
        if left is not None:
            detail += f", ~{int(left)}s left of a typical build"
        return ("HOLD", EXIT_HOLD, "a board build is in flight" + detail + "; a deploy throws it away" + window)
    return None


def classify(processes: list[dict]) -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    """Split into (infrastructure, job children, defunct, unidentifiable).

    Infrastructure is the container shell (ppid 0), whatever it started directly
    -- on the workers that is `graceful-shell-command.sh` and the long-lived
    `run_refresh_worker.py` -- and anything whose cmdline names a known
    long-lived server. On web the gunicorn WORKERS are forked from the master
    rather than from the shell, so a purely topological rule marks them as jobs
    and the service can never be deployed. Anything else is work in flight.
    """
    by_pid = {p.get("pid"): p for p in processes if p.get("pid") is not None}
    shell_pids = {p["pid"] for p in by_pid.values() if p.get("ppid") in (0, None)}
    # Fall back to init-parented when no explicit shell is present, so a service
    # without the wrapper still classifies rather than calling everything a job.
    infra_parents = shell_pids or {1}
    infra, jobs, defunct, unknown = [], [], [], []
    for proc in by_pid.values():
        cmdline = " ".join(proc.get("cmdline") or []).strip()
        is_server = any(marker in cmdline for marker in INFRASTRUCTURE_CMDLINE_MARKERS)
        if proc.get("pid") in infra_parents or proc.get("ppid") in infra_parents or is_server:
            infra.append(proc)
        elif cmdline:
            jobs.append(proc)
        elif is_defunct(proc):
            # Already dead, awaiting reap. Reported so it stays visible, but it
            # cannot be "killed by a deploy" and must not block one.
            defunct.append(proc)
        else:
            # Nothing readable at all -- not even a name. Could be live work, so
            # it must not be silently dropped into the clear branch.
            unknown.append(proc)
    return infra, jobs, defunct, unknown


def min_deploy_interval_seconds(service: str) -> int:
    """The spacing this service requires, honouring both env overrides.

    Per-service override wins over the global one, which wins over the table.
    A value that will not parse falls back rather than raising: a preflight that
    dies on a malformed env var teaches people to skip the preflight.
    """
    keys = (
        "SYNDICATE_DEPLOY_MIN_INTERVAL_SECONDS_" + str(service or "").replace("-", "_").upper(),
        "SYNDICATE_DEPLOY_MIN_INTERVAL_SECONDS",
    )
    for name in keys:
        raw = str(os.environ.get(name) or "").strip()
        if raw:
            try:
                return max(0, int(float(raw)))
            except (TypeError, ValueError):
                continue
    return int(DEFAULT_MIN_DEPLOY_INTERVAL_SECONDS.get(service, 0))


def _deploy_restart_moment(deploy: dict) -> str:
    """When this deploy actually restarted the service, best available.

    `finishedAt` is the moment the new instance took over, which is what the
    spacing is measured from. A deploy still in flight has none, so its start is
    used -- it has already restarted the service or is about to, and either way
    firing another now is the "one build cancelled another" failure.
    """
    for field in ("finishedAt", "updatedAt", "createdAt"):
        value = str(deploy.get(field) or "").strip()
        if value:
            return value
    return ""


FLEET = ("web", "refresh-worker", "live-odds-worker")


def is_ancestor(candidate: str, descendant: str) -> bool | None:
    """True when `candidate` is already contained in `descendant`. None if git cannot say."""
    try:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", candidate, descendant],
            cwd=REPO_ROOT, capture_output=True, timeout=30,
        )
        return result.returncode == 0
    except Exception:
        return None


def _main_worktree_root() -> Path:
    """The tree `deploy-guard.py` reads -- see `deploy_claim._main_worktree_root`.

    Same fix, same measurement, 2026-09-03: run from a session worktree this
    wrote its CLEAR receipt into that worktree, while the guard read the primary
    tree and answered `the CLEAR preflight is for <other sha>`. Both locks have
    to land in the tree the guard reads, or fixing only one still blocks.
    """
    import subprocess

    for args in (
        ["git", "rev-parse", "--path-format=absolute", "--git-common-dir"],
        ["git", "rev-parse", "--git-common-dir"],
    ):
        try:
            done = subprocess.run(
                args, cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=15
            )
        except Exception:
            continue
        if done.returncode != 0:
            continue
        raw = (done.stdout or "").strip()
        if not raw:
            continue
        common = Path(raw)
        if not common.is_absolute():
            common = (REPO_ROOT / common).resolve()
        if common.name == ".git" and common.parent.is_dir():
            return common.parent
    return REPO_ROOT


RECEIPT_DIR = _main_worktree_root() / ".syndicate" / "deploy" / "preflight"


def _parse_pairs(values) -> tuple[dict[str, str], list[str]]:
    """`FIELD=VALUE` strings -> ({field: value}, [malformed]). A later pair wins."""
    pairs: dict[str, str] = {}
    bad: list[str] = []
    for raw in values or []:
        text = str(raw or "")
        field, sep, value = text.partition("=")
        field = field.strip()
        if not sep or not field:
            bad.append(text)
            continue
        pairs[field] = value.strip()
    return pairs, bad


def expectation_problem(expect, baseline, baseline_read_at, no_expectation, now):
    """(problem or None, detail) for `NO_EXPECTATION`. Pure: `main()` owns the verdict.

    Rule 1 of this file applies: an unreadable timestamp REFUSES rather than
    passing, because "I could not tell how old the baseline is" is not fresh.
    The waiver is checked first and recorded, never silent.
    """
    expected, bad_expect = _parse_pairs(expect)
    base, bad_base = _parse_pairs(baseline)
    detail = {
        "expect": expected,
        "baseline": base,
        "baseline_read_at": baseline_read_at or None,
        "baseline_age_seconds": None,
        "no_expectation_reason": None,
    }
    waiver = str(no_expectation or "").strip()
    if waiver:
        detail["no_expectation_reason"] = waiver
        return None, detail
    if bad_expect or bad_base:
        return "malformed FIELD=VALUE: " + ", ".join(repr(b) for b in bad_expect + bad_base), detail
    if not expected:
        return "no --expect FIELD=VALUE: state what this deploy should change, as numbers", detail
    if not baseline_read_at:
        return "no --baseline-read-at: say when the baseline was read", detail
    age = _age_seconds(baseline_read_at, now)
    if age is None:
        return f"--baseline-read-at {baseline_read_at!r} is not a readable UTC time", detail
    detail["baseline_age_seconds"] = round(age, 1)
    if age < -EXPECTATION_BASELINE_MAX_FUTURE_SKEW_SECONDS:
        return f"--baseline-read-at is {-age:.0f}s in the future", detail
    if age > EXPECTATION_BASELINE_MAX_AGE_SECONDS:
        return (f"the baseline is {age / 60:.0f} min old (limit "
                f"{EXPECTATION_BASELINE_MAX_AGE_SECONDS // 60} min); re-read it now, in the regime "
                f"this deploy will land in"), detail
    missing = sorted(field for field in expected if field not in base)
    if missing:
        return "no --baseline for predicted field(s): " + ", ".join(missing), detail
    return None, detail


def _write_receipt(args, report, verdict, reason, live_commit) -> None:
    """Persist this verdict so `deploy-guard.py` can gate on it.

    WHY A FILE. The guard runs in a different process, seconds-to-minutes later,
    and cannot see this run's exit code. Before 2026-08-18 it gated on whether
    your session id was the coordinator's; it now gates on whether a preflight
    actually returned CLEAR recently, which is a property of the WORLD rather
    than of who is asking.

    WHY EVERY VERDICT AND NOT ONLY `CLEAR`. Writing only on CLEAR would leave a
    stale CLEAR in place when a later run returns HOLD -- preflight, get CLEAR,
    a sim starts, preflight again and get HOLD, and the guard would still be
    reading the first receipt and let the deploy through. Overwriting on every
    verdict makes the newest reading the one that counts, so a HOLD actively
    REVOKES the CLEAR before it. An unknown must never leave the permissive
    branch standing.

    Never raises: a preflight that cannot write its receipt must still print its
    verdict and return its exit code. The guard treats an absent receipt as
    "not preflighted", which is the safe reading.
    """
    try:
        RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        payload = {
            "service": args.service,
            "verdict": verdict,
            "reason": reason,
            "holder": args.holder or None,
            "target_commit": args.target_commit or None,
            "live_commit": live_commit or None,
            "written_at": time.time(),
            "written_at_iso": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "jobs_in_flight": len(report.get("jobs_in_flight") or []),
            # HOW the evidence was obtained, and how old it was. A CLEAR from a
            # live endpoint read and a CLEAR from a log line are different
            # claims, and without these the receipt cannot be audited after the
            # fact -- which is the only time anyone reads it. `#465`.
            "sample_source": report.get("sample_source"),
            "sample_age_seconds": report.get("sample_age_seconds"),
            # `#563`. On the receipt and not only in the report, so "were we
            # hammering this service" is answerable from the deploy trail
            # afterwards rather than by reconstructing it from the Render API by
            # hand, which is what it took the first time.
            "min_deploy_interval_seconds": report.get("min_deploy_interval_seconds"),
            "seconds_since_last_deploy": (report.get("last_deploy") or {}).get("age_seconds"),
            "allow_rapid": report.get("allow_rapid"),
            # `NO_EXPECTATION`. On the receipt so the stated prediction and the
            # baseline it rests on outlive the session that made them.
            "expectation": report.get("expectation"),
            # todo #784: which *_LIVE_MECHANISMS transition this deploy carries and the receipt that scored it
            # (or the waiver), so a later reader can see what the guard let through.
            "outcome_gate": report.get("outcome_gate"),
            # lane betting-change-windows: what the deployer declared, and any recorded exception.
            "betting_window": report.get("betting_window"),
        }
        (RECEIPT_DIR / f"{args.service}.json").write_text(
            json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--service", required=True, choices=sorted(SERVICE_IDS))
    parser.add_argument("--target-commit", default="", help="commit you intend to deploy; warns if already live")
    parser.add_argument("--reinject-env", action="store_true",
                        help="the target being ALREADY LIVE is deliberate: the code is "
                             "unchanged and an env var needs a deploy to reach the "
                             "running process. Waives ONLY the redundancy HOLD.")
    parser.add_argument("--allow-off-main", action="store_true",
                        help="permit a target commit that is NOT on origin/main. Such a "
                             "deploy cannot compose with another session's -- whichever "
                             "lands second silently reverts the first. Record why in deploys.md.")
    parser.add_argument("--allow-mid-build", action="store_true",
                        help="permit a refresh-worker deploy while a board build is in flight. "
                             "For a revert or an already-broken board; recorded on the receipt.")
    parser.add_argument("--allow-rapid", action="store_true",
                        help="permit a deploy inside this service's minimum spacing. The "
                             "escape hatch is here because a rate limit with no override "
                             "turns an outage into a longer one -- a revert must always be "
                             "able to go out. Record why in deploys.md.")
    parser.add_argument("--expect", action="append", default=[], metavar="FIELD=VALUE",
                        help="what this deploy should make FIELD read (repeatable). Required "
                             "unless --no-expectation; every FIELD needs a --baseline.")
    parser.add_argument("--baseline", action="append", default=[], metavar="FIELD=VALUE",
                        help="what FIELD reads NOW, before deploying (repeatable).")
    parser.add_argument("--baseline-read-at", default="", metavar="UTC",
                        help="when the baseline was read, e.g. 2026-09-15T15:29:24Z. Refused "
                             "past 15 min, the same window as a CLEAR.")
    parser.add_argument("--no-expectation", default="", metavar="REASON",
                        help="waive the expectation check (a revert, an env re-inject). The "
                             "reason is recorded on the receipt; say it in deploys.md too.")
    parser.add_argument("--no-outcome-gate", default="", metavar="REASON",
                        help="waive the outcome gate for a *_LIVE_MECHANISMS change (an urgent "
                             "revert, a league the gate cannot replay yet). Recorded on the receipt; "
                             "say it in deploys.md too.")
    parser.add_argument("--accept-outcome-regression", default="", metavar="REASON",
                        help="load a candidate whose outcome-gate receipt has WORSE cells anyway. "
                             "Recorded on the receipt with the cells it accepts.")
    parser.add_argument("--betting-change", choices=("yes", "no"), default="",
                        help="does this deploy load a live-betting change? yes is refused outside a betting-change "
                             "window (.syndicate/betting_change_windows.md) unless --outside-window")
    parser.add_argument("--outside-window", default="", metavar="REASON",
                        help="a betting change outside a window: revert | risk reduction | broken money path, and why")
    parser.add_argument("--no-full-baseline", default="", metavar="REASON",
                        help="deploy a commit with no green FULL pytest baseline on it (a revert, or a "
                             "CI outage). Recorded on the receipt.")
    parser.add_argument("--max-sample-age-seconds", type=int, default=DEFAULT_MAX_SAMPLE_AGE_SECONDS)
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--holder",
        default=os.environ.get("SYNDICATE_DEPLOY_HOLDER", ""),
        help="your lane/session name. If another holder owns this service's deploy claim, "
             "preflight returns CLAIMED (exit 3) instead of CLEAR.",
    )
    # `--target render` was removed 2026-11-15 (lane render-retirement): production is the
    # fleet, and the user said Render must not be used or needed for anything. `auto` and
    # `fleet` are kept so existing commands still parse; both read the fleet.
    parser.add_argument("--target", choices=("auto", "fleet"), default="auto",
                        help="kept for old commands: production is the local fleet, always.")
    args = parser.parse_args()

    service_id = SERVICE_IDS[args.service]
    now = datetime.now(timezone.utc)
    report: dict = {"service": args.service, "service_id": service_id, "checked_at": now.isoformat(),
                    "platform": "fleet"}

    fleet_role = FLEET_ROLE.get(args.service)
    fleet_error = ""
    # The fleet has no deploy object: "live" is the commit the role LOADED.
    # An unreadable status leaves live_commit empty, which skips the
    # redundancy check and never reads as CLEAR by itself -- the job sample
    # below decides, and it has its own UNKNOWN.
    try:
        fleet_head, status = fleet_status()
    except Exception as exc:  # noqa: BLE001
        fleet_head, status, fleet_error = "", {}, f"{type(exc).__name__}: {exc}"
    live_commit = str((status.get(fleet_role) or {}).get("live_commit") or "") if fleet_role else ""
    report["fleet_head"] = fleet_head[:8] or None
    if fleet_error:
        report["fleet_status_error"] = fleet_error
    report["fleet"] = fleet_live_commits_from(status)
    report["live_commit"] = live_commit[:8]
    report["live_finished_at"] = None

    redundant = False
    if args.target_commit and live_commit:
        contained = is_ancestor(args.target_commit, live_commit)
        report["target_commit"] = args.target_commit[:8]
        report["target_already_live"] = contained
        redundant = contained is True
    # --reinject-env: "already live" is redundant for CODE and NOT for ENV. A
    # restart does not re-inject environment variables; only a deploy does, so
    # "the code is right and the env is stale" is a real state whose minimal fix
    # is a deploy of the SHA already running. Refusing it does not prevent a
    # deploy -- it pushes the operator into deploying `origin/main` instead, which
    # ships every other lane's code as collateral (6,217 lines on 2026-09-09) and
    # makes the post-deploy reading ambiguous. Only THIS branch is waived: jobs in
    # flight, cron runs, unreadable processes, OFF_MAIN, TOO_SOON and a foreign
    # claim are all evaluated before it and still HOLD.
    if redundant and args.reinject_env:
        report["redundancy_waived"] = True
        redundant = False

    # Composition check. `origin/main` is re-read from the local repo, so a stale
    # fetch reads as off-main rather than as on-main: an unknown must not land on
    # the permissive branch, and the remedy (`git fetch origin`) is in the reason.
    off_main = False
    if args.target_commit and not args.allow_off_main:
        on_main = is_ancestor(args.target_commit, "origin/main")
        report["target_on_main"] = on_main
        off_main = on_main is not True

    # SAMPLING ON THE FLEET: web is reloaded by a rolling HUP that kills nothing in
    # flight; each worker is read from ONE `ps` snapshot of its descendants. There
    # is no branch here that turns "cannot see" into "nothing running": an
    # unreadable fleet leaves `sample` empty, and the staleness gate says UNKNOWN.
    sample = parsed = None
    sample_source = "fleet: unread"
    is_cron = args.service in CRON_SERVICES
    fleet_last_deploy: dict = {}
    if is_cron:
        # The old Render crons are supervisor SCHEDULED_JOBS on the fleet, which load
        # code from disk when they fire -- there is nothing here to deploy, and
        # nothing this script can sample. UNKNOWN.
        report["cron_run"] = {"error": "on the fleet this is a local_production.py scheduled job "
                                       "(it loads code at its next run; nothing to deploy)"}
        report["cron_run_in_flight"] = None
        sample_source = "fleet: not applicable to a cron"
    elif fleet_role == "web":
        if fleet_error or not (status.get("web") or {}).get("up"):
            sample_source = "fleet: web role status " + ("unreadable" if fleet_error else "DOWN")
        else:
            sample, parsed = (now.isoformat().replace("+00:00", "Z"), ""), {"processes": []}
            sample_source = "fleet: " + WEB_RELOAD_NOTE
    else:
        try:
            fleet_jobs, fleet_facts, fleet_last_deploy = fleet_role_processes(fleet_role, now)
        except Exception as exc:  # noqa: BLE001 -- unreadable is UNKNOWN below
            fleet_jobs, fleet_facts = None, {"reason": f"{type(exc).__name__}: {exc}"}
        report["fleet_worker"] = fleet_facts
        sample_source = "fleet: ps snapshot of the worker's descendants"
        if fleet_jobs is not None:
            sample = (now.isoformat().replace("+00:00", "Z"), "")
            # Every live descendant of a fleet worker is a job a restart kills:
            # the worker root itself is the only infrastructure, and it is
            # excluded by `_worker_children`.
            parsed = {"processes": [], "process_count": len(fleet_jobs)}
            report["_fleet_jobs"] = fleet_jobs
    age = _age_seconds(sample[0], now) if (sample and parsed) else None
    report["sample_at"] = sample[0] if sample else None
    report["sample_age_seconds"] = round(age, 1) if age is not None else None
    # Which path produced the verdict. Without this the receipt cannot be
    # audited: a CLEAR from a live endpoint read and a CLEAR from a log line are
    # different claims about how the evidence was obtained.
    report["sample_source"] = sample_source

    infra: list[dict] = []
    jobs: list[dict] = []
    defunct: list[dict] = []
    unidentifiable: list[dict] = []
    if parsed:
        infra, jobs, defunct, unidentifiable = classify(parsed.get("processes") or [])
    if "_fleet_jobs" in report:
        jobs = report.pop("_fleet_jobs")
    report["process_count"] = (parsed or {}).get("process_count")
    fmt = lambda p: {
        "pid": p.get("pid"), "ppid": p.get("ppid"), "rss_mb": p.get("rss_mb"),
        "cmdline": " ".join(p.get("cmdline") or []),
    }
    report["infrastructure"] = [fmt(p) for p in infra]
    report["jobs_in_flight"] = [fmt(p) for p in jobs]
    report["defunct"] = [fmt(p) for p in defunct]
    report["unidentifiable"] = [fmt(p) for p in unidentifiable]

    # The board build is a THREAD, so it is invisible to everything above.
    # Read once, recorded on the receipt whatever the verdict, so a deploy that
    # went ahead can be checked against what was in flight when it fired.
    board_build_pair: tuple[bool | None, dict] = (False, {})
    if args.service == BOARD_BUILD_HOLD_SERVICE:
        board_build_pair = read_board_build_state(FLEET_BASE_URL)
    board_build_hold = board_build_verdict(args.service, bool(getattr(args, "allow_mid_build", False)), board_build_pair)
    report["board_build"] = {
        "in_flight": board_build_pair[0],
        "facts": board_build_pair[1],
        "allow_mid_build": bool(getattr(args, "allow_mid_build", False)),
    }
    supervisor_jobs: tuple[list[dict] | None, str] | None = None
    if args.service == SUPERVISOR_JOBS_SERVICE or (laptop_ssh_args() and args.service != "web"):
        supervisor_jobs = read_supervisor_jobs()
        report["supervisor_jobs_running"] = supervisor_jobs[0]
        if supervisor_jobs[1]:
            report["supervisor_jobs_error"] = supervisor_jobs[1]

    # The deploy claim is consulted BEFORE the process checks, because it answers
    # a different question: not "is it safe to deploy now" but "is this yours to
    # deploy at all". A CLEAR lull is worth nothing if a peer is mid-train on the
    # same service -- that is precisely how one build cancelled another.
    claim = None
    try:
        from deploy_claim import active_claim  # noqa: PLC0415 -- optional, must never break preflight

        claim = active_claim(args.service)
    except Exception:  # a missing or broken claim tool must not block a deploy
        claim = None
    foreign_claim = claim if (claim and claim.get("holder") != (args.holder or None)) else None
    report["deploy_claim"] = (
        {"holder": claim.get("holder"), "target_commit": claim.get("target_commit"),
         "acquired_at_iso": claim.get("acquired_at_iso"), "yours": foreign_claim is None}
        if claim else None
    )

    # `#563`. HOW LONG SINCE THIS SERVICE LAST RESTARTED.
    #
    # Computed unconditionally so the numbers reach the report even when the
    # limit is 0 or overridden -- a deploy log that records "spacing not
    # enforced" alongside the actual gap is auditable; one that records nothing
    # cannot answer "were we hammering it" after the fact, which is the question
    # that took a whole evening to answer by hand.
    min_interval = min_deploy_interval_seconds(args.service)
    report["min_deploy_interval_seconds"] = min_interval
    last_deploy: dict = {}
    since_last_deploy: float | None = None
    try:
        # On the fleet: the worker root's start (web: unknown -- a HUP keeps the
        # master, so its age is not the last reload; recorded, not refused).
        last_deploy = fleet_last_deploy
        since_last_deploy = _age_seconds(_deploy_restart_moment(last_deploy), now) if last_deploy else None
    except Exception as exc:  # noqa: BLE001
        report["last_deploy_error"] = f"{type(exc).__name__}: {exc}"
    report["last_deploy"] = (
        {
            "id": last_deploy.get("id"),
            "status": last_deploy.get("status"),
            "commit": str((last_deploy.get("commit") or {}).get("id") or "")[:8] or None,
            "trigger": last_deploy.get("trigger"),
            "restarted_at": _deploy_restart_moment(last_deploy) or None,
            "age_seconds": since_last_deploy,
        }
        if last_deploy else None
    )

    # TOO_SOON ONLY WHEN WE ACTUALLY KNOW, and this is the one place in this file
    # where an unknown is deliberately NOT refused. Rule 1 says unknown must not
    # land on the permissive branch -- it applies to the question this script
    # exists for ("is something running that a deploy would kill"), which is
    # answered from the process sample and still refuses on absence.
    #
    # This is a different question. If the deploys endpoint cannot be read, the
    # process checks below are unaffected and still decide; refusing here as
    # well would mean a status-read blip blocks every deploy including a revert,
    # which is a worse failure than the one being prevented. The unknown is
    # RECORDED (`last_deploy: null`, or `last_deploy_error`) rather than
    # swallowed, so a preflight that could not see the history says so.
    too_soon = (
        min_interval > 0
        and not args.allow_rapid
        and since_last_deploy is not None
        and since_last_deploy < min_interval
    )
    report["too_soon"] = too_soon
    report["allow_rapid"] = bool(args.allow_rapid)

    # THE SAME GATE, ASKED OF THE EVIDENCE THE SERVICE ACTUALLY EMITS. For a
    # cron "I could not tell" is an unreadable run history, not a stale sample;
    # both land on UNKNOWN, because rule 1 does not care which instrument was
    # unavailable.
    expectation_issue, expectation_detail = expectation_problem(
        args.expect, args.baseline, args.baseline_read_at, args.no_expectation, now)
    report["expectation"] = {**expectation_detail, "problem": expectation_issue}

    # THE OUTCOME GATE (todo #784). Only an env re-inject on a fleet role reads it: that is the path every env
    # change takes (drained down/up), and a TERM / reload-web reuses the old env.
    outcome_issue, outcome_detail = None, {}
    if fleet_role and args.reinject_env:
        changes, read_error = [], ""
        try:
            running_mech, derived_mech = fleet_mechanism_values(
                fleet_role, (status.get(fleet_role) or {}).get("pid"))
            changes = mechanism_changes(running_mech, derived_mech)
        except Exception as exc:  # noqa: BLE001 -- unreadable is decided by outcome_gate_problem, never "no change"
            read_error = f"{type(exc).__name__}: {exc}"
        try:
            gate_dir = _outcome_gate_module().receipt_dir(_main_worktree_root())
        except Exception as exc:  # noqa: BLE001
            gate_dir, read_error = Path("."), read_error or f"outcome gate module: {type(exc).__name__}: {exc}"
        outcome_issue, outcome_detail = outcome_gate_problem(
            changes, read_error, True, gate_dir, now.timestamp(),
            args.no_outcome_gate, args.accept_outcome_regression)
    report["outcome_gate"] = {**outcome_detail, "problem": outcome_issue} if outcome_detail else None
    try:
        window_issue, window_detail = betting_window_problem(args.betting_change, args.outside_window,
                                                             datetime.now(timezone.utc))
    except Exception as exc:  # noqa: BLE001 -- an unreadable schedule refuses a declared betting change
        window_issue = (f"betting-change window schedule unreadable ({type(exc).__name__}: {exc})"
                        if args.betting_change == "yes" else None)
        window_detail = {"betting_change": args.betting_change or "undeclared", "error": str(exc)}
    report["betting_window"] = {**window_detail, "problem": window_issue}
    baseline_issue, baseline_detail = full_baseline_problem(args.target_commit or "", args.no_full_baseline)
    report["full_baseline"] = {**baseline_detail, "problem": baseline_issue}

    stale = True if is_cron else (age is None or age > args.max_sample_age_seconds)
    if off_main:
        verdict, code = "OFF_MAIN", EXIT_OFF_MAIN
        on_main = report.get("target_on_main")
        reason = (
            f"{args.target_commit[:8]} is not contained in origin/main"
            + (" (git could not say -- run `git fetch origin`)" if on_main is None else "")
            + ". A SHA off main cannot compose with another session's deploy: whichever "
              "lands second silently reverts the first. Rebase onto origin/main and "
              "deploy a commit that is on it, or pass --allow-off-main and say why in "
              "deploys.md."
        )
    elif foreign_claim:
        verdict, code = "CLAIMED", EXIT_CLAIMED
        reason = (
            f"deploy claim on {args.service} is held by {foreign_claim.get('holder')}"
            + (f" for {str(foreign_claim.get('target_commit'))[:8]}" if foreign_claim.get("target_commit") else "")
            + ". Coordinate with them, or --force the claim if that session is gone."
        )
    elif too_soon:
        # ORDERED BEFORE THE STALE-SAMPLE CHECK, and that ordering is the point
        # rather than an accident. Immediately after a deploy the worker has
        # usually not printed an ALL_PROCESS_MEMORY line yet, so the sample IS
        # stale -- and UNKNOWN would mask TOO_SOON behind a reason that tells the
        # operator to wait for a log line when what they actually need is to wait
        # 22 more minutes. Both refuse, so the gate is unchanged either way; the
        # REASON is what decides what the reader does next, and only one of them
        # is true.
        verdict, code = "TOO_SOON", EXIT_TOO_SOON
        wait_s = max(0, int(min_interval - (since_last_deploy or 0)))
        last = report.get("last_deploy") or {}
        in_flight = str(last.get("status") or "").strip().lower() in {"update_in_progress", "in_progress"}
        reason = (
            (f"a deploy of {args.service} is STILL IN FLIGHT ({last.get('id')}, "
             f"started {since_last_deploy:.0f}s ago). Deploying now cancels it mid-update, "
             f"which restarts the service twice rather than once."
             if in_flight else
             f"{args.service} was deployed {since_last_deploy / 60:.0f} min ago "
             f"({last.get('id')}, {last.get('trigger') or 'unknown trigger'}), "
             f"inside its {min_interval / 60:.0f} min minimum spacing.")
            + f" Wait {wait_s // 60} min {wait_s % 60}s."
            + (" refresh-worker takes ~21 min from boot to its first board publish, so a"
               " deploy inside that window leaves the board frozen and throws away the"
               " build in flight (`#563`)." if args.service == "refresh-worker" else "")
            + " If this is a revert or the board is already broken, --allow-rapid and say"
              " why in deploys.md."
        )
    elif stale:
        verdict, code = "UNKNOWN", EXIT_UNKNOWN
        if is_cron:
            reason = ("cannot read this cron's run history ("
                      + str((report.get("cron_run") or {}).get("error") or "unknown")
                      + "), so whether a run is executing is unknown")
        else:
            reason = ("cannot read the fleet (" + str(report.get("fleet_status_error")
                      or (report.get("fleet_worker") or {}).get("reason") or sample_source)
                      + "), so whether a job is running is unknown")
    elif board_build_hold is not None:
        verdict, code, reason = board_build_hold
    elif laptop_jobs_verdict(args.service, supervisor_jobs) is not None:
        verdict, code, reason = laptop_jobs_verdict(args.service, supervisor_jobs)
    elif jobs:
        verdict, code = "HOLD", EXIT_HOLD
        reason = f"{len(jobs)} job(s) in flight; a deploy kills them"
    elif unidentifiable:
        verdict, code = "UNKNOWN", EXIT_UNKNOWN
        reason = f"{len(unidentifiable)} child process(es) with no readable cmdline"
    elif redundant:
        verdict, code = "HOLD", EXIT_HOLD
        reason = f"{args.target_commit[:8]} is already contained in live {live_commit[:8]} -- the deploy is redundant"
    elif outcome_issue:
        # After every "wait" verdict (a replay never fixes a job in flight), before NO_EXPECTATION: both are fixed
        # by the operator, and this one is the expensive fix, so it is named first.
        verdict, code = "OUTCOME_GATE", EXIT_OUTCOME_GATE
        reason = (outcome_issue
                  + ". The gate replays this season's completed games on both values and scores them against the "
                    "finals (scripts/live_mechanism_outcome_gate.py, run on the fleet). For an urgent revert or a "
                    'league it cannot replay, --no-outcome-gate "<reason>".')
    elif window_issue:
        verdict, code = "OUTSIDE_WINDOW", EXIT_OUTSIDE_WINDOW
        reason = (window_issue + ". Betting changes load only in scheduled windows "
                  "(.syndicate/betting_change_windows.md; user 2026-11-18). Queue it: land it default-off or keep it "
                  "on its branch until the window.")
    elif baseline_issue:
        verdict, code = "NO_FULL_BASELINE", EXIT_NO_FULL_BASELINE
        reason = (baseline_issue + ". A deploy ships ALL of main, so the full pytest baseline must have passed on "
                  "this exact commit: `gh workflow run ci.yml --ref main` (runs on main's head; wait for green), "
                  'or --no-full-baseline "<reason>" for a revert.')
    elif expectation_issue:
        # LAST BEFORE CLEAR, deliberately. Every verdict above means "do not deploy
        # now" for a reason the operator cannot write away; this one is fixed by
        # writing two lines, so it must never mask them.
        verdict, code = "NO_EXPECTATION", EXIT_NO_EXPECTATION
        reason = (expectation_issue
                  + ". Read the baseline now and re-run with --expect FIELD=VALUE "
                    "--baseline FIELD=VALUE --baseline-read-at <UTC>, or pass "
                    '--no-expectation "<reason>" for a revert or an env re-inject.')
    else:
        verdict, code = "CLEAR", EXIT_CLEAR
        reason = ("no cron run in flight" if is_cron else "only infrastructure processes running") + (
            f" ({len(defunct)} defunct child(ren) awaiting reap -- already dead, cannot be killed by a deploy)" if defunct else ""
        ) + (
            "; REDUNDANCY WAIVED by --reinject-env -- same-commit deploy to re-inject env"
            if report.get("redundancy_waived") else ""
        ) + (
            "; EXPECTATION WAIVED: " + str(expectation_detail.get("no_expectation_reason"))
            if expectation_detail.get("no_expectation_reason") else ""
        ) + _outcome_gate_clear_note(outcome_detail) + (
            "; BETTING CHANGE OUTSIDE A WINDOW, EXCEPTION: " + str(window_detail.get("outside_window_reason"))
            if window_detail.get("betting_change") == "yes" and not window_detail.get("in_window")
            and window_detail.get("outside_window_reason") else ""
        )
    report["verdict"] = verdict
    report["reason"] = reason
    _write_receipt(args, report, verdict, reason, live_commit)

    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
        return code

    print(f"service        {args.service}  (FLEET)")
    print(f"live commit    {live_commit[:8] or '?'}   (loaded by the role)   "
          f"fleet HEAD {report.get('fleet_head') or '?'}"
          + (f"   STATUS UNREADABLE: {fleet_error}" if fleet_error else ""))
    # PRINTED ON EVERY RUN, INCLUDING WHEN THE LIMIT IS OFF. A spacing rule that
    # only appears when it fires is one nobody knows the shape of until it blocks
    # them, and "not rate-limited" needs to be a thing a reader can SEE -- two of
    # the three services are at 0 because their cycle is unmeasured, not because
    # they are known to be safe.
    _last = report.get("last_deploy") or {}
    _gap = "unknown" if since_last_deploy is None else f"{since_last_deploy / 60:.0f} min ago"
    if min_interval > 0:
        _limit = f"min spacing {min_interval // 60} min"
        if args.allow_rapid:
            _limit += "  [OVERRIDDEN by --allow-rapid]"
    else:
        _limit = "not rate-limited (no measured cycle for this service)"
    print(f"last deploy    {_gap}"
          + (f"   {_last.get('id')} {_last.get('status') or ''} trigger={_last.get('trigger') or '?'}" if _last else "")
          + f"   {_limit}")
    if claim:
        who = "YOU" if foreign_claim is None else claim.get("holder")
        print(f"deploy claim   held by {who}"
              + (f"   target {str(claim.get('target_commit'))[:8]}" if claim.get("target_commit") else "")
              + (f"   since {claim.get('acquired_at_iso')}" if claim.get("acquired_at_iso") else ""))
    else:
        print("deploy claim   none -- acquire one before deploying "
              "(scripts/deploy_claim.py acquire --service "
              f"{args.service} --holder <you>)")
    if args.target_commit:
        state = {True: "ALREADY LIVE -- redundant", False: "not yet live", None: "git could not say"}[report.get("target_already_live")]
        print(f"target commit  {args.target_commit[:8]}   {state}")
    _exp = report.get("expectation") or {}
    if _exp.get("no_expectation_reason"):
        print("expectation    WAIVED: " + str(_exp["no_expectation_reason"]))
    elif _exp.get("expect"):
        _age_text = "" if _exp.get("baseline_age_seconds") is None else f"   age {_exp['baseline_age_seconds']:.0f}s"
        print(f"baseline       read at {_exp.get('baseline_read_at') or '?'}{_age_text}")
        for _field, _value in _exp["expect"].items():
            _before = (_exp.get("baseline") or {}).get(_field, "<NO BASELINE>")
            print(f"  expect       {_field}: {_before} -> {_value}")
    else:
        print("expectation    NONE -- --expect FIELD=VALUE --baseline FIELD=VALUE --baseline-read-at <UTC>")
    _gate = report.get("outcome_gate") or {}
    if _gate:
        _changed = ", ".join(f"{c['key']} {c['current_hash']}->{c['candidate_hash']}" for c in _gate.get("changes") or [])
        print("outcome gate   " + (f"WAIVED: {_gate['waived']}" if _gate.get("waived") else
                                   f"UNREADABLE: {_gate['read_error']}" if _gate.get("read_error") else
                                   f"changes: {_changed}" if _changed else "no *_LIVE_MECHANISMS change")
              + (f"   PROBLEM: {_gate['problem']}" if _gate.get("problem") else ""))
    # A CRON'S RECEIPT MUST NOT DISPLAY AN INSTRUMENT IT NEVER USED. Printing
    # `sample NONE` for a cron is the exact shape of a FAILED process read --
    # which for every other service means UNKNOWN -- so the line named the wrong
    # evidence for the verdict printed beside it. Say which instrument answered.
    if is_cron:
        _run = (report.get("cron_run") or {}).get("newest_run") or {}
        _err = (report.get("cron_run") or {}).get("error")
        print(f"run history    {report['sample_source']}"
              + (f"   UNREADABLE ({_err})" if _err else
                 f"   newest run {_run.get('id')}"
                 f"   started {_run.get('started_at')}"
                 f"   in_flight={report.get('cron_run_in_flight')}"))
    else:
        print(f"sample         {report['sample_at'] or 'NONE'}"
              + (f"   age {age:.0f}s" if age is not None else ""))

    # D5. Printed on EVERY run, including CLEAR, for the same reason the process
    # enumeration is: the number you need is the one for the service you are NOT
    # deploying. `<-- deploying` marks the target so the other two read as
    # context rather than as instructions.
    print("\ndeployed commit per service:")
    for name in FLEET:
        row = report["fleet"].get(name) or {}
        marker = "  <-- deploying" if SERVICE_IDS.get(args.service) == row.get("service_id") else ""
        if row.get("error"):
            print(f"  {name:18s} UNREADABLE ({row['error']}){marker}")
        else:
            print(f"  {name:18s} {row.get('live_commit') or '?':8s}  "
                  f"finished {row.get('finished_at') or '?'}{marker}")
    # The enumeration is the point. Print it ALWAYS, including on CLEAR --
    # a verdict with no list is what made the original check misleading.
    if is_cron:
        # A cron has no process list, and printing an empty "processes" block
        # under the run-history line above would read as a check that found
        # nothing rather than one that was never applicable to this service.
        print(f"\n{verdict}: {reason}")
        return code
    if supervisor_jobs is not None:
        print("\n" + supervisor_jobs_line(*supervisor_jobs))
    print(f"\nprocesses ({report['process_count']} reported):")
    for label, group in (("infra", infra), ("JOB", jobs), ("defunct", defunct), ("UNKNOWN", unidentifiable)):
        for proc in group:
            cmd = " ".join(proc.get("cmdline") or []) or "<no cmdline>"
            print(f"  [{label:7s}] pid {str(proc.get('pid')):>6s}  ppid {str(proc.get('ppid')):>6s}  "
                  f"rss {str(proc.get('rss_mb')):>8s}  {cmd[:96]}")
    if not (infra or jobs or defunct or unidentifiable):
        print("  <none enumerated>")
    print(f"\n{verdict}: {reason}")
    return code


if __name__ == "__main__":
    sys.exit(main())

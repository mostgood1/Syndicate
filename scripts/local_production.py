"""Run Syndicate PRODUCTION on one machine -- web, refresh-worker,
live-odds-worker and the shared state store -- from the fleet's own config.
Lane `local-production-host` `[2026-09-30]`: all three Render services are
billing-suspended. Since lane `render-config-retirement` `[2026-11-17]` nothing
here reads a Render file: not `render.yaml`, not `<home>/render_env/`.

    py -3 scripts/local_production.py init        # home dir + secrets template
    py -3 scripts/local_production.py doctor      # everything that would stop `up`
    py -3 scripts/local_production.py up          # bootstrap once, then supervise forever
    py -3 scripts/local_production.py status      # pids, /healthz, log tails
    py -3 scripts/local_production.py down        # stop a running `up`
    py -3 scripts/local_production.py env --role refresh-worker   # the derived env, secrets masked
    py -3 scripts/local_production.py backup      # snapshot data root + redis (also a nightly job)
    py -3 scripts/local_production.py ci-run      # the ci-suite cron, in its own checkout (also a job)

Runbook: docs/ai_context/local_production_runbook.md.

HOW THIS DIFFERS FROM scripts/fleet_local.py
--------------------------------------------
`fleet_local.py` is a REHEARSAL harness: replay-only network, no API keys, no
admin token, paper money, a bounded run. That is right for testing code and
wrong for serving production. This tool is the production counterpart:

* Each role's env is built at `up` from three layers, a later one winning:
    1. `scripts/fleet_role_spec.json` -- the keys each role DECLARES (frozen
       2026-11-17 from what render.yaml declared; render.yaml is not read).
    2. `<home>/fleet_env/<role>.json` -- the role's full env snapshot (taken
       from Render once on 2026-10-01, migrated by `fleet_env_snapshot.py`).
       Every declared value is shadowed by it (measured 2026-11-08).
    3. `<home>/local_production.env` -- operator overrides, `ROLE__KEY` for one
       role.
  then the forced keys below. Nothing here restates a run-mode: loop ownership
  (`SYNDICATE_MLB_REFRESH_TICK_OWNER`, `SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP`,
  the intelligence loop on refresh-worker only, ...) is whatever those layers
  say for that role.
* Keys the spec declares without a value (`generate` / `from_web` /
  `sync_false`) and keys no layer declares (venue keys, ANTHROPIC_API_KEY, the
  `*_AUTORUN` switches) come from the snapshot or from `local_production.env`
  -- never from the repo. `init` writes a template listing every such key.
* Real network, real keys, a long-running supervisor that restarts a role that
  exits (Render restarts a crashed worker; so does this).

WHAT IS CHANGED FROM THOSE LAYERS, AND WHY EACH ONE
---------------------------------------------------
Everything not listed is passed through verbatim.

  {data_root}[/...]             -> <home>/data/...   one shared disk (see below)
  {repo_root}[/...]             -> <repo>/...        (the snapshot's old Render
                                   disk paths, /opt/render/project/{data,src},
                                   became these placeholders at migration)
  SYNDICATE_REFRESH_STATE_URL   -> local redis       the keyvalue `fromService`
  ADMIN_TOKEN (fromService/generateValue) -> local_production.env, one value
  SYNDICATE_WEB_PUBLISH_URL     -> REMOVED           see "one shared disk"
  SYNDICATE_BOOTSTRAP_ON_START  -> 0 in the roles    `up` seeds ONCE, first
  PORT                          -> --port
  SYNDICATE_HOSTED=true, SYNDICATE_SERVICE_NAME / _ID, SYNDICATE_INSTANCE_ID,
  SYNDICATE_GIT_COMMIT (`SERVICE_MARKERS`) -- and, since step 3a (2026-11-17),
  NOT the Render-era names (RENDER, RENDER_SERVICE_NAME, ...), which no reader
  consults since step 3b
                                -> set, because the code branches on them:
                                   the request-path compute guard, portfolio
                                   auth (`required` when hosted), disk
                                   compaction, per-service lanes. Without them
                                   the web process quietly behaves like a
                                   developer laptop instead of production.
                                   Readers ask these names only
                                   (`service_identity`).
  SYNDICATE_EXECUTION_MODE / _LIVE_ARMED -> paper, 0
                                   UNLESS `up --allow-live-execution`. Real
                                   money is never armed by a config file alone.
  SYNDICATE_EXECUTION_ENABLED   -> 1 (paper fills, venue settlement, ORDER_PATH)
                                   unless local_production.env says 0.

ONE SHARED DISK
---------------
On Render each service had its OWN 50 GB disk, so workers pushed artifacts to
web over the private network (`SYNDICATE_WEB_PUBLISH_URL` ->
`/api/ops/artifacts/publish`) and pulled web's copies back. On one machine all
three roles read and write the same `SYNDICATE_DATA_ROOT`, so publishing to
ourselves would only re-write files in place over HTTP. With the URL unset the
publisher skips cleanly (`PULL_SKIP_NOT_CONFIGURED` / `SEASON_PULL_SKIP_...`),
which is the correct no-op here. `--publish-loopback` restores it against the
local web if a web-side side effect of publish ever turns out to matter.

STATE STORE
-----------
Production is `SYNDICATE_REFRESH_STATE_BACKEND=keyvalue` with
`SYNDICATE_REQUIRE_HOSTED_STORAGE=true`; with `SYNDICATE_HOSTED=true` the workers REFUSE a
file backend (`assert_refresh_state_backend_ready`). So the default here is a
local Redis, and `up` starts `redis-server` itself (persistent, loopback only)
when one is installed and nothing is listening. `--state file` is the fallback
for a machine with no Redis at all: it clears SYNDICATE_HOSTED and
REQUIRE_HOSTED_STORAGE, which is honest on one shared disk but means the
hosted-only branches above are OFF -- `doctor` says so.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
LOGSTAMP_DIR = REPO_ROOT / "scripts" / "local_logstamp"
# `python scripts/local_production.py` puts scripts/ on sys.path, not the repo
# root, and `down` imports syndicate.features.shared.process_liveness.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
# The fleet's own role spec (declared keys per role). `render.yaml` is NOT read:
# it was the source of this file once, frozen 2026-11-17 (lane
# `render-config-retirement`), and a `render.yaml` push is refused by the guard.
ROLE_SPEC_PATH = REPO_ROOT / "scripts" / "fleet_role_spec.json"
IS_WINDOWS = os.name == "nt"

# Path placeholders in the spec, the snapshot and the local file. Expanded per
# `up` against `--home` and this checkout (`expand_path`).
DATA_ROOT_TOKEN = "{data_root}"
REPO_ROOT_TOKEN = "{repo_root}"
ENV_FILE_NAME = "local_production.env"
# `<home>/fleet_env/<role>.json`: each role's env snapshot (`env_snapshot_path`).
ENV_SNAPSHOT_DIR_NAME = "fleet_env"
PIDFILE_NAME = "supervisor.json"

ROLE_ORDER = ("web", "refresh-worker", "live-odds-worker")
ROLE_SPEC_SOURCES = ("value", "generate", "from_web", "keyvalue", "sync_false")
# Render plan memory: each role's DEFAULT emulated cap (`derive_role_env`), which
# `local_production.env` overrides. `status` prints the cap a role actually runs
# with (`role_running_memory_cap_mb`), not this.
PLAN_MEMORY_MB = {"web": 2048, "refresh-worker": 4096, "live-odds-worker": 2048}

EXECUTION_KEYS = ("SYNDICATE_EXECUTION_MODE", "SYNDICATE_EXECUTION_LIVE_ARMED", "SYNDICATE_EXECUTION_ENABLED")
# PAPER, BUT RUNNING. Mode=paper and armed=0 are what keep money off: a live
# order needs BOTH mode=live and armed=1, and in paper `place_order` never calls
# a venue submitter. ENABLED was forced to 0 here too (copied from
# fleet_local.py, a replay harness that also strips the venue keys), and that
# silenced far more than orders: on 2026-10-02 the fleet's whole life showed
# 431 PORTFOLIO_COMMIT, 0 PORTFOLIO_EXECUTED / PAPER2_EXECUTED, 0
# VENUE_SETTLEMENT, 0 ORDER_PATH -- no paper evidence, no settlement of the
# real venue accounts. So ENABLED defaults to 1; `SYNDICATE_EXECUTION_ENABLED=0`
# in local_production.env still turns the whole tick off.
PAPER_EXECUTION = {"SYNDICATE_EXECUTION_MODE": "paper", "SYNDICATE_EXECUTION_LIVE_ARMED": "0"}
PAPER_EXECUTION_ENABLED_DEFAULT = "1"

# Known dashboard-only keys: read by the code, set on the live services, and
# declared NOWHERE in render.yaml (names from scripts/_fleet_guard.py and the
# env snapshots). `init` lists them in the template so none is forgotten.
DASHBOARD_ONLY_KEYS: dict[str, str] = {
    "ANTHROPIC_API_KEY": "Ask the Syndicate LLM briefings (absent = snapshot-only answers)",
    "CFBD_API_KEY": "NCAAF stats (CollegeFootballData)",
    "KALSHI_API_KEY_ID": "Kalshi venue -- quotes and (only when live-armed) orders",
    "KALSHI_PRIVATE_KEY": "Kalshi RSA key, PEM with literal \\n newlines",
    "POLYMARKET_US_API_KEY_ID": "Polymarket US venue",
    "POLYMARKET_US_PRIVATE_KEY": "Polymarket US signing key",
    "SYNDICATE_EXECUTION_VENUE": "e.g. kalshi,polymarket",
    "SYNDICATE_EXECUTION_MODE": "paper (default) | live -- live ALSO needs `up --allow-live-execution`",
    "SYNDICATE_EXECUTION_LIVE_ARMED": "0 | 1",
    "SYNDICATE_EXECUTION_ENABLED": "0 | 1",
    "SYNDICATE_PORTFOLIO_USERNAME": "portfolio page login (required once SYNDICATE_HOSTED=true)",
    "SYNDICATE_PORTFOLIO_PASSWORD_HASH": "werkzeug hash: python -c \"from werkzeug.security import generate_password_hash as g; print(g('pw'))\"",
}

# Deliberately NOT carried over even when present in the env file: they point at
# Render itself, and a local fleet must not act on production's account.
NEVER_CARRY = ("RENDER_API_KEY",)

# The service markers every role gets (lane `render-config-retirement`, todo #766). Readers
# ask `service_identity.service_marker(<name>)`; there is no Render-era fallback any more
# (step 3b, user "drop the RENDER names too", 2026-11-17). The same names as
# `syndicate/features/shared/service_identity.SERVICE_MARKERS`, pinned by
# `tests/test_service_marker_readers.py`; spelled out rather than imported because
# importing `syndicate` installs its global urllib opener, and the supervisor process must
# not change. Since the 21:53Z 11-17 `up` at `91d865fd5` every role carries only these.
SERVICE_MARKERS: tuple[str, ...] = (
    "SYNDICATE_HOSTED",
    "SYNDICATE_SERVICE_NAME",
    "SYNDICATE_SERVICE_ID",
    "SYNDICATE_INSTANCE_ID",
    "SYNDICATE_GIT_COMMIT",
    "SYNDICATE_EXTERNAL_URL",
    "SYNDICATE_GIT_BRANCH",
)


def read_marker(env: dict[str, str], name: str) -> str | None:
    """`service_identity.service_marker` over a given environ."""
    if name not in SERVICE_MARKERS:
        raise KeyError(name)
    return env.get(name)


# --------------------------------------------------------------------------
# fleet role spec + env snapshot -> per-role env
# --------------------------------------------------------------------------


@dataclass
class RoleEnvKey:
    key: str
    value: str | None  # None = the snapshot or the local file decides
    source: str  # value | generate | from_web | keyvalue | sync_false (ROLE_SPEC_SOURCES)


def load_role_spec(path: Path = ROLE_SPEC_PATH) -> dict[str, list[RoleEnvKey]]:
    """{role: [RoleEnvKey, ...]} from `scripts/fleet_role_spec.json`, in file order.

    It holds what render.yaml declared for each service on 2026-11-17, key for
    key (`tests/test_fleet_role_spec.py`), with the Render disk paths turned
    into `{data_root}` / `{repo_root}`. A malformed spec refuses to start
    rather than run a role on a partial env."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    roles = doc.get("roles") if isinstance(doc, dict) else None
    if not isinstance(roles, dict):
        raise SystemExit(f"{path}: no `roles` object")
    out: dict[str, list[RoleEnvKey]] = {}
    for role in ROLE_ORDER:
        entries = roles.get(role)
        if not isinstance(entries, list) or not entries:
            raise SystemExit(f"{path}: no keys for role {role!r}; expected {list(ROLE_ORDER)}")
        keys: list[RoleEnvKey] = []
        for entry in entries:
            name = str((entry or {}).get("key") or "").strip()
            source = str((entry or {}).get("source") or "")
            if not name or source not in ROLE_SPEC_SOURCES:
                raise SystemExit(f"{path}: bad entry for role {role!r}: key={name!r} source={source!r}")
            if source == "value":
                if "value" not in entry:
                    raise SystemExit(f"{path}: {role} {name} is source=value with no value")
                keys.append(RoleEnvKey(name, str(entry["value"]), source))
            else:
                keys.append(RoleEnvKey(name, None, source))
        out[role] = keys
    return out


def parse_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines; `#` comments; optional surrounding quotes. `\\n` inside a
    double-quoted value becomes a newline (PEM keys)."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            quote = value[0]
            value = value[1:-1]
            if quote == '"':
                value = value.replace("\\n", "\n")
        if key:
            values[key] = value
    return values


def expand_path(value: str, *, data_root: Path) -> str:
    """`{data_root}[/...]` -> the data root, `{repo_root}[/...]` -> this checkout.

    Same rule the Render-era `rewrite_path` applied to `/opt/render/project/
    {data,src}` (exact, or the token plus `/`), so a migrated value expands to
    exactly what its original was rewritten to (`tests/test_fleet_env_snapshot.py`)."""
    if value == DATA_ROOT_TOKEN or value.startswith(DATA_ROOT_TOKEN + "/"):
        tail = value[len(DATA_ROOT_TOKEN):].lstrip("/")
        return str(data_root.joinpath(*tail.split("/")) if tail else data_root)
    if value == REPO_ROOT_TOKEN or value.startswith(REPO_ROOT_TOKEN + "/"):
        tail = value[len(REPO_ROOT_TOKEN):].lstrip("/")
        return str(REPO_ROOT.joinpath(*tail.split("/")) if tail else REPO_ROOT)
    return value


@dataclass
class Settings:
    home: Path
    port: int = 10000
    host: str = "127.0.0.1"
    state: str = "redis"
    redis_url: str = "redis://127.0.0.1:6379/0"
    allow_live_execution: bool = False
    publish_loopback: bool = False

    @property
    def data_root(self) -> Path:
        return self.home / "data"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def run_dir(self) -> Path:
        return self.home / "run"

    @property
    def env_file(self) -> Path:
        return self.home / ENV_FILE_NAME


def env_snapshot_path(settings: "Settings", role: str) -> Path:
    """The fleet's per-role env snapshot, `<home>/fleet_env/<role>.json`.

    Taken from Render ONCE on 2026-10-01 into `render_env/`, and migrated here by
    `scripts/fleet_env_snapshot.py migrate` on 2026-11-17 (lane
    `render-config-retirement`). The fleet's own file: Render is not a recovery
    path for it (the encrypted copy is `fleet_secrets_backup.py`). This launcher
    never opens `render_env/`."""
    return settings.home / ENV_SNAPSHOT_DIR_NAME / f"{role}.json"


def missing_env_snapshots(settings: "Settings", roles: Iterable[str]) -> list[str]:
    return [role for role in roles if not env_snapshot_path(settings, role).is_file()]


def load_env_snapshot(settings: "Settings", role: str) -> dict[str, str]:
    path = env_snapshot_path(settings, role)
    if not path.is_file():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    values = payload.get("values") if isinstance(payload, dict) else None
    return {str(k): ("" if v is None else str(v)) for k, v in (values or {}).items()}


def git_commit() -> str:
    """HEAD of the checkout. A checkout with no `.git` (the laptop's, 2026-12-22: code arrives as an archive, not a
    clone) falls back to `<REPO_ROOT>/.deployed_commit`, written by whoever lays the code down. Without that every role
    started with NO `SYNDICATE_GIT_COMMIT` marker, so preflight could not read what was loaded."""
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=20)
        head = out.stdout.strip()
        if head:
            return head
    except Exception:
        pass
    try:
        text = (REPO_ROOT / ".deployed_commit").read_text(encoding="utf-8").strip().split()[0]
        return text if len(text) == 40 and all(c in "0123456789abcdef" for c in text) else ""
    except Exception:
        return ""


def role_scope_prefix(role: str) -> str:
    """`live-odds-worker` -> `LIVE_ODDS_WORKER__`: the prefix a role-scoped key carries in the local file."""
    return role.upper().replace("-", "_") + "__"


def role_local_view(local: dict[str, str], role: str) -> tuple[dict[str, str], list[str]]:
    """The local file as ONE role sees it: global keys, then that role's `ROLE__KEY` overrides.

    The local file applies every key to every role, so a value that legitimately
    differs per role (live-odds-worker's `SYNDICATE_ACTIVE_SPORTS` carries nba/nhl,
    web's does not) could only live in the imported Render snapshot, which a
    re-import overwrites. `LIVE_ODDS_WORKER__SYNDICATE_ACTIVE_SPORTS=...` pins it
    for that role alone `[2026-10-05, lane local-env-role-scoped-pin]`.

    Another role's scoped key is dropped, never exported under its literal name.
    A prefix that names no role is an ordinary key (so a real env key containing
    `__` keeps working).
    """
    prefixes = {r: role_scope_prefix(r) for r in ROLE_ORDER}
    view: dict[str, str] = {}
    scoped: dict[str, str] = {}
    for key, value in local.items():
        owner = next((r for r, p in prefixes.items() if key.startswith(p) and len(key) > len(p)), None)
        if owner is None:
            view[key] = value
        elif owner == role:
            scoped[key[len(prefixes[owner]):]] = value
    view.update(scoped)
    return view, sorted(scoped)


def derive_role_env(
    role: str,
    spec: dict[str, list[RoleEnvKey]],
    local: dict[str, str],
    settings: Settings,
    *,
    snapshot: dict[str, str] | None = None,
    base_env: dict[str, str] | None = None,
    instance_id: str = "",
) -> tuple[dict[str, str], dict[str, Any]]:
    """Role spec -> env snapshot (`fleet_env/<role>.json`) -> local file -> forced.

    The snapshot layer matters: the declared keys were 166 behind what the
    services ran (learnings.md, FORBIDDEN note on render.yaml), and those
    undeclared keys are where most `*_AUTORUN` switches and all venue
    credentials live."""
    env = dict(os.environ if base_env is None else base_env)
    # A stray neutral marker in the operator's shell must not leak in (one inherited
    # `SYNDICATE_HOSTED` would decide hosted-ness on its own), and stray Render-era
    # names are dropped too: nothing reads them, and a role env should not carry them.
    for name in list(env):
        if name.startswith("RENDER_") or name == "RENDER" or name in SERVICE_MARKERS:
            env.pop(name, None)
    audit: dict[str, Any] = {"rewritten": [], "local": [], "unset": [], "forced": {}, "snapshot": 0}
    snapshot = snapshot or {}
    # Role-scoped `ROLE__KEY` lines resolve to plain keys for this role only, and
    # beat the same key's global line; every layer below sees the resolved view.
    local, audit["role_scoped"] = role_local_view(local, role)

    for item in spec[role]:
        if item.source == "value":
            value = expand_path(item.value or "", data_root=settings.data_root)
            if value != item.value:
                audit["rewritten"].append(item.key)
            env[item.key] = value
        elif item.source == "keyvalue":
            env[item.key] = settings.redis_url
        else:  # generate / from_web / sync_false -> the snapshot or the local file decides
            if item.key in snapshot:
                env[item.key] = expand_path(str(snapshot[item.key]), data_root=settings.data_root)
            elif item.key in local:
                env[item.key] = local[item.key]
                audit["local"].append(item.key)
            else:
                env.pop(item.key, None)
                audit["unset"].append(item.key)

    # The snapshot overrides the spec's declaration: it is what the services
    # actually ran.
    for key, value in snapshot.items():
        if key in NEVER_CARRY or value is None:
            continue
        new = expand_path(str(value), data_root=settings.data_root)
        if env.get(key) != new:
            audit["snapshot"] += 1
        env[key] = new
        if key in audit["unset"]:
            audit["unset"].remove(key)

    # Local file: explicit operator overrides, applied to every role. With no
    # snapshot this is also where undeclared keys come from.
    for key, value in local.items():
        if key in NEVER_CARRY:
            continue
        env[key] = expand_path(value, data_root=settings.data_root)
        if key in audit["unset"]:
            audit["unset"].remove(key)
        if key not in audit["local"]:
            audit["local"].append(key)

    # No cgroup here, so every memory-headroom gate read None and failed CLOSED
    # (chip publish, MLB overview isolation, MLB daily sim -- first native-
    # Windows run, 2026-09-30). Give each role its old Render plan as a ceiling;
    # memory_observability then measures the role's process-tree RSS against
    # it. A default, so local_production.env can still override it.
    if role in PLAN_MEMORY_MB and not str(env.get("SYNDICATE_LOCAL_MEMORY_LIMIT_MB") or "").strip():
        env["SYNDICATE_LOCAL_MEMORY_LIMIT_MB"] = str(PLAN_MEMORY_MB[role])

    forced: dict[str, str] = {
        "SYNDICATE_BOOTSTRAP_ON_START": "0",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "SYNDICATE_LOCAL_PRODUCTION": "1",
        "SYNDICATE_WEB_WORKER_RECYCLE_STAMP": str(settings.run_dir / "web_worker_recycle.stamp"),
    }
    local_web = f"http://127.0.0.1:{settings.port}"
    # Every worker->web URL points at the local web. Until 2026-11-15 an unset
    # key fell back to the retired Render host (live_lens_loop.py
    # _wnba_live_box_base_url); every fallback is the fleet now, and these keep
    # the port in step with `--port`.
    forced["SYNDICATE_INTERNAL_WEB_BASE_URL"] = local_web
    forced["SYNDICATE_WNBA_LIVE_BOX_BASE_URL"] = local_web
    forced["SYNDICATE_BASE_URL"] = local_web
    if not settings.publish_loopback:
        env.pop("SYNDICATE_WEB_PUBLISH_URL", None)
    else:
        forced["SYNDICATE_WEB_PUBLISH_URL"] = local_web
    # The service markers are set in BOTH state modes. Without them web is not
    # `_is_render_web_dyno()`, and then syndicate/app.py starts the intelligence
    # and live-refresh loops on first request WITHOUT reading their flags --
    # duplicating refresh-worker's board build on the same disk.
    # Each marker under its neutral name (steps 3a/3b, user "go ahead with step 3",
    # 2026-11-17), in exactly the cases the Render name was set before; every reader
    # asks these names only (`service_identity`, `tests/test_service_marker_readers.py`).
    markers: dict[str, str] = {
        "SYNDICATE_SERVICE_NAME": f"local-{role}",
        "SYNDICATE_SERVICE_ID": f"local-{role}",
        "SYNDICATE_INSTANCE_ID": instance_id or f"local-{role}-{int(time.time())}",
    }
    commit = git_commit()
    if commit:
        markers["SYNDICATE_GIT_COMMIT"] = commit
    public = local.get("SYNDICATE_PUBLIC_URL", "").strip()
    if public:
        markers["SYNDICATE_EXTERNAL_URL"] = public
    if settings.state == "redis":
        markers["SYNDICATE_HOSTED"] = "true"
    forced.update(markers)
    if settings.state == "redis":
        forced.update(
            {
                "SYNDICATE_REFRESH_STATE_BACKEND": "keyvalue",
                "SYNDICATE_REFRESH_STATE_URL": settings.redis_url,
            }
        )
    else:
        forced["SYNDICATE_REFRESH_STATE_BACKEND"] = "filesystem"
        env.pop("SYNDICATE_REQUIRE_HOSTED_STORAGE", None)
        env.pop("SYNDICATE_REFRESH_STATE_URL", None)
    if role == "web":
        forced["PORT"] = str(settings.port)

    if not settings.allow_live_execution:
        forced.update(PAPER_EXECUTION)
        # Only the operator's own file may turn paper execution off; the
        # snapshot's value is about LIVE money and does not apply here.
        forced["SYNDICATE_EXECUTION_ENABLED"] = (
            str(local.get("SYNDICATE_EXECUTION_ENABLED") or "").strip() or PAPER_EXECUTION_ENABLED_DEFAULT
        )

    for key, value in forced.items():
        if env.get(key) != value:
            audit["forced"][key] = value
        env[key] = value

    existing = env.get("PYTHONPATH") or ""
    front = [str(REPO_ROOT)]
    # Every line a role prints gets its UTC emission time (scripts/local_logstamp):
    # Render stamped lines, a log file does not, and render_logs --local reads these.
    if str(env.get("SYNDICATE_LOCAL_LOG_TIMESTAMPS", "1")).strip() != "0":
        front.insert(0, str(LOGSTAMP_DIR))
    env["PYTHONPATH"] = os.pathsep.join(front + ([existing] if existing else []))
    return env, audit


def money_is_live(env: dict[str, str]) -> bool:
    return (
        str(env.get("SYNDICATE_EXECUTION_MODE") or "").strip().lower() == "live"
        and str(env.get("SYNDICATE_EXECUTION_LIVE_ARMED") or "").strip().lower() in {"1", "true", "yes", "on"}
    )


SECRET_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PRIVATE", "HASH", "URL")


def mask(key: str, value: str) -> str:
    if any(h in key.upper() for h in SECRET_HINTS) and value and not value.startswith(("/", "http://127.", "redis://127.")):
        return f"<set, {len(value)} chars>"
    return value


# --------------------------------------------------------------------------
# role commands
# --------------------------------------------------------------------------


def gunicorn_usable() -> bool:
    # No `shutil.which("gunicorn")`: web is launched as `sys.executable -m
    # gunicorn`, which never needs PATH, and a venv python run without
    # activation (the WSL boot task) has no venv bin/ on PATH -- that check
    # silently fell back to waitress on Linux (first WSL2 run, 2026-10-01).
    if IS_WINDOWS:
        return False
    probe = subprocess.run([sys.executable, "-c", "import gunicorn.util, fcntl"], capture_output=True, timeout=60)
    return probe.returncode == 0


def role_command(role: str, env: dict[str, str], settings: Settings) -> tuple[list[str], str]:
    if role == "web":
        workers = env.get("WEB_CONCURRENCY", "2")
        threads = env.get("GUNICORN_THREADS", "4")
        if gunicorn_usable():
            # The fleet's own start command (every role's command is defined here,
            # never read from a file; it began as render.yaml's startCommand minus
            # the `sh -c` wrapper). It runs from the repo root, so
            # ./gunicorn.conf.py (memory guard, access-log durations) loads.
            return (
                [
                    sys.executable, "-m", "gunicorn", "wsgi:application",
                    "--bind", f"{settings.host}:{settings.port}",
                    "--workers", workers,
                    "--threads", threads,
                    "--timeout", env.get("GUNICORN_TIMEOUT", "60"),
                    "--graceful-timeout", env.get("GUNICORN_GRACEFUL_TIMEOUT", "30"),
                    "--keep-alive", env.get("GUNICORN_KEEPALIVE", "5"),
                    "--access-logfile", "-",
                ],
                "gunicorn",
            )
        # Windows: gunicorn imports fcntl and cannot run. waitress is a
        # production WSGI server (threaded, one process); give it the same
        # number of request slots web had (workers x threads).
        slots = max(4, int(workers or 1) * int(threads or 1))
        return (
            [
                sys.executable, "-m", "waitress",
                f"--host={settings.host}", f"--port={settings.port}",
                f"--threads={slots}", "--channel-timeout=120",
                "wsgi:application",
            ],
            "waitress",
        )
    if role == "refresh-worker":
        return [sys.executable, "scripts/run_refresh_worker.py"], "python"
    if role == "live-odds-worker":
        return [sys.executable, "scripts/run_live_odds_refresh_worker.py"], "python"
    raise ValueError(role)


# --------------------------------------------------------------------------
# redis
# --------------------------------------------------------------------------


def _redis_host_port(url: str) -> tuple[str, int]:
    from urllib.parse import urlparse

    parsed = urlparse(url)
    return parsed.hostname or "127.0.0.1", int(parsed.port or 6379)


def port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def redis_ping(url: str) -> tuple[bool, str]:
    try:
        import redis

        client = redis.Redis.from_url(url, socket_timeout=3, socket_connect_timeout=3)
        client.ping()
        info = client.info("server")
        return True, f"redis {info.get('redis_version', '?')}"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"


def find_redis_server() -> str | None:
    for name in ("redis-server", "memurai", "valkey-server"):
        found = shutil.which(name)
        if found:
            return found
    return None


def start_local_redis(settings: Settings) -> subprocess.Popen | None:
    """Start a persistent, loopback-only redis if nothing answers. Returns the
    process when WE started it (so `up` stops it on exit), else None."""
    ok, _ = redis_ping(settings.redis_url)
    if ok:
        return None
    host, port = _redis_host_port(settings.redis_url)
    if host not in {"127.0.0.1", "localhost"}:
        raise SystemExit(f"redis at {settings.redis_url} does not answer, and it is not local so it cannot be started here.")
    binary = find_redis_server()
    if not binary:
        raise SystemExit(
            "no redis answering at %s and no redis-server/memurai on PATH.\n"
            "  Windows: install Memurai Developer (redis-compatible) or run redis in WSL/Docker,\n"
            "           or rerun with --state file (see the runbook for what that turns off).\n"
            "  Linux:   apt install redis-server" % settings.redis_url
        )
    redis_dir = settings.home / "redis"
    redis_dir.mkdir(parents=True, exist_ok=True)
    log = (settings.logs_dir / "redis.log").open("a", encoding="utf-8")
    proc = subprocess.Popen(
        [
            binary, "--bind", "127.0.0.1", "--port", str(port), "--dir", str(redis_dir),
            "--appendonly", "yes", "--save", "300 10", "--protected-mode", "yes",
        ],
        stdout=log, stderr=subprocess.STDOUT,
    )
    for _ in range(40):
        if redis_ping(settings.redis_url)[0]:
            print(f"  [redis] started pid={proc.pid} dir={redis_dir}", flush=True)
            return proc
        if proc.poll() is not None:
            break
        time.sleep(0.25)
    raise SystemExit(f"redis-server did not come up; see {settings.logs_dir / 'redis.log'}")


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def default_home() -> Path:
    override = os.environ.get("SYNDICATE_LOCAL_HOME", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if IS_WINDOWS:
        # NOT under OneDrive: the data root is tens of GB of churning files.
        base = os.environ.get("LOCALAPPDATA") or str(Path.home())
        return Path(base) / "SyndicateProd"
    return Path.home() / "syndicate-prod"


def settings_from_args(args: argparse.Namespace) -> Settings:
    home = Path(args.home).expanduser().resolve() if args.home else default_home()
    return Settings(
        home=home,
        port=int(args.port),
        host=str(args.host),
        state=str(args.state),
        redis_url=str(args.redis_url),
        allow_live_execution=bool(getattr(args, "allow_live_execution", False)),
        publish_loopback=bool(getattr(args, "publish_loopback", False)),
    )


def template_text(spec: dict[str, list[RoleEnvKey]]) -> str:
    needed: dict[str, set[str]] = {}
    for role, items in spec.items():
        for item in items:
            if item.source in {"generate", "from_web", "sync_false"}:
                needed.setdefault(item.key, set()).add(role)
    lines = [
        "# Syndicate local production -- secrets and dashboard-only settings.",
        "# NEVER commit this file. Read by scripts/local_production.py for every role.",
        "# Blank or commented-out = the key is ABSENT, and absent is not always 'off':",
        "# check the code default before relying on it (CLAUDE.md #284).",
        "",
        "# --- declared in scripts/fleet_role_spec.json without a value ---",
    ]
    for key in sorted(needed):
        roles = ",".join(sorted(needed[key]))
        default = ""
        if key == "ADMIN_TOKEN":
            import secrets

            default = secrets.token_hex(24)
        lines.append(f"# roles: {roles}")
        lines.append(f"{key}={default}" if default else f"# {key}=")
    lines += ["", "# --- read by the code, declared in no spec (also in fleet_env/<role>.json) ---"]
    for key, why in DASHBOARD_ONLY_KEYS.items():
        lines.append(f"# {why}")
        lines.append(f"# {key}=")
    lines += [
        "",
        "# --- local-only ---",
        "# Public URL if you expose the site (cloudflared etc.); becomes SYNDICATE_EXTERNAL_URL.",
        "# SYNDICATE_PUBLIC_URL=https://syndicate.example.com",
        "# cloudflared named-tunnel token: `up` then also runs the tunnel as a role.",
        "# CLOUDFLARED_TUNNEL_TOKEN=",
        "",
    ]
    return "\n".join(lines)


def cmd_init(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    for path in (settings.home, settings.data_root, settings.logs_dir, settings.run_dir):
        path.mkdir(parents=True, exist_ok=True)
    if settings.env_file.exists() and not args.force:
        print(f"kept existing {settings.env_file} (use --force to rewrite the template)")
    else:
        settings.env_file.write_text(template_text(load_role_spec()), encoding="utf-8")
        try:
            os.chmod(settings.env_file, 0o600)
        except OSError:
            pass
        print(f"wrote {settings.env_file} -- fill in the keys you have, then run `doctor`.")
    print(f"home      {settings.home}")
    print(f"data root {settings.data_root}")
    return 0


def checkout_depth_ok(repo_root: Path) -> bool:
    """True when `repo_root_from` (parents[3]) exists for pipeline/*.py (#313)."""
    return len((Path(repo_root) / "pipeline" / "x.py").parents) > 3


def _check(ok: bool, label: str, detail: str = "", *, warn: bool = False) -> bool:
    tag = "OK  " if ok else ("WARN" if warn else "FAIL")
    print(f"  [{tag}] {label}" + (f" -- {detail}" if detail else ""))
    return ok or warn


def cmd_doctor(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    print(f"LOCAL PRODUCTION DOCTOR   home={settings.home}   state={settings.state}")
    ok = True
    ok &= _check(sys.version_info[:2] == (3, 11), "python 3.11 (production has run 3.11.9 since the Render era)",
                 platform.python_version(), warn=sys.version_info[:2] >= (3, 11))
    # `#313`: pipeline/intelligence_state.py does `repo_root_from(__file__)`,
    # which is `parents[3]` -- two levels ABOVE the repo. A checkout at
    # C:\Syndicate raises IndexError on import and web never starts (first
    # native-Windows run, 2026-09-30). On Render it resolves to /opt/render.
    depth_ok = checkout_depth_ok(REPO_ROOT)
    ok &= _check(depth_ok, "checkout depth",
                 str(REPO_ROOT) if depth_ok else
                 f"{REPO_ROOT} is too shallow: web crashes on import (#313). "
                 "Clone at least two directories below the drive root, e.g. C:\\SyndicateProd\\repo\\Syndicate")
    missing = []
    for module in ("flask", "redis", "pandas", "numpy", "onnxruntime", "yaml", "psutil"):
        try:
            __import__(module)
        except Exception:
            missing.append(module)
    web_server = "gunicorn" if gunicorn_usable() else "waitress"
    try:
        __import__(web_server)
    except Exception:
        missing.append(web_server)
    ok &= _check(not missing, "python packages", "missing: " + ", ".join(missing) + "  -> pip install -r requirements.txt psutil waitress pyyaml" if missing else f"web server: {web_server}")

    try:
        spec = load_role_spec()
        _check(True, "role spec parsed", f"{ROLE_SPEC_PATH.name}: " + ", ".join(f"{r}={len(spec[r])} keys" for r in ROLE_ORDER))
    except (Exception, SystemExit) as exc:  # noqa: BLE001
        _check(False, "role spec parsed", str(exc))
        return 1

    local = parse_env_file(settings.env_file)
    imported = {r: load_env_snapshot(settings, r) for r in ROLE_ORDER}
    missing_snapshots = missing_env_snapshots(settings, ROLE_ORDER)
    # FATAL since 2026-11-17: `up` refuses to start without every role's snapshot
    # (see `cmd_up`), because the snapshot is where the venue keys and the
    # `*_AUTORUN` switches live, and absent is not off.
    ok &= _check(not missing_snapshots, f"role env snapshot (<home>/{ENV_SNAPSHOT_DIR_NAME}/<role>.json)",
                 ", ".join(f"{r}={len(imported[r])} keys" for r in ROLE_ORDER) if not missing_snapshots
                 else f"MISSING for {missing_snapshots} -- `up` will refuse. Restore it with "
                      "scripts/fleet_secrets_backup.py restore (runbook: 'Fleet secrets backup'; a backup "
                      "from before 2026-11-17 holds render_env/: run scripts/fleet_env_snapshot.py migrate "
                      "--home <restored dir>), or start with `up --allow-missing-env-snapshot`")
    ok &= _check(settings.env_file.is_file(), "secrets file", str(settings.env_file) if settings.env_file.is_file() else "missing -- run `init`")
    for key, why in (
        ("ADMIN_TOKEN", "ops API, artifact export/publish"),
        ("ODDS_API_KEY", "every odds refresh"),
    ):
        present = bool(local.get(key) or imported["web"].get(key) or any(i.key == key and i.value for i in spec["web"]))
        ok &= _check(present, f"{key}", why if present else f"ABSENT -- {why} will not work")
    for key in ("ANTHROPIC_API_KEY", "KALSHI_API_KEY_ID", "POLYMARKET_US_API_KEY_ID", "CFBD_API_KEY", "SYNDICATE_PORTFOLIO_USERNAME"):
        have = bool(local.get(key) or any(imported[r].get(key) for r in ROLE_ORDER))
        _check(have, key, "set" if have else "absent (feature degrades, not fatal)", warn=True)

    unset: dict[str, list[str]] = {}
    for role in ROLE_ORDER:
        _, audit = derive_role_env(role, spec, local, settings, snapshot=load_env_snapshot(settings, role))
        for key in audit["unset"]:
            unset.setdefault(key, []).append(role)
    if unset:
        print("  [INFO] declared keys with no value in any layer (absent on these roles):")
        for key in sorted(unset):
            print(f"           {key}  ({', '.join(unset[key])})")

    if settings.state == "redis":
        good, detail = redis_ping(settings.redis_url)
        if not good:
            good = find_redis_server() is not None
            detail = "not running, but a server binary is on PATH -- `up` will start it" if good else detail + " and no redis-server/memurai on PATH"
        ok &= _check(good, f"state store {settings.redis_url}", detail)
    else:
        _check(True, "state store: filesystem",
               "SYNDICATE_HOSTED/REQUIRE_HOSTED_STORAGE cleared -> request-path compute guard is warn-only, portfolio auth only if creds set",
               warn=True)

    web_host = settings.host
    ok &= _check(not port_open(web_host if web_host != "0.0.0.0" else "127.0.0.1", settings.port), f"port {settings.port} free",
                 "" if not port_open("127.0.0.1", settings.port) else "something is already listening")

    settings.home.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(settings.home).free / 1e9
    ok &= _check(free_gb >= 60, "disk free at home", f"{free_gb:.0f} GB (Render gave each service 50 GB)", warn=free_gb >= 20)
    try:
        import psutil

        total_gb = psutil.virtual_memory().total / 1e9
        _check(total_gb >= 12, "RAM", f"{total_gb:.1f} GB (Render plans summed to 8 GB; 12+ leaves room for the OS)", warn=True)
    except Exception:
        pass
    if "onedrive" in str(settings.home).lower():
        _check(False, "home is under OneDrive", "move it (SYNDICATE_LOCAL_HOME) -- OneDrive syncing a live data root is unsafe", warn=True)
    if IS_WINDOWS:
        _check(False, "native Windows",
               "WSL2 (Ubuntu) is the supported host: on native Windows os.replace onto an open "
               "file fails intermittently, gunicorn does not run (waitress serves web), and "
               "memory guards read nothing. See the runbook.", warn=True)
        _check(True, "Windows sleep", "disable sleep/Modern Standby on AC power or the workers stall (see runbook)", warn=True)

    data_seeded = (settings.data_root / "mlb_source").exists()
    _check(data_seeded, "data root seeded", str(settings.data_root) if data_seeded else "not yet -- `up` seeds it from the checkout first", warn=True)
    if not settings.allow_live_execution:
        print("  [INFO] money: PAPER (live execution needs `up --allow-live-execution` AND the env file set to live)")
    print()
    print("DOCTOR: " + ("READY" if ok else "NOT READY"))
    return 0 if ok else 1


def cmd_env(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    spec = load_role_spec()
    local = parse_env_file(settings.env_file)
    env, audit = derive_role_env(args.role, spec, local, settings, snapshot=load_env_snapshot(settings, args.role), base_env={})
    for key in sorted(env):
        print(f"{key}={mask(key, env[key]) if not args.unmask else env[key]}")
    print(f"# rewritten paths: {len(audit['rewritten'])}  local: {len(audit['local'])}  unset: {audit['unset']}", file=sys.stderr)
    print(f"# forced: {sorted(audit['forced'])}", file=sys.stderr)
    return 0


def run_bootstrap(settings: Settings, spec: dict[str, list[RoleEnvKey]], local: dict[str, str]) -> int:
    """Seed the shared data root from the checkout ONCE, before any role starts.
    Same script and env Render ran at boot (seed-only: existing files are never
    overwritten), but one pass instead of three racing ones on one disk."""
    env, _ = derive_role_env("refresh-worker", spec, local, settings, snapshot=load_env_snapshot(settings, "refresh-worker"))
    env["SYNDICATE_BOOTSTRAP_ON_START"] = "1"
    settings.data_root.mkdir(parents=True, exist_ok=True)
    (settings.data_root / "reports").mkdir(parents=True, exist_ok=True)
    started = time.time()
    print(f"  [bootstrap] seeding {settings.data_root} from {REPO_ROOT / 'data'} ...", flush=True)
    with (settings.logs_dir / "bootstrap.log").open("a", encoding="utf-8") as log:
        log.write(f"\n==== bootstrap {dt.datetime.now(dt.timezone.utc).isoformat()} ====\n")
        log.flush()
        rc = subprocess.run(
            [sys.executable, "scripts/bootstrap_data_root.py"], cwd=str(REPO_ROOT), env=env, stdout=log, stderr=subprocess.STDOUT
        ).returncode
    print(f"  [bootstrap] rc={rc} in {time.time() - started:.0f}s (log {settings.logs_dir / 'bootstrap.log'})", flush=True)
    return rc


@dataclass
class Supervised:
    name: str
    command: list[str]
    env: dict[str, str]
    log_path: Path
    process: subprocess.Popen | None = None
    started_at: float = 0.0
    restarts: int = 0
    backoff: float = 5.0


@dataclass(frozen=True)
class ScheduledJob:
    name: str
    hour: int  # UTC
    minute: int  # UTC
    argv: tuple[str, ...]  # after sys.executable; "{home}" is replaced with the local home
    weekday: int | None = None  # None = daily; 0 = Monday (Render cron `* * 1`)
    # Repeating job: due whenever its last START is at least this many minutes old (hour/minute are
    # then ignored; the first run is the first tick). Still one process at a time: a running job is
    # never relaunched. `last_run_date` is stamped on every start, so the watchdog's "has not run
    # today" check reads it like a daily job due at hour:minute.
    every_minutes: int | None = None
    # Stagger (default OFF; SYNDICATE_JOB_STAGGER=on in the supervisor env): an interval job is only due once the
    # minute-of-its-period is >= phase_minute, so the hourly jobs stop starting on the same tick after every restart.
    phase_minute: int = 0


# Render cron jobs that were created in the dashboard, not in render.yaml, plus
# the local-only backup. Render crons do not catch up; a laptop can be asleep at
# the scheduled minute, so each job runs ONCE on its UTC day at the first
# supervisor tick at or after its time. Every job gets refresh-worker's env (one
# shared disk, so the local data root IS the one each cron used to publish to).
SCHEDULED_JOBS: tuple[ScheduledJob, ...] = (
    # `sim-input-reports` crn-dafj4ie7bikc738q9ol0, `0 7 * * *` (state_worker.md).
    # Production ran `--publish --verify` from a cron with an EMPTY disk, so it
    # pulled basketball's inputs from web first. Here the inputs are already on
    # the shared disk (`--no-pull`), and publishing onto that disk is a no-op.
    ScheduledJob("sim-input-reports", 7, 0, ("scripts/publish_sim_input_reports.py", "--no-pull")),
    # `ci-suite` crn-dafg4h0u01pc73aavs6g, `0 8 * * *`. Runs in its own checkout
    # with a scrubbed env (`ci-run`) -- never against the fleet's Redis or data.
    ScheduledJob("ci-suite", 8, 0, ("scripts/local_production.py", "--home", "{home}", "ci-run")),
    # `data-backup`: local-only. Render kept the three disks; here the data root
    # is the ONLY copy of everything written since 2026-09-30. `--keep 2`
    # [2026-12-03, user]: 7 hard-linked local snapshots grew the WSL disk until this PC
    # ran out of space (compacted 12-03); the off-disk archive already keeps 2 nights
    # (`--offdisk-keep 2`). The argparse default (7) is unchanged for manual runs.
    ScheduledJob("data-backup", 9, 15, ("scripts/local_production.py", "--home", "{home}", "backup", "--keep", "2")),
    # `mlb-season-artifacts` crn-dafffnn40ujc73b349pg, `0 9 * * 1`. Without
    # `--publish` it builds straight into the data root, which is the disk
    # refresh-worker's `pull_season_artifacts` would have copied them to.
    # DAILY since 2026-12-14 (MLB caretaker, plan row 16): the script still REBUILDS only on Monday unless
    # SYNDICATE_MLB_SEASON_ARTIFACTS_DAILY is on; every other in-season day it is a read-only `generated_at` age
    # alarm (rc 5 when an artifact is over 8 days old). Off-season it exits 0 as before.
    ScheduledJob("mlb-season-artifacts", 9, 0, ("scripts/publish_mlb_season_artifacts.py",)),
    # `model-scorecard` crn-dam0ao942hec73cge0rg, `30 11 * * *` (state_model.md).
    # Production ran `--publish --verify`; `--publish` is an HTTP self-publish
    # onto the disk `write()` already wrote to, so it is dropped here.
    ScheduledJob("model-scorecard", 11, 30, ("scripts/publish_model_scorecard.py", "--verify")),
    # `self-tune-nightly` (plan row 13a, lane product-optimization-program, 2026-12-14): every sport's
    # scripts/self_tune/*_rows.py export, then run.py, REPORT-ONLY (reports/self_tune/nightly/). It promotes only when
    # SYNDICATE_SELF_TUNE_APPLY is on (absent = off), and a betting promotion is still only a kit line for LOAD YES.
    ScheduledJob("self-tune-nightly", 13, 0, ("scripts/self_tune/nightly.py",)),
    # `movement-by-sport` (lane `layer2-freshness-1h`, 2026-10-02, user "go ahead
    # with 1"): per sport, does the MARKET's move since a price was first seen
    # predict the close beyond fair value? Read-only on the quote log; writes
    # reports/intelligence/movement_by_sport/<date>.json. A sport gets its own
    # movement weight only when this reads `momentum`/`reversion` on >= 20 games.
    # 10:30Z: after the night's games are final and after the 09:15 backup.
    ScheduledJob("movement-by-sport", 10, 30, ("scripts/consensus_movement_by_sport.py",)),
    # `ncaab-team-ratings` (lane `intelligence-evidence-coverage`, 2026-10-07,
    # user "build the NCAAB ratings producer"): adjusted O/D/tempo from ESPN box
    # scores into ncaab_source/data/processed/team_ratings_<season>_asof_*.csv,
    # incremental (only new finals are fetched). 10:45Z: after the night's
    # games are final; in the offseason it re-reads a complete season and
    # fetches nothing.
    ScheduledJob("ncaab-team-ratings", 10, 45, ("scripts/build_ncaab_team_ratings.py",)),
    # `nba-totals-calibration` (lane `basketball-scenario-calibration`, user decision 2026-10-15: enable the FINAL
    # Phase 2 NBA config on a passing VALID read): the walk-forward game-total calibration file for today's slate
    # (anchored yesterday) from the regular-season smart sims + recon finals. WRITES NOTHING unless
    # nba_engine_config.json is present and enabled on the NBA processed root -- so this entry is inert until then.
    ScheduledJob("nba-totals-calibration", 11, 5, ("scripts/build_nba_totals_calibration.py",)),
    # `basketball-linescores` (lane `games-rail-full-detail`, user 2026-10-13 "keep the pbp step
    # for the line scores"; added under a USER-APPROVED cross-lane override -- this file is claimed by
    # `basketball-native-live-state` for its rotation-stints entry only): yesterday's NBA + WNBA
    # quarter scores from ESPN's scoreboard (one request per league) into
    # <league>_source/data/processed/linescores_<date>.json, read by the games-rail line score.
    ScheduledJob("basketball-linescores", 10, 35, ("scripts/fetch_basketball_linescores.py",)),
    # `mlb-matchup-splits` + `nfl-defense-vs-position` (lane
    # `intelligence-evidence-coverage`, phase 2, 2026-10-08, user "focus on
    # recency and matchups"): batter vs LHP/RHP / vs team + the full-season
    # batter-game log from the raw Statcast pitches (~21 s, 68 MB), and what
    # each NFL defense allows per position from nflverse pbp + roster. Both
    # write dated files the board's recency/matchup sentence reads.
    ScheduledJob("mlb-matchup-splits", 10, 50, ("scripts/build_mlb_matchup_splits.py",)),
    ScheduledJob("nfl-defense-vs-position", 10, 55, ("scripts/build_nfl_defense_vs_position.py",)),
    # NBA / WNBA: what each team allows to G/F/C per game, one table per
    # (season, phase) -- regular season and playoffs never mixed (~9 s).
    ScheduledJob("basketball-defense-vs-position", 11, 0, ("scripts/build_basketball_defense_vs_position.py",)),
    # NHL this-season team table for explanations ONLY (user 2026-10-08: "advanced
    # data that includes this season"): writes nhl_team_season_to_date_<season>.csv,
    # never a `<stem>_<season>.csv` the sim loaders prefer. Cached payloads: ~3 requests a new game.
    ScheduledJob("nhl-season-to-date", 11, 5, ("scripts/build_nhl_season_to_date.py",)),
    # NHL: what each team allows to opposing forwards / defensemen per game (this
    # season's cached box scores, no fetching); after nhl-season-to-date fills the cache.
    ScheduledJob("nhl-defense-vs-position", 11, 10, ("scripts/build_nhl_defense_vs_position.py",)),
    # NHL player data (plan row 17, 2026-12-14). DEFAULT-OFF: unless SYNDICATE_NHL_PLAYER_DATA_DAILY is truthy each is
    # a read-only file-mtime age alarm (rc 5 when player_game_stats / the current-season log / the newest boxscore cache file
    # > 3 d, the in-season `<stem>_<season>.csv` rate files the sim reads > 7 d, a closed prior-season log missing;
    # July-September exits 0). The switch only re-runs the game-log builder: the cache and the season rate files are
    # refreshed by nhl-season-to-date and the in-season refresh, so production does not need it.
    ScheduledJob("nhl-player-game-logs", 11, 12, ("scripts/nhl_player_data_job.py", "game-logs")),
    ScheduledJob("nhl-boxscore-pbp-cache", 11, 13, ("scripts/nhl_player_data_job.py", "boxscore-pbp")),
    # Soccer per-match player log (ESPN summaries; incremental -- one request per new
    # final): what soccer prop recency / vs-opponent history reads before live boxes.
    ScheduledJob("soccer-player-match-log", 11, 15, ("scripts/build_soccer_player_match_log.py",)),
    # NBA / WNBA multi-season player game log with opponent (ESPN; incremental): the
    # "history vs this team" basketball props read beyond the one-season box history.
    ScheduledJob("basketball-player-game-log", 11, 20, ("scripts/build_basketball_player_game_log.py",)),
    # MLB multi-season player game logs + hand splits (StatsAPI; past seasons kept, the
    # current season re-fetched): "last 10", "vs this team" and "vs LHP/RHP" over years.
    ScheduledJob("mlb-player-game-logs", 11, 25, ("scripts/build_mlb_player_game_logs.py",)),
    # NCAAF weekly recommendation summary (cards / picks fallback, archive, readiness gate):
    # newest projections week x newest book grids, every row carrying the model's skill verdict.
    ScheduledJob("ncaaf-recommendation-summary", 11, 35, ("scripts/build_ncaaf_recommendation_summary.py",)),
    # NBA / WNBA / NCAAB rotation stints from completed games' ESPN play-by-play (lane
    # `basketball-native-live-state`, P2 of docs/ai_context/basketball_live_native_plan.md): dated
    # per-day stints / player intervals / pair minutes / play context, consolidated into the
    # `rotation_stints_history` the smart sim reads. Replaces the vendored `update-rotations-espn-history`
    # step the props refreshes used to subprocess. Incremental (only dates not yet complete are fetched;
    # one ESPN summary per new final). 11:45Z: after the night's games are final.
    # `ncaab-player-priors` (lane `ncaab-native-live-tier`, P4; user decision 2026-10-12: the NCAAB
    # live lens resumes P1's PLAYER engine): per-player box rows for new finals, then a DATED
    # player_priors_<season>_asof_<date>.csv the live re-sim reads. Incremental; in the offseason it
    # re-reads a complete season and fetches nothing. 11:40Z: after the night's finals.
    ScheduledJob("ncaab-player-priors", 11, 40, ("scripts/build_ncaab_player_priors.py",)),
    ScheduledJob("basketball-rotation-stints", 11, 45, ("scripts/build_basketball_rotation_stints.py",)),
    # `nba-signals` (lane `signal-engine-nba`, user 2026-10-13 "yes go ahead with all three"): the dated, as-of
    # matchup-signal table for TODAY's slate (US Central date) from `player_game_log_<season>.csv`, written before
    # tip-off to `nba_source/signals/<season>/<date>.jsonl`. Read by nothing that sizes or ranks yet. 11:50Z: after
    # `basketball-player-game-log` (11:20Z) has appended last night's games.
    ScheduledJob("nba-signals", 11, 50, ("scripts/build_nba_signals.py", "--as-of", "today")),
    # `preserve-forward-inputs` (lane `forward-input-preservation`, user 2026-10-14 "yes set up the quote file copy
    # job"): mirrors each CLOSED day's quote log, filtered to the markets the registered forward tests read, to
    # `research/forward_inputs/<sport>/quotes/` -- a path no retention rule matches -- so the season-long reads (H7, R1,
    # S1F, M1/M2) outlive the 120-day `book_quotes` rule. Read by nothing until a final read runs `--restore`.
    ScheduledJob("preserve-forward-inputs", 12, 5, ("scripts/preserve_forward_inputs.py",)),
    # `kalshi-maker-shadow` (lane `kalshi-maker-shadow-paper`, 2026-10-20): the PAPER-ONLY Kalshi maker
    # (resting-bid) shadow, pre-registered in .syndicate/findings_2026-10-20_kalshi_maker_shadow_preregistration.md.
    # Places NO order (no order module is importable from it; a test pins that). HOURLY because venue_odds keeps
    # only the last 48 points per ticker and game-day markets fill that in ~2h; hourly never exceeded 39.
    # The evaluation takes its pre-registered looks once a day, after the night's results settle.
    ScheduledJob("kalshi-maker-shadow", 0, 0, ("scripts/run_kalshi_maker_shadow.py",), every_minutes=60, phase_minute=3),
    ScheduledJob("kalshi-maker-shadow-eval", 12, 30, ("scripts/evaluate_kalshi_maker_shadow.py",)),
    # `min-ev-tuner-readout` (lane `min-ev-tuner-readout-fleet`, 2026-10-22): the min_ev tuner's daily shadow
    # readout as a dated artifact, reports/intelligence/min_ev_tuner_readout/<date>.json, with no Claude session
    # involved (the app's scheduled-task timer never fired here: 0 automatic runs 10-20..10-22). 13:15Z: after the
    # worker's >= 12:00Z pass. rc 2 = the state is not today's. The watchdog checks the pass itself (min_ev_tuner_watch).
    ScheduledJob("min-ev-tuner-readout", 13, 15, ("scripts/min_ev_tuner_daily_readout.py",)),
    # `live-cell-scorecard` (lane `live-cell-scorecard`, 2026-10-24; coordinator: read-only reporting, no user
    # decision needed): the live + paper Kalshi/Polymarket cell scorecard with game-clustered CIs, three windows,
    # and FLAGS for every cell whose CI90 excludes 0, diffed against the previous night. READ-ONLY on the ledger;
    # writes only reports/intelligence/live_cell_scorecard/<date>.{json,md}. Renices itself to 19. rc 2 = the
    # live ledger document did not read (#658), so no count was written. 13:30Z: after the night's settlement.
    ScheduledJob("live-cell-scorecard", 13, 30, ("scripts/live_cell_scorecard.py", "nightly")),
    # `decision-policy-paper` (lane `decision-policy-paper`, Decision Engine Phase 2, #736, 2026-10-26): decision
    # policy v1 as a PAPER-ONLY track, pre-registered in .syndicate/findings_2026-10-26_decision_policy_v1_
    # preregistration.md. Every 15 min it books from the newest heavy builds' DecisionRecords into its own book
    # (reports/intelligence/decision_policy_paper/); no order module is importable from it (a test pins that).
    # INERT until SYNDICATE_DECISION_POLICY_PAPER=paper is in the env: absent = off, and off writes nothing.
    # Enabling is the user's decision. The nightly pass grades on the Pinnacle close + final scores (13:45Z, after
    # the night's finals) and takes the pre-registered gate looks.
    ScheduledJob("decision-policy-paper", 0, 0, ("scripts/run_decision_policy_paper.py", "book"), every_minutes=15),
    ScheduledJob("decision-policy-paper-nightly", 13, 45, ("scripts/run_decision_policy_paper.py", "nightly")),
    # `kalshi-combo-capture` (lane `kalshi-combo-capture`, #742; E4 Stage 2, #740): a forward, read-only capture of
    # Kalshi combo (MVE) markets holding a same-game pair in a sport we model -- legs, result, volume and last price
    # of TRADED ones (no per-combo trade reads by default) -- swept by settlement time from a watermark, so a missed
    # hour is caught up, not lost. Public unauthenticated GETs only; writes reports/intelligence/kalshi_combo_capture/.
    # INERT until SYNDICATE_KALSHI_COMBO_CAPTURE=on is in the env: absent = off, and off sends no request. The user
    # approved enabling it (2026-10-27); a checkout older than 6872eb2c must never run with the key set.
    ScheduledJob("kalshi-combo-capture", 0, 0, ("scripts/kalshi_combo_capture.py", "run", "--invoker", "supervisor"),
                 every_minutes=60, phase_minute=17),
    # `evaluation-fair-tier` (lane `product-optimization-program`, evaluation owner, 2026-12-04, findings §14; fleet
    # ops asked for a job instead of the Owner Watch panel launching it): live pregame game-line ROI split by the
    # fair tier the board used (Pinnacle anchor vs median consensus), every sport, joined from the decision records.
    # READ-ONLY on the ledger; writes only reports/evaluation/fair_tier_live.json. Renices itself to 19. rc 4 = the
    # live ledger document did not read, nothing written. 13:50Z: after the night's settlement.
    ScheduledJob("evaluation-fair-tier", 13, 50, ("scripts/evaluation_feeds/fair_tier_feed.py",)),
    # `model-scorecard-v2` (lane `product-optimization-program`, evaluation owner, 2026-12-07, findings §15/§19;
    # coordinator design): the SHADOW scorecard graded on the earliest sighting that carries a model number, beside
    # `model-scorecard`. Own state and latest file under reports/model_scorecard/ (`model_scorecard_v2`); no overlay,
    # no optimizer, no publish; nothing reads it. Renices itself to 19. Trial 12-07: 243 MB peak, 39 s for NCAAF on
    # 3 board dates. 12:30Z: after the live scorecard's 11:30Z run, so the two never grade at once.
    ScheduledJob("model-scorecard-v2", 12, 30, ("scripts/publish_model_scorecard_v2.py",)),
    # `nfl-qb-status` (lane `nfl-qb-change-adj`, football owner, 2026-12-08; pre-registration
    # .syndicate/findings_2026-12-08_nfl_qb_change_prereg.md): every 30 min, the announced (ESPN depth chart, past
    # Out/Doubtful) vs usual (nflverse pbp) starting QB for every NFL game not yet kicked off, appended to
    # nfl_source/qb_status_<date>.json with E0 and E0_adj = E0 + 2.86 x. RECORD-ONLY: nothing served or bet reads it.
    # INERT until SYNDICATE_NFL_QB_CHANGE_ADJ=shadow is in the env: absent = off, and off sends no request. ~5 ESPN
    # GETs + 2 per team on a game day; reads the 68 MB pbp once per run (~20 s).
    ScheduledJob("nfl-qb-status", 0, 0, ("scripts/capture_nfl_qb_status.py",), every_minutes=30, phase_minute=7),
    # `kalshi-lip-pilot` (lane portfolio-monitor, F24; user 2026-12-14 "go on the portfolio S8"): the Kalshi
    # liquidity-reward maker pilot, syndicate/features/shared/kalshi_lip_pilot.py. INERT unless
    # SYNDICATE_KALSHI_LIP_PILOT is `shadow` (public GETs, places nothing) or `live` (post-only bids, $500 ceiling,
    # only while live + armed + no kill switch). Each start loops a tick a minute for 58 min. `live` is a betting
    # change: a betting-change window and the user's LOAD YES.
    ScheduledJob("kalshi-lip-pilot", 0, 0, ("scripts/run_kalshi_lip_pilot.py",), every_minutes=60),
    # `cell-grades` (lane `product-optimization-program`, evaluation owner; user 2026-12-08 05:35Z "Yes do it" to the
    # shared per-cell grade, docs/ai_context/unified_cell_grade_design.md): SHADOW. Reads the scorecard, registry,
    # tournament, cheat-sheet scorecard and slip record already published and writes
    # evaluation/cell_grades/cell_grades_latest.json|.md; re-grades nothing; nothing reads it. Trial 12-08: 30 MB,
    # 0.3 s. 12:45Z: after the scorecard (11:30Z) and v2 (12:30Z).
    # `strict-live-cells` (same lane, 2026-12-08; coordinator from the NHL owner: a live cell is PROVEN only on a
    # strict read): grades live full-game h2h/spreads/totals and the rail's green/probation rules on the ledgers with
    # rows whose game state is newer than the quote dropped; writes evaluation/cell_grades/strict_live_cells.json,
    # which `cell-grades` reads. Read-only. Trial 12-08: 176 MB, 126 s for 19 days x 6 sports. 12:15Z: before it.
    ScheduledJob("strict-live-cells", 12, 15, ("scripts/evaluation_feeds/strict_live_cells.py",)),
    # `price-ev-calibration` (same lane, 2026-12-08; decision engine: the paper-first live gate reads it as a re-arm
    # VETO -- an overstated cell stays paper). Claimed vs realised price-shopping EV per venue|sport|family|phase from
    # the execution ledger; writes evaluation/price_ev_calibration/. Read-only. 12:20Z.
    ScheduledJob("price-ev-calibration", 12, 20, ("scripts/evaluation_feeds/price_ev_calibration.py",)),
    # `onesided-fair` (evaluation owner, product-optimization-program, 2026-12-09): one-sided prop fair
    # (book_margin_model) vs real outcomes per sport|market|fair band, the scorecard's own grader; grades each kickoff
    # date once into evaluation/onesided_fair/graded/. Read-only, nothing consumes it yet. Seeded by hand 12-09 01:13Z
    # (28/28 dates, ~6 min at nice 19); nightly it grades 1 date. 12:25Z: after price-ev, before cell-grades.
    ScheduledJob("onesided-fair", 12, 25, ("scripts/evaluation_feeds/onesided_fair_calibration.py",)),
    ScheduledJob("cell-grades", 12, 45, ("scripts/publish_cell_grades.py",)),
)


def job_stagger_on(env: dict[str, str] | None = None) -> bool:
    """`SYNDICATE_JOB_STAGGER=on` in the supervisor env turns on `ScheduledJob.phase_minute`. Absent = off."""
    return str((env if env is not None else os.environ).get("SYNDICATE_JOB_STAGGER") or "").strip().lower() in {"1", "true", "yes", "on"}


def job_is_due(
    job: ScheduledJob, now: dt.datetime, last_run_date: str | None, last_started_at: str | None = None,
    stagger: bool = False,
) -> bool:
    if job.every_minutes:
        if stagger and job.phase_minute and (now.minute % job.every_minutes) < job.phase_minute:
            return False
        try:
            started = dt.datetime.fromisoformat(str(last_started_at))
        except (TypeError, ValueError):
            return True
        if started.tzinfo is None:
            started = started.replace(tzinfo=dt.timezone.utc)
        return (now - started).total_seconds() >= job.every_minutes * 60
    if last_run_date == now.date().isoformat():
        return False
    if job.weekday is not None and now.weekday() != job.weekday:
        return False
    return (now.hour, now.minute) >= (job.hour, job.minute)


KILLED_RERUN_DELAY_S = 20 * 60


def _job_pid_alive(pid: Any) -> bool:
    from syndicate.features.shared.process_liveness import pid_is_alive

    try:
        return bool(pid) and pid_is_alive(int(pid), zombie_is_dead=True)
    except (TypeError, ValueError):
        return False


def running_supervisor_jobs(settings: "Settings") -> list[dict[str, Any]]:
    """Scheduled jobs whose recorded pid is still alive (started, not finished).

    Lane `down-kills-supervisor-jobs` (2026-12-02): `down` takes the supervisor's
    jobs with it, and before this nothing looked. The 11-29 08:23Z down/up killed
    that day's ci-suite (`finished_at` None), and data-backup (09:15-~09:39Z daily,
    the data root's only copy) is exposed the same way. A zombie counts as finished.
    """
    try:
        state = json.loads((settings.run_dir / "scheduled_jobs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for name, row in sorted((state or {}).items()):
        if not isinstance(row, dict) or not row.get("started_at") or row.get("finished_at"):
            continue
        if _job_pid_alive(row.get("pid")):
            out.append({"name": name, "pid": row.get("pid"), "started_at": row.get("started_at")})
    return out


def run_due_jobs(
    settings: "Settings",
    env: dict[str, str],
    running: dict[str, subprocess.Popen],
    *,
    now: dt.datetime | None = None,
    jobs: Sequence[ScheduledJob] = SCHEDULED_JOBS,
) -> None:
    state_path = settings.run_dir / "scheduled_jobs.json"
    try:
        state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    except ValueError:
        state = {}
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.date().isoformat()
    for job in jobs:
        name = job.name
        proc = running.get(name)
        if proc is not None:
            if proc.poll() is None:
                continue
            print(f"  [job:{name}] finished rc={proc.returncode}", flush=True)
            fleet_event("job_finish", job=name, rc=proc.returncode, pid=proc.pid)
            state.setdefault(name, {})["last_rc"] = proc.returncode
            state[name]["finished_at"] = now.isoformat()
            running.pop(name, None)
        row = state.get(name, {})
        # KILLED MID-RUN by an earlier supervisor (`down`, a crash): started, never
        # finished, and its pid is gone. Before 2026-12-02 its `last_run_date` kept
        # it from running again that UTC day (the 11-29 ci-suite). Clear the date so
        # a daily or weekly job is due again; an interval job already reruns on its
        # `started_at`. An orphan still running it is left alone (no second copy).
        # Lane `down-kills-supervisor-jobs`.
        if name not in running and row.get("started_at") and not row.get("finished_at"):
            if _job_pid_alive(row.get("pid")):
                continue
            # No recorded pid = cannot tell it was killed: keep the old skip.
            if not job.every_minutes and row.get("pid") and not row.get("killed_at"):
                # Rerun KILLED_RERUN_DELAY after this supervisor first sees it, not at
                # once: a fresh `up` is mid cold board build, and ci-suite peaks ~3 GB.
                rerun_after = now + dt.timedelta(seconds=KILLED_RERUN_DELAY_S)
                print(f"  [job:{name}] was killed mid-run (started {row.get('started_at')}, "
                      f"pid {row.get('pid')} gone) -- due again after {rerun_after.isoformat()}", flush=True)
                fleet_event("job_killed", job=name, started_at=row.get("started_at"), pid=row.get("pid"),
                            rerun_after=rerun_after.isoformat())
                row = dict(row, last_run_date=None, killed_at=now.isoformat(), rerun_after=rerun_after.isoformat())
                state[name] = row
            if row.get("rerun_after"):
                try:
                    if now < dt.datetime.fromisoformat(str(row["rerun_after"])):
                        continue
                except ValueError:
                    pass
        if not job_is_due(job, now, row.get("last_run_date"), row.get("started_at"), stagger=job_stagger_on({**os.environ, **parse_env_file(settings.env_file)})):
            continue
        argv = [part.replace("{home}", str(settings.home)) for part in job.argv]
        log_path = settings.logs_dir / f"job-{name}.log"
        rotate_log(log_path)
        handle = log_path.open("a", encoding="utf-8", errors="replace")
        handle.write(f"\n==== {name} {now.isoformat()} ====\n")
        handle.flush()
        running[name] = subprocess.Popen([sys.executable, *argv], cwd=str(REPO_ROOT), env=env, stdout=handle, stderr=subprocess.STDOUT)
        state[name] = {"last_run_date": today, "started_at": now.isoformat(), "pid": running[name].pid}
        print(f"  [job:{name}] started pid={running[name].pid} log={log_path}", flush=True)
        fleet_event("job_start", job=name, pid=running[name].pid)
    state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")


def _spawn(item: Supervised) -> None:
    item.log_path.parent.mkdir(parents=True, exist_ok=True)
    rotate_log(item.log_path)
    handle = item.log_path.open("a", encoding="utf-8", errors="replace")
    handle.write(f"\n==== start {dt.datetime.now(dt.timezone.utc).isoformat()} restarts={item.restarts} cmd={' '.join(item.command)} ====\n")
    handle.flush()
    kwargs: dict[str, Any] = {}
    if IS_WINDOWS:
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    item.process = subprocess.Popen(item.command, cwd=str(REPO_ROOT), env=item.env, stdout=handle, stderr=subprocess.STDOUT, **kwargs)
    item.started_at = time.time()
    print(f"  [{item.name}] pid={item.process.pid} log={item.log_path}", flush=True)
    fleet_event("role_start", role=item.name, pid=item.process.pid, restarts=item.restarts,
                instance_id=(item.env or {}).get("SYNDICATE_INSTANCE_ID"))


def rotate_log(path: Path, max_bytes: int = 200 * 1024 * 1024, keep: int = 5) -> None:
    try:
        if not path.is_file() or path.stat().st_size < max_bytes:
            return
        for index in range(keep - 1, 0, -1):
            older = path.with_name(f"{path.name}.{index}")
            if older.exists():
                older.replace(path.with_name(f"{path.name}.{index + 1}"))
        path.replace(path.with_name(f"{path.name}.1"))
    except OSError:
        pass


def rotate_running_log(path: Path, max_bytes: int = 200 * 1024 * 1024, keep: int = 5) -> bool:
    """Rotate a log a LIVE role is still appending to (copy, then truncate).

    `rotate_log` renames, which only works at spawn: a running role keeps its
    handle on the renamed file. refresh-worker does not exit on its own, so its
    log grew 108 MB in 3.5 h with nothing ever rotating it (2026-10-01). The
    roles' handles are opened in append mode, so after the truncate their next
    write lands at the new end of file. Lines written between the copy and the
    truncate are lost -- a few lines once per 200 MB."""
    try:
        if not path.is_file() or path.stat().st_size < max_bytes:
            return False
        for index in range(keep - 1, 0, -1):
            older = path.with_name(f"{path.name}.{index}")
            if older.exists():
                older.replace(path.with_name(f"{path.name}.{index + 1}"))
        shutil.copyfile(path, path.with_name(f"{path.name}.1"))
        with path.open("r+b") as handle:
            handle.truncate(0)
        return True
    except OSError:
        return False


def ensure_redis_durable(url: str) -> str:
    """Turn on AOF on an ALREADY-RUNNING redis that `up` did not start.

    `start_local_redis` starts its own redis with `--appendonly yes`, but on the
    WSL host apt's systemd redis-server answers first, so `up` reuses it with the
    distro defaults: appendonly=no, RDB `save 3600 1 300 100 60 10000`
    (measured 2026-10-01) -- a crash could drop up to an hour of state. Render
    keyvalue is persistent. CONFIG REWRITE makes it survive a redis restart; if
    the config file is not writable the change still holds until then."""
    try:
        import redis

        client = redis.Redis.from_url(url, socket_timeout=5, socket_connect_timeout=5)
        current = str(client.config_get("appendonly").get("appendonly", "")).lower()
        if current == "yes":
            return "aof=already-on"
        client.config_set("appendonly", "yes")
        try:
            client.config_rewrite()
            return "aof=enabled+persisted"
        except Exception as exc:  # noqa: BLE001
            return f"aof=enabled (runtime only; CONFIG REWRITE failed: {type(exc).__name__})"
    except Exception as exc:  # noqa: BLE001
        return f"aof=unknown ({type(exc).__name__}: {exc})"


def _terminate(process: subprocess.Popen | None, timeout: float = 30.0) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        if IS_WINDOWS:
            process.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
        else:
            os.killpg(process.pid, signal.SIGTERM)
    except Exception:
        try:
            process.terminate()
        except Exception:
            pass
    try:
        process.wait(timeout=timeout)
    except Exception:
        try:
            if IS_WINDOWS:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
            else:
                os.killpg(process.pid, signal.SIGKILL)
        except Exception:
            process.kill()


def wait_healthy(settings: Settings, timeout: float) -> bool:
    deadline = time.time() + timeout
    url = f"http://127.0.0.1:{settings.port}/healthz"
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as response:
                if response.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(2)
    return False


def cmd_up(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    for path in (settings.home, settings.data_root, settings.logs_dir, settings.run_dir):
        path.mkdir(parents=True, exist_ok=True)
    pidfile = settings.run_dir / PIDFILE_NAME
    if pidfile.is_file():
        try:
            prior = json.loads(pidfile.read_text(encoding="utf-8"))
            import psutil

            if psutil.pid_exists(int(prior.get("supervisor_pid") or 0)):
                raise SystemExit(f"already running (supervisor pid {prior['supervisor_pid']}). `down` first.")
        except (ValueError, ImportError):
            pass

    spec = load_role_spec()
    local = parse_env_file(settings.env_file)
    if not settings.env_file.is_file():
        raise SystemExit(f"no {settings.env_file}. Run `init` first.")
    roles = [r for r in ROLE_ORDER if r in args.roles]
    # FAIL CLOSED ON A MISSING SNAPSHOT `[2026-11-17, lane render-config-retirement]`.
    # The snapshot holds the venue keys and most `*_AUTORUN` switches; a role
    # started without it runs with them ABSENT, and absent is not off. Until this
    # lane a missing file was a doctor WARN and `up` ran spec-only. A loud refusal
    # beats a quiet fleet that trades differently.
    missing = missing_env_snapshots(settings, roles)
    if missing and not getattr(args, "allow_missing_env_snapshot", False):
        raise SystemExit(
            f"no env snapshot for {missing} under {settings.home / ENV_SNAPSHOT_DIR_NAME}. Restore it "
            "(runbook 'Fleet secrets backup'; a pre-2026-11-17 backup holds render_env/: run "
            "scripts/fleet_env_snapshot.py migrate --home <dir>), or pass --allow-missing-env-snapshot "
            "to start those roles from the spec and local_production.env alone.")

    live_money = settings.allow_live_execution and any(
        money_is_live({**load_env_snapshot(settings, r), **local}) for r in roles
    )
    print(f"LOCAL PRODUCTION UP   home={settings.home}   state={settings.state}   port={settings.port}   commit={git_commit()[:12]}")
    print(f"  money: {'LIVE -- real orders can be placed' if live_money else 'paper'}", flush=True)
    set_fleet_events_path(settings.logs_dir / FLEET_EVENTS_LOG)
    fleet_event("up", commit=git_commit()[:12], money="live" if live_money else "paper", roles=list(roles),
                state=settings.state, env_sha16=_file_sha16(settings.env_file))

    redis_proc = start_local_redis(settings) if settings.state == "redis" else None
    if redis_proc is not None:
        fleet_event("redis_start", pid=redis_proc.pid)
    if settings.state == "redis":
        print(f"  [redis] {ensure_redis_durable(settings.redis_url)}", flush=True)

    if not args.skip_bootstrap:
        rc = run_bootstrap(settings, spec, local)
        if rc != 0:
            print("  [bootstrap] non-zero exit -- continuing; roles read whatever is present (see log)", flush=True)

    boot = int(time.time())
    items: list[Supervised] = []
    for role in roles:
        env, audit = derive_role_env(role, spec, local, settings, snapshot=load_env_snapshot(settings, role), instance_id=f"local-{role}-{boot}")
        command, server = role_command(role, env, settings)
        if role == "web" and server == "waitress":
            print("  [web] waitress (gunicorn cannot run on Windows). Same app, one process, threaded.", flush=True)
        if audit["unset"]:
            print(f"  [{role}] {len(audit['unset'])} declared key(s) with no value in any layer: {', '.join(audit['unset'])}", flush=True)
        items.append(Supervised(role, command, env, settings.logs_dir / f"{role}.log"))
    token = local.get("CLOUDFLARED_TUNNEL_TOKEN", "").strip()
    if token and not args.no_tunnel and shutil.which("cloudflared"):
        tunnel_env = dict(os.environ)
        tunnel_env["TUNNEL_TOKEN"] = token
        items.append(Supervised("tunnel", ["cloudflared", "tunnel", "--no-autoupdate", "run"], tunnel_env, settings.logs_dir / "tunnel.log"))

    stopping = {"flag": False}

    def _stop(*_: Any) -> None:
        stopping["flag"] = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)
    if IS_WINDOWS and hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _stop)  # type: ignore[attr-defined]

    def _write_pidfile() -> None:
        pidfile.write_text(
            json.dumps(
                {
                    "supervisor_pid": os.getpid(),
                    "started_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "port": settings.port,
                    "state": settings.state,
                    "roles": {i.name: (i.process.pid if i.process else None) for i in items},
                    "restarts": {i.name: i.restarts for i in items},
                    "redis_pid": redis_proc.pid if redis_proc else None,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    jobs: dict[str, subprocess.Popen] = {}
    try:
        # web first, workers after it answers: the workers' first tick reads
        # state web may still be seeding, and a worker publish/pull against a
        # dead web only produces noise.
        for item in items:
            _spawn(item)
            if item.name == "web":
                healthy = wait_healthy(settings, timeout=float(args.web_start_timeout))
                print(f"  [web] /healthz {'200' if healthy else 'NOT answering yet -- starting workers anyway'}", flush=True)
        _write_pidfile()
        job_env = next((i.env for i in items if i.name == "refresh-worker"), None)
        stop_file = settings.run_dir / "stop"
        stop_file.unlink(missing_ok=True)
        last_rotation_check = 0.0
        last_pressure: dict[str, Any] | None = None
        last_pressure_at = 0.0
        while not stopping["flag"]:
            if stop_file.exists():
                stop_file.unlink(missing_ok=True)
                break
            if time.time() - last_rotation_check >= 60:
                last_rotation_check = time.time()
                try:
                    pressure = read_host_pressure()
                    line = host_pressure_line(last_pressure, pressure, time.time() - last_pressure_at,
                                              _mem_available_note())
                    if line:
                        print(f"  [host] {line}", flush=True)
                    if pressure:
                        last_pressure, last_pressure_at = pressure, time.time()
                except Exception as exc:  # noqa: BLE001 - an instrument must never stop the supervisor
                    print(f"  [host] HOST_PRESSURE_FAILED {type(exc).__name__}", flush=True)
                for item in items:
                    if rotate_running_log(item.log_path):
                        print(f"  [{item.name}] log rotated (copy+truncate) at 200 MB", flush=True)
            if job_env is not None and not args.no_jobs:
                try:
                    run_due_jobs(settings, job_env, jobs)
                except Exception as exc:  # noqa: BLE001
                    print(f"  [jobs] {type(exc).__name__}: {exc}", flush=True)
            for item in items:
                if item.process is not None and item.process.poll() is None:
                    continue
                code = item.process.poll() if item.process else None
                ran = time.time() - item.started_at
                # A role that stayed up 10+ minutes gets a fresh backoff; one
                # that crash-loops backs off to 5 minutes rather than burning
                # CPU (and API quota) on restarts.
                item.backoff = 5.0 if ran > 600 else min(item.backoff * 2, 300.0)
                print(f"  [{item.name}] exited code={code} after {ran:.0f}s -- restarting in {item.backoff:.0f}s", flush=True)
                verdict = note_role_exit(settings, local, item.name, code, ran)
                fleet_event("role_exit", role=item.name, code=code, signal=_signal_name(code) if code is not None else None,
                            ran_s=round(ran), backoff_s=item.backoff,
                            claim=(verdict.split()[0] if verdict else None))
                if verdict:
                    print(f"  [{item.name}] {verdict}", flush=True)
                deadline = time.time() + item.backoff
                while time.time() < deadline and not stopping["flag"]:
                    time.sleep(1)
                if stopping["flag"]:
                    break
                item.restarts += 1
                if item.name in ROLE_ORDER:
                    item.env["SYNDICATE_INSTANCE_ID"] = f"local-{item.name}-{int(time.time())}"
                _spawn(item)
                _write_pidfile()
            time.sleep(2)
    finally:
        print("  stopping roles ...", flush=True)
        fleet_event("down_begin", reason="signal" if stopping["flag"] else "stop_file_or_error")
        for proc in jobs.values():
            _terminate(proc)
        for item in reversed(items):
            _terminate(item.process)
        if redis_proc is not None:
            _terminate(redis_proc, timeout=15)
        pidfile.unlink(missing_ok=True)
        fleet_event("down_done")
        print("  stopped.", flush=True)
    return 0


#: Roles whose signal deaths are checked against a deploy claim. The refresh-
#: worker is the one a stray restart hurts: it kills the in-flight board build
#: and the restart pays a ~20 min cold ranking_records rebuild (measured
#: 2026-10-07, five unannounced restarts in one afternoon kept the board stale).
CLAIM_GUARDED_ROLES = ("refresh-worker",)
ROLE_RESTARTS_LOG = "role_restarts.jsonl"
# One timestamped JSON line per supervisor event (up, redis start, role start/exit, job start/finish/killed, down),
# in logs/. supervisor.log's lines carry no timestamp, so a confounded window (a restart, a Redis restart, a job)
# could not be dated from it. Every area reads this file to mark such windows. The print lines are unchanged, so
# existing greps keep working. Lane fleet-ops-owner, 2026-12-08. Read-only for every reader; never raises.
FLEET_EVENTS_LOG = "fleet_events.jsonl"
FLEET_EVENTS_MAX_BYTES = 20 * 1024 * 1024
_FLEET_EVENTS_PATH: Path | None = None


def set_fleet_events_path(path: Path | None) -> None:
    global _FLEET_EVENTS_PATH
    _FLEET_EVENTS_PATH = path


def fleet_event(event: str, **fields: Any) -> dict | None:
    """Append one event to the fleet events file (if `up` set one). Never raises: a full disk must not stop the
    supervisor. Returns the entry written, or None."""
    path = _FLEET_EVENTS_PATH
    if path is None:
        return None
    entry = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds"), "event": event,
             "supervisor_pid": os.getpid(), **fields}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        rotate_log(path, max_bytes=FLEET_EVENTS_MAX_BYTES)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True, default=str) + "\n")
    except Exception:  # noqa: BLE001 - an event line is never worth the supervisor
        return None
    return entry


def _file_sha16(path: Path) -> str | None:
    try:
        import hashlib

        return hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    except OSError:
        return None
_CLAIM_DEFAULT_TTL_SECONDS = 45 * 60


def deploy_claim_dir(local: dict[str, str]) -> Path:
    """Where `scripts/deploy_claim.py` writes claims, as seen from THIS host.

    The claims live in the primary Windows tree; the fleet runs from a WSL
    checkout whose own `.syndicate/deploy_claims` never receives one, so the
    fleet sets `SYNDICATE_DEPLOY_CLAIM_DIR` to the `/mnt/c/...` path."""
    override = _setting(local, "SYNDICATE_DEPLOY_CLAIM_DIR")
    if override:
        return Path(override).expanduser()
    return REPO_ROOT / ".syndicate" / "deploy_claims"


def active_role_claim(claim_dir: Path, role: str, *, now: float | None = None) -> dict | None:
    """The unexpired claim on `role`, else None. Same file and TTL rule as
    deploy_claim.py. Missing, expired AND unreadable all read as unclaimed --
    an unknown claim must not default to the permissive answer."""
    try:
        claim = json.loads((claim_dir / f"{role}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(claim, dict):
        return None
    try:
        age = (time.time() if now is None else now) - float(claim.get("acquired_at") or 0)
        ttl = float(claim.get("ttl_seconds") or _CLAIM_DEFAULT_TTL_SECONDS)
    except (TypeError, ValueError):
        return None
    return None if age > ttl else claim


def _signal_name(code: int | None) -> str | None:
    """The signal a role died of, from a Popen returncode (-N) or a shell's 128+N."""
    if code is None:
        return None
    number = -code if code < 0 else code - 128 if code in (128 + 9, 128 + 15) else 0
    if number <= 0:
        return None
    try:
        return signal.Signals(number).name
    except ValueError:
        return f"SIG{number}"


def record_role_event(settings: Settings, local: dict[str, str], role: str, event: str, **fields: Any) -> dict:
    """Check `role`'s claim, append one JSON line to logs/role_restarts.jsonl, return it."""
    claim = active_role_claim(deploy_claim_dir(local), role)
    entry = {
        "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "role": role,
        "event": event,
        "claimed": claim is not None,
        "holder": (claim or {}).get("holder"),
        **fields,
    }
    try:
        settings.logs_dir.mkdir(parents=True, exist_ok=True)
        with (settings.logs_dir / ROLE_RESTARTS_LOG).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
    except OSError:
        pass
    return entry


def note_role_exit(settings: Settings, local: dict[str, str], role: str, code: int | None, ran_s: float) -> str | None:
    """A guarded role exited without the supervisor stopping it: say whether a claim
    covered it. The exit already happened -- this cannot refuse it, only make it
    impossible to do silently. SIGKILL can also be the kernel OOM killer.

    ANY exit counts, not only a signal death: the refresh-worker traps SIGTERM and
    exits 0, so a manual `kill -TERM` reads `code=0` (measured 2026-10-07 19:14 CT,
    `exited code=0 after 17334s`). A signal-only check missed exactly the restarts
    it was written for."""
    if role not in CLAIM_GUARDED_ROLES or code is None:
        return None
    sig = _signal_name(code)
    entry = record_role_event(settings, local, role, "exit", code=code, signal=sig, ran_s=round(ran_s))
    how = f"signal={sig}" if sig else f"code={code}"
    if entry["claimed"]:
        return f"CLAIMED_RESTART {how} holder={entry['holder']}"
    hint = " (or the OOM killer)" if sig == "SIGKILL" else (" (graceful TERM, or a crash)" if not sig else "")
    return (
        f"UNCLAIMED_RESTART {how}{hint} -- no unexpired deploy claim on {role}. "
        f"Restart only under `deploy_claim.py acquire --service {role}` + check_deploy_safety, "
        f"right after a save (learnings.md). Logged to {ROLE_RESTARTS_LOG}."
    )


def _kill_pid_tree(pid: int) -> bool:
    """Kill `pid` and its descendants. True if anything was alive to kill."""
    try:
        import psutil

        proc = psutil.Process(pid)
        for child in proc.children(recursive=True):
            try:
                child.kill()
            except Exception:
                pass
        proc.kill()
        return True
    except Exception:
        return False


ODDS_JOB_SCRIPT = "run_refresh_odds_job.py"


def _manifest_path_arg(cmdline: list[str]) -> str | None:
    for i, arg in enumerate(cmdline):
        if arg == "--manifest-path" and i + 1 < len(cmdline):
            return cmdline[i + 1]
        if arg.startswith("--manifest-path="):
            return arg.split("=", 1)[1]
    return None


def fleet_odds_job_pids(data_root: Path, processes: Iterable[tuple[int, list[str]]]) -> list[int]:
    """Pids of this fleet's odds-refresh jobs: `run_refresh_odds_job.py` whose
    `--manifest-path` lies under `data_root`. Matched on the command line, never
    the environment, so a research run or another checkout's job is not this
    fleet's even when it runs the same script."""
    root = Path(data_root).resolve()
    found: list[int] = []
    for pid, cmdline in processes:
        if not any(str(arg).replace("\\", "/").endswith("/" + ODDS_JOB_SCRIPT) or arg == ODDS_JOB_SCRIPT for arg in cmdline):
            continue
        manifest = _manifest_path_arg([str(a) for a in cmdline])
        if not manifest:
            continue
        try:
            Path(manifest).resolve().relative_to(root)
        except (ValueError, OSError):
            continue
        found.append(int(pid))
    return found


def _reap_fleet_odds_jobs(settings: Settings, *, keep: bool = False, timeout: float = 15.0) -> list[int]:
    """Stop the odds-refresh jobs the roles launched, after the roles are gone.

    WHY `down` HAS TO DO THIS ITSELF. `ops_refresh` launches every odds job with
    `start_new_session=True` (`ops_refresh.py:1466`, so the launch never blocks the
    tick), which puts it outside the role's process group -- and `_terminate`
    stops a role with `killpg` on that group. Measured 2026-10-08 on the fleet:
    both full downs that night (00:50Z, 01:39Z) left a `run_refresh_odds_job.py`
    tree running, reparented away from the supervisor, outside every role's
    memory reading, and running the code from BEFORE the restart. Killing it
    loses one refresh attempt: the next tick's `_assert_no_active_refresh_run`
    finds `running` with a dead pid, stamps it `failed`, and launches again.

    Only `down`. A role that exits on its own (the live-odds-worker's 6 h uptime
    recycle, a crash) keeps its jobs, which is the point of detaching them; the
    next worker sees them through the manifest pid. Other detached work (the MLB
    daily sim) is meant to outlive a restart and is not touched here.
    """
    try:
        import psutil
    except Exception:
        print("  [odds-jobs] psutil unavailable -- detached odds jobs NOT checked", flush=True)
        return []
    snapshot: list[tuple[int, list[str]]] = []
    for proc in psutil.process_iter(["pid", "cmdline"]):
        try:
            cmdline = proc.info.get("cmdline") or []
        except Exception:
            continue
        if proc.info.get("pid") != os.getpid() and cmdline:
            snapshot.append((int(proc.info["pid"]), list(cmdline)))
    pids = fleet_odds_job_pids(settings.data_root, snapshot)
    if not pids:
        return []
    if keep:
        print(f"  [odds-jobs] kept {len(pids)} detached odds job(s) (--keep-odds-jobs): {', '.join(map(str, pids))}", flush=True)
        return []
    victims: list[Any] = []
    for pid in pids:
        try:
            leader = psutil.Process(pid)
            # Children FIRST: once the leader dies they are reparented and can no
            # longer be found from it.
            victims.extend([leader, *leader.children(recursive=True)])
        except Exception:
            continue
    for proc in victims:
        try:
            proc.terminate()
        except Exception:
            pass
    _gone, alive = psutil.wait_procs(victims, timeout=timeout)
    for proc in alive:
        try:
            proc.kill()
        except Exception:
            pass
    for pid in pids:
        manifest = next((_manifest_path_arg(c) for p, c in snapshot if p == pid), None) or ""
        run = Path(manifest).parent.name if manifest else "?"
        print(f"  [odds-jobs] stopped detached odds job pid={pid} run={run}", flush=True)
    print(f"  [odds-jobs] {len(pids)} job(s), {len(victims)} process(es); {len(alive)} needed SIGKILL", flush=True)
    return pids


def cmd_down(args: argparse.Namespace) -> int:
    from syndicate.features.shared.process_liveness import pid_is_alive

    settings = settings_from_args(args)
    keep_odds_jobs = bool(getattr(args, "keep_odds_jobs", False))
    pidfile = settings.run_dir / PIDFILE_NAME
    stop_file = settings.run_dir / "stop"
    if not pidfile.is_file():
        print("not running (no pidfile).")
        _reap_fleet_odds_jobs(settings, keep=keep_odds_jobs)
        return 0
    info = json.loads(pidfile.read_text(encoding="utf-8"))
    pid = int(info.get("supervisor_pid") or 0)

    # A supervisor that is already gone cannot read the stop file, so waiting
    # for it only burns the timeout (measured 2026-09-30: 90 s against a
    # supervisor the cloud session had already killed). Reap whatever it
    # recorded instead -- its roles and redis can outlive it as orphans.
    if not pid_is_alive(pid, zombie_is_dead=True):
        print(f"supervisor {pid} is not running (stale pidfile).")
        recorded = dict(info.get("roles") or {})
        if info.get("redis_pid"):
            recorded["redis"] = info["redis_pid"]
        for name, child_pid in recorded.items():
            if child_pid and pid_is_alive(int(child_pid), zombie_is_dead=True):
                killed = _kill_pid_tree(int(child_pid))
                print(f"  [{name}] orphan pid={child_pid} {'killed' if killed else 'could not be killed'}")
        pidfile.unlink(missing_ok=True)
        stop_file.unlink(missing_ok=True)
        _reap_fleet_odds_jobs(settings, keep=keep_odds_jobs)
        print("down.")
        return 0

    # `down` takes the refresh-worker with it, so it needs the same claim a
    # restart does. systemd's ExecStop (INVOCATION_ID is set) is a host
    # shutdown and is never refused -- only recorded.
    local = parse_env_file(settings.env_file)
    via_systemd = bool(os.environ.get("INVOCATION_ID"))
    unclaimed_ok = str(getattr(args, "unclaimed_ok", "") or "").strip()
    claim = active_role_claim(deploy_claim_dir(local), "refresh-worker")
    if claim is None and not via_systemd and not unclaimed_ok:
        record_role_event(settings, local, "refresh-worker", "down_refused")
        print(
            "REFUSED: `down` stops the refresh-worker, and no unexpired deploy claim covers it.\n"
            "  python scripts/deploy_claim.py acquire --service refresh-worker --holder <lane>\n"
            "  then check_deploy_safety (idle = right after a save), then `down` again.\n"
            "  Override: --unclaimed-ok \"<reason>\" (recorded)."
        )
        return 3
    # `down` kills the supervisor's running scheduled jobs too (lane
    # `down-kills-supervisor-jobs`, 2026-12-02). It does NOT refuse: the 12-08
    # window batch's down lands inside ci-suite (08:00-~09:12Z) by design, and a
    # refusal there would strand a half-applied batch. It names and records them
    # instead, and the next `up` reruns each killed daily job (run_due_jobs).
    jobs_running = running_supervisor_jobs(settings)
    if jobs_running:
        print("WARNING: `down` kills these running scheduled jobs; the next `up` reruns them "
              f"{KILLED_RERUN_DELAY_S // 60} min after it starts:\n"
              + "\n".join(f"    {j['name']} pid={j['pid']} started {j['started_at']}" for j in jobs_running), flush=True)
    record_role_event(
        settings, local, "refresh-worker", "down",
        via="systemd" if via_systemd else "cli", reason=unclaimed_ok or None,
        killed_jobs=[j["name"] for j in jobs_running] or None,
    )
    stop_file.write_text("stop", encoding="utf-8")
    deadline = time.time() + float(args.timeout)
    while time.time() < deadline and pidfile.is_file():
        if not pid_is_alive(pid, zombie_is_dead=True):
            break
        time.sleep(1)
    if pidfile.is_file():
        if pid_is_alive(pid, zombie_is_dead=True):
            print(f"supervisor {pid} did not stop in {args.timeout}s -- killing its process tree")
            _kill_pid_tree(pid)
        pidfile.unlink(missing_ok=True)
    stop_file.unlink(missing_ok=True)
    _reap_fleet_odds_jobs(settings, keep=keep_odds_jobs)
    print("down.")
    return 0


BACKUP_EXCLUDES = ("*.lock", "*.pid")
BACKUP_SNAPSHOT_FORMAT = "%Y%m%dT%H%M%SZ"


def _setting(local: dict[str, str], key: str) -> str:
    return (os.environ.get(key) or local.get(key) or "").strip()


def default_backup_dir(settings: Settings, local: dict[str, str]) -> Path:
    """Where the hard-linked snapshots live: `SYNDICATE_LOCAL_BACKUP_DIR`, else
    `<home>-backup` beside the home -- the SAME filesystem as the data root, on
    purpose. rsync must preserve mtimes for `--link-dest` to match anything,
    and WSL's `/mnt/c` (9p, `uid=0`, no metadata) refuses every utime from the
    WSL user: measured 2026-10-01, 2,946 `failed to set times` in 4 minutes
    with 2,768 of ~41k files copied. The off-disk copy is a single archive
    instead (`default_offdisk_dir`)."""
    override = _setting(local, "SYNDICATE_LOCAL_BACKUP_DIR")
    if override:
        return Path(override).expanduser()
    return settings.home.parent / f"{settings.home.name}-backup"


def default_offdisk_dir(local: dict[str, str]) -> Path | None:
    """Where the newest snapshot is archived OFF the data root's disk image:
    `SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR`, else `/mnt/c/SyndicateBackup` on WSL
    (the WSL disk is one VHDX file, so this survives a lost or unregistered
    distro), else none. Still the same physical disk -- copying it to a second
    drive or off the machine is the only protection against disk failure."""
    override = _setting(local, "SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR")
    if override:
        return Path(override).expanduser()
    if not IS_WINDOWS and Path("/mnt/c").is_dir():
        return Path("/mnt/c/SyndicateBackup")
    return None


def _on_windows_drive(path: Path) -> bool:
    """True for a WSL path onto a Windows drive (`/mnt/c/...`), which is drvfs/9p."""
    parts = path.as_posix().split("/")
    return len(parts) >= 3 and parts[0] == "" and parts[1] == "mnt" and len(parts[2]) == 1


def default_offdisk_staging_dir(local: dict[str, str], offdisk: Path) -> Path | None:
    """Where the archive is WRITTEN before it is moved into `offdisk`:
    `SYNDICATE_LOCAL_BACKUP_OFFDISK_STAGING_DIR`, else -- on WSL, when `offdisk`
    is on a Windows drive -- `~/syndicate-prod-backup-staging` on the WSL disk,
    else -- when `offdisk` is inside a OneDrive folder -- `SyndicateBackup-staging`
    beside that OneDrive folder, else none (the `.partial` is written in `offdisk`).

    WSL staging (lane backup-offdisk-enomem, 2026-11-16): the gzip stream into
    /mnt/c failed with `gzip: stdout: Cannot allocate memory` on 10-30, 11-10
    (attempt 1) and 11-16 (both attempts), a 9p write refused under Windows
    commit pressure (11-16: 54 of 63 GB committed). Compressing on ext4 keeps the
    long write off 9p; only a plain copy crosses, and `archive_offdisk` retries
    that copy without redoing the compress.

    A sync client works on a file while it changes, so a `.partial` written
    inside OneDrive is a 7 GB moving target; moved in at the end, the finished
    archive appears at once. Beside the OneDrive folder is the same volume, so
    the move is a rename and not a 7 GB copy. Measured 2026-10-30: the first
    nightly archive written after the OneDrive client resumed syncing failed
    mid-write (`gzip: stdout: Cannot allocate memory`). The cause is not
    established; staging rules this one out."""
    override = _setting(local, "SYNDICATE_LOCAL_BACKUP_OFFDISK_STAGING_DIR")
    if override:
        return Path(override).expanduser()
    if not IS_WINDOWS and _on_windows_drive(offdisk):
        return Path.home() / "syndicate-prod-backup-staging"
    parts = offdisk.parts
    for i, part in enumerate(parts):
        if part == "OneDrive" or part.startswith("OneDrive - "):
            return Path(*parts[:i]) / "SyndicateBackup-staging"
    return None


_PSI_RE = re.compile(r"^(some|full)\s+avg10=([0-9.]+)\s+avg60=([0-9.]+)\s+avg300=([0-9.]+)\s+total=([0-9]+)\s*$")


def read_host_pressure(path: Path = Path("/proc/pressure/memory")) -> dict[str, Any] | None:
    """Host memory PSI (`some`/`full` avg10 and cumulative `total` us), or None if unreadable.

    Lead (d), 2026-12-03: refresh-worker printed nothing for 520.8 s on 11-29
    (20:44:28-20:53:09Z) while live-odds-worker ran far over its ceiling and web
    timed out workers. The workers' own watchdog could not speak from inside the
    freeze. The supervisor is a separate process, and PSI's `total` is a
    cumulative stall counter, so even a reading taken after a gap says how long
    the host's tasks stalled on memory during it."""
    try:
        text = path.read_text(encoding="ascii")
    except OSError:
        return None
    out: dict[str, Any] = {}
    for line in text.splitlines():
        m = _PSI_RE.match(line.strip())
        if m:
            out[f"{m.group(1)}_avg10"] = float(m.group(2))
            out[f"{m.group(1)}_total_us"] = int(m.group(5))
    return out or None


def host_pressure_line(previous: dict[str, Any] | None, current: dict[str, Any] | None,
                       elapsed_s: float, mem_note: str, stall_ms_floor: float = 1000.0) -> str | None:
    """The `HOST_PRESSURE` log line, or None when there is nothing to say.

    It prints when the host's tasks were FULLY stalled on memory for at least
    `stall_ms_floor` ms since the last reading (the event lead (d) needs), and
    stays silent otherwise, so a calm host adds no log lines. An unknown delta
    (first reading, unreadable file, counter reset) is never read as calm and
    never printed as a stall: it just waits for the next pair."""
    if not previous or not current:
        return None
    a, b = previous.get("full_total_us"), current.get("full_total_us")
    if not isinstance(a, int) or not isinstance(b, int) or b < a:
        return None
    full_ms = (b - a) / 1000.0
    if full_ms < stall_ms_floor:
        return None
    sa, sb = previous.get("some_total_us"), current.get("some_total_us")
    some_ms = (sb - sa) / 1000.0 if isinstance(sa, int) and isinstance(sb, int) and sb >= sa else None
    payload = {
        "window_s": round(elapsed_s, 1),
        "full_stall_ms": round(full_ms, 1),
        "some_stall_ms": round(some_ms, 1) if some_ms is not None else None,
        "full_avg10": current.get("full_avg10"),
        "some_avg10": current.get("some_avg10"),
        "mem": mem_note,
    }
    return f"HOST_PRESSURE {json.dumps(payload, sort_keys=True)}"


def _mem_available_note() -> str:
    """`MemAvailable=<MB>` from /proc/meminfo, for a failed archive write's log line."""
    try:
        for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
            if line.startswith("MemAvailable:"):
                return f"MemAvailable={int(line.split()[1]) // 1024}MB"
    except (OSError, ValueError, IndexError):
        pass
    return "MemAvailable=unknown"


def archive_offdisk(snapshot: Path, offdisk: Path, keep: int, *, staging: Path | None = None,
                    retries: int = 1, retry_delay: float = 300.0) -> dict[str, Any]:
    """`tar | gzip -1` the snapshot into ONE file (a single sequential write: no
    per-file metadata for 9p to refuse), `.partial` until complete, written in
    `staging` when given (`default_offdisk_staging_dir`) and moved into
    `offdisk`; keep the newest `keep`. A failed write is retried `retries`
    times, `retry_delay` seconds apart: on 2026-10-30 the 09:21Z write failed
    and a re-run of the same snapshot at 15:19Z succeeded."""
    offdisk.mkdir(parents=True, exist_ok=True)
    work = staging or offdisk
    work.mkdir(parents=True, exist_ok=True)
    for folder in {offdisk, work}:
        for stale in folder.glob("*.tar.gz.partial"):
            stale.unlink(missing_ok=True)
    target = offdisk / f"{snapshot.name}.tar.gz"
    partial = work / f"{snapshot.name}.tar.gz.partial"
    command = ["tar", "-C", str(snapshot.parent), "--use-compress-program=gzip -1", "-cf", str(partial), snapshot.name]
    if shutil.which("nice") and not IS_WINDOWS:
        command = ["nice", "-n", "15"] + command
    failures: list[str] = []
    while True:
        proc = subprocess.run(command, capture_output=True, text=True)
        # tar exits 1 for "file changed as we read it"; the snapshot is not being
        # written, so anything non-zero here is a real failure.
        if proc.returncode == 0 and partial.is_file():
            break
        partial.unlink(missing_ok=True)
        failures.append(f"rc={proc.returncode} {(proc.stderr or '')[-300:].strip()} {_mem_available_note()}")
        if len(failures) > retries:
            return {"ok": False, "rc": proc.returncode, "error": (proc.stderr or "")[-300:],
                    "attempts": len(failures), "failures": failures}
        print(f"off-disk archive attempt {len(failures)} failed ({failures[-1]}); retrying in {retry_delay:.0f}s", flush=True)
        time.sleep(retry_delay)
    try:
        partial.rename(target)
    except OSError:
        if work == offdisk:
            raise
        # staging on another volume: copy in under the .partial name, then rename.
        # The copy is the only write that crosses into /mnt/c, so it is retried on
        # its own and a failure never redoes the compress.
        landing = offdisk / partial.name
        copy_failures: list[str] = []
        while True:
            try:
                shutil.copyfile(partial, landing)
                break
            except OSError as exc:
                landing.unlink(missing_ok=True)
                copy_failures.append(f"copy {exc!r} {_mem_available_note()}")
                if len(copy_failures) > retries:
                    partial.unlink(missing_ok=True)
                    return {"ok": False, "rc": None, "error": copy_failures[-1],
                            "attempts": len(failures) + 1, "copy_attempts": len(copy_failures),
                            "failures": failures + copy_failures}
                print(f"off-disk archive copy attempt {len(copy_failures)} failed ({copy_failures[-1]}); "
                      f"retrying in {retry_delay:.0f}s", flush=True)
                time.sleep(retry_delay)
        failures.extend(copy_failures)
        partial.unlink(missing_ok=True)
        landing.rename(target)
    archives = sorted(p for p in offdisk.glob("*.tar.gz") if p.is_file())
    for old in archives[: max(0, len(archives) - keep)]:
        old.unlink(missing_ok=True)
    return {"ok": True, "path": str(target), "bytes": target.stat().st_size,
            "attempts": len(failures) + 1, "failures": failures, "staging": str(staging) if staging else None}


def _complete_snapshots(dest: Path) -> list[Path]:
    snaps = []
    for path in dest.iterdir() if dest.is_dir() else []:
        if not path.is_dir() or path.name.endswith(".partial"):
            continue
        try:
            dt.datetime.strptime(path.name, BACKUP_SNAPSHOT_FORMAT)
        except ValueError:
            continue
        if (path / "manifest.json").is_file():
            snaps.append(path)
    return sorted(snaps, key=lambda p: p.name)


def _count_tree(root: Path) -> tuple[int, int]:
    files = size = 0
    for dirpath, _dirs, names in os.walk(root):
        for name in names:
            if any(Path(name).match(pattern) for pattern in BACKUP_EXCLUDES):
                continue
            try:
                size += os.stat(os.path.join(dirpath, name)).st_size
                files += 1
            except OSError:
                pass
    return files, size


# `backup` exit code when the Windows C: drive (the WSL disk file and the OneDrive staging live there) is under the floor.
EXIT_BACKUP_C_LOW = 8


def backup_c_free_refusal(env: dict[str, str] | None = None, mount: str = "/mnt/c") -> str | None:
    """Refuse the backup when C: is nearly full. DEFAULT OFF: `SYNDICATE_BACKUP_MIN_C_FREE_GB` unset or 0 = no check.

    The nightly snapshot plus its OneDrive staging copy writes ~25 GB through C:; on 2026-12-18 C: held 2.7 GB
    free. Unknown (mount unreadable) is NOT a refusal: a backup that cannot see C: still beats none.
    """
    raw = (env if env is not None else os.environ).get("SYNDICATE_BACKUP_MIN_C_FREE_GB", "")
    try:
        floor = float(raw or 0)
    except ValueError:
        return None
    if floor <= 0:
        return None
    try:
        free_gb = shutil.disk_usage(mount).free / 1e9
    except OSError:
        return None
    if free_gb < floor:
        return f"REFUSING: C: has {free_gb:.0f} GB free, under the {floor:.0f} GB floor (SYNDICATE_BACKUP_MIN_C_FREE_GB)"
    return None


def cmd_backup(args: argparse.Namespace) -> int:
    """Snapshot the data root (rsync, hard-linked against the previous snapshot)
    and the Redis state, keep the newest `--keep`. A snapshot is only renamed
    from `<ts>.partial` to `<ts>` once its manifest is written, so a run that
    dies half way never looks like a backup."""
    settings = settings_from_args(args)
    local = parse_env_file(settings.env_file)
    dest = Path(args.dest).expanduser() if args.dest else default_backup_dir(settings, local)
    if not settings.data_root.is_dir():
        print(f"REFUSING: no data root at {settings.data_root}")
        return 2
    rsync = shutil.which("rsync")
    if not rsync:
        print("REFUSING: rsync not found (the backup is implemented for the Linux/WSL host).")
        return 3
    floor_refusal = backup_c_free_refusal()
    if floor_refusal:
        print(floor_refusal, flush=True)
        return EXIT_BACKUP_C_LOW
    dest.mkdir(parents=True, exist_ok=True)
    for stale in dest.glob("*.partial"):
        shutil.rmtree(stale, ignore_errors=True)
    started = dt.datetime.now(dt.timezone.utc)
    name = started.strftime(BACKUP_SNAPSHOT_FORMAT)
    partial = dest / f"{name}.partial"
    (partial / "data").mkdir(parents=True)
    previous = _complete_snapshots(dest)
    src_files, src_bytes = _count_tree(settings.data_root)
    # -rt, not -a: a --dest on drvfs/9p cannot chown, so -a would exit 23 there.
    command = [rsync, "-rt", "--delete"] + [f"--exclude={p}" for p in BACKUP_EXCLUDES]
    if previous:
        command.append(f"--link-dest={previous[-1] / 'data'}")
    command += [f"{settings.data_root}/", f"{partial / 'data'}/"]
    if shutil.which("nice") and not IS_WINDOWS:
        command = ["nice", "-n", "15"] + command
    print(f"backup {settings.data_root} -> {partial}  (link-dest {previous[-1].name if previous else 'none'})", flush=True)
    rc = subprocess.run(command).returncode
    # 24 = "some files vanished before they could be transferred": the roles keep
    # writing during the copy. Anything else is a failed snapshot.
    if rc not in (0, 24):
        print(f"FAILED: rsync rc={rc}; {partial} left for inspection and removed by the next run")
        return 4
    redis_note = "skipped (state=file)"
    if settings.state == "redis":
        redis_cli = shutil.which("redis-cli")
        if redis_cli:
            host, port = _redis_host_port(settings.redis_url)
            proc = subprocess.run([redis_cli, "-h", host, "-p", str(port), "--rdb", str(partial / "redis.rdb")],
                                  capture_output=True, text=True)
            redis_note = "ok" if proc.returncode == 0 and (partial / "redis.rdb").is_file() else f"FAILED rc={proc.returncode}"
        else:
            redis_note = "skipped (no redis-cli)"
    dst_files, dst_bytes = _count_tree(partial / "data")
    manifest = {
        "snapshot": name,
        "started_at": started.isoformat(),
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "source": str(settings.data_root),
        "source_files_at_start": src_files,
        "source_bytes_at_start": src_bytes,
        "snapshot_files": dst_files,
        "snapshot_bytes": dst_bytes,
        "rsync_rc": rc,
        "link_dest": previous[-1].name if previous else None,
        "redis": redis_note,
        "commit": git_commit(),
    }
    (partial / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    partial.rename(dest / name)
    kept = _complete_snapshots(dest)
    for old in kept[: max(0, len(kept) - int(args.keep))]:
        shutil.rmtree(old, ignore_errors=True)
    print(f"snapshot {dest / name}: {dst_files} files / {dst_bytes / 1e9:.2f} GB "
          f"(source at start {src_files} / {src_bytes / 1e9:.2f} GB), redis {redis_note}, rsync rc={rc}", flush=True)
    rc_out = 5 if redis_note.startswith("FAILED") else 0
    offdisk = None if args.no_offdisk else (Path(args.offdisk).expanduser() if args.offdisk else default_offdisk_dir(local))
    if offdisk is None:
        print("off-disk archive: none configured (SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR)")
        return rc_out
    staging = default_offdisk_staging_dir(local, offdisk)
    started_archive = time.time()
    result = archive_offdisk(dest / name, offdisk, int(args.offdisk_keep), staging=staging,
                             retries=int(args.offdisk_retries), retry_delay=float(args.offdisk_retry_delay))
    if not result["ok"]:
        print(f"FAILED: off-disk archive into {offdisk}: rc={result['rc']} {result['error']} "
              f"(attempts {result['attempts']}, staged in {staging or offdisk})")
        return 6
    print(f"off-disk archive {result['path']}: {result['bytes'] / 1e9:.2f} GB in {time.time() - started_archive:.0f}s "
          f"(attempts {result['attempts']}, staged in {staging or offdisk})")
    return rc_out


SECRETS_BACKUP_SCRIPT = REPO_ROOT / "scripts" / "fleet_secrets_backup.py"
# `backup`'s exit code when the data backup succeeded and the secrets backup did not.
EXIT_SECRETS_BACKUP_FAILED = 7


def cmd_backup_and_secrets(args: argparse.Namespace) -> int:
    """`backup` = the data snapshot + off-disk archive (`cmd_backup`, unchanged), THEN the
    encrypted secrets backup (`scripts/fleet_secrets_backup.py`) into `<offdisk>/secrets`.

    WHY HERE `[2026-11-16, lane render-retirement, todo #766 D5 option E1, user "Yes, build
    E1"]`. `render_env/` and `local_production.env` live beside the data root, not in it, so
    `cmd_backup` never carried them, and their only recovery -- re-importing from Render --
    was retired 2026-11-15. The nightly `data-backup` job runs this subcommand fresh each
    night from the fleet checkout, so this takes effect at the next fleet ff, with no
    restart. A separate function so `cmd_backup` (whose off-disk section another lane
    holds) is not edited.

    Exit code: the data backup's when it failed (data first); else
    `EXIT_SECRETS_BACKUP_FAILED` when the secrets step failed or found no passphrase file
    (the watchdog WARNs on any non-zero job rc); else 0. `--no-offdisk` or no off-disk
    directory skips the secrets step too: there is nowhere off this disk to put it.
    """
    rc = cmd_backup(args)
    if getattr(args, "no_secrets", False):
        print("secrets backup: skipped (--no-secrets)", flush=True)
        return rc
    settings = settings_from_args(args)
    local = parse_env_file(settings.env_file)
    offdisk = None if args.no_offdisk else (Path(args.offdisk).expanduser() if args.offdisk else default_offdisk_dir(local))
    if offdisk is None:
        print("secrets backup: skipped (no off-disk directory)", flush=True)
        return rc
    command = [sys.executable, str(SECRETS_BACKUP_SCRIPT), "--home", str(settings.home),
               "backup", "--out", str(offdisk / "secrets")]
    secrets_rc = subprocess.run(command).returncode
    if secrets_rc != 0:
        print(f"FAILED: secrets backup rc={secrets_rc} (data backup rc={rc})", flush=True)
        return rc or EXIT_SECRETS_BACKUP_FAILED
    return rc


# Keys that make a process act on the fleet's state or on a venue. The CI run
# gets none of them: a test suite run with the fleet's env would read and write
# the live Redis and data root.
#
# HOME is NOT passed through either. Scrubbing env vars is not enough while HOME
# is real: code that falls back to `~/syndicate-prod/local_production.env`
# (deploy_claim.py `_local_production_env_claim_dir`, default_home(),
# check_deploy_safety's fleet log) reaches production from a "clean" env. On
# 10-13 and 10-14 a ci-suite run wrote live 45-min `web` deploy claims held by
# lane-a/session-aaa into the production claim dir that way -- the fleet's
# local_production.env names it in SYNDICATE_DEPLOY_CLAIM_DIR. ci_env() points
# HOME (and USERPROFILE, Path.home() on Windows) at a throwaway dir and
# SYNDICATE_LOCAL_HOME at a path under it that does not exist. The interpreter
# is the venv's absolute sys.executable and the fleet has no ~/.local site
# packages, so imports do not depend on HOME; git in the ci-checkout needs no
# global config (same owner, so no safe.directory).
CI_ENV_PASSTHROUGH = ("PATH", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR", "TERM", "SHELL")
CI_DEAD_REDIS_URL = "redis://127.0.0.1:1/0"


def ci_env(home: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    base = dict(os.environ if base is None else base)
    env = {key: base[key] for key in CI_ENV_PASSTHROUGH if key in base}
    home = Path(home)
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["SYNDICATE_LOCAL_HOME"] = str(home / "no-local-production-home")
    # Redis URLs that DEFAULT to redis://127.0.0.1:6379 -- on the fleet host that
    # is the live store. Measured 2026-10-14: test_oddsapi_quota patched the
    # forward switch on (bypassing SYNDICATE_ODDSAPI_QUOTA_FORWARD) and wrote its
    # fake headers into the fleet's quota document, whose `baseline` they still
    # were. Port 1 refuses at once, so any such path fails instead of landing.
    env["SYNDICATE_ODDSAPI_QUOTA_FORWARD"] = "0"
    env["SYNDICATE_ODDSAPI_QUOTA_FORWARD_URL"] = CI_DEAD_REDIS_URL
    env["SYNDICATE_LOCAL_REDIS_URL"] = CI_DEAD_REDIS_URL
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def reset_ci_home(home: Path) -> Path:
    """A fresh, empty HOME for one ci-suite run."""
    shutil.rmtree(home, ignore_errors=True)
    home.mkdir(parents=True, exist_ok=True)
    return home


JANITOR_SCRIPT = "scripts/keyvalue_janitor.py"


def run_state_janitor(settings: Settings, *, run=subprocess.run) -> int | None:
    """Sweep test-fixture keys out of the fleet's Redis. Runs in the PARENT
    env (not the scrubbed ci env), because it has to reach the fleet Redis.
    Never raises: the suite's verdict must not depend on the cleanup. The URL
    goes through the child's env, not argv, so it is never in a process list.
    Returns the janitor's exit code, or None when it did not run."""
    script = REPO_ROOT / JANITOR_SCRIPT
    if not script.is_file():
        print(f"janitor: {JANITOR_SCRIPT} missing at this checkout; skipped", flush=True)
        return None
    command = [sys.executable, str(script), "--apply", "--backup-dir", str(settings.run_dir / "janitor-backups"),
               "--min-idle-seconds", "300"]
    if shutil.which("nice") and not IS_WINDOWS:
        command = ["nice", "-n", "15"] + command
    env = dict(os.environ)
    env["SYNDICATE_JANITOR_REDIS_URL"] = settings.redis_url
    try:
        rc = run(command, cwd=str(REPO_ROOT), env=env).returncode
    except Exception as exc:  # noqa: BLE001 -- cleanup must not fail the cron
        print(f"janitor: could not run ({type(exc).__name__})", flush=True)
        return None
    print(f"janitor: exit {rc}", flush=True)
    return rc


def cmd_ci_run(args: argparse.Namespace) -> int:
    """The `ci-suite` cron, bracketed by the state-store janitor. It runs BEFORE
    the suite too: a `finally` does not survive the supervisor killing this
    process at the job's time cap, so the previous night's leftovers are swept
    at the start of the next run. Neither sweep changes the returned code."""
    _janitor_quietly(args)
    try:
        return _ci_run_suite(args)
    finally:
        _janitor_quietly(args)


def _janitor_quietly(args: argparse.Namespace) -> None:
    try:
        run_state_janitor(settings_from_args(args))
    except Exception as exc:  # noqa: BLE001 -- never mask the suite's own result
        print(f"janitor: skipped ({type(exc).__name__})", flush=True)


# The suite's own oom_score_adj (todo #850, findings_2026-11-18_board_split_memory_guard.md section 15). Every role
# runs at 0, and the suite did too. On 2026-11-20 at 08:49Z a pytest chunk ran away to 8.4 GB and the host's global
# OOM killed it. That was luck: the kernel kills the largest process, so a ~3.5 GB runaway on a night the board child
# sits at 4.1 GB kills the board child. At 1000 the kernel picks the suite first. Its chunks inherit the value through
# fork and exec. An unprivileged process may raise its own value.
# ABSENT = ON (1000). This is not a betting change and touches no role, and an absent-off switch would need a drained
# `down`/`up` to do anything. `0` / `off` = the old behaviour (the inherited value is left alone).
CI_SUITE_OOM_SCORE_ADJ_ENV = "SYNDICATE_CI_SUITE_OOM_SCORE_ADJ"
CI_SUITE_OOM_SCORE_ADJ_DEFAULT = 1000
_OFF_WORDS = ("0", "off", "false", "no")


def ci_suite_oom_score_adj(environ: dict[str, str] | None = None) -> int | None:
    """The value to spawn the suite at, or None for off. Absent or unparseable -> the default (on)."""
    raw = str((os.environ if environ is None else environ).get(CI_SUITE_OOM_SCORE_ADJ_ENV, "")).strip().lower()
    if raw in _OFF_WORDS:
        return None
    try:
        value = int(raw)
    except ValueError:
        return CI_SUITE_OOM_SCORE_ADJ_DEFAULT
    return min(value, 1000) if value > 0 else None


def _set_own_oom_score_adj(value: int):
    """A preexec_fn: runs in the forked child before exec. It never raises, because a failed write must not stop
    the suite. The CI_SUITE_OOM_SCORE_ADJ line reads the value back, so a failure shows as read=0."""

    def _apply() -> None:
        try:
            with open("/proc/self/oom_score_adj", "w") as fh:
                fh.write(str(value))
        except OSError:
            pass

    return _apply


def read_oom_score_adj(pid: int) -> str:
    try:
        return Path(f"/proc/{int(pid)}/oom_score_adj").read_text().strip()
    except (OSError, ValueError):
        return "unreadable"


def spawn_ci_suite(command: list[str], *, cwd: str, env: dict[str, str], environ: dict[str, str] | None = None) -> int:
    """Run the suite's command at the switch's oom_score_adj and return its exit code. It prints
    CI_SUITE_OOM_SCORE_ADJ with the value read back from the child's /proc. Popen returns only after the exec
    succeeded, so the preexec_fn has already run when the value is read."""
    adj = ci_suite_oom_score_adj(environ)
    preexec = _set_own_oom_score_adj(adj) if adj is not None and not IS_WINDOWS else None
    with subprocess.Popen(command, cwd=cwd, env=env, preexec_fn=preexec) as proc:
        try:
            read = read_oom_score_adj(proc.pid) if not IS_WINDOWS else "n/a"
            print(f"CI_SUITE_OOM_SCORE_ADJ switch={adj if adj is not None else 'off'} pid={proc.pid} read={read}",
                  flush=True)
            return proc.wait()
        except BaseException:
            proc.kill()
            raise


def _ci_run_suite(args: argparse.Namespace) -> int:
    """run_ci_suite.py at this checkout's HEAD, in a
    SEPARATE clone (<home>/ci-checkout) so test output never dirties the
    checkout the fleet runs from, with a scrubbed env so no test can reach the
    fleet's Redis, data root or venue keys. Render ran it on its own instance
    with `--pytest-chunks 8 --pytest-workers 0`."""
    settings = settings_from_args(args)
    checkout = settings.home / "ci-checkout"
    head = git_commit()
    if not head:
        print("REFUSING: cannot read this checkout's HEAD")
        return 2
    git = ["git", "-c", f"safe.directory={REPO_ROOT}"]
    if not (checkout / ".git").is_dir():
        shutil.rmtree(checkout, ignore_errors=True)
        rc = subprocess.run(git + ["clone", "--quiet", "--no-checkout", str(REPO_ROOT), str(checkout)]).returncode
        if rc != 0:
            print(f"FAILED: clone rc={rc}")
            return 3
    for step in (["fetch", "--quiet", str(REPO_ROOT), head], ["checkout", "--quiet", "--force", "--detach", head],
                 ["clean", "-fdq"]):
        rc = subprocess.run(git + ["-C", str(checkout)] + step).returncode
        if rc != 0:
            print(f"FAILED: git {step[0]} rc={rc}")
            return 3
    summary = settings.run_dir / "ci-suite-latest.json"
    command = [sys.executable, "scripts/run_ci_suite.py", "--pytest-chunks", "8", "--pytest-workers", "0", "--json", str(summary)]
    if shutil.which("nice") and not IS_WINDOWS:
        command = ["nice", "-n", "15"] + command
    env = ci_env(reset_ci_home(settings.home / "ci-home"))
    print(f"ci-suite at {head[:12]} in {checkout} (env scrubbed to {sorted(env)}, HOME={env['HOME']})", flush=True)
    return spawn_ci_suite(command, cwd=str(checkout), env=env)


def role_loaded_commit(pid: int | None) -> str | None:
    """SYNDICATE_GIT_COMMIT from the role's own environment: the commit of the
    supervisor's last `up`. NOT what a role runs after a role-only restart
    (the supervisor reuses the env) or a gunicorn HUP -- see `role_code`."""
    if not pid:
        return None
    try:
        import psutil

        return read_marker(psutil.Process(int(pid)).environ(), "SYNDICATE_GIT_COMMIT")
    except Exception:
        return None


MEMORY_LIMIT_KEY = "SYNDICATE_LOCAL_MEMORY_LIMIT_MB"


def _cap_mb(raw: Any) -> int | None:
    try:
        value = int(float(str(raw).strip()))
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def role_running_memory_cap_mb(pid: int | None) -> int | None:
    """The cap a role RUNS with: `SYNDICATE_LOCAL_MEMORY_LIMIT_MB` from its own
    environment (that one key only). The env is built once at `up` and a role
    restart reuses it, so this -- not the env file -- is the cap in force."""
    if not pid:
        return None
    try:
        import psutil

        return _cap_mb(psutil.Process(int(pid)).environ().get(MEMORY_LIMIT_KEY))
    except Exception:
        return None


def memory_cap_label(running: int | None, next_up: int | None, plan: int | None) -> str:
    """`status`'s cap text. It used to print `PLAN_MEMORY_MB` ("Render plan 2048
    MB") whatever the role ran with: measured 2026-10-08, live-odds-worker read
    2048 there while it ran under 3072. A next-`up` value that differs is named,
    because nothing else shows an env-file edit still waiting for a full `up`."""
    if running is not None:
        if next_up is not None and next_up != running:
            return f"cap {running} MB; env file gives {next_up} MB at next up"
        return f"cap {running} MB"
    if next_up is not None:
        return f"cap ? MB (role env unreadable; env file gives {next_up} MB)"
    return f"cap ? MB (plan default {plan} MB)" if plan else ""


def head_at(epoch: float, repo: Path = REPO_ROOT) -> str | None:
    """The checkout's HEAD at `epoch`, from its reflog (newest first). None when
    the reflog cannot answer: no git, no reflog, or `epoch` older than it."""
    try:
        out = subprocess.run(
            ["git", "reflog", "show", "--date=unix", "--format=%H %gd", "HEAD"],
            cwd=str(repo), capture_output=True, text=True, timeout=30,
        )
    except Exception:
        return None
    if out.returncode != 0:
        return None
    for line in out.stdout.splitlines():
        match = re.match(r"^([0-9a-f]{40}) \S*@\{(\d+)\}$", line.strip())
        if match and int(match.group(2)) <= epoch:
            return match.group(1)
    return None


def proc_stat_start_ticks(stat_text: str) -> int:
    """`starttime` (field 22, clock ticks since boot) from a /proc/<pid>/stat
    line. Split after the LAST ')': the command name may hold spaces and ')'."""
    return int(stat_text.rsplit(")", 1)[1].split()[19])


def linux_start_epoch(pid: int) -> float | None:
    """A process's start as a wall-clock epoch, to the clock tick; None off Linux.

    psutil's `create_time` adds the boot-relative start to /proc/stat `btime`,
    which is WHOLE seconds, so it reads up to 1 s early. Measured 2026-10-27 on
    the fleet: btime sat 0.992 s before the true boot, and a process spawned
    just after a commit read as started BEFORE its reflog stamp in 58 of 60
    tries (0 of 60 with this). That is how `status` named web's previous commit
    after the 2026-10-26 HUP of 7c9a2772 (workers 07:49:13 CT, ff 07:49:14).

    ONLY A FALLBACK FOR AN AGED PROCESS `[2026-11-11]`. The boot moment comes
    from TODAY's wall-minus-boottime offset, and on WSL that offset drifts:
    every process's computed start slid ~1 s earlier per minute of wall time.
    Measured on the fleet:
    - live-odds-worker pid 246202 read 22:34:48.9Z at ~22:46Z and 22:33:44.4Z at
      23:39Z. That is before its 22:34:21Z ff, though it spawned at 22:34:53Z.
    - refresh-worker pid 225134 spawned after its 20:45:28Z ff, but read 106 s
      early by 22:4xZ, so `status` printed the pre-ff commit as STALE.
    - web's 15 h master read 9 min early.
    The ORDER of processes read at one moment is still right, because they share
    the offset. `role_start_epoch` prefers a wall-clock record made at spawn
    (`role_spawn_stamp`, `gunicorn_worker_boot_epoch`)."""
    try:
        ticks = proc_stat_start_ticks(Path(f"/proc/{int(pid)}/stat").read_text())
        boot = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    except Exception:
        return None


_SPAWN_STAMP_RE = re.compile(r"^local-.+-(\d{9,11})$")


def role_spawn_stamp(pid: int | None) -> float | None:
    """The supervisor's own wall-clock record of when it spawned this process.

    The record is the epoch in `SYNDICATE_INSTANCE_ID=local-<role>-<epoch>`, read
    from the process's own environ (that key only).
    - On a restart, the supervisor sets the stamp to `int(time.time())`
      immediately before `_spawn`.
    - At `up`, the stamp is the boot moment, taken just before the roles
      spawn. `SYNDICATE_GIT_COMMIT` is exact then anyway.
    The stamp is per process and fixed at exec, so unlike `linux_start_epoch` it
    does not drift with age.

    Measured 2026-11-11, the stamp against the role log's `==== start` line:
    refresh-worker 22:58:12 vs 22:58:12.6; web's master 08:32:11 vs 08:32:11.1.

    The stamp is whole seconds. `head_at` compares it with whole-second reflog
    stamps, so it reads post-ff for any spawn in the ff's own second or later.
    gunicorn workers inherit the MASTER's stamp, so web uses
    `gunicorn_worker_boot_epoch` instead."""
    if not pid:
        return None
    try:
        import psutil

        raw = read_marker(psutil.Process(int(pid)).environ(), "SYNDICATE_INSTANCE_ID") or ""
    except Exception:
        return None
    match = _SPAWN_STAMP_RE.match(raw.strip())
    return float(match.group(1)) if match else None


_ISO_PREFIX_RE = re.compile(rb"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z ")
_GUNICORN_TS_RE = re.compile(rb"\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) ([+-]\d{4})\]")


def gunicorn_worker_boot_epoch(pid: int, logs_dir: Path | None) -> float | None:
    """The wall-clock moment gunicorn logged `Booting worker with pid: <pid>`.

    The search covers `web.log`, then `web.log.1` (a running rotation copies the
    log there). It prefers the line's own ISO prefix (ms) over gunicorn's
    bracketed stamp (whole seconds). The line is exact for this pid: gunicorn
    writes it from inside the new worker, so it carries no clock drift.
    Measured 2026-11-11: worker 261286 logged 23:38:21.866Z, and its /proc start
    read 23:38:19.0Z."""
    if not logs_dir:
        return None
    needle = f"Booting worker with pid: {int(pid)}".encode()
    for name in ("web.log", "web.log.1"):
        path = Path(logs_dir) / name
        try:
            import mmap

            with path.open("rb") as handle, mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                end = len(mm)
                while True:
                    at = mm.rfind(needle, 0, end)
                    if at < 0:
                        break
                    after = mm[at + len(needle): at + len(needle) + 1]
                    if after.isdigit():          # pid 12 must not match pid 123
                        end = at
                        continue
                    line = mm[mm.rfind(b"\n", 0, at) + 1: at]
                    iso = _ISO_PREFIX_RE.match(line)
                    if iso:
                        return dt.datetime.fromisoformat(iso.group(1).decode()).replace(tzinfo=dt.timezone.utc).timestamp()
                    stamp = _GUNICORN_TS_RE.search(line)
                    if stamp:
                        return dt.datetime.strptime(b" ".join(stamp.groups()).decode(), "%Y-%m-%d %H:%M:%S %z").timestamp()
                    break
        except (OSError, ValueError):
            continue
    return None


def _plausible(record: float | None, estimate: float | None, now: float) -> bool:
    """Is the spawn-time record plausibly THIS process's start?

    It must sit within max(300 s, 5% of the process's age) of the /proc
    estimate. The drift measured 2026-11-11 was ~1.5% of age, and a record that
    belongs to another process is minutes or hours off."""
    if record is None:
        return False
    if estimate is None:
        return record <= now + 5
    return abs(record - estimate) <= max(300.0, 0.05 * max(0.0, now - estimate))


def role_start_epoch(pid: int | None, role: str = "", logs_dir: Path | None = None) -> float | None:
    """When the role's CODE was loaded, as a wall-clock epoch.

    For web, gunicorn's OLDEST worker: a HUP replaces the workers (which import
    the app) and keeps the master. For the workers, the process itself; its
    children are sims, started later.

    A wall-clock record made at spawn wins over the drifting /proc estimate
    (see `linux_start_epoch`):
    - workers use `role_spawn_stamp`;
    - web's oldest worker uses `gunicorn_worker_boot_epoch`, when `logs_dir` is
      given.
    Each record must be `_plausible` against the estimate. The estimate also
    picks web's oldest worker, which is safe because order at one moment does
    not drift.

    `head_at` compares this with whole-second reflog stamps, so a role started
    in the same second as an ff but BEFORE it still reads as after it. A deploy
    restarts after its ff, never before."""
    if not pid:
        return None
    try:
        import psutil

        def started(proc) -> float:
            precise = linux_start_epoch(proc.pid)
            return precise if precise is not None else proc.create_time()

        now = time.time()
        proc = psutil.Process(int(pid))
        if role == "web":
            kids = [(started(c), c.pid) for c in proc.children()]
            if kids:
                estimate, oldest = min(kids)
                booted = gunicorn_worker_boot_epoch(oldest, logs_dir)
                return booted if _plausible(booted, estimate, now) else estimate
        estimate = started(proc)
        stamp = role_spawn_stamp(pid)
        return stamp if _plausible(stamp, estimate, now) else estimate
    except Exception:
        return None


def role_code(pid: int | None, role: str = "", repo: Path = REPO_ROOT,
              logs_dir: Path | None = None) -> tuple[str, str]:
    """(commit, source) for what a role RUNS: HEAD at its start (`reflog`), else
    the env stamp (`env`, exact only for a role started by `up`).

    Measured 2026-10-02: live-odds-worker read `code=927d1787` from its env
    while it ran c1067485, which it loaded at a role-only restart (its split log
    line exists only in c1067485)."""
    started = role_start_epoch(pid, role, logs_dir=logs_dir)
    if started is not None:
        commit = head_at(started, repo)
        if commit:
            return commit, "reflog"
    return role_loaded_commit(pid) or "", "env"


# Paths no role imports or reads at runtime: a gap made only of these leaves a
# role's loaded code identical to HEAD's. `scripts/local_production.py` and
# `deploy/local/` are the SUPERVISOR and host install tooling -- no role imports
# them (only a comment in memory_observability.py names the file) -- so a change
# there needs `down`/`up` of the supervisor, not a role restart.
NON_RUNTIME_PATHSPECS = (":!.syndicate", ":!docs", ":!tests", ":!reports", ":!data", ":!*.md",
                         ":!scripts/local_production.py", ":!deploy/local")


def runtime_files_between(old: str, new: str, repo: Path = REPO_ROOT) -> list[str] | None:
    """Files that differ between two commits and could change what a role runs.

    None when git cannot answer (unknown commit, shallow clone, no git): the
    caller must treat that as STALE, never as current."""
    try:
        out = subprocess.run(
            ["git", "diff", "--name-only", old, new, "--", ".", *NON_RUNTIME_PATHSPECS],
            cwd=str(repo), capture_output=True, text=True, timeout=30,
        )
    except Exception:
        return None
    if out.returncode != 0:
        return None
    return [line for line in out.stdout.splitlines() if line.strip()]


def code_stamp_note(loaded: str, head: str, *, diff=runtime_files_between) -> str:
    """The `status` suffix for a role spawned on `loaded` while the checkout is at `head`.

    A commit-stamp comparison alone called every role STALE after a ledger-only
    fast-forward (2026-10-02: roles on `9856dd92`, HEAD `82bd182e`, one ledger
    commit between). Only a RUNTIME difference needs a restart."""
    if not loaded or not head or loaded == head:
        return ""
    files = diff(loaded, head)
    if files is None:
        return f" (HEAD {head[:8]}: STALE? cannot diff {loaded[:8]}..{head[:8]} -- treat as stale)"
    if not files:
        return f" (HEAD {head[:8]}: no role code changed -- nothing to load)"
    return f" (HEAD {head[:8]}: STALE -- {len(files)} runtime file(s) changed; restart the role to load HEAD)"


def _tail(path: Path, lines: int) -> list[str]:
    if lines <= 0 or not path.is_file():
        return []
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        handle.seek(max(0, size - 64 * 1024))
        return handle.read().decode("utf-8", errors="replace").splitlines()[-lines:]


def reload_progress(old_workers: set[int], current_workers: set[int], expected: int) -> str:
    """Where a HUP reload is: `booting` (fewer than `expected` new workers),
    `draining` (new set up, an old worker still alive), or `done`."""
    new = current_workers - old_workers
    if len(new) < expected:
        return "booting"
    if current_workers & old_workers:
        return "draining"
    return "done"


def _healthz_probe(port: int, timeout: float = 5.0) -> tuple[bool, float, str]:
    started = time.monotonic()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=timeout) as response:
            ok = response.status == 200
            via = response.headers.get("X-Syndicate-Health") or "flask"
            response.read()
        return ok, time.monotonic() - started, via
    except Exception as exc:  # noqa: BLE001 - every failure is a reading here
        return False, time.monotonic() - started, type(exc).__name__


def cmd_reload_web(args: argparse.Namespace) -> int:
    """Load new web code with a gunicorn HUP -- lane `web-restart-healthz` `[2026-10-06]`.

    WHY NOT TERM. On 2026-10-06 a session loaded web code by sending TERM to the
    gunicorn master (deploys.md 18:48:23Z). The master took ~2 min to drain and exit
    under a saturated host, the supervisor then restarted it, and between the old
    master closing its listener and the new one binding, `/healthz` was REFUSED
    (watchdog: down, Connection refused, 18:52:27Z), followed by ~8 min of cold
    workers. A HUP keeps the master and its listening socket: new workers boot (and
    import the new code) while the old ones drain, so a client waits at worst for a
    worker -- it is never refused. The supervisor sees no exit and keeps its pid.
    Polls `/healthz` every `--interval` s throughout and prints max latency and
    failures. Exit 0 only when every old worker is gone, the full new set is up, and
    `/healthz` answers 200; 1 otherwise (the reload is not confirmed -- go look)."""
    settings = settings_from_args(args)
    pidfile = settings.run_dir / PIDFILE_NAME
    if not pidfile.is_file():
        print("not running (no pidfile).")
        return 1
    info = json.loads(pidfile.read_text(encoding="utf-8"))
    master = (info.get("roles") or {}).get("web")
    port = int(info.get("port") or settings.port)
    try:
        import psutil

        proc = psutil.Process(int(master))
        cmdline = " ".join(proc.cmdline())
    except Exception as exc:  # noqa: BLE001
        print(f"web master {master} not readable ({type(exc).__name__}); nothing sent.")
        return 1
    if "gunicorn" not in cmdline or os.name == "nt":
        print("web is not a gunicorn master here (waitress/Windows); HUP does not apply -- use down/up.")
        return 1
    old = {c.pid for c in proc.children()}
    expected = int(args.workers or len(old) or 2)
    print(f"web master {master}: HUP; old workers {sorted(old)}; waiting for {expected} new", flush=True)
    os.kill(int(master), signal.SIGHUP)
    started = time.monotonic()
    deadline = started + float(args.timeout)
    probes = failures = 0
    worst = 0.0
    state = "booting"
    last_ok = False
    while time.monotonic() < deadline:
        ok, latency, via = _healthz_probe(port)
        probes += 1
        failures += 0 if ok else 1
        worst = max(worst, latency)
        last_ok = ok
        try:
            current = {c.pid for c in proc.children()}
        except Exception:  # noqa: BLE001 - the master itself died
            print("web master vanished during the reload -- the supervisor restarts it; NOT confirmed.")
            return 1
        state = reload_progress(old, current, expected)
        print(f"  +{time.monotonic() - started:5.1f}s healthz={'200' if ok else 'FAIL'} {latency:.2f}s via={via} "
              f"workers={sorted(current)} {state}", flush=True)
        if state == "done" and ok:
            break
        time.sleep(max(0.0, float(args.interval) - latency))
    print(f"RELOAD_WEB {json.dumps({'state': state, 'healthz_ok_last': last_ok, 'probes': probes, 'failures': failures, 'max_latency_s': round(worst, 2), 'elapsed_s': round(time.monotonic() - started, 1)}, sort_keys=True)}",
          flush=True)
    return 0 if state == "done" and last_ok else 1


def cmd_status(args: argparse.Namespace) -> int:
    settings = settings_from_args(args)
    pidfile = settings.run_dir / PIDFILE_NAME
    if not pidfile.is_file():
        print("not running (no pidfile).")
        return 1
    info = json.loads(pidfile.read_text(encoding="utf-8"))
    print(f"supervisor pid={info.get('supervisor_pid')} since {info.get('started_at')} state={info.get('state')}")
    try:
        import psutil
    except Exception:
        psutil = None  # type: ignore[assignment]
    head = git_commit()
    try:
        spec, local = load_role_spec(), parse_env_file(settings.env_file)
    except Exception:
        spec = local = None
    for name, pid in (info.get("roles") or {}).items():
        next_up = None
        if spec is not None and local is not None and name in PLAN_MEMORY_MB:
            try:
                env, _ = derive_role_env(name, spec, local, settings, snapshot=load_env_snapshot(settings, name), base_env={})
                next_up = _cap_mb(env.get(MEMORY_LIMIT_KEY))
            except Exception:
                next_up = None
        rss = "?"
        alive = False
        if psutil is not None and pid:
            try:
                proc = psutil.Process(int(pid))
                alive = proc.is_running()
                total = proc.memory_info().rss + sum(c.memory_info().rss for c in proc.children(recursive=True))
                rss = f"{total / 1024 / 1024:.0f} MB"
            except Exception:
                pass
        cap = memory_cap_label(role_running_memory_cap_mb(pid), next_up, PLAN_MEMORY_MB.get(name))
        loaded, source = role_code(pid, name, logs_dir=settings.logs_dir)
        code = ""
        if loaded:
            code = f"  code={loaded[:8]}" + ("" if source == "reflog" else "(env stamp)") + code_stamp_note(loaded, head)
        print(f"  {name:17} pid={pid} {'up' if alive else 'DOWN'}  rss={rss}" + (f" ({cap})" if cap else "")
              + f"  restarts={(info.get('restarts') or {}).get(name, 0)}" + code)
    port = int(info.get("port") or settings.port)
    for path in ("/healthz", "/api/ops/version"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=10) as response:
                body = response.read(300).decode("utf-8", errors="replace").replace("\n", " ")
                print(f"  GET {path} -> {response.status}  {body[:160]}")
        except Exception as exc:  # noqa: BLE001
            print(f"  GET {path} -> {type(exc).__name__}: {exc}")
    try:
        job_state = json.loads((settings.run_dir / "scheduled_jobs.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        job_state = {}
    for job in SCHEDULED_JOBS:
        row = job_state.get(job.name) or {}
        when = f"{'Mon ' if job.weekday == 0 else ''}{job.hour:02d}:{job.minute:02d}Z"
        if job.every_minutes:
            when = f"every {job.every_minutes}m"
        print(f"  job {job.name:21} {when:10} last_run={row.get('last_run_date', 'never')}  rc={row.get('last_rc', '-')}")
    for name in (info.get("roles") or {}):
        print(f"\n--- {name} (last {args.lines} lines) ---")
        for line in _tail(settings.logs_dir / f"{name}.log", args.lines):
            print(f"  {line}")
    return 0


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--home", help="state/data/logs dir (default: SYNDICATE_LOCAL_HOME, else %%LOCALAPPDATA%%\\SyndicateProd or ~/syndicate-prod)")
    parser.add_argument("--port", type=int, default=int(os.environ.get("SYNDICATE_LOCAL_PORT") or 10000))
    parser.add_argument("--host", default=os.environ.get("SYNDICATE_LOCAL_BIND") or "127.0.0.1",
                        help="web bind address; 127.0.0.1 unless you mean to expose it on the LAN")
    parser.add_argument("--state", choices=("redis", "file"), default="redis")
    parser.add_argument("--redis-url", default=os.environ.get("SYNDICATE_LOCAL_REDIS_URL") or "redis://127.0.0.1:6379/0")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="create the home dir and the secrets template")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("doctor", help="check everything `up` needs; starts nothing")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("env", help="print one role's derived env (secrets masked)")
    p.add_argument("--role", choices=ROLE_ORDER, required=True)
    p.add_argument("--unmask", action="store_true")
    p.set_defaults(func=cmd_env)

    p = sub.add_parser("up", help="seed once, start redis if needed, supervise the roles until stopped")
    p.add_argument("--roles", default=",".join(ROLE_ORDER))
    p.add_argument("--skip-bootstrap", action="store_true")
    p.add_argument("--allow-live-execution", action="store_true",
                   help="let the env file's SYNDICATE_EXECUTION_* through. Without this, money is always paper.")
    p.add_argument("--publish-loopback", action="store_true", help="point SYNDICATE_WEB_PUBLISH_URL at the local web")
    p.add_argument("--allow-missing-env-snapshot", action="store_true",
                   help="start roles that have no <home>/fleet_env/<role>.json (venue keys and *_AUTORUN switches then "
                        "come only from local_production.env); refused without this flag")
    p.add_argument("--no-tunnel", action="store_true")
    p.add_argument("--no-jobs", action="store_true", help="do not run the scheduled jobs (SCHEDULED_JOBS: the Render crons + data-backup)")
    p.add_argument("--web-start-timeout", type=float, default=180.0)
    p.set_defaults(func=cmd_up)

    p = sub.add_parser("down", help="stop a running `up`")
    p.add_argument("--timeout", type=float, default=90.0)
    p.add_argument("--unclaimed-ok", metavar="REASON", default="", help="stop without a refresh-worker deploy claim (recorded in logs/role_restarts.jsonl)")
    p.add_argument("--keep-odds-jobs", action="store_true", help="leave the roles' detached run_refresh_odds_job.py trees running (the pre-2026-10-08 behaviour)")
    p.set_defaults(func=cmd_down)

    p = sub.add_parser("backup", help="snapshot the data root + redis (hard-linked, keeps --keep), then the encrypted secrets backup; a scheduled job")
    p.add_argument("--dest", help="snapshot directory (default SYNDICATE_LOCAL_BACKUP_DIR, else <home>-backup)")
    p.add_argument("--keep", type=int, default=7)
    p.add_argument("--offdisk", help="archive directory (default SYNDICATE_LOCAL_BACKUP_OFFDISK_DIR, else /mnt/c/SyndicateBackup on WSL)")
    p.add_argument("--offdisk-keep", type=int, default=2)
    p.add_argument("--offdisk-retries", type=int, default=1, help="retry a failed archive write this many times")
    p.add_argument("--offdisk-retry-delay", type=float, default=300.0, help="seconds between archive attempts")
    p.add_argument("--no-offdisk", action="store_true")
    p.add_argument("--no-secrets", action="store_true",
                   help="skip the encrypted secrets backup that follows the data backup (fleet_secrets_backup.py)")
    p.set_defaults(func=cmd_backup_and_secrets)

    p = sub.add_parser("ci-run", help="the ci-suite cron: run_ci_suite.py in <home>/ci-checkout with a scrubbed env")
    p.set_defaults(func=cmd_ci_run)

    p = sub.add_parser("reload-web", help="load new web code by gunicorn HUP (rolling; never refuses), then confirm")
    p.add_argument("--timeout", type=float, default=300.0)
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--workers", type=int, default=0, help="new workers to wait for (default: as many as before)")
    p.set_defaults(func=cmd_reload_web)

    p = sub.add_parser("status", help="pids, memory, health, log tails")
    p.add_argument("--lines", type=int, default=8)
    p.set_defaults(func=cmd_status)

    args = parser.parse_args(list(argv))
    if hasattr(args, "roles") and isinstance(args.roles, str):
        args.roles = [r.strip() for r in args.roles.split(",") if r.strip()]
        unknown = [r for r in args.roles if r not in ROLE_ORDER]
        if unknown:
            parser.error(f"unknown role(s) {unknown}; known: {ROLE_ORDER}")
    return args


def main(argv: Iterable[str] | None = None) -> int:
    args = parse_args(list(argv if argv is not None else sys.argv[1:]))
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

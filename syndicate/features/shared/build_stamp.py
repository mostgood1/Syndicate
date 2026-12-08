"""Which build wrote this row: a code + env stamp for Bet slip picks and live rail rows. DEFAULT OFF.

WHY `[2026-12-08, lane fleet-ops-owner; user "lets proceed" to the unify-the-app list, item 5]`. Grades are read per
cell over weeks, while the fleet loads code (an ff) and env (a drained up) several times a week. Without a stamp a
grade cannot be split at a load, so a change and the weather around it read as one population. Each stamped row now
says which build wrote it.

SWITCH `SYNDICATE_BUILD_STAMP` = on | 1 | true | yes. Anything else, or absent = OFF: no field is added and the
row is byte-identical to today.

THE STAMP, `{"code": <12-hex>, "env": <16-hex>, "up": <12-hex> | absent}`:
- `code`: the commit the fleet checkout pointed at when THIS process first asked for a stamp (read from `.git`
  once, no subprocess). It is what the process imported: an ff that lands after the process started does not change
  it, and a board child spawned after the ff gets the new one. Falls back to `up` when `.git` cannot be read.
- `env`: sha256 over this process's `SYNDICATE_*` env keys and values, sorted, minus the per-process markers
  (`SYNDICATE_INSTANCE_ID`, `SYNDICATE_GIT_COMMIT`), first 16 hex. Only the hash leaves the process: no key name or
  value is written. Two rows with the same `env` ran with the same SYNDICATE_* switches.
- `up`: the `SYNDICATE_GIT_COMMIT` service marker, i.e. the commit at the role's last full `up` (a lower bound
  after an ff, which is why `code` is separate).

Both values are computed once per process and cached; a stamp costs a dict copy.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Mapping, MutableMapping

from syndicate.features.shared.service_identity import service_marker

ENV_SWITCH = "SYNDICATE_BUILD_STAMP"
FIELD = "build"
_VOLATILE = frozenset({"SYNDICATE_INSTANCE_ID", "SYNDICATE_GIT_COMMIT"})
_REPO = Path(__file__).resolve().parents[3]
_CACHE: dict[str, Any] = {}


def enabled(env: Mapping[str, str] | None = None) -> bool:
    raw = str((os.environ if env is None else env).get(ENV_SWITCH) or "").strip().lower()
    return raw in {"1", "on", "true", "yes"}


def _git_dir(repo: Path) -> Path | None:
    dot = repo / ".git"
    if dot.is_dir():
        return dot
    if dot.is_file():  # a worktree: "gitdir: <path>"
        text = dot.read_text(encoding="utf-8", errors="replace").strip()
        if text.startswith("gitdir:"):
            return Path(text[len("gitdir:"):].strip())
    return None


def head_commit(repo: Path | None = None) -> str | None:
    """The commit `repo`'s HEAD names, read from `.git` without running git. None when it cannot be read."""
    try:
        gd = _git_dir(repo or _REPO)
        if gd is None:
            return None
        head = (gd / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head or None
        ref = head[len("ref:"):].strip()
        common = gd
        cfile = gd / "commondir"
        if cfile.is_file():
            common = (gd / cfile.read_text(encoding="utf-8").strip()).resolve()
        for base in (gd, common):
            loose = base / ref
            if loose.is_file():
                return loose.read_text(encoding="utf-8").strip() or None
        packed = common / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split(" ", 1)
                if len(parts) == 2 and parts[1] == ref:
                    return parts[0]
    except OSError:
        return None
    return None


def env_hash(env: Mapping[str, str] | None = None) -> str:
    src = os.environ if env is None else env
    items = sorted((k, str(v)) for k, v in src.items() if k.startswith("SYNDICATE_") and k not in _VOLATILE)
    h = hashlib.sha256()
    for k, v in items:
        h.update(k.encode("utf-8", "replace") + b"=" + v.encode("utf-8", "replace") + b"\x00")
    return h.hexdigest()[:16]


def stamp() -> dict[str, str]:
    """This process's build stamp (cached after the first call)."""
    if "stamp" not in _CACHE:
        up = (service_marker("SYNDICATE_GIT_COMMIT") or "").strip()[:12]
        code = (head_commit() or "")[:12] or up
        out = {"code": code or "unknown", "env": env_hash()}
        if up:
            out["up"] = up
        _CACHE["stamp"] = out
    return dict(_CACHE["stamp"])


def apply(record: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Add the stamp to `record` when the switch is on and it has none. Off = untouched. Never raises."""
    try:
        if enabled() and FIELD not in record:
            record[FIELD] = stamp()
    except Exception:  # noqa: BLE001 - a stamp is never worth a lost row
        pass
    return record


def _reset_for_tests() -> None:
    _CACHE.clear()

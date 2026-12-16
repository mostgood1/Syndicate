"""Log-only heap census for the board child (lane `board-memory-owner`, 2026-12-16).

WHY. The board child (`pipeline.board_build_process --serve`) reaches ~5.8 GB inside its first build and is
recycled about hourly (12-16 21:59Z read: 28 anonymous mappings over 66 MB hold 3.4 GB resident, the ~64 MB glibc
arena heaps only 105 MB, the arena cap of 2 holding). So the growth is large buffers or big retained Python
containers, and nothing the child logs says which. This module answers that with ONE line per completed build:

    BOARD_CHILD_CENSUS {"pid":..,"build":n,"rss_mb":..,"types":[..],"containers":[..],"lru":[..],"strings":[..]}

Default OFF: `SYNDICATE_BOARD_PROCESS_CHILD_CENSUS` absent / 0 = no import cost, no work, behaviour unchanged.
`on` runs it after each of the child's first `SYNDICATE_BOARD_PROCESS_CHILD_CENSUS_MAX` (default 4) completed
builds, so the cost (a gc walk, seconds) is bounded per child. Read only: it frees nothing and changes no state.
Not a betting change.
"""
from __future__ import annotations

import gc
import json
import os
import sys
import time
from typing import Any

CENSUS_ENV = "SYNDICATE_BOARD_PROCESS_CHILD_CENSUS"
CENSUS_MAX_ENV = "SYNDICATE_BOARD_PROCESS_CHILD_CENSUS_MAX"
CENSUS_MAX_DEFAULT = 4
_TRUE = {"1", "true", "yes", "on"}
_BIG_LEN = 20_000
_TOP = 12


def census_enabled(env: "dict[str, str] | None" = None) -> bool:
    e = os.environ if env is None else env
    return str(e.get(CENSUS_ENV, "") or "").strip().lower() in _TRUE


def census_max(env: "dict[str, str] | None" = None) -> int:
    e = os.environ if env is None else env
    try:
        return max(0, int(str(e.get(CENSUS_MAX_ENV, "") or CENSUS_MAX_DEFAULT)))
    except ValueError:
        return CENSUS_MAX_DEFAULT


def _deep_sample_bytes(obj: Any, *, depth: int = 3, budget: int = 400) -> int:
    """Rough deep size of `obj`: shallow size plus a bounded walk. Estimate, not exact."""
    seen: set[int] = set()
    todo = [(obj, 0)]
    total = 0
    while todo and budget > 0:
        o, d = todo.pop()
        if id(o) in seen:
            continue
        seen.add(id(o))
        budget -= 1
        try:
            total += sys.getsizeof(o)
        except Exception:  # noqa: BLE001
            continue
        if d >= depth:
            continue
        if isinstance(o, dict):
            for k, v in list(o.items())[:50]:
                todo.append((k, d + 1))
                todo.append((v, d + 1))
        elif isinstance(o, (list, tuple, set, frozenset)):
            for v in list(o)[:50]:
                todo.append((v, d + 1))
    return total


def _estimated_deep_mb(container: Any) -> float:
    n = len(container)
    if n <= 0:
        return 0.0
    shallow = sys.getsizeof(container)
    if isinstance(container, dict):
        items = list(container.items())[:100]
        per = sum(_deep_sample_bytes(k) + _deep_sample_bytes(v) for k, v in items) / max(1, len(items))
    else:
        items = list(container)[:100]
        per = sum(_deep_sample_bytes(v) for v in items) / max(1, len(items))
    return (shallow + per * n) / (1024.0 * 1024.0)


def _module_owner_map() -> dict[int, str]:
    out: dict[int, str] = {}
    for name, mod in list(sys.modules.items()):
        d = getattr(mod, "__dict__", None)
        if not isinstance(d, dict):
            continue
        for attr, val in list(d.items()):
            if isinstance(val, (dict, list, set, tuple)) and len(val) >= 1000:
                out.setdefault(id(val), f"{name}.{attr}")
    return out


def _rss_mb() -> float | None:
    try:
        with open("/proc/self/status", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024.0, 1)
    except Exception:  # noqa: BLE001
        return None
    return None


def take_census(*, build: int = 0, top: int = _TOP) -> dict[str, Any]:
    """The census as a dict. Pure read; may take seconds on a multi-million object heap."""
    t0 = time.time()
    owners = _module_owner_map()
    type_n: dict[str, int] = {}
    type_b: dict[str, int] = {}
    big: list[tuple[int, str, int, Any]] = []
    lru: list[tuple[int, str]] = []
    strings: list[tuple[int, str, str]] = []
    objs = gc.get_objects()
    for o in objs:
        tn = type(o).__name__
        try:
            sz = sys.getsizeof(o)
        except Exception:  # noqa: BLE001
            continue
        type_n[tn] = type_n.get(tn, 0) + 1
        type_b[tn] = type_b.get(tn, 0) + sz
        if isinstance(o, (dict, list, set, tuple)):
            try:
                n = len(o)
            except Exception:  # noqa: BLE001
                continue
            if n >= _BIG_LEN:
                big.append((n, tn, sz, o))
        elif tn == "_lru_cache_wrapper":
            try:
                ci = o.cache_info()
                name = getattr(o, "__module__", "?") + "." + getattr(o, "__qualname__", getattr(o, "__name__", "?"))
                lru.append((int(ci.currsize), name))
            except Exception:  # noqa: BLE001
                pass
        elif isinstance(o, (str, bytes)) and sz >= 1_000_000:
            strings.append((sz, tn, repr(o[:60])))
    big.sort(key=lambda t: -t[0])
    containers = []
    for n, tn, sz, o in big[:top]:
        first = ""
        if isinstance(o, dict) and o:
            first = repr(next(iter(o)))[:80]
        containers.append({
            "type": tn, "len": n, "shallow_mb": round(sz / 1048576.0, 1),
            "deep_est_mb": round(_estimated_deep_mb(o), 1),
            "owner": owners.get(id(o), ""), "first_key": first,
        })
    types = sorted(type_b.items(), key=lambda kv: -kv[1])[:top]
    del objs, big
    return {
        "pid": os.getpid(), "build": int(build), "rss_mb": _rss_mb(),
        "gc_objects": sum(type_n.values()),
        "types": [{"type": k, "n": type_n[k], "shallow_mb": round(v / 1048576.0, 1)} for k, v in types],
        "containers": containers,
        "lru": [{"name": nm, "currsize": cs} for cs, nm in sorted(lru, reverse=True)[:top] if cs > 0],
        "strings": [{"type": tn, "mb": round(sz / 1048576.0, 1), "head": h} for sz, tn, h in sorted(strings, reverse=True)[:5]],
        "census_s": round(time.time() - t0, 2),
    }


def census_line(build: int = 0) -> str:
    return "BOARD_CHILD_CENSUS " + json.dumps(take_census(build=build), separators=(",", ":"), default=str)

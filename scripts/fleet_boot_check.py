"""Post-boot fleet check: web health, Redis not empty, WSL DNS. Read-only; optional email on failure.

Run it ~5 min after a boot or a logon (a Windows task can call it). It never repairs anything:
the 12-09 Redis boot race and the 11-30 WSL DNS death were both found late because nothing looked.

    python scripts/fleet_boot_check.py [--base-url http://127.0.0.1:10000] [--redis-floor 100] [--email]

Exit 0 = all pass, 1 = any FAIL. A probe that cannot run is a FAIL (unknown is not healthy).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))


def check_healthz(fetch: Callable[[str], int], base_url: str) -> dict[str, Any]:
    try:
        code = fetch(base_url.rstrip("/") + "/healthz")
    except Exception as exc:
        return {"name": "healthz", "ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    return {"name": "healthz", "ok": code == 200, "detail": f"HTTP {code}"}


def check_redis(dbsize: Callable[[], int], floor: int) -> dict[str, Any]:
    try:
        n = int(dbsize())
    except Exception as exc:
        return {"name": "redis_dbsize", "ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    return {"name": "redis_dbsize", "ok": n >= floor, "detail": f"dbsize={n} floor={floor}"}


def check_dns(resolve: Callable[[str], bool], host: str = "api.the-odds-api.com") -> dict[str, Any]:
    try:
        ok = bool(resolve(host))
    except Exception as exc:
        return {"name": "wsl_dns", "ok": False, "detail": f"{type(exc).__name__}: {exc}"}
    return {"name": "wsl_dns", "ok": ok, "detail": f"{host} {'resolves' if ok else 'does NOT resolve'} inside WSL"}


def _fetch(url: str) -> int:
    with urllib.request.urlopen(url, timeout=15) as response:
        return int(response.status)


def _wsl(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(["wsl", "--", *cmd], capture_output=True, text=True, timeout=30)


def _dbsize() -> int:
    out = _wsl(["redis-cli", "dbsize"])
    return int(out.stdout.strip().split()[-1])


def _resolve(host: str) -> bool:
    return _wsl(["getent", "hosts", host]).returncode == 0


def run(base_url: str, floor: int, fetch=_fetch, dbsize=_dbsize, resolve=_resolve) -> dict[str, Any]:
    checks = [check_healthz(fetch, base_url), check_redis(dbsize, floor), check_dns(resolve)]
    return {"at": dt.datetime.now(dt.timezone.utc).isoformat(), "ok": all(c["ok"] for c in checks), "checks": checks}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:10000")
    parser.add_argument("--redis-floor", type=int, default=100)
    parser.add_argument("--email", action="store_true", help="email Amyn through alert_mailer when any check fails")
    args = parser.parse_args(argv)
    result = run(args.base_url, args.redis_floor)
    print(json.dumps(result, indent=2))
    if args.email and not result["ok"]:
        import alert_mailer
        import local_production as lp

        failed = [c for c in result["checks"] if not c["ok"]]
        body = "Post-boot fleet check failed:\n" + "\n".join(f"- {c['name']}: {c['detail']}" for c in failed)
        alert_mailer.deliver(lp.Settings(home=lp.default_home()),
                             [{"kind": "alert", "subject": "fleet boot check FAILED", "body": body}],
                             dt.datetime.now(dt.timezone.utc))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Fleet Status page for the in-app /ops console (lane surface-consistency-oversight, 2026-12-14).

User 12-14 ("yes do it", reach = home network + Tailscale now, public later): one signed-in page with what owners
and the user otherwise ask a Claude session to look up. Plan: docs/ai_context/ops_console_plan.md.

Run by the Windows task `Syndicate ops status collect` every 5 minutes (Idle, IgnoreNew, 4-minute limit), or on the
Linux laptop by the user timer `syndicate-ops-status.timer` (12-22 port, scripts/ops_status/systemd/). No Claude, no LLM. Writes `<data root>/reports/ops_status/index.html` and `status.json`; web only reads them
(`syndicate/blueprints/ops_status.py`, default off). Fleet ops' nine conditions (12-14):

  1. Never wake WSL: `wsl -l --running` first; when it is down, write nothing to the data root (it is inside WSL),
     record "fleet down/compacting" in the local copy, and stop.
  2. Supervisor files are read directly (`run/supervisor.json`, `run/scheduled_jobs.json`, `run/watchdog_state.json`
     restarts, the tail of `logs/fleet_events.jsonl`). Never `local_production.py status`. `run/env_before_*.json`
     hold role env: never opened.
  3. Logs: seek-from-end tails only (TAIL_BYTES).
  4. Redis: PING, DBSIZE, INFO memory only.
  5. Each output: temp file, then os.replace in the same directory.
  6. Missing sims: from the served game-chips feed, recomputed only when its `published_at` changes.
  7. No secret values: never reads fleet_env/, local_production.env, alerts.env or an env-snapshot file; the mailer
     outbox gives subjects and times only.
  8. A run over 60 s logs SLOW_RUN in the local log.
  9. Sets no SYNDICATE_ service marker (it starts no fleet code).

Every section carries its own `read_at` and `error`, so one broken source shows as stale, not as a blank page.
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as dt
import html
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable

DISTRO = "Ubuntu-24.04"
# LAPTOP (2026-12-22): on Linux the fleet is local, so there is no WSL to wake and the paths live under the home directory.
_LINUX = os.name != "nt"
DEFAULT_HOME = os.path.expanduser("~/syndicate-prod") if _LINUX else rf"\\wsl$\{DISTRO}\home\amyn\syndicate-prod"
LOCAL_DIR = Path(os.path.expanduser("~/ops_status")) if _LINUX else Path(r"C:\SyndicateProd\ops_status")
SURFACE_HISTORY = (Path(os.path.expanduser("~/surface_consistency/history.jsonl")) if _LINUX
                   else Path(r"C:\SyndicateProd\surface_consistency\history.jsonl"))
BASE_URL = "http://127.0.0.1:10000"
TAIL_BYTES = 2_000_000
SLOW_RUN_S = 60.0
ROLE_LOGS = ("web", "refresh-worker", "live-odds-worker")
SUPERVISOR_FILES = ("supervisor.json", "scheduled_jobs.json")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    return value.isoformat(timespec="seconds").replace("+00:00", "Z")


def section(fn: Callable[[], Any]) -> dict[str, Any]:
    """Run one source; never raise. {read_at, data} or {read_at, error}."""
    started = _now()
    try:
        return {"read_at": _iso(started), "data": fn()}
    except Exception as exc:  # one broken source must not blank the page
        return {"read_at": _iso(started), "error": f"{type(exc).__name__}: {str(exc)[:200]}"}


def tail_lines(path: Path, nbytes: int = TAIL_BYTES) -> list[str]:
    """The last `nbytes` of a file as lines (the first, partial line dropped). Seek-from-end only."""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        start = max(0, size - nbytes)
        handle.seek(start)
        raw = handle.read()
    lines = raw.decode("utf-8", errors="replace").splitlines()
    return lines[1:] if start > 0 and lines else lines


def write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


# ------------------------------------------------------------------ sources


def wsl_running(distro: str = DISTRO) -> bool:
    if _LINUX:
        return True  # the fleet is this host; nothing to wake
    out = subprocess.run(["wsl.exe", "-l", "--running"], capture_output=True, timeout=20, creationflags=NO_WINDOW)
    text = out.stdout.decode("utf-16-le", errors="ignore") if b"\x00" in out.stdout else out.stdout.decode(errors="ignore")
    return distro.lower() in text.replace("\x00", "").lower()


def read_fleet(home: Path, now: dt.datetime) -> dict[str, Any]:
    run = home / "run"
    sup = json.loads((run / "supervisor.json").read_text(encoding="utf-8"))
    jobs = json.loads((run / "scheduled_jobs.json").read_text(encoding="utf-8"))
    try:
        restarts = json.loads((run / "watchdog_state.json").read_text(encoding="utf-8")).get("restarts") or {}
    except (OSError, ValueError):
        restarts = {}
    events = []
    for line in tail_lines(home / "logs" / "fleet_events.jsonl", 400_000)[-400:]:
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    job_rows = []
    for name, job in sorted(jobs.items()):
        if not isinstance(job, dict):
            continue
        job_rows.append({"job": name, "last_run_date": job.get("last_run_date"), "started_at": job.get("started_at"),
                         "finished_at": job.get("finished_at"), "last_rc": job.get("last_rc")})
    notable = [e for e in events if e.get("event") not in {"job_start", "job_finish"}][-15:]
    failed = [e for e in events if e.get("event") == "job_finish" and e.get("rc") not in (0, None)][-10:]
    return {
        "state": sup.get("state"), "started_at": sup.get("started_at"), "port": sup.get("port"),
        "roles": sup.get("roles") or {}, "supervisor_restarts": sup.get("restarts") or {},
        "watchdog_restarts": restarts, "jobs": job_rows, "recent_events": notable, "failed_jobs": failed,
    }


def _memory_line(lines: list[str], marker: str) -> dict[str, Any] | None:
    for line in reversed(lines):
        if marker in line and "{" in line:
            try:
                payload = json.loads(line[line.index("{"):])
            except ValueError:
                continue
            keep = ("memory_current_mb", "memory_max_mb", "memory_pct_of_max", "stage", "sport")
            return {"at": line.split(" ", 1)[0], **{k: payload.get(k) for k in keep if k in payload}}
    return None


def read_roles(home: Path) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for role in ROLE_LOGS:
        lines = tail_lines(home / "logs" / f"{role}.log")
        out[role] = {
            "last_line_at": next((l.split(" ", 1)[0] for l in reversed(lines) if l[:4].isdigit()), None),
            "memory": _memory_line(lines, "CONTAINER_MEMORY") or _memory_line(lines, "MEMORY_WATCHDOG"),
        }
    return out


def read_builds(home: Path) -> dict[str, Any]:
    """BUILD_SPAN_EXIT stage=<s> elapsed_s=<x> in the refresh-worker log tail: last and max per stage."""
    stages: dict[str, dict[str, Any]] = {}
    for line in tail_lines(home / "logs" / "refresh-worker.log"):
        if "BUILD_SPAN_EXIT" not in line:
            continue
        fields = dict(part.split("=", 1) for part in line.split() if "=" in part)
        stage, elapsed = fields.get("stage"), fields.get("elapsed_s")
        try:
            seconds = float(elapsed)
        except (TypeError, ValueError):
            continue
        row = stages.setdefault(stage, {"stage": stage, "n": 0, "max_s": 0.0})
        row["n"] += 1
        row["max_s"] = max(row["max_s"], seconds)
        row["last_s"], row["last_at"] = seconds, line.split(" ", 1)[0]
    return {"stages": sorted(stages.values(), key=lambda r: -r["max_s"])[:15]}


def redis_command(*parts: str, host: str = "127.0.0.1", port: int = 6379) -> bytes:
    allowed = {("PING",), ("DBSIZE",), ("INFO", "memory")}
    if tuple(parts) not in allowed:
        raise ValueError(f"redis command not allowed: {parts}")
    payload = f"*{len(parts)}\r\n" + "".join(f"${len(p)}\r\n{p}\r\n" for p in parts)
    # 10 s, not 3: 67 of ~1,312 runs 12-14..12-19 timed out at 3 s on a busy host (Redis answered on retry).
    with socket.create_connection((host, port), timeout=10) as sock:
        sock.sendall(payload.encode())
        sock.settimeout(10)
        chunks, data = [], b""
        while True:
            chunk = sock.recv(65536)
            if not chunk:
                break
            chunks.append(chunk)
            data = b"".join(chunks)
            if data.startswith((b"+", b":", b"-")) and data.endswith(b"\r\n"):
                break
            if data.startswith(b"$"):
                head, _, rest = data.partition(b"\r\n")
                if len(rest) >= int(head[1:]) + 2:
                    break
        return data


def read_redis() -> dict[str, Any]:
    ping = redis_command("PING").strip().decode(errors="replace")
    dbsize = redis_command("DBSIZE").strip().decode(errors="replace").lstrip(":")
    info = redis_command("INFO", "memory").decode(errors="replace")
    fields = dict(line.split(":", 1) for line in info.splitlines() if ":" in line)
    return {"ping": ping, "dbsize": int(dbsize) if dbsize.isdigit() else dbsize,
            "used_memory_human": fields.get("used_memory_human", "").strip(),
            "used_memory_peak_human": fields.get("used_memory_peak_human", "").strip(),
            "maxmemory_human": fields.get("maxmemory_human", "").strip()}


class _MemoryStatus(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _read_host_linux() -> dict[str, Any]:
    info: dict[str, float] = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, rest = line.partition(":")
        info[key] = float(rest.split()[0]) * 1024.0  # kB -> bytes
    gb = 1024 ** 3
    total, avail = info.get("MemTotal", 0.0), info.get("MemAvailable", 0.0)
    swap_total, swap_free = info.get("SwapTotal", 0.0), info.get("SwapFree", 0.0)
    disk = shutil.disk_usage("/")
    return {"memory_load_pct": round(100.0 * (1 - avail / total)) if total else 0,
            "ram_free_gb": round(avail / gb, 1), "ram_total_gb": round(total / gb, 1),
            "commit_free_gb": round((avail + swap_free) / gb, 1), "commit_total_gb": round((total + swap_total) / gb, 1),
            "c_free_gb": round(disk.free / gb, 1)}


def read_host() -> dict[str, Any]:
    if _LINUX:
        return _read_host_linux()
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(_MemoryStatus)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    gb = 1024 ** 3
    disk = shutil.disk_usage("C:\\")
    return {"memory_load_pct": status.dwMemoryLoad,
            "ram_free_gb": round(status.ullAvailPhys / gb, 1), "ram_total_gb": round(status.ullTotalPhys / gb, 1),
            "commit_free_gb": round(status.ullAvailPageFile / gb, 1),
            "commit_total_gb": round(status.ullTotalPageFile / gb, 1),
            "c_free_gb": round(disk.free / gb, 1)}


TASKS_REFRESH_S = 15 * 60
TASKS_TIMEOUT_S = 45


def _systemd_time(text: str) -> str | None:
    """"Tue 2026-12-22 17:20:00 UTC" -> "2026-12-22T17:20:00" (a zone other than UTC is appended); "" / "n/a" -> None."""
    parts = text.split()
    if len(parts) >= 3 and "-" in parts[1]:
        zone = f" {parts[3]}" if len(parts) > 3 and parts[3] != "UTC" else ""
        return f"{parts[1]}T{parts[2]}{zone}"
    return None


def _parse_show(out: str) -> dict[str, dict[str, str]]:
    """`systemctl show` over several units: blank-line separated blocks of KEY=VALUE, keyed by Id."""
    res: dict[str, dict[str, str]] = {}
    for block in out.strip().split("\n\n"):
        row = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        if row.get("Id"):
            res[row["Id"]] = row
    return res


def _query_tasks_linux() -> list[dict[str, Any]]:
    """The laptop's ported tasks: one row per `syndicate-*.timer` (user units), same shape as the Windows rows."""
    def show(units: list[str], props: str) -> dict[str, dict[str, str]]:
        out = subprocess.run(["systemctl", "--user", "show", "-p", props, *units], capture_output=True, text=True,
                             timeout=TASKS_TIMEOUT_S).stdout
        return _parse_show(out)
    listed = subprocess.run(["systemctl", "--user", "list-unit-files", "syndicate-*.timer", "--no-legend"],
                            capture_output=True, text=True, timeout=TASKS_TIMEOUT_S).stdout.split()
    timers = sorted({u for u in listed if u.endswith(".timer")})
    if not timers:
        return []
    trow = show(timers, "Id,ActiveState,NextElapseUSecRealtime,LastTriggerUSec")
    srow = show([t[:-6] + ".service" for t in timers], "Id,ActiveState,Result,ExecMainStatus")
    rows = []
    for t in timers:
        tr, sr = trow.get(t, {}), srow.get(t[:-6] + ".service", {})
        running = sr.get("ActiveState") in ("active", "activating")
        failed = sr.get("Result") not in (None, "", "success") or sr.get("ActiveState") == "failed"
        rows.append({"name": t[:-6], "state": "Running" if running else ("Ready" if tr.get("ActiveState") == "active" else "Disabled"),
                     "last_run": _systemd_time(tr.get("LastTriggerUSec", "")), "last_result": 1 if failed else 0,
                     "next_run": _systemd_time(tr.get("NextElapseUSecRealtime", "")),
                     "ok": running or not failed})
    return sorted(rows, key=lambda r: (r["ok"], r["name"]))


def _query_tasks() -> list[dict[str, Any]]:
    if _LINUX:
        return _query_tasks_linux()
    # `-TaskName 'Syndicate*'` filters inside the cmdlet (about 1 s here) instead of piping every task through
    # Where-Object. The child inherits this run's Idle class and starved under host memory pressure: 261 of ~1,312
    # runs 12-14..12-19 timed out at 60 s, the cause of nearly all SLOW_RUN lines.
    script = ("Get-ScheduledTask -TaskName 'Syndicate*' | ForEach-Object { "
              "$i = Get-ScheduledTaskInfo -InputObject $_; [pscustomobject]@{ name=$_.TaskName; state=[string]$_.State; "
              "last_run=$i.LastRunTime.ToUniversalTime().ToString('s'); last_result=$i.LastTaskResult; "
              "next_run=if ($i.NextRunTime) { $i.NextRunTime.ToUniversalTime().ToString('s') } else { $null } } } "
              "| ConvertTo-Json -Compress")
    out = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=TASKS_TIMEOUT_S, creationflags=NO_WINDOW)
    rows = json.loads(out.stdout or "[]")
    rows = rows if isinstance(rows, list) else [rows]
    for row in rows:
        result = row.get("last_result")
        # 0 = success, 267009 = running, 267011 = not yet run; a task that is Running now is fine whatever its last code
        row["ok"] = result in (0, 267009, 267011) or row.get("state") == "Running"
    return sorted(rows, key=lambda r: (r.get("ok", False), r.get("name") or ""))


def read_tasks(cache_path: Path, *, now: float | None = None,
               query: Callable[[], list[dict[str, Any]]] = _query_tasks) -> dict[str, Any]:
    """Windows tasks, re-queried at most every TASKS_REFRESH_S; a failed query serves the last good list as stale."""
    now = time.time() if now is None else now
    try:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cached = {}
    if cached.get("rows") is not None and now - float(cached.get("at") or 0) < TASKS_REFRESH_S:
        return {"rows": cached["rows"], "queried_at": cached.get("queried_at"), "stale": False}
    try:
        rows = query()
    except Exception as exc:
        if cached.get("rows") is None:
            raise
        return {"rows": cached["rows"], "queried_at": cached.get("queried_at"), "stale": True,
                "stale_reason": f"{type(exc).__name__}"}
    queried_at = _iso(_now())
    write_atomic(cache_path, json.dumps({"at": now, "queried_at": queried_at, "rows": rows}))
    return {"rows": rows, "queried_at": queried_at, "stale": False}


def _token_header(base_url: str) -> dict[str, str]:
    """The site sign-in (2026-12-30) answers 401 to a request with no session. The ops token is the way in for local scripts."""
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from _base_url import admin_token
        token = admin_token(base_url)
    except Exception:  # noqa: BLE001 -- no token is the same as before: the read fails visibly, the section reports it
        token = ""
    return {"X-Admin-Token": token} if token else {}


_SIMS_CACHE: dict[str, Any] = {}


def read_missing_sims(base_url: str, cache_path: Path) -> dict[str, Any]:
    """Non-final games on today's board with no simulated final line. Recomputed only when published_at changes."""
    request = urllib.request.Request(f"{base_url}/api/board/game-chips", headers=_token_header(base_url))
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.loads(response.read().decode("utf-8"))
    published = payload.get("published_at")
    try:
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cached = {}
    if cached.get("published_at") == published and published:
        return cached
    per_sport: dict[str, dict[str, int]] = {}
    missing = []
    for chip in payload.get("chips") or []:
        sport, state = chip.get("sport") or "?", str(chip.get("state") or "")
        counts = per_sport.setdefault(sport, {"games": 0, "not_final": 0, "no_sim": 0})
        counts["games"] += 1
        if state == "final":
            continue
        counts["not_final"] += 1
        if not ((chip.get("intervals") or {}).get("final")):
            counts["no_sim"] += 1
            missing.append({"sport": sport, "matchup": chip.get("matchup"), "state": state,
                            "start": chip.get("start_time_utc"), "league": chip.get("league_display")})
    result = {"published_at": published, "date": payload.get("date"), "per_sport": per_sport,
              "missing": missing[:60], "missing_total": len(missing)}
    write_atomic(cache_path, json.dumps(result))
    return result


def read_alerts(home: Path) -> dict[str, Any]:
    lines = [l for l in tail_lines(home / "logs" / "alert_mailer.log", 400_000) if l.strip()][-40:]
    try:
        outbox = json.loads((home / "run" / "alert_outbox.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        outbox = {}
    queued = [{"kind": q.get("kind"), "subject": str(q.get("subject") or "")[:160], "at": q.get("queued_at")}
              for q in (outbox.get("queue") or []) if isinstance(q, dict)]
    return {"log": [l[:300] for l in reversed(lines)], "queued": queued, "last_sent_at": outbox.get("last_sent_at")}


def read_surfaces(path: Path = SURFACE_HISTORY) -> list[dict[str, Any]]:
    rows = []
    for line in tail_lines(path, 600_000)[-14:]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        checks = r.get("checks") or {}
        rows.append({"date": r.get("date"), "rc": r.get("rc"), "read_to": r.get("read_to"),
                     "over": [k for k, c in checks.items() if isinstance(c, dict) and c.get("verdict") == "OVER"],
                     "n_checks": len(checks), "fetch_errors": sorted((r.get("fetch_errors") or {}).keys())})
    return list(reversed(rows))


# ------------------------------------------------------------------ render


def _e(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _table(headers: list[str], rows: list[list[Any]]) -> str:
    head = "".join(f"<th>{_e(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body or '<tr><td colspan=9>none</td></tr>'}</tbody></table>"


def _card(title: str, sec: dict[str, Any], inner: Callable[[Any], str]) -> str:
    meta = f"read {_e(sec.get('read_at'))}"
    if "error" in sec:
        return f"<section><h2>{_e(title)}</h2><p class=bad>Unavailable: {_e(sec['error'])}</p><p class=m>{meta}</p></section>"
    return f"<section><h2>{_e(title)}</h2>{inner(sec.get('data'))}<p class=m>{meta}</p></section>"


def render(status: dict[str, Any]) -> str:
    s = status["sections"]
    parts = []
    parts.append(_card("Fleet", s["fleet"], lambda d: (
        f"<p>Supervisor <b>{_e(d['state'])}</b> since {_e(d['started_at'])}; roles "
        + ", ".join(f"{_e(k)} pid {_e(v)}" for k, v in (d.get("roles") or {}).items())
        + f". Restarts (supervisor): {_e(d.get('supervisor_restarts'))}; (watchdog): {_e(d.get('watchdog_restarts'))}.</p>"
        + "<h3>Failed jobs (recent)</h3>" + _table(["job", "rc", "at"], [[e.get("job"), e.get("rc"), e.get("ts")] for e in d["failed_jobs"]])
        + "<h3>Recent events</h3>" + _table(["event", "detail", "at"], [[e.get("event"), e.get("role") or e.get("job") or "", e.get("ts")] for e in d["recent_events"]])
        + "<h3>Supervisor jobs</h3>" + _table(["job", "last day", "started", "finished", "rc"],
                                              [[j["job"], j["last_run_date"], j["started_at"], j["finished_at"], j["last_rc"]] for j in d["jobs"]]))))
    parts.append(_card("Roles", s["roles"], lambda d: _table(
        ["role", "last log line", "memory MB", "of max", "stage"],
        [[r, v.get("last_line_at"), (v.get("memory") or {}).get("memory_current_mb"),
          (v.get("memory") or {}).get("memory_pct_of_max"), (v.get("memory") or {}).get("stage")] for r, v in d.items()])))
    parts.append(_card("Redis", s["redis"], lambda d: _table(["ping", "keys", "used", "peak", "max"],
        [[d["ping"], d["dbsize"], d["used_memory_human"], d["used_memory_peak_human"], d["maxmemory_human"]]])))
    parts.append(_card("Host", s["host"], lambda d: _table(["memory load %", "RAM free GB", "commit free GB", "disk free GB"],
        [[d["memory_load_pct"], f"{d['ram_free_gb']} of {d['ram_total_gb']}", f"{d['commit_free_gb']} of {d['commit_total_gb']}", d["c_free_gb"]]])))
    parts.append(_card("Board build stages (refresh-worker log tail)", s["builds"], lambda d: _table(
        ["stage", "last s", "max s", "n", "last at"], [[r["stage"], r.get("last_s"), r["max_s"], r["n"], r.get("last_at")] for r in d["stages"]])))
    parts.append(_card("Games with no sim (today's board, not final)", s["missing_sims"], lambda d: (
        _table(["sport", "games", "not final", "no sim"], [[k, v["games"], v["not_final"], v["no_sim"]] for k, v in sorted(d["per_sport"].items())])
        + f"<p class=m>board published {_e(d.get('published_at'))}; {_e(d.get('missing_total'))} without a sim</p>"
        + _table(["sport", "game", "state", "start"], [[m["sport"], m["matchup"], m["state"], m["start"]] for m in d["missing"][:30]]))))
    parts.append(_card("Windows tasks (Syndicate*)", s["tasks"], lambda d: (
        f"<p class=m>queried {_e(d.get('queried_at'))}" + (" (STALE: the latest query failed)" if d.get("stale") else "") + "</p>"
        + _table(["task", "state", "last run (UTC)", "result", "next run (UTC)"],
                 [[("" if r.get("ok") else "FAIL ") + str(r.get("name")), r.get("state"), r.get("last_run"), r.get("last_result"), r.get("next_run")] for r in d["rows"]]))))
    parts.append(_card("Alerts (email)", s["alerts"], lambda d: (
        f"<p>Last sent {_e(d.get('last_sent_at'))}; queued {len(d['queued'])}.</p>"
        + _table(["queued kind", "subject", "at"], [[q["kind"], q["subject"], q["at"]] for q in d["queued"]])
        + "<pre>" + _e("\n".join(d["log"][:25])) + "</pre>")))
    parts.append(_card("Surface consistency (daily)", s["surfaces"], lambda d: _table(
        ["date", "rc", "checks", "over", "fetch failed"], [[r["date"], r["rc"], r["n_checks"], ", ".join(r["over"]), ", ".join(r["fetch_errors"])] for r in d])))
    return ("<!doctype html><html lang=en><head><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Fleet Status</title><style>"
            ":root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--m:#5b6475;--line:#dde1e8;--bad:#b3261e}"
            "@media (prefers-color-scheme:dark){:root{--bg:#12151b;--card:#1a1e26;--ink:#e6e9ef;--m:#9aa3b2;--line:#2a303b;--bad:#ff8a80}}"
            "body{margin:0;padding:16px;background:var(--bg);color:var(--ink);font:14px/1.4 system-ui,sans-serif}"
            "section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px 16px;margin:0 0 12px}"
            "h1{font-size:18px;margin:0 0 12px}h2{font-size:15px;margin:0 0 8px}h3{font-size:13px;margin:12px 0 4px;color:var(--m)}"
            "table{border-collapse:collapse;width:100%;font-size:13px}th,td{text-align:left;padding:3px 8px;border-bottom:1px solid var(--line)}"
            "th{color:var(--m);font-weight:500}.m{color:var(--m);font-size:12px;margin:6px 0 0}.bad{color:var(--bad)}"
            "pre{font-size:12px;white-space:pre-wrap;color:var(--m)}</style></head><body>"
            f"<h1>Fleet Status</h1><p class=m>Collected {_e(status['collected_at'])} in {_e(status['elapsed_s'])} s by the "
            "Windows task Syndicate ops status collect (every 5 minutes). Times are UTC.</p>"
            + "".join(parts) + "</body></html>")


# ------------------------------------------------------------------ main


def collect(home: Path, base_url: str, local_dir: Path) -> dict[str, Any]:
    started = time.monotonic()
    now = _now()
    sections = {
        "fleet": section(lambda: read_fleet(home, now)),
        "roles": section(lambda: read_roles(home)),
        "redis": section(read_redis),
        "host": section(read_host),
        "builds": section(lambda: read_builds(home)),
        "missing_sims": section(lambda: read_missing_sims(base_url, local_dir / "missing_sims_cache.json")),
        "tasks": section(lambda: read_tasks(local_dir / "tasks_cache.json")),
        "alerts": section(lambda: read_alerts(home)),
        "surfaces": section(read_surfaces),
    }
    return {"collected_at": _iso(now), "elapsed_s": round(time.monotonic() - started, 1), "sections": sections}


def _log(local_dir: Path, text: str) -> None:
    local_dir.mkdir(parents=True, exist_ok=True)
    with (local_dir / "collect.log").open("a", encoding="utf-8") as handle:
        handle.write(f"{_iso(_now())} {text}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--home", default=DEFAULT_HOME)
    parser.add_argument("--base-url", default=BASE_URL)
    parser.add_argument("--local-dir", default=str(LOCAL_DIR))
    parser.add_argument("--print", action="store_true", help="print a one-line summary per section")
    args = parser.parse_args(argv)
    local_dir = Path(args.local_dir)
    if not wsl_running():
        _log(local_dir, "WSL_DOWN fleet down/compacting; nothing written to the data root")
        write_atomic(local_dir / "status.json", json.dumps({"collected_at": _iso(_now()), "fleet": "down/compacting"}))
        print("WSL down: skipped")
        return 0
    home = Path(args.home)
    status = collect(home, args.base_url, local_dir)
    out_dir = home / "data" / "reports" / "ops_status"
    write_atomic(out_dir / "status.json", json.dumps(status, default=str))
    write_atomic(out_dir / "index.html", render(status))
    errors = [k for k, v in status["sections"].items() if "error" in v]
    _log(local_dir, f"OK elapsed_s={status['elapsed_s']} errors={errors}")
    if status["elapsed_s"] > SLOW_RUN_S:
        _log(local_dir, f"SLOW_RUN elapsed_s={status['elapsed_s']}")
    if args.print:
        for key, value in status["sections"].items():
            print(key, "ERROR " + value["error"] if "error" in value else "ok")
    print(f"elapsed_s={status['elapsed_s']} errors={errors}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

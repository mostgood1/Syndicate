"""Fleet-ops owner's panel for Owner Watch (lane fleet-ops-owner, area fleet-ops; Amyn 12-02 "add/optimize these
ops dashboards to provide necessary information to each owner"). READ-ONLY: it reads the fleet's run/ state files,
the tails of the role logs, /proc on the WSL distro (over \\\\wsl.localhost), the fleet checkout's HEAD, and the repo's
deploy claims. It restarts, deploys, prices, stakes and places nothing. Betting change: no.

The owner's 30-second answers:
  1. ARE THE ROLES ALIVE? per role: pid present, RSS, supervisor restarts, age of its newest timestamped log line
     (the real liveness signal: `local_production.py status` can say DOWN while a role is writing logs), /healthz.
  2. IS THE HOST OK? MemAvailable, swap used, load, the WSL resolvers and DNS failures in the log tails (the 11-30
     outage ran ~10 h with no instrument naming DNS).
  3. ARE THE LOOPS BEATING? newest line of each heartbeat marker in the worker logs, judged against its cadence.
  4. IS WEB SERVING? board query time over the last hour, gunicorn WORKER TIMEOUT kills.
  5. WHAT IS RUNNING / FAILING ON THE SUPERVISOR? scheduled jobs: running now (a drained down/up kills them, and a
     killed job does not rerun that UTC day), non-zero rc, not run today.
  6. WHAT IS ALARMING? the watchdog's active alerts.
  7. DEPLOY STATE: fleet checkout HEAD, deploy claims held.

Hooked from build_owner_watch.render(): `if area == "fleet-ops": body.append(fleet_ops_panel.render(...))`.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import os
import re
import statistics
import time
import urllib.request
from pathlib import Path
from typing import Any

E = html.escape
NEEDS = ("Are the roles alive, is the host healthy (memory, DNS), are the loops beating, is web serving, which "
         "supervisor job is running or failing, and what the watchdog is alarming on.")
DISTRO = r"\\wsl.localhost\Ubuntu-24.04"
HOME = DISTRO + r"\home\amyn\syndicate-prod"
FLEET_CHECKOUT = DISTRO + r"\home\amyn\Syndicate"
REPO = r"C:\Users\tempadmin\Coding\Syndicate"
APP = "http://127.0.0.1:10000"
TAIL = {"web": 3_000_000, "refresh-worker": 4_000_000, "live-odds-worker": 4_000_000}
LOG_STALE_MIN = {"web": 10, "refresh-worker": 10, "live-odds-worker": 5}
# (role, [module] MARKER, label, stale after minutes). A marker that only fires on live games says so.
HEARTBEATS = [
    ("live-odds-worker", "[live_lens_loop] TICK_COMPLETE", "live lens tick", 15),
    ("live-odds-worker", "[kalshi_odds] TICK", "Kalshi odds tick", 15),
    ("live-odds-worker", "[venue_poll] KALSHI", "venue poll (Kalshi)", 20),
    ("live-odds-worker", "[execution_exits_fast] FAST_EXIT_PASS", "fast-exit pass", 20),
    ("live-odds-worker", "[execution_ledger] RECONCILE", "execution reconcile", 30),
    ("live-odds-worker", "[live_odds_worker] NCAAB_LIVE_AUTORUN_PREV", "NCAAB live autorun", 20),
    ("live-odds-worker", "[live_odds_worker] WNCAAB_LIVE_AUTORUN_PREV", "WNCAAB live autorun", 20),
    ("live-odds-worker", "[live_odds_worker] NFL_LINES_AUTORUN_PREV", "NFL lines autorun", 20),
    ("refresh-worker", "[book_grid] LIVE_GAMELINE_BUILD", "book grid live game-line build", 15),
    ("refresh-worker", "[intelligence] OVERVIEW_SPORT_END", "board overview build", 20),
    ("refresh-worker", "[refresh_worker] MLB_SIM_TICK", "MLB sim tick", 30),
    ("refresh-worker", "[paper_settlement] PNL", "paper settlement", 30),
]
DNS_RE = re.compile(r"name resolution|NameResolutionError|Name or service not known|getaddrinfo failed", re.I)
TS_RE = re.compile(r"^(20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?)Z ")


def _tail(path: str, n: int) -> list[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - n))
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[1:] if size > n else lines


def _ts(line: str) -> float | None:
    m = TS_RE.match(line)
    if not m:
        return None
    try:
        return dt.datetime.fromisoformat(m.group(1)).replace(tzinfo=dt.timezone.utc).timestamp()
    except ValueError:
        return None


def _age_min(ts: float | None, now: float) -> str:
    if ts is None:
        return "none in tail"
    m = max(0.0, (now - ts) / 60)
    return f"{m:.0f} min" if m < 120 else f"{m / 60:.1f} h"


def _read_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _meminfo() -> dict[str, int]:
    out: dict[str, int] = {}
    try:
        for line in open(DISTRO + r"\proc\meminfo", encoding="ascii"):
            k, v = line.split(":", 1)
            out[k] = int(v.split()[0])
    except (OSError, ValueError):
        pass
    return out


def _proc_rss_mb(pid: Any) -> float | None:
    try:
        for line in open(DISTRO + rf"\proc\{int(pid)}\status", encoding="ascii"):
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except (OSError, ValueError, TypeError):
        return None
    return None


def _tree_rss_mb(pid: Any) -> tuple[float | None, int]:
    """Main RSS plus every descendant's (gunicorn's master is ~9 MB; its workers hold the memory)."""
    total, n, todo, seen = 0.0, 0, [pid], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        r = _proc_rss_mb(p)
        if r is None:
            continue
        total += r
        n += 1
        try:
            todo += open(DISTRO + rf"\proc\{int(p)}\task\{int(p)}\children", encoding="ascii").read().split()
        except (OSError, ValueError):
            pass
    return (total if n else None), n


def _fleet_head() -> str:
    try:
        head = open(FLEET_CHECKOUT + r"\.git\HEAD", encoding="ascii").read().strip()
        if not head.startswith("ref:"):
            return head[:9]
        ref = head.split(" ", 1)[1]
        p = FLEET_CHECKOUT + "\\.git\\" + ref.replace("/", "\\")
        if os.path.exists(p):
            return open(p, encoding="ascii").read().strip()[:9]
        for line in open(FLEET_CHECKOUT + r"\.git\packed-refs", encoding="ascii"):
            if line.rstrip().endswith(ref):
                return line[:9]
    except OSError:
        pass
    return "?"


def _healthz() -> str:
    try:
        with urllib.request.urlopen(APP + "/healthz", timeout=4) as r:
            return f"{r.status}"
    except Exception as exc:  # noqa: BLE001
        return type(exc).__name__


def _dot(state: str) -> str:
    return f"<span class='dot {state}'></span>"


def render(ctx: dict[str, Any], out_dir: Path, ct_str: Any) -> str:
    now = time.time()
    parts: list[str] = ["<h4>Fleet health <span class='mute'>fleet-ops panel, read-only; "
                        f"read {E(ct_str(dt.datetime.now(dt.timezone.utc)))}</span></h4>"]
    sup = _read_json(HOME + r"\run\supervisor.json") or {}
    tails = {r: _tail(HOME + rf"\logs\{r}.log", n) for r, n in TAIL.items()}

    # 1. roles
    rows = []
    for role in ("web", "refresh-worker", "live-odds-worker"):
        pid = (sup.get("roles") or {}).get(role)
        alive = bool(pid) and os.path.exists(DISTRO + rf"\proc\{pid}")
        rss, nproc = _tree_rss_mb(pid) if alive else (None, 0)
        last = next((t for t in (_ts(l) for l in reversed(tails[role])) if t), None)
        lag = None if last is None else (now - last) / 60
        st = "ok" if alive and lag is not None and lag <= LOG_STALE_MIN[role] else "stale"
        rows.append(f"<tr><td>{_dot(st)}{E(role)}</td><td>{E(str(pid))}{'' if alive else ' (gone)'}</td>"
                    f"<td>{'' if rss is None else f'{rss:,.0f} MB ({nproc} proc)'}</td>"
                    f"<td>{(sup.get('restarts') or {}).get(role, '?')}</td><td>{_age_min(last, now)}</td></tr>")
    parts.append("<table class='narrow'><thead><tr><th>role</th><th>pid</th><th>RSS, role tree</th><th>restarts</th>"
                 "<th>newest log line</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
                 f"<div class='mute small'>/healthz {E(_healthz())} &middot; supervisor pid {E(str(sup.get('supervisor_pid')))}"
                 f" state {E(str(sup.get('state')))} &middot; fleet checkout HEAD <code>{E(_fleet_head())}</code>"
                 " &middot; live-odds-worker restarts itself every ~6 h (exit 0), so its count climbs by design</div>")

    # 2. host + DNS
    mi = _meminfo()
    try:
        load = open(DISTRO + r"\proc\loadavg", encoding="ascii").read().split()[:3]
    except OSError:
        load = ["?"]
    avail = mi.get("MemAvailable", 0) / 1024
    swap = (mi.get("SwapTotal", 0) - mi.get("SwapFree", 0)) / 1024
    try:
        resolvers = [l.split()[1] for l in open(DISTRO + r"\mnt\wsl\resolv.conf", encoding="ascii")
                     if l.startswith("nameserver")]
    except OSError:
        resolvers = []
    dns_hits = {}
    for role in ("live-odds-worker", "refresh-worker"):
        recent = [l for l in tails[role] if (_ts(l) or 0) >= now - 900]
        dns_hits[role] = sum(1 for l in recent if DNS_RE.search(l))
    mem_state = "ok" if avail >= 2300 else "stale"
    dns_state = "ok" if sum(dns_hits.values()) == 0 and "10.255.255.254" not in resolvers else "stale"
    parts.append(f"<ul class='feeds'><li>{_dot(mem_state)}host MemAvailable <b>{avail:,.0f} MB</b> of "
                 f"{mi.get('MemTotal', 0) / 1024:,.0f}; swap used {swap:,.0f} MB; load {E(' '.join(load))} "
                 "<span class='mute'>(alarm under 2,300 MB: #873's live reserve)</span></li>"
                 f"<li>{_dot(dns_state)}DNS: resolvers {E(', '.join(resolvers) or '?')}; name-resolution errors in the "
                 f"last 15 min: live-odds-worker {dns_hits['live-odds-worker']}, refresh-worker "
                 f"{dns_hits['refresh-worker']} <span class='mute'>(10.255.255.254 = the WSL relay that died 11-30; "
                 "the hand fix is lost at the next WSL restart)</span></li></ul>")

    # 3. heartbeats
    hb = []
    for role, marker, label, stale in HEARTBEATS:
        last = next((t for t in (_ts(l) for l in reversed(tails[role]) if marker in l) if t), None)
        lag = None if last is None else (now - last) / 60
        st = "ok" if lag is not None and lag <= stale else "stale"
        hb.append(f"<tr><td>{_dot(st)}{E(label)}</td><td class='mute'>{E(role)}</td><td>{_age_min(last, now)}</td>"
                  f"<td class='mute'>{stale} min</td></tr>")
    # the dashboard hub's own rebuild (a Windows task; it stalled 12-02 9:58 AM on a 2-minute task limit)
    try:
        last_line = _tail(r"C:\SyndicateProd\dashboards\build_hub.log", 4000)[-1]
        hub_ts = dt.datetime.fromisoformat(last_line.split()[0]).timestamp()  # naive local time, as the log writes it
        hub_ok = " ok " in f" {last_line} "
    except (IndexError, ValueError):
        hub_ts, hub_ok = None, False
    hub_lag = None if hub_ts is None else (now - hub_ts) / 60
    hub_state = "ok" if hub_ok and hub_lag is not None and hub_lag <= 12 else "stale"
    hb.append(f"<tr><td>{_dot(hub_state)}dashboard hub rebuild{'' if hub_ok else ' (last run not ok)'}</td>"
              f"<td class='mute'>Windows task</td><td>{_age_min(hub_ts, now)}</td><td class='mute'>12 min</td></tr>")
    # feed freshness alarm (Windows task `Syndicate feed freshness`, hourly): last run age + feeds in breach
    ff_log = r"C:\SyndicateProd\ops_status\feed_freshness.log"
    try:
        ff_ts = os.path.getmtime(ff_log)
        ff_lines = _tail(ff_log, 60)
        ff_bad = sum(1 for l in ff_lines[-24:] if l.startswith(("STALE", "MISSING")))
    except OSError:
        ff_ts, ff_bad = None, -1
    ff_lag = None if ff_ts is None else (now - ff_ts) / 60
    ff_state = "ok" if ff_lag is not None and ff_lag <= 90 and ff_bad == 0 else "stale"
    hb.append(f"<tr><td>{_dot(ff_state)}feed freshness alarm"
              f"{'' if ff_bad == 0 else (' (no log)' if ff_bad < 0 else f' ({ff_bad} feeds stale)')}</td>"
              f"<td class='mute'>Windows task</td><td>{_age_min(ff_ts, now)}</td><td class='mute'>90 min</td></tr>")
    parts.append("<h4>Loop heartbeats <span class='mute'>newest marker line in the log tail (~30-60 min); "
                 "game-driven loops go quiet with no games on</span></h4><table class='narrow'><thead><tr><th>loop</th>"
                 "<th>role</th><th>last</th><th>stale after</th></tr></thead><tbody>" + "".join(hb) + "</tbody></table>")

    # 4. web
    q = []
    dec = json.JSONDecoder()
    timeouts = 0
    for l in tails["web"]:
        t = _ts(l)
        if "WORKER TIMEOUT" in l:
            timeouts += 1
        if t and t >= now - 3600 and "QUERY_STAGE_MS" in l:
            try:
                q.append(dec.raw_decode(l[l.index("{"):])[0]["total_ms"] / 1000)
            except (ValueError, KeyError):
                pass
    span = next((_ts(l) for l in tails["web"] if _ts(l)), None)
    q_txt = (f"{len(q)} board queries, median {statistics.median(q):.1f} s, max {max(q):.1f} s" if q
             else "no board queries logged")
    web_state = "ok" if (not q or statistics.median(q) < 8) and timeouts == 0 else "stale"
    parts.append(f"<ul class='feeds'><li>{_dot(web_state)}web, last hour: {q_txt}; gunicorn WORKER TIMEOUT kills in the "
                 f"log tail (since {E(ct_str(span) if span else '?')}): <b>{timeouts}</b> <span class='mute'>(slow board: "
                 "board + surfaces owners measure the 25.9 MB page; this is the fleet-side reading)</span></li></ul>")

    # 5. jobs
    jobs = _read_json(HOME + r"\run\scheduled_jobs.json") or {}
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    running, bad = [], []
    for name, j in sorted(jobs.items()):
        if not isinstance(j, dict):
            continue
        if j.get("started_at") and not j.get("finished_at"):
            running.append(f"{name} (since {ct_str(dt.datetime.fromisoformat(j['started_at']))})")
        elif j.get("last_rc") not in (0, None):
            bad.append(f"{name}: rc {j.get('last_rc')} on {j.get('last_run_date')}")
    stale_jobs = [n for n, j in jobs.items() if isinstance(j, dict) and (j.get("last_run_date") or "") <
                  (dt.date.fromisoformat(today) - dt.timedelta(days=1)).isoformat()]
    parts.append("<h4>Supervisor jobs <span class='mute'>run/scheduled_jobs.json; a drained down/up kills a running "
                 "job and it does not rerun that UTC day</span></h4><ul class='feeds'>"
                 f"<li>{_dot('stale' if running else 'ok')}running now: {E(', '.join(running) or 'none (a down/up is job-safe)')}</li>"
                 f"<li>{_dot('stale' if bad else 'ok')}last run failed: {E('; '.join(bad) or 'none')}</li>"
                 f"<li>{_dot('ok')}not run since yesterday (weekly jobs expected): {E(', '.join(sorted(stale_jobs)) or 'none')}</li></ul>")

    # 6. watchdog
    wd = _read_json(HOME + r"\run\watchdog_state.json") or {}
    act = wd.get("active") or {}
    li = "".join(f"<li>{_dot('ok' if a.get('severity') == 'warn' else 'stale')}<b>{E(k)}</b> "
                 f"<span class='mute'>{E(a.get('severity', ''))} since {E(ct_str(dt.datetime.fromisoformat(a['since'])) if a.get('since') else '?')}</span>: "
                 f"{E(str(a.get('message', ''))[:220])}</li>" for k, a in sorted(act.items()))
    parts.append(f"<h4>Watchdog active alerts <span class='mute'>{len(act)}; last check "
                 f"{E(ct_str(dt.datetime.fromisoformat(wd['last_check'])) if wd.get('last_check') else '?')}</span></h4>"
                 f"<ul class='feeds'>{li or '<li>none</li>'}</ul>")

    # 7. claims
    claims = []
    for f in glob.glob(os.path.join(REPO, ".syndicate", "deploy_claims", "*")):
        d = _read_json(f) or {}
        claims.append(f"{os.path.basename(f)}: {d.get('holder', '?')} until {d.get('expires_at', '?')}")
    parts.append(f"<div class='mute small'>deploy claims held: {E('; '.join(claims) or 'none')}</div>")
    return "".join(parts)

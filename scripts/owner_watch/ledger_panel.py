"""Owner Watch panel for area `ledger`: the schedule matchup check (drafted by lane dashboard-audit, child of ledger-owner).

READ-ONLY. Loaded by build_owner_watch.py (`render(ctx, out_dir, ct_str) -> str`). It never runs the check inside the
build: ESPN reads take 20-60 s across the soccer leagues, and the hub kills the build at 2 min. Instead a detached
Idle-priority child runs scripts/schedule_matchup_check.py's check on the live rail at most every 15 min and writes
cache/matchup_check.json; the build only reads that file (cost ~0 s). Betting change: no.

What it shows: every live-rail game checked against the ESPN schedule (OK / FLIP / NOMATCH, home and away
included), and each flagged game in red. A NOMATCH is often spelling (hand-verify it; add the alias to
schedule_matchup_check.py when it is). Why: the user found NDSU @ New Mexico on 12-04 before any check did.

Install: copy this file and scripts/schedule_matchup_check.py into C:\\SyndicateProd\\owner_watch\\.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

E = html.escape
HERE = Path(__file__).resolve().parent
CACHE = HERE / "cache" / "matchup_check.json"
REPO_SCRIPTS = Path(r"C:\Users\tempadmin\Coding\Syndicate\scripts")  # for _base_url (fleet URL + token)
EVERY_S = 15 * 60
CHILD_MAX_S = 240
STALE_S = 60 * 60


def _ct(ts: dt.datetime) -> str:
    y = ts.year

    def nth_sunday(m: int, n: int) -> dt.datetime:
        d = dt.datetime(y, m, 1, tzinfo=dt.timezone.utc)
        return d + dt.timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))

    dst = nth_sunday(3, 2) + dt.timedelta(hours=8) <= ts < nth_sunday(11, 1) + dt.timedelta(hours=7)
    return (ts + dt.timedelta(hours=-5 if dst else -6)).strftime("%m-%d %I:%M %p ") + ("CDT" if dst else "CST")


def _run_check() -> None:
    for p in (str(HERE), str(REPO_SCRIPTS)):
        if p not in sys.path:
            sys.path.insert(0, p)
    import schedule_matchup_check as smc  # noqa: PLC0415

    at = dt.datetime.now(dt.timezone.utc)
    doc: dict[str, Any] = {"at": at.isoformat(timespec="seconds")}
    try:
        lo = at.date().isoformat()
        hi = (at.date() + dt.timedelta(days=1)).isoformat()
        doc.update(smc.check(smc.rail_games(), lo, hi))
    except Exception as exc:  # noqa: BLE001 - an unreadable source is the reading
        doc["error"] = f"{type(exc).__name__}: {str(exc)[:200]}"
    try:  # every board game today and the next 2 days must carry a sim (12-08: 54 UEFA games had none)
        lo = at.date().isoformat()
        doc["sims"] = smc.sim_check(smc.chips(lo), lo, (at.date() + dt.timedelta(days=2)).isoformat())
    except Exception as exc:  # noqa: BLE001
        doc["sims"] = {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, default=list), encoding="utf-8")
    os.replace(tmp, CACHE)


def _spawn_if_due() -> None:
    lock = CACHE.with_suffix(".lock")
    try:
        if time.time() - CACHE.stat().st_mtime < EVERY_S:
            return
    except OSError:
        pass
    try:
        if time.time() - lock.stat().st_mtime < CHILD_MAX_S:
            return  # a child is already running
    except OSError:
        pass
    import subprocess  # noqa: PLC0415

    CACHE.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()), encoding="utf-8")
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
             | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0))
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--check"], creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def panel(now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now(dt.timezone.utc)
    try:
        _spawn_if_due()
    except Exception:  # noqa: BLE001 - a failed spawn only leaves the cache older
        pass
    head = ("<h4>Schedule matchup check <span class='mute'>live rail vs the ESPN schedule, home/away included; "
            "every 15 min, off the build</span></h4>")
    try:
        doc = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _sweep(now) + head + "<p class='mute small'>first check running; it shows at the next build</p>"
    at = dt.datetime.fromisoformat(doc["at"])
    age = (now - at).total_seconds()
    when = f"read {E(_ct(at))}" + (" <span class='bad'>(stale: the check has not run for over an hour)</span>"
                                   if age > STALE_S else "")
    return _sweep(now) + _sims(doc.get("sims") or {}, when) + _matchups(doc, head, when)


def _sims(s: dict, when: str) -> str:
    head = "<h4>Games with no sim <span class='mute'>board game chips, today and the next 2 days</span></h4>"
    if s.get("error"):
        return head + f"<p class='bad'>could not check: {E(s['error'])} ({when})</p>"
    if not s:
        return ""
    if not s.get("no_sim"):
        return head + f"<p><span class='good'>all {s.get('games', 0)} games carry a sim</span> ({when})</p>"
    leagues = "; ".join(f"{E(r['sport'])} {E(r['league'] or '-')} {r['no_sim']} of {r['games']}"
                        for r in s.get("by_league") or [])
    return head + (f"<p><span class='bad'>{s['no_sim']} of {s.get('games', 0)} games have no sim, "
                   f"{s.get('no_sim_with_plays', 0)} of them with plays</span> ({when})</p>"
                   f"<ul class='feeds'><li class='bad'>{leagues}</li></ul>")


def _matchups(doc: dict, head: str, when: str) -> str:
    if doc.get("error"):
        return head + f"<p class='bad'>could not check: {E(doc['error'])} ({when})</p>"
    if not doc.get("checked"):
        return head + f"<p class='mute'>no live rail games to check ({when})</p>"
    c = doc.get("counts") or {}
    flagged = doc.get("flagged") or []
    cls = "bad" if flagged else "good"
    errs = f", ESPN read errors {doc['espn_errors']}" if doc.get("espn_errors") else ""
    line = (f"<p><span class='{cls}'>{c.get('ok', 0)} of {doc.get('checked', 0)} games match</span>; "
            f"flip {c.get('flip', 0)}, no schedule match {c.get('nomatch', 0)}{errs} ({when})</p>")
    rows = "".join(
        f"<li class='bad'>{E(f['verdict'].upper())} {E(f['sport'])}: {E(f['matchup'])} ({f.get('n', 0)} rail rows)"
        f"{' &mdash; ESPN has ' + E(f['espn']) if f.get('espn') else ''}</li>" for f in flagged)
    return head + line + (f"<ul class='feeds'>{rows}</ul>" if rows else "")


SWEEP = Path(r"C:\SyndicateProd\dashboard_audit\latest.json")


def _sweep(now: dt.datetime) -> str:
    """Zero-AI dashboard sweep (scripts/dashboard_sweep.py, task SyndicateDashboardSweep, every 3 h)."""
    head = ("<h4>Dashboard sweep <span class='mute'>aged, stale, OVERDUE and flagged callouts on every tab; "
            "scripts/dashboard_sweep.py every 3 h, no Claude</span></h4>")
    try:
        doc = json.loads(SWEEP.read_text(encoding="utf-8"))
        at = dt.datetime.fromisoformat(doc["at"])
    except (OSError, ValueError, KeyError):
        return head + "<p class='bad small'>no sweep file yet (task SyndicateDashboardSweep)</p>"
    age_h = (now - at).total_seconds() / 3600
    stale = " <span class='bad'>(stale: over 4 h)</span>" if age_h > 4 else ""
    n = int(doc.get("count") or 0)
    out = [head, f"<p class='small {'bad' if n else 'good'}'>{n} item(s), read {E(_ct(at))}{stale}"
                 f"{' &mdash; sweep error: ' + E(doc.get('error', '')) if doc.get('rc') else ''}</p><ul class='small'>"]
    for sec, lines in (doc.get("sections") or {}).items():
        for ln in lines:
            out.append(f"<li><span class='mute'>{E(sec)}</span> {E(ln)}</li>")
    out.append("</ul>")
    return "".join(out)


def render(ctx: Any = None, out_dir: Any = None, ct_str: Any = None) -> str:
    now = ctx.get("now") if isinstance(ctx, dict) else None
    return panel(now if isinstance(now, dt.datetime) else None)


if __name__ == "__main__":
    if "--check" in sys.argv:
        try:
            _run_check()
        finally:
            try:
                CACHE.with_suffix(".lock").unlink()
            except OSError:
                pass
    else:
        print(panel())

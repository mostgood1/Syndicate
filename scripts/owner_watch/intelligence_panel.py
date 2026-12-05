"""Owner Watch panel for the intelligence area (owner lane intelligence-owner).

What the intelligence owner checks first, read from the fleet web role's own access log: how long an Ask
(`POST /api/syndicate/query`) takes and how big it is, and how big and slow `/api/intelligence/status` is. Both were
measured by hand on 2026-12-03 (Ask 14-52 s; status 201,652,054 B in 195,711 ms), and nothing showed either number
day to day. When the surfaces lane's `[ask] ASK_STAGE_MS` line is loaded, the slowest stage of each Ask is shown too.

It reads only the TAIL of `~/syndicate-prod/logs/web.log` (and `web.log.1` when the tail does not reach back 24 h),
over the WSL share, at most TAIL_BYTES per file. It never calls the fleet. Read-only; betting change: no.
"""
from __future__ import annotations

import html
import json
import os
import re
from datetime import datetime, timedelta, timezone

NEEDS = ("Intelligence owner view: Ask latency and size from the web access log (p50 / p90 / max, last 24 h), "
         "the status API's size and time, and the slowest Ask stage once ASK_STAGE_MS is logged.")
FEEDS = [("intelligence state history", "reports/intelligence/intelligence_state_history_*.jsonl", 2)]

TAIL_BYTES = 24 * 1024 * 1024
WINDOW = timedelta(hours=24)
ACCESS_RE = re.compile(r'^(\S+Z) \S+ - - \[[^\]]*\] "(GET|POST) (/api/syndicate/query|/api/intelligence/status)[^"]*" '
                       r'(\d{3}) (\d+) "[^"]*" "[^"]*" (\d+)ms')
STAGE_RE = re.compile(r"^(\S+Z) \[ask\] ASK_STAGE_MS (\{.*\})\s*$")
ASK_SLOW_MS = 10_000          # an Ask slower than this is flagged
STATUS_SLOW_MS = 60_000       # the pipeline diagnostic reads the status API with a 60 s timeout


def _logs_dir(root: str) -> str:
    return os.path.join(os.path.dirname(os.path.normpath(root)), "logs")


def _tail_lines(path: str) -> list[str]:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - TAIL_BYTES))
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[1:] if size > TAIL_BYTES else lines  # the first line of a cut tail is partial


def _ts(text: str):
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def collect(root: str, now: datetime) -> dict:
    """{'ask': [(ts, status, bytes, ms)], 'status': [...], 'stages': [(ts, dict)], 'covered_from': ts}."""
    since = now - WINDOW
    out = {"ask": [], "status": [], "stages": [], "covered_from": None}
    logs = _logs_dir(root)
    for name in ("web.log", "web.log.1"):
        lines = _tail_lines(os.path.join(logs, name))
        oldest = None
        for line in lines:
            m = ACCESS_RE.match(line)
            if m:
                ts = _ts(m.group(1))
                if ts is None:
                    continue
                oldest = ts if oldest is None or ts < oldest else oldest
                if ts >= since:
                    key = "ask" if m.group(3) == "/api/syndicate/query" else "status"
                    out[key].append((ts, int(m.group(4)), int(m.group(5)), int(m.group(6))))
                continue
            s = STAGE_RE.match(line)
            if s:
                ts = _ts(s.group(1))
                if ts is not None and ts >= since:
                    try:
                        out["stages"].append((ts, json.loads(s.group(2))))
                    except ValueError:
                        pass
        if oldest is not None:
            out["covered_from"] = oldest if out["covered_from"] is None else min(out["covered_from"], oldest)
        if oldest is not None and oldest <= since:
            break  # web.log alone reaches back past the window
    return out


def _pct(values, q):
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(q * (len(ordered) - 1))))]


def _secs(ms):
    return "n/a" if ms is None else f"{ms / 1000:.1f} s"


def _mb(b):
    if b is None:
        return "n/a"
    return f"{b / 1e6:,.1f} MB" if b >= 1e6 else f"{b / 1e3:,.0f} KB"


def render(ctx, out_dir=None, ct_str=None) -> str:
    E = html.escape
    root = ctx.get("root") if isinstance(ctx, dict) else ctx
    now = (ctx.get("now") if isinstance(ctx, dict) else None) or out_dir
    if not isinstance(now, datetime):
        now = datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    data = collect(str(root), now)
    parts = ["<div class='intel-panel'><h4>Intelligence: check first</h4>"]
    since = data["covered_from"]
    if since is None:
        parts.append("<p class='bad'>web.log not readable over the WSL share; nothing to show.</p></div>")
        return "".join(parts)
    if since > now - WINDOW:
        parts.append(f"<p class='mute'>The log tail reaches back only to {since:%m-%d %H:%MZ}, not a full 24 h.</p>")

    ask = data["ask"]
    ms = [r[3] for r in ask]
    slow = [r for r in ask if r[3] > ASK_SLOW_MS]
    cls = "bad" if slow else "good"
    parts.append(
        f"<p>Ask (POST /api/syndicate/query), last 24 h: <b>{len(ask)}</b> asks; p50 {_secs(_pct(ms, 0.5))}, "
        f"p90 {_secs(_pct(ms, 0.9))}, max {_secs(max(ms) if ms else None)}; body p50 "
        f"{_mb(_pct([r[2] for r in ask], 0.5))}. <span class='{cls}'>{len(slow)} of {len(ask)} over "
        f"{ASK_SLOW_MS // 1000} s</span>; non-200: {sum(1 for r in ask if r[1] != 200)}.</p>")

    stages = data["stages"]
    if stages:
        worst = {}
        for _t, line in stages:
            st = line.get("stages") or {}
            if st:
                name = max(st, key=lambda k: st[k] or 0)
                worst[name] = worst.get(name, 0) + 1
        top = ", ".join(f"{E(k)} {v}" for k, v in sorted(worst.items(), key=lambda kv: -kv[1]))
        tot = [int(l.get("total") or 0) for _t, l in stages]
        parts.append(f"<p>ASK_STAGE_MS: {len(stages)} timed asks, total p50 {_secs(_pct(tot, 0.5))}; slowest stage per "
                     f"ask: {top or 'n/a'}.</p>")
    else:
        parts.append("<p class='mute'>No [ask] ASK_STAGE_MS lines yet (the stage timer is not loaded on web).</p>")

    st = data["status"]
    if st:
        last = max(st, key=lambda r: r[0])
        cls = "bad" if last[3] > STATUS_SLOW_MS else "good"
        parts.append(f"<p>GET /api/intelligence/status, last 24 h: {len(st)} call(s); newest {last[0]:%m-%d %H:%MZ} "
                     f"<span class='{cls}'>{_mb(last[2])} in {_secs(last[3])}</span> (the pipeline diagnostic gives up "
                     f"at {STATUS_SLOW_MS // 1000} s). Switch SYNDICATE_INTELLIGENCE_STATUS_SINGLE_COPY, PR #156.</p>")
    else:
        parts.append("<p class='mute'>No /api/intelligence/status calls in the last 24 h (good: one call costs minutes "
                     "of a web worker).</p>")
    parts.append("</div>")
    return "".join(parts)

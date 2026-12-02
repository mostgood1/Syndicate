"""Owner Watch panel for area `surfaces` (owner lane `surface-consistency-oversight`).

READ-ONLY. Loaded by build_owner_watch.py's per-area block (`render(ctx, out_dir, ct_str) -> str`, the convention of the
other *_panel.py files beside it); it returns an HTML fragment that is
placed inside the area's section. It must never raise into the builder (the hook catches it too) and must stay fast:
small local JSON reads only; the page probes run in a detached child every 10 min and the build reads
their cache (it took ~9 s of an ~11 s owner build when it probed inline). Betting change: no.

What the surfaces owner needs on one screen:
  1. Do the surfaces agree? The daily cross-surface consistency check (scheduled task `surface-consistency-daily`,
     5:18 PM CT): per-check verdict, bad / n, the first example of any OVER, and the last 7 runs' exit codes.
  2. Are the pages people open up? `/` (the board, same page as /intelligence) and `/market-board` on the fleet web: HTTP status and time.
  3. What is queued for the area's next betting-change window, with its newest before-reading.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import os
import time
import urllib.request
from pathlib import Path
from typing import Any

E = html.escape
CHECK_DIR = Path(r"C:\SyndicateProd\surface_consistency")
ONENUM_DIR = Path(r"C:\tmp\w1208_onenum")
APP = "http://127.0.0.1:10000"
PAGES = ("/", "/market-board")   # "/" renders the same board page as /intelligence (same bytes, 12-02)
PROBE_TIMEOUT_S = 15.0
PAGE_BIG_BYTES = 2_000_000    # gzip bytes; /intelligence inlines the whole board (25.9 MB raw, 4.8 MB gzip, 12-02)
CHECK_STALE_H = 26.0          # the task runs once a day; a reading older than this means a missed run
SLOW_PAGE_S = 3.0


def _ct(ts: dt.datetime | None) -> str:
    if ts is None:
        return "-"
    # Central time: CST (UTC-6) outside DST; DST Mar 2nd Sun .. Nov 1st Sun (UTC-5).
    y = ts.year

    def nth_sunday(m: int, n: int) -> dt.datetime:
        d = dt.datetime(y, m, 1, tzinfo=dt.timezone.utc)
        d += dt.timedelta(days=(6 - d.weekday()) % 7 + 7 * (n - 1))
        return d

    dst = nth_sunday(3, 2) + dt.timedelta(hours=8) <= ts < nth_sunday(11, 1) + dt.timedelta(hours=7)
    off = -5 if dst else -6
    return (ts + dt.timedelta(hours=off)).strftime("%m-%d %I:%M %p ") + ("CDT" if dst else "CST")


def _iso(s: Any) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _consistency(now: dt.datetime) -> str:
    p = CHECK_DIR / "latest.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"<h4>Cross-surface consistency</h4><p class='bad'>no reading: {E(type(exc).__name__)} on {E(str(p))}</p>"
    read_to = _iso(d.get("read_to"))
    age_h = (now - read_to).total_seconds() / 3600 if read_to else None
    stale = age_h is None or age_h > CHECK_STALE_H
    checks = d.get("checks") or []
    over = [c for c in checks if c.get("verdict") != "OK"]
    rows = []
    for c in checks:
        ok = c.get("verdict") == "OK"
        ex = ""
        if not ok and c.get("examples"):
            ex = E(json.dumps(c["examples"][0], separators=(",", ":"))[:220])
        rows.append(f"<tr><td>{E(str(c.get('check')))}</td><td class='{'good' if ok else 'bad'}'>"
                    f"{E(str(c.get('verdict')))}</td><td>{c.get('bad', '-')} of {c.get('n', '-')}</td>"
                    f"<td class='mute small'>{ex}</td></tr>")
    hist = []
    try:
        lines = (CHECK_DIR / "history.jsonl").read_text(encoding="utf-8").splitlines()[-7:]
        for ln in lines:
            h = json.loads(ln)
            rc = h.get("rc")
            bad = [k for k, v in (h.get("checks") or {}).items() if v.get("verdict") != "OK"]
            hist.append(f"<span class='{'good' if rc == 0 else 'bad'}' title='{E(', '.join(bad) or 'all OK')}'>"
                        f"{E(str(h.get('date'))[5:])} rc {rc}</span>")
    except (OSError, ValueError):
        hist.append("<span class='mute'>history unreadable</span>")
    err = ""
    try:
        e = (CHECK_DIR / "latest.err").read_text(encoding="utf-8", errors="replace").strip()
        if e:
            err = f"<div class='bad small'>stderr: {E(e[-240:])}</div>"
    except OSError:
        pass
    head = (f"<h4>Cross-surface consistency <span class='mute'>slate {E(str(d.get('date')))}, read "
            f"{E(_ct(read_to))}{' &middot; <b class=bad>STALE: daily task missed</b>' if stale else ''} &middot; "
            f"{len(checks) - len(over)} of {len(checks)} checks OK</span></h4>")
    return (head + f"<div class='small'>last runs: {' &middot; '.join(hist)}</div>{err}"
            "<table class='narrow'><thead><tr><th>check</th><th>verdict</th><th>bad</th><th>first example</th>"
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table>")


PROBE_CACHE = Path(__file__).resolve().parent / "cache" / "surfaces_probe.json"
PROBE_EVERY_S = 10 * 60        # re-probe at most this often; the build never waits on a probe


def _probe_pages() -> list[dict[str, Any]]:
    out = []
    for path in PAGES:
        t = time.time()
        row: dict[str, Any] = {"path": path}
        try:
            req = urllib.request.Request(APP + path, headers={"Accept-Encoding": "gzip"})  # what a browser fetches
            with urllib.request.urlopen(req, timeout=PROBE_TIMEOUT_S) as r:
                row["code"] = r.status
                row["bytes"] = len(r.read())
        except Exception as exc:  # noqa: BLE001 - a probe failure is the reading
            row["error"] = type(exc).__name__
        row["seconds"] = round(time.time() - t, 2)
        out.append(row)
    return out


def _write_probe_cache() -> None:
    PROBE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    doc = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "pages": _probe_pages()}
    tmp = PROBE_CACHE.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc), encoding="utf-8")
    os.replace(tmp, PROBE_CACHE)


def _spawn_probe_if_due() -> None:
    """Start a detached child that refreshes the cache; the build returns at once (cost ~0 s)."""
    lock = PROBE_CACHE.with_suffix(".lock")
    try:
        age = time.time() - PROBE_CACHE.stat().st_mtime
    except OSError:
        age = None
    if age is not None and age < PROBE_EVERY_S:
        return
    try:
        if time.time() - lock.stat().st_mtime < 2 * PROBE_TIMEOUT_S * len(PAGES):
            return                                   # a probe child is already running
    except OSError:
        pass
    import subprocess  # noqa: PLC0415
    import sys  # noqa: PLC0415
    PROBE_CACHE.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(str(os.getpid()), encoding="utf-8")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)         | getattr(subprocess, "IDLE_PRIORITY_CLASS", 0)
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--probe"], creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)


def _probe() -> str:
    try:
        _spawn_probe_if_due()
    except Exception:  # noqa: BLE001 - a failed spawn only leaves the cache older
        pass
    try:
        doc = json.loads(PROBE_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ("<h4>Pages people open</h4><p class='mute small'>first probe running; it shows at the next build</p>")
    cells = []
    for row in doc.get("pages") or []:
        path, el = row.get("path", "?"), float(row.get("seconds") or 0)
        if "error" in row:
            cls, txt = "bad", f"{row['error']} after {el:.1f}s"
        else:
            size = int(row.get("bytes") or 0)
            big = size > PAGE_BIG_BYTES
            cls = "good" if row.get("code") == 200 and el < SLOW_PAGE_S and not big else "warn"
            txt = f"{row.get('code')} in {el:.1f}s, {size / 1e6:.1f} MB on the wire{' (heavy)' if big else ''}"
        cells.append(f"<li><a href='{APP}{E(path)}'>{E(path)}</a> <span class='{cls}'>{E(txt)}</span></li>")
    return ("<h4>Pages people open <span class='mute'>fleet web, gzip, probed "
            f"{E(_ct(_iso(doc.get('at'))))} (every {PROBE_EVERY_S // 60} min, off the build); slow &gt; "
            f"{SLOW_PAGE_S:.0f}s</span></h4><ul class='feeds'>{''.join(cells)}</ul>")


def _queue() -> str:
    files = sorted(glob.glob(str(ONENUM_DIR / "reading_before_*.json")), key=os.path.getmtime)
    rd = ""
    if files:
        try:
            r = json.loads(Path(files[-1]).read_text(encoding="utf-8"))
            cards = r.get("cards") or 0
            p1 = r.get("P1_unstamped", 0)
            rd = (f" Newest before-reading {E(_ct(_iso(r.get('read_at'))))}: Win% &minus; fair misses the model edge by "
                  f"&gt; 0.5 pp on {p1:,} of {cards:,} pregame cards ({100 * p1 / cards:.0f}%), opposite sides on "
                  f"{r.get('P2', '-')}; stamped {r.get('stamped', 0)} (0 until loaded).") if cards else ""
        except (OSError, ValueError):
            rd = " Before-reading unreadable."
    return ("<h4>Queued for the next betting-change window <span class='mute'>12-08 2-7 AM CST; needs Amyn's LOAD YES"
            "</span></h4><ul class='feeds'><li><b>C, one model number per card</b> "
            "(<code>SYNDICATE_LAYER2_ONE_MODEL_NUMBER</code>, on main, off)." + rd + "</li></ul>")


def panel(ctx: dict[str, Any]) -> str:
    now = ctx.get("now") or dt.datetime.now(dt.timezone.utc)
    parts = []
    for fn in (lambda: _consistency(now), _probe, _queue):
        try:
            parts.append(fn())
        except Exception as exc:  # noqa: BLE001
            parts.append(f"<p class='bad small'>panel part failed: {E(type(exc).__name__)}: {E(str(exc)[:160])}</p>")
    return "".join(parts)


def render(ctx: dict[str, Any], out_dir: Any = None, ct_str: Any = None) -> str:
    return panel(ctx)


if __name__ == "__main__":
    import sys as _sys
    if "--probe" in _sys.argv:
        try:
            _write_probe_cache()
        finally:
            try:
                PROBE_CACHE.with_suffix(".lock").unlink()
            except OSError:
                pass
    else:
        print(panel({}))

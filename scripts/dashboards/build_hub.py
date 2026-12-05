"""Build the central dashboard hub: C:\\SyndicateProd\\dashboards\\index.html.

Fleet-watcher, 2026-11-20 (user: "I want all 3 of these available in one central dashboard hub" / "the tabs are blank,
fix the hub"). Browsers refuse to frame one local file inside another (file:// iframes render blank), so this embeds
each dashboard's own self-contained HTML into the hub via iframe `srcdoc`. No network, no Claude, no credits.

Run by the Windows task `SyndicateDashboardHub` every 5 minutes (pythonw, no window). Reads the three pages, writes
the hub atomically. A missing page becomes a "not built yet" tab instead of failing the whole hub.

Versioned in the repo as `scripts/dashboards/build_hub.py` from 2026-12-02 (thread "Tailor ops dashboards for each
owner"); the task still runs the copy in C:\\SyndicateProd\\dashboards, so copy this file there to change the hub.
That thread added the OWNERS tab: Owner Watch (`scripts/owner_watch/build_owner_watch.py`, installed at
C:\\SyndicateProd\\owner_watch), one panel per owner area. The hub rebuilds it each cycle first, in a child process
that is started and not waited on (the task is killed at 2 minutes), so the tab shows the newest finished
build, at most one cycle old. Deep link to one area: `#owners/<area slug>`.
"""
from __future__ import annotations

import datetime as dt
import html
import os
import subprocess
import sys
import time
from pathlib import Path

OUT = Path(r"C:\SyndicateProd\dashboards\index.html")
LOG = Path(r"C:\SyndicateProd\dashboards\build_hub.log")
OWNER_BUILDER = Path(r"C:\SyndicateProd\owner_watch\build_owner_watch.py")
OWNER_LOCK_STALE_S = 10 * 60  # an owner build older than this is presumed dead
PAGES = [
    ("engine", "Engine Watch", Path(r"C:\tmp\elp\engine_watch\engine_watch.html"),
     "Decision engine. Rebuilt hourly at :15 (SyndicateEngineWatch)."),
    ("portfolio", "Portfolio Watch", Path(r"C:\tmp\pfmon\page\dashboard.html"),
     "Live book. Rebuilt every 30 min (SyndicatePortfolioWatch)."),
    ("rail", "Rail Watch", Path(r"C:\SyndicateProd\railmon\railwatch\index.html"),
     "Layer 2 Games Rail. Rebuilt ~every 20 min, 10 AM-2 AM CT (SyndicateRailWatch)."),
    ("owners", "Owners", Path(r"C:\SyndicateProd\owner_watch\index.html"),
     "One panel per owner area (owners.md). Rebuilt with the hub every 5 min."),
]

EXTERNAL_LINKS_JS = (
    "<script>document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href]');"
    "if(a&&/^https?:/i.test(a.getAttribute('href'))){a.target='_blank';a.rel='noopener';}},true);</script>"
)

STYLE = """
:root { --bg:#f6f5f1; --card:#ffffff; --ink:#1c1b19; --mute:#6b6862; --line:#e2dfd8; --accent:#2f6f5e; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#151514; --card:#1e1e1c; --ink:#ecebe7; --mute:#a19e97; --line:#33322f; --accent:#6cc2a8; } }
* { box-sizing: border-box; }
html, body { margin:0; height:100%; background:var(--bg); color:var(--ink);
  font:14px/1.4 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
body { display:flex; flex-direction:column; }
header { display:flex; align-items:center; gap:16px; flex-wrap:wrap; padding:10px 16px;
  border-bottom:1px solid var(--line); background:var(--card); }
h1 { font-size:16px; margin:0; font-weight:600; }
nav { display:flex; gap:4px; flex-wrap:wrap; }
nav button { font:inherit; padding:6px 12px; border:1px solid var(--line); border-radius:6px;
  background:transparent; color:var(--ink); cursor:pointer; }
nav button[aria-selected="true"] { background:var(--accent); border-color:var(--accent); color:#fff; }
.meta { margin-left:auto; color:var(--mute); font-size:12px; }
main { flex:1; min-height:0; }
iframe { display:none; width:100%; height:100%; border:0; background:#fff; }
iframe.on { display:block; }
"""

SCRIPT = """
const NOTES = %s;
// `sub` deep-links inside a tab: #owners/basketball opens Owner Watch at its #area-basketball section.
function show(k, sub) {
  document.querySelectorAll("nav button").forEach(b => b.setAttribute("aria-selected", b.dataset.k === k));
  document.querySelectorAll("iframe").forEach(f => f.classList.toggle("on", f.dataset.k === k));
  document.getElementById("note").textContent = NOTES[k];
  try { localStorage.setItem("hubTab", k); } catch (e) {}
  const want = "#" + k + (sub ? "/" + sub : "");
  if (location.hash !== want) history.replaceState(null, "", want);
  if (sub) {
    const f = document.querySelector('iframe[data-k="' + k + '"]');
    if (f && f.dataset.base) f.src = f.dataset.base + "#area-" + sub;
  }
}
document.querySelectorAll("nav button").forEach(b => b.addEventListener("click", () => show(b.dataset.k)));
let [start, startSub] = location.hash.slice(1).split("/");
if (!NOTES[start]) { startSub = null; try { start = localStorage.getItem("hubTab"); } catch (e) { start = null; } }
show(NOTES[start] ? start : "engine", startSub);
window.addEventListener("hashchange", () => { const [k, s] = location.hash.slice(1).split("/"); if (NOTES[k]) show(k, s); });
"""


def ct_now() -> str:
    # US Central without tzdata: CST (UTC-6) from the first Sunday in Nov to the second Sunday in Mar, else CDT.
    now = dt.datetime.now(dt.timezone.utc)
    y = now.year
    def nth_sunday(month, n):
        d = dt.datetime(y, month, 1, tzinfo=dt.timezone.utc)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    dst = nth_sunday(3, 2) + dt.timedelta(hours=8) <= now < nth_sunday(11, 1) + dt.timedelta(hours=7)
    off = -5 if dst else -6
    return (now + dt.timedelta(hours=off)).strftime("%m-%d %I:%M %p") + (" CDT" if dst else " CST")


def page_doc(path: Path) -> tuple[str, str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
        # EXTERNAL links inside an embedded page (e.g. Rail Watch's past-day claude.ai pages) must open a new browser
        # tab: navigating the srcdoc frame itself shows a blank frame. In-page links (#day-..., used by Rail Watch's
        # day picker) must stay in the frame -- a blanket <base target="_blank"> broke them (user 11-20 "rail
        # dashboard date buttons dont work").
        low = text.lower()
        i = low.rfind("</body>")
        text = (text[:i] + EXTERNAL_LINKS_JS + text[i:]) if i >= 0 else text + EXTERNAL_LINKS_JS
        built =dt.datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %I:%M %p")
        return text, built
    except OSError:
        return ("<!doctype html><meta charset='utf-8'><body style='font:15px system-ui;padding:24px'>"
                f"<p>Not built yet: <code>{html.escape(str(path))}</code></p>"), "missing"


def build() -> str:
    notes, buttons, frames, docs = {}, [], [], {}
    for key, title, path, note in PAGES:
        doc, built = page_doc(path)
        notes[key] = f"{note} Last built {built}."
        buttons.append(f'<button role="tab" data-k="{key}">{html.escape(title)}</button>')
        # Loaded as a blob: URL by the hub script, not srcdoc: a srcdoc frame cannot change its own #hash, which broke
        # Rail Watch's #day-... picker (user 11-20 "rail dashboard date buttons dont work").
        docs[key] = doc
        frames.append(f'<iframe data-k="{key}" title="{html.escape(title)}"></iframe>')
    import json
    return ("<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<meta http-equiv=\"refresh\" content=\"300\"><title>Syndicate Dashboards</title>"
            f"<style>{STYLE}</style></head><body>"
            "<header><h1>Syndicate Dashboards</h1><nav role=\"tablist\">" + "".join(buttons) + "</nav>"
            f"<div class=\"meta\"><span id=\"note\"></span> &middot; hub built {ct_now()}</div></header>"
            "<main>" + "".join(frames) + "</main>"
            "<script>const DOCS = " + json.dumps(docs).replace("</", "<\\/") + ";\n"
            "document.querySelectorAll('iframe[data-k]').forEach(f => { f.dataset.base = URL.createObjectURL("
            "new Blob([DOCS[f.dataset.k]], {type: 'text/html'})); f.src = f.dataset.base; });</script>"
            f"<script>{SCRIPT % json.dumps(notes)}</script></body></html>\n")


def build_owner_page() -> str:
    """START an Owner Watch rebuild and return at once; the hub embeds the newest finished page.

    Not waited on (changed 12-02): the task `SyndicateDashboardHub` has a 2-minute execution limit, and while the
    WSL share was slow an owner build took 58 s to 171 s, so the task was killed mid-run (LastTaskResult 267014) and
    the hub stopped refreshing from 9:58 AM CST. The owner builder guards itself with build.lock, so a slow build is
    never started twice. The child breaks away from the task's job so the task's end does not kill it.
    """
    if not OWNER_BUILDER.exists():
        return "owners: builder missing"
    lock = OWNER_BUILDER.parent / "build.lock"
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime < OWNER_LOCK_STALE_S:
            return "owners: build already running"
    except OSError:
        pass
    base = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    for flags in (base | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0), base):
        try:
            subprocess.Popen([sys.executable, str(OWNER_BUILDER)], cwd=str(OWNER_BUILDER.parent),
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags, close_fds=True)
            return "owners: build started"
        except OSError as exc:
            err = exc
    return f"owners: {type(err).__name__}"


def main() -> int:
    owner_msg = build_owner_page()
    try:
        out = build()
        tmp = OUT.with_suffix(".html.tmp")
        tmp.write_text(out, encoding="utf-8")
        os.replace(tmp, OUT)
        msg = f"ok {len(out)} bytes; {owner_msg}"
        rc = 0
    except Exception as exc:  # noqa: BLE001
        msg, rc = f"FAILED {type(exc).__name__}: {exc}; {owner_msg}", 1
    try:
        lines = LOG.read_text(encoding="utf-8").splitlines()[-299:] if LOG.exists() else []
        lines.append(f"{dt.datetime.now().isoformat(timespec='seconds')} {msg}")
        LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except OSError:
        pass
    return rc


if __name__ == "__main__":
    sys.exit(main())

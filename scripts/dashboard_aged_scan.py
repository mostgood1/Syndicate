"""Dashboard-audit standing aged/stale scan (lane dashboard-audit, added 2026-12-14 after a miss).

NOTE: Engine Watch header tiles (gates, M2, M3) are drawn by JS from data-draw placeholders, so
this text read shows "\u2014" there by design; never report blank tiles from it.

Read-only. Prints every aged, stale, OVERDUE or flagged callout on the four dashboard tabs
(Owners, Engine Watch, Rail Watch, Portfolio Watch), not just reds.
Usage: py -3 scripts/dashboard_aged_scan.py
"""
import re, json, sys, os, html, tempfile
D = os.path.join(tempfile.gettempdir(), "dashboard_aged_scan")
os.makedirs(D, exist_ok=True)
def _h2t(src_path, out_path):
    t = open(src_path, encoding="utf-8", errors="replace").read()
    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", "", t)
    t = re.sub(r"(?i)<br\s*/?>|</(p|div|li|tr|h[1-6]|section|table|ul|ol)>", "\n", t)
    t = re.sub(r"(?i)</t[dh]>", " | ", t)
    t = re.sub(r"<[^>]+>", "", t)
    t = html.unescape(t)
    t = "\n".join(l.strip() for l in t.splitlines() if l.strip())
    open(out_path, "w", encoding="utf-8").write(t)

pages = {"owners": r"C:\SyndicateProd\owner_watch\index.html", "engine": r"C:\tmp\elp\engine_watch\engine_watch.html",
         "rail": r"C:\SyndicateProd\railmon\railwatch\index.html", "portfolio": r"C:\SyndicateProd\portfolio_watch\page\dashboard.html"}
for k, p in pages.items():
    out = os.path.join(D, f"da_{k}.txt")
    if os.path.exists(p):
        _h2t(p, out)
    else:
        print(f"!! {k} page MISSING: {p}")
        open(out, "w", encoding="utf-8").write("")
ow = open(os.path.join(D, "da_owners.txt"), encoding="utf-8").read().splitlines()
print("== OWNERS needs attention")
for i, l in enumerate(ow):
    if "Needs attention" in l:
        print("  ", l[l.index("Needs attention"):][:200])
        for x in ow[i + 1:i + 12]:
            if x.startswith("mlb") or x.startswith("no owner"): break
            print("  ", x[:200])
        break
print("== OWNERS OVERDUE / stale rows")
for l in ow:
    if "OVERDUE" in l or "(stale" in l or re.search(r"\b\d+ d old", l) or "panel failed" in l or re.search(r"^down · since", l):
        print("  ", l[:220])
    m = re.search(r"\| ([\d.]+) d \| \S+ \(stale after ([\d.]+) (d|h)\)", l)
    if m:
        age = float(m.group(1)); lim = float(m.group(2)) * (1 if m.group(3) == "d" else 1 / 24)
        if age >= lim: print("   STALE FEED", l[:200])
print("== OWNERS watchdog")
for i, l in enumerate(ow):
    if l.startswith("Watchdog active"):
        for x in ow[i:i + 10]:
            if re.search(r"(warn|fail) since", x) or x.startswith("Watchdog"): print("  ", x[:200])
        break
ew = open(os.path.join(D, "da_engine.txt"), encoding="utf-8").read().splitlines()
print("== ENGINE")
for l in ew:
    if re.search(r"\bdue\b|[1-9][0-9]* of [0-9]+ engine feeds need attention|: due|stale|missing", l): print("  ", l[:200])
t = open(pages["portfolio"], encoding="utf-8").read()
print("== PORTFOLIO findings not RESOLVED/FIXED (first_seen)")
m = re.search(r'"findings"\s*:\s*\[', t)
if m:
    arr, _ = json.JSONDecoder().raw_decode(t, m.end() - 1)
    for a in arr:
        st = str(a.get("status", ""))
        if not re.match(r"(RESOLVED|FIXED|KILL|Falsified|DOWNGRADED|Props closed|CLOSED|SUPERSEDED|WATCH|S8 PASS)", st):
            print(f"   {a.get('id')} first {a.get('first_seen')} owner {str(a.get('owner'))[:50]} | {st[:110]}")
r = re.findall(r'\{"at":"[^"]+"[^}]*', t)
if r:
    newest = max(r, key=lambda x: re.search(r'"at":"([^"]+)"', x).group(1))
    print("   newest reading", " ".join(re.findall(r'"(?:at|anomalies|state_age_s|endpoints_ok)":[^,]*', newest)))
rw = open(os.path.join(D, "da_rail.txt"), encoding="utf-8").read().splitlines()
print("== RAIL (newest day block)")
for l in rw[:60]:
    if re.search(r"failed|hole|missed [1-9]|not run|stale|no live model", l, re.I) and "Causes seen" not in l: print("  ", l[:200])

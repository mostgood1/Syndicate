"""Coverage of the women's quote log: of the games that reach a Q4 lead of 20+ (2:00-6:00 left), how many have any full-game totals quote, by month.
Usage: basketball_womens_quote_coverage.py WORKDIR   (reads le/wncaab, q/wncaab_*, espn_finals.json, hb/)"""
import sys, os, glob, gzip, json, difflib, datetime as dt, importlib.util
from collections import defaultdict
W = sys.argv[1]
spec = importlib.util.spec_from_file_location("gg", os.path.join(os.path.dirname(os.path.abspath(__file__)), "basketball_gap_alert_grade.py"))
sys.argv = ["x", W]
G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
meta = {}; nbooks = defaultdict(set)
for f in sorted(glob.glob(f"{W}/q/wncaab_*.jsonl.gz")):
    for l in gzip.open(f, "rt"):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        if r.get("market") == "totals" and r.get("segment") == "full" and r.get("line") is not None:
            meta[r["event_id"]] = (r["home_team"], r["away_team"], G.ep(r["commence_time"]))
            nbooks[r["event_id"]].add(r["bookmaker"])
by_day = defaultdict(list)
for ev, (h, a, ct) in meta.items():
    by_day[dt.datetime.fromtimestamp(ct, dt.timezone.utc).strftime("%Y-%m-%d")].append((ev, G.norm(h) + "|" + G.norm(a)))
cand = {}
for f in sorted(glob.glob(f"{W}/le/wncaab/*.jsonl")):
    for l in open(f):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        s = r.get("state")
        if r.get("source") != "live_resim" or not s or r.get("carried") or s["period"] != 4:
            continue
        d = r["date"]
        if "2026-12-22" <= d < "2026-12-30":
            continue                                   # held-back slates stay unread
        if 2 <= s["clockSeconds"] / 60 <= 6 and abs(s["homeScore"] - s["awayScore"]) >= 20:
            cand[r["event_id"]] = (r["home_name"], r["away_name"], d)
allg = {}
for f in sorted(glob.glob(f"{W}/le/wncaab/*.jsonl")):
    for l in open(f):
        try:
            r = json.loads(l)
        except ValueError:
            continue
        d = r["date"]
        if "2026-12-22" <= d < "2026-12-30":
            continue
        allg[r["event_id"]] = (r["home_name"], r["away_name"], d)
def matched(hn, an, d):
    key, skey = G.norm(hn) + "|" + G.norm(an), G.norm(an) + "|" + G.norm(hn)
    d0 = dt.datetime.strptime(d, "%Y-%m-%d"); c = []
    for k in (-1, 0, 1):
        c += by_day.get((d0 + dt.timedelta(days=k)).strftime("%Y-%m-%d"), [])
    sc = lambda q: max(difflib.SequenceMatcher(None, key, q[1]).ratio(), difflib.SequenceMatcher(None, skey, q[1]).ratio())
    b = max(c, key=sc, default=None)
    return b if b and sc(b) >= 0.82 else None
for title, pop in (("all women's games with live readings", allg), ("games that reached a Q4 lead of 20+ at 2:00-6:00 left", cand)):
    byp = defaultdict(lambda: [0, 0, 0])
    for eid, (hn, an, d) in pop.items():
        p = d[:7] if d < "2026-12-01" else ("2026-12-01..21" if d < "2026-12-22" else "12-30/31 forward")
        m = matched(hn, an, d)
        byp[p][0] += 1
        if m:
            byp[p][1] += 1
            if len(nbooks[m[0]]) >= 3:
                byp[p][2] += 1
    print(f"\n{title}: games, with any full-game total quote, with quotes from >=3 books")
    for p in sorted(byp):
        n, m, m3 = byp[p]
        print(f"  {p:18s} {n:4d}  {m:4d} ({100*m/n:.0f}%)  {m3:4d} ({100*m3/n:.0f}%)")
    n = sum(v[0] for v in byp.values()); m = sum(v[1] for v in byp.values())
    print(f"  total              {n:4d}  {m:4d} ({100*m/n:.0f}%)")

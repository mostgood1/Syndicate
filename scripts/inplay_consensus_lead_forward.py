"""Grade the PRE-REGISTERED 14-day consensus-lead forward test (PR #162, recorder field `ca`).
Read-only; run on the fleet host under nice 19: python3 scripts/inplay_consensus_lead_forward.py
Cells: A = ca-ba > 60 (guard would refuse), B = |ca-ba| <= 60, C = book behind consensus.
PASS = pooled A ROI < B ROI and A CI95 upper < 0. Window 2026-12-04..2026-12-17, nba+ncaab."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import inplay_suggested_age_grade as g
from collections import defaultdict
root = os.path.expanduser("~/syndicate-prod/data")
rows = [r for r in g.load_graded(root, "2026-12-04", "2026-12-17") if r["sport"] in ("nba", "ncaab")]
found = g.join_ba(root, rows)
cells = defaultdict(list); miss = defaultdict(int)
for r in rows:
    rec = found.get((r["date"], r["sport"], r["k"], r["t"]))
    if rec is None: miss[(r["sport"], "unjoined")] += 1; continue
    ca, ba = rec.get("ca"), rec.get("ba")
    if not isinstance(ca, (int, float)) or not isinstance(ba, (int, float)):
        miss[(r["sport"], "no_clock")] += 1; continue
    d = ca - ba
    c = "A" if d > 60 else ("B" if abs(d) <= 60 else "C_book_ahead")
    for s in (r["sport"], "pooled"): cells[(s, c)].append(dict(r, ev=rec.get("ev", r.get("ev"))))
print("graded live rows", len(rows), "missing", dict(miss))
for k in sorted(cells): print(k, g.summarise(cells[k], 2000))

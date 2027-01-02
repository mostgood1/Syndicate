"""Signed-miss tables from a frames file written by the basketball adapter.
usage: pregame_bias_tables.py FRAMES_JSON OUT_TXT
Signed miss = number minus final (+ means the number ran HIGH). Margin is home minus away; the line's margin is minus the home spread.
Splits: month, favorite at home vs on the road, whether we lean home or road against the line. Counted as looked at: month x2 markets, 2 sides x2 markets, 2 leans x2 markets."""
import sys, os, json, random, statistics, importlib.util
FRAMES, OUT = sys.argv[1:3]
here = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); G = importlib.util.module_from_spec(spec)
_argv = sys.argv; sys.argv = [_argv[0]]; spec.loader.exec_module(G); sys.argv = _argv
frames = json.load(open(FRAMES))
rows = []
for f in frames:
    sn = f["snap"].get("pub") or {}
    sp = G.consensus(sn, "spread"); tl = G.consensus(sn, "total")
    rows.append(dict(month=f["date"][:7], mm=f.get("model_margin"), tm=f.get("model_total"), lm=(-sp if sp is not None else None), lt=tl, am=f["margin"], at=f["total"]))
out = []; P = out.append
def ci(v, n=1000):
    r = random.Random(7); m = len(v); xs = sorted(statistics.mean(v[r.randrange(m)] for _ in range(m)) for _ in range(n)); return xs[int(.05 * n)], xs[int(.95 * n)]
def line(label, pairs):
    if len(pairs) < 10: P(f"  {label:34s} {len(pairs):3d}g  too few"); return
    o = [a - c for a, _, c in pairs]; l = [b - c for _, b, c in pairs]; d = [x - y for x, y in zip(o, l)]
    lo, hi = ci(d)
    P(f"  {label:34s} {len(pairs):3d}g  ours-final {statistics.mean(o):+6.2f}  line-final {statistics.mean(l):+6.2f}  |ours| err {statistics.mean(abs(x) for x in o):5.2f} line {statistics.mean(abs(x) for x in l):5.2f}  ours worse by {statistics.mean(abs(x) for x in o)-statistics.mean(abs(x) for x in l):+.2f}")
def get(rs, mk):
    a, b, c = ("mm", "lm", "am") if mk == "margin" else ("tm", "lt", "at")
    return [(r[a], r[b], r[c]) for r in rs if r[a] is not None and r[b] is not None]
P("Signed miss = number minus final; + means the number ran HIGH (margin: home minus away). Price/line = consensus when we published.")
for mk in ("total", "margin"):
    P(f"\n== {mk}, by month ==")
    for m in sorted({r["month"] for r in rows}): line(m, get([r for r in rows if r["month"] == m], mk))
    line("all", get(rows, mk))
P("\n== home and road: who the line has as favorite (margin and total) ==")
for mk in ("margin", "total"):
    for nm, fn in (("home favorite", lambda r: r["lm"] is not None and r["lm"] > 0), ("road favorite", lambda r: r["lm"] is not None and r["lm"] < 0)):
        line(f"{mk}: {nm}", get([r for r in rows if fn(r)], mk))
P("\n== where we lean against the line ==")
for mk in ("margin", "total"):
    a, b = ("mm", "lm") if mk == "margin" else ("tm", "lt")
    for nm, fn in (("we lean home" if mk == "margin" else "we are above the line", lambda r: r[a] is not None and r[b] is not None and r[a] > r[b]), ("we lean road" if mk == "margin" else "we are below the line", lambda r: r[a] is not None and r[b] is not None and r[a] < r[b])):
        line(f"{mk}: {nm}", get([r for r in rows if fn(r)], mk))
P("\n(splits read here: months, 2 favorite sides x2 markets, 2 leans x2 markets; count them all as looked at)")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))

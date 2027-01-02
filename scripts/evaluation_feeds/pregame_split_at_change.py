"""Grade a frames file in two parts, before and after a load that changed the number.
usage: pregame_split_at_change.py FRAMES_JSON CUT_UTC OUT_TXT [BOOK]   (e.g. 2026-12-08T08:39:00Z)
Reports per part: games, accuracy vs the line, signed misses, information slope, and the pooled 'both sides, every gap' record at BOOK (default fanatics, price when we published). Small cells are not printed."""
import sys, json, random, statistics as S, datetime as dt, importlib.util, os
FR, CUT, OUT = sys.argv[1:4]; BOOK = sys.argv[4] if len(sys.argv) > 4 else "fanatics"
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); _a = sys.argv; sys.argv = [_a[0]]
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G); sys.argv = _a
cut = dt.datetime.fromisoformat(CUT.replace("Z", "+00:00")).timestamp()
d = json.load(open(FR)); fr = d["frames"] if isinstance(d, dict) else d
out = []; P = out.append
def ci(v):
    r = random.Random(11); m = len(v); xs = sorted(S.mean(v[r.randrange(m)] for _ in range(m)) for _ in range(1000)); return xs[50], xs[950]
def slope(x, y):
    mx, my = S.mean(x), S.mean(y); sxx = sum((a - mx) ** 2 for a in x); return sum((a - mx) * (b - my) for a, b in zip(x, y)) / sxx if sxx else 0
def part(name, fs):
    P(f"\n===== {name}: {len(fs)} games, {min(f['date'] for f in fs)}..{max(f['date'] for f in fs)} =====")
    for mk, a, b, sg in (("margin", "model_margin", "margin", "spread"), ("total", "model_total", "total", "total")):
        rows = []
        for f in fs:
            c = G.consensus(f["snap"].get("pub") or {}, sg)
            if c is None or f.get(a) is None: continue
            rows.append((f[a], (-c if mk == "margin" else c), f[b]))
        if len(rows) < 15: P(f"  {mk}: {len(rows)} games, too few"); continue
        diff = [abs(r[2] - r[0]) - abs(r[2] - r[1]) for r in rows]; lo, hi = ci(diff)
        sl = slope([r[0] - r[1] for r in rows], [r[2] - r[1] for r in rows])
        P(f"  {mk}: {len(rows)} games; ours miss {S.mean(abs(r[2]-r[0]) for r in rows):.2f} line {S.mean(abs(r[2]-r[1]) for r in rows):.2f}; ours minus line {S.mean(diff):+.2f} [{lo:+.2f},{hi:+.2f}]; signed (number-final) ours {S.mean(r[0]-r[2] for r in rows):+.2f} line {S.mean(r[1]-r[2] for r in rows):+.2f}; slope {sl:+.2f}")
    res = G.grade(fs, 9999)
    for r in res["rows"]:
        if r["view"] == "pub" and r["book"] == BOOK and r["band"] == "all" and r["side"] == "both" and r["period"] in ("all", "train") and r["market"] in ("spread", "total"):
            P(f"  {BOOK} price when we published, {r['market']}: {r['games']} games, {r['wins']} wins, return {100*r['ret']:+.1f}% [{100*r['lo']:+.1f},{100*r['hi']:+.1f}]")
            break
    for r in res["rows"]:
        if r["view"] == "pub" and r["book"] == BOOK and r["band"] == "all" and r["side"] == "both" and r["period"] in ("all", "train") and r["market"] == "total":
            P(f"  {BOOK} price when we published, total: {r['games']} games, {r['wins']} wins, return {100*r['ret']:+.1f}% [{100*r['lo']:+.1f},{100*r['hi']:+.1f}]"); break
P(f"Split at {CUT} by the version's generated_at. Lead with the AFTER part.")
after = [f for f in fr if f["gen_at"] >= cut]; before = [f for f in fr if f["gen_at"] < cut]
if after: part("AFTER", after)
if before: part("BEFORE", before)
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))

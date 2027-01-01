"""Return of taking the OTHER side of our spread bets (the line's side), by gap size, before and after a cut time.
usage: pregame_opposite_side.py FRAMES_JSON CUT_UTC OUT_TXT [BOOK] [VIEW]   price when we published, flat 1 unit, pushes void.
Counts as one more look at the same games (pre-registered as an extra, not a tested rule)."""
import sys, json, os, datetime as dt, importlib.util, statistics as S
FR, CUT, OUT = sys.argv[1:4]; BOOK = sys.argv[4] if len(sys.argv) > 4 else "fanatics"; VIEW = sys.argv[5] if len(sys.argv) > 5 else "pub"
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); _a = sys.argv; sys.argv = [_a[0]]
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G); sys.argv = _a
cut = dt.datetime.fromisoformat(CUT.replace("Z", "+00:00")).timestamp()
d = json.load(open(FR)); fr = d["frames"] if isinstance(d, dict) else d
def opp(f, mk):
    snap = f["snap"].get(VIEW) or {}; b = snap.get(BOOK)
    if not b: return None
    m, t = f["margin"], f["total"]
    if mk == "spread":
        cl = G.consensus(snap, "spread")
        if not b.get("spread") or cl is None or f.get("model_margin") is None: return None
        gap = f["model_margin"] + cl; ours_home = gap > 0; line, ph, pa = b["spread"]
        home = not ours_home; px = ph if home else pa; ln = line if home else -line
        res = (m + ln) if home else (-m + ln)
    else:
        ct = G.consensus(snap, "total")
        if not b.get("total") or ct is None or f.get("model_total") is None: return None
        gap = f["model_total"] - ct; ours_over = gap > 0; line, po, pu = b["total"]
        over = not ours_over; px = po if over else pu; res = (t - line) if over else (line - t)
    ret = None if res == 0 else ((G.dec(px) - 1) if res > 0 else -1.0)
    return abs(gap), ret
out = []; P = out.append
P(f"Taking the OTHER side of our bets at {BOOK}, {VIEW} price, split at {CUT}. Gap = our number minus consensus, in points. One more look at these games.")
for mk in ("spread", "total"):
    for nm, sel in (("AFTER", lambda f: f["gen_at"] >= cut), ("BEFORE", lambda f: f["gen_at"] < cut)):
        P(f"\n== {mk}, {nm} ==")
        rows = [o for f in fr if f.get("group", "regular") == "regular" and sel(f) for o in [opp(f, mk)] if o]
        for lab, lo, hi in (("every gap", 0, 1e9), ("under 2", 0, 2), ("2-4", 2, 4), ("4-7", 4, 7), ("7+", 7, 1e9)):
            rets = [r for g, r in rows if lo <= g < hi and r is not None]; n = len(rets)
            if n < 30: P(f"  {lab:10s} {n:4d} games, too few to show a return"); continue
            w = sum(1 for r in rets if r > 0); lo_, hi_ = G.boot(rets)
            P(f"  {lab:10s} {n:4d} games, {w}-{n-w} ({100*w/n:.0f}% won), return {100*S.mean(rets):+.1f}% [{100*lo_:+.1f},{100*hi_:+.1f}]")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))

"""Summarise the H2F walk-forward json (prereg 2026-12-26): consensus hit - fair and real-price returns, dev vs holdout, bootstrap by game."""
import json, sys, statistics as st, random
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from ncaab_h2_fresh_totals_walkforward import boot

f = json.load(open(sys.argv[1]))["flags"]
HOLD = "2026-12-22"
def block(name, fl):
    if not fl:
        print(name, "no flags"); return
    g = {}
    for x in fl: g.setdefault(x["e"], []).append((1.0 if x["y"] else 0.0) - x["pm"])
    lo, hi = boot(g); m = sum(sum(v) for v in g.values()) / sum(len(v) for v in g.values())
    print(f"{name}: flags {len(fl)} games {len(g)}  hit {sum(x['y'] for x in fl)/len(fl):.3f} vs fair {sum(x['pm'] for x in fl)/len(fl):.3f}  hit-fair {100*m:+.1f} pp [{100*lo:+.1f},{100*hi:+.1f}]  model chance {sum(x['pc'] for x in fl)/len(fl):.3f}")
    rp = [x for x in fl if x.get("real") and x["real"]["win"] is not None]
    if rp:
        gr, gc = {}, {}
        for x in rp:
            gr.setdefault(x["e"], []).append(x["real"]["ret"]); gc.setdefault(x["e"], []).append((1.0 if x["real"]["win"] else 0.0) - x["real"]["chance"])
        lr, hr = boot(gr); lc, hc = boot(gc)
        mr = sum(sum(v) for v in gr.values()) / len(rp); mc = sum(sum(v) for v in gc.values()) / len(rp)
        print(f"   REAL price (DK/Fanatics, >=30 s after flag, re-recorded <=20 s): {len(rp)} bets / {len(gr)} games ({len(fl)-len(rp)} flags had no such price)  return {100*mr:+.1f}% [{100*lr:+.1f},{100*hr:+.1f}]  hit-chance at price {100*mc:+.1f} pp [{100*lc:+.1f},{100*hc:+.1f}]  mean dec {st.mean(x['real']['dec'] for x in rp):.3f}")
block("ALL dev 12-08..12-21 (development only)", [x for x in f if x["day"] < HOLD])
block("HOLDOUT 12-22..", [x for x in f if x["day"] >= HOLD])
block("dev first half 12-08..12-14", [x for x in f if x["day"] <= "2026-12-14"])
block("dev second half 12-15..12-21", [x for x in f if "2026-12-14" < x["day"] < HOLD])
print("c used by day:", sorted({(x["day"], x["c"]) for x in f})[:3], "...", sorted({(x["day"], x["c"]) for x in f})[-2:])

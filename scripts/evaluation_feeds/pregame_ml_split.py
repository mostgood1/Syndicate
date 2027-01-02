"""Moneyline bets (our side, Fanatics, price when we published) split by favorite/underdog, home/away, gap size; average price and break-even.
usage: pregame_ml_split.py FRAMES_JSON OUT_TXT [BOOK]"""
import sys, json, os, statistics as S, importlib.util
FR, OUT = sys.argv[1:3]; BOOK = sys.argv[3] if len(sys.argv) > 3 else "fanatics"
here = os.path.dirname(os.path.abspath(__file__))
sp = importlib.util.spec_from_file_location("g", os.path.join(here, "pregame_gap_grader.py")); _a = sys.argv; sys.argv = [_a[0]]
G = importlib.util.module_from_spec(sp); sp.loader.exec_module(G); sys.argv = _a
d = json.load(open(FR)); fr = d["frames"] if isinstance(d, dict) else d
bets = []
for f in fr:
    b = (f["snap"].get("pub") or {}).get(BOOK)
    if not b or not b.get("ml") or f.get("model_pwin_home") is None or f["margin"] == 0: continue
    ph, pa = b["ml"]; imp = G.novig(ph, pa); gap = f["model_pwin_home"] - imp; home = gap > 0
    px = ph if home else pa; won = (f["margin"] > 0) if home else (f["margin"] < 0)
    fav = (imp > .5) == home; pside = f["model_pwin_home"] if home else 1 - f["model_pwin_home"]; mside = imp if home else 1 - imp
    bets.append(dict(home=home, fav=fav, gap=abs(gap), px=px, ret=(G.dec(px) - 1) if won else -1.0, won=won, ours=pside, mkt=mside, be=1 / G.dec(px)))
out = []; P = out.append
def row(lab, v):
    if len(v) < 5: P(f"  {lab:28s} {len(v):3d} bets, too few"); return
    r = [x["ret"] for x in v]; lo, hi = G.boot(r) if len(v) >= 10 else (float("nan"),) * 2
    P(f"  {lab:28s} {len(v):3d} bets, won {sum(x['won'] for x in v):3d} ({100*S.mean(x['won'] for x in v):.0f}%), break-even at avg price {100*S.mean(x['be'] for x in v):.0f}%, our avg prob {100*S.mean(x['ours'] for x in v):.0f}%, market no-vig {100*S.mean(x['mkt'] for x in v):.0f}%, avg price {S.mean(G.dec(x['px']) for x in v):.2f} decimal, return {100*S.mean(r):+.1f}% [{100*lo:+.1f},{100*hi:+.1f}]")
P(f"{BOOK} moneyline, price when we published, our side, {len(bets)} games")
row("all", bets)
for lab, sel in (("favorite (market)", lambda x: x["fav"]), ("underdog (market)", lambda x: not x["fav"]), ("our side is home", lambda x: x["home"]), ("our side is away", lambda x: not x["home"]),
                 ("home favorite", lambda x: x["home"] and x["fav"]), ("home underdog", lambda x: x["home"] and not x["fav"]), ("away favorite", lambda x: (not x["home"]) and x["fav"]), ("away underdog", lambda x: (not x["home"]) and not x["fav"]),
                 ("gap under 2.5 points", lambda x: x["gap"] < .025), ("gap 2.5 to 5", lambda x: .025 <= x["gap"] < .05), ("gap 5 to 10", lambda x: .05 <= x["gap"] < .10), ("gap 10+", lambda x: x["gap"] >= .10)):
    row(lab, [x for x in bets if sel(x)])
P("\nCalibration of our side's probability against what happened (our prob vs win rate):")
for lo, hi in ((0, .4), (.4, .5), (.5, .6), (.6, 1)):
    v = [x for x in bets if lo <= x["ours"] < hi]
    if v: P(f"  our prob {lo:.1f}-{hi:.1f}: {len(v)} bets, our avg {100*S.mean(x['ours'] for x in v):.0f}%, market avg {100*S.mean(x['mkt'] for x in v):.0f}%, actual {100*S.mean(x['won'] for x in v):.0f}%")
open(OUT, "w").write("\n".join(out) + "\n"); print("\n".join(out))

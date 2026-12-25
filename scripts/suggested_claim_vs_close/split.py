import json,sys,collections,random
S=sys.argv[1]
rows=[json.loads(l) for l in open(S+"/joined.jsonl")]
import statistics
dates=sorted({r["date"] for r in rows}); print(dates[0],dates[-1],len(dates))
SPLIT="2026-12-01"
def cl(r): return r.get("ev_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"]<=120
def stats(rs):
    c=[r for r in rs if cl(r)]
    if len(c)<30: return None
    return dict(n=len(rs),nc=len(c),claimed=sum(r["ev"] for r in c)/len(c),close=sum(r["ev_close"] for r in c)/len(c),
                real=100*sum(r["pnl"] for r in rs)/len(rs),games=len({r["event"] for r in rs}))
def cellkey(r): return (r["sport"], "prop" if r["family"]=="prop" else "game")
tr=[r for r in rows if r["date"]<SPLIT]; te=[r for r in rows if r["date"]>=SPLIT]
print("train",len(tr),"test",len(te))
print("cell | TRAIN claimed close ret% | TEST claimed close ret% real | predicted-from-train close | n")
cells=sorted({cellkey(r) for r in rows})
ret={}
for c in cells:
    a=stats([r for r in tr if cellkey(r)==c]); b=stats([r for r in te if cellkey(r)==c])
    if a: ret[c]=a["close"]/a["claimed"]
    if a and b:
        pred=b["claimed"]*ret[c]
        print(c, f"| {a['claimed']:.2f} {a['close']:.2f} {100*a['close']/a['claimed']:.0f}% | {b['claimed']:.2f} {b['close']:.2f} {100*b['close']/b['claimed']:.0f}% {b['real']:+.1f} | pred {pred:.2f} vs actual {b['close']:.2f} | n {a['nc']}/{b['nc']} g{b['games']}")
# pooled out-of-sample: does shrink-by-cell-retention predict close edge better than raw claim?
c=[r for r in te if cl(r) and cellkey(r) in ret]
mae_raw=sum(abs(r["ev"]-r["ev_close"]) for r in c)/len(c)
mae_shr=sum(abs(r["ev"]*ret[cellkey(r)]-r["ev_close"]) for r in c)/len(c)
bias_raw=sum(r["ev"]-r["ev_close"] for r in c)/len(c); bias_shr=sum(r["ev"]*ret[cellkey(r)]-r["ev_close"] for r in c)/len(c)
print("test rows",len(c),"mean |claimed-close|",round(mae_raw,2),"shrunk",round(mae_shr,2),"| bias claimed",round(bias_raw,2),"shrunk",round(bias_shr,2))
# by mins to start, train retention
print("retention by minutes-to-start (train | test)")
for lo,hi in ((0,60),(60,180),(180,720),(720,1440),(1440,1e9)):
    a=stats([r for r in tr if lo<=r["mins"]<hi]); b=stats([r for r in te if lo<=r["mins"]<hi])
    print(lo,hi, a and f"{100*a['close']/a['claimed']:.0f}% close {a['close']:.2f} real {a['real']:+.1f} n{a['nc']}", "|", b and f"{100*b['close']/b['claimed']:.0f}% close {b['close']:.2f} real {b['real']:+.1f} n{b['nc']}")
print("retention by book (train | test)")
for bk in ("draftkings","fanatics","fanduel","betmgm","betrivers","pinnacle","kalshi","novig","bovada","betonlineag","mybookieag"):
    a=stats([r for r in tr if r["bk"]==bk]); b=stats([r for r in te if r["bk"]==bk])
    print(bk, a and f"{100*a['close']/a['claimed']:.0f}% close {a['close']:.2f} real {a['real']:+.1f} n{a['nc']}", "|", b and f"{100*b['close']/b['claimed']:.0f}% close {b['close']:.2f} real {b['real']:+.1f} n{b['nc']}")

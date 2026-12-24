import json,sys,collections,math
S=sys.argv[1]
rows=[json.loads(l) for l in open(S+"/joined.jsonl")]
rows=[r for r in rows if r.get("ev_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"]<=120]
SPLIT="2026-12-01"
tr=[r for r in rows if r["date"]<SPLIT]; te=[r for r in rows if r["date"]>=SPLIT]
def mb(r):
    m=r["mins"]; return "0-60" if m<60 else "60-180" if m<180 else "180-720" if m<720 else "720+"
def sf(r): return (r["sport"],"prop" if r["family"]=="prop" else "game")
feats={"sport_family":sf,"book":lambda r:r["bk"],"mins":mb,"book+mins":lambda r:(r["bk"],mb(r)),"sport_family+book":lambda r:(sf(r),r["bk"]),
       "sport_family+mins":lambda r:(sf(r),mb(r))}
glob=sum(r["ev_close"] for r in tr)/sum(r["ev"] for r in tr)
def fit(f,minn=150):
    g=collections.defaultdict(list)
    for r in tr: g[f(r)].append(r)
    out={}
    for k,v in g.items():
        if len(v)>=minn: out[k]=sum(x["ev_close"] for x in v)/sum(x["ev"] for x in v)
    return out
def score(pred):
    e=[pred(r)-r["ev_close"] for r in te]
    n=len(e); return math.sqrt(sum(x*x for x in e)/n), sum(e)/n
print("model | test RMSE vs edge-at-close | test bias (pred - close)")
print("raw claimed", *map(lambda x:round(x,3),score(lambda r:r["ev"])))
print("global factor %.2f"%glob, *map(lambda x:round(x,3),score(lambda r:r["ev"]*glob)))
for name,f in feats.items():
    m=fit(f)
    print(name,len(m),"groups", *map(lambda x:round(x,3),score(lambda r:r["ev"]*m.get(f(r),glob))))
# best: is there signal to also SELECT? within test, rank picks by predicted edge (book+mins) top/bottom half realized and close
m=fit(feats["book+mins"])
for r in te: r["pred"]=r["ev"]*m.get(feats["book+mins"](r),glob)
te.sort(key=lambda r:r["pred"]); h=len(te)//2
for name,rs in (("low half predicted",te[:h]),("high half predicted",te[h:])):
    print(name,"claimed %.2f close %.2f realized %.2f n%d"%(sum(r["ev"] for r in rs)/len(rs),sum(r["ev_close"] for r in rs)/len(rs),100*sum(r["pnl"] for r in rs)/len(rs),len(rs)))

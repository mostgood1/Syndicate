import json,sys,collections,math,random
S=sys.argv[1]
allrows=[json.loads(l) for l in open(S+"/joined.jsonl")]
rows=[r for r in allrows if r.get("ev_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"]<=120]
SPLIT="2026-12-01"
for r in rows: r["short"]=r["ev"]-r["ev_close"]
def mb(r):
    m=r["mins"]; return "0-180" if m<180 else "180-720" if m<720 else "720+"
def se_mean(rs,key):
    by=collections.defaultdict(list)
    for r in rs: by[r["event"]].append(r[key])
    n=sum(map(len,by.values())); m=sum(sum(v) for v in by.values())/n
    # cluster-robust se of the mean
    G=len(by); s=sum((sum(v)-m*len(v))**2 for v in by.values())
    return m, math.sqrt(s)/n*math.sqrt(G/(G-1)) if G>1 else float("nan"), n, G
def z2p(z): return math.erfc(abs(z)/math.sqrt(2))
pm_tr=se_mean([r for r in rows if r["date"]<SPLIT],"short")[0]; pm_te=se_mean([r for r in rows if r["date"]>=SPLIT],"short")[0]
print("pooled shortfall (claimed - edge at close, pp EV): train %.2f test %.2f"%(pm_tr,pm_te))
groups={}
def add(name,f): groups[name]=f
for sp in ("nba","nhl","nfl","ncaaf","ncaab","soccer"):
    for fam in ("prop","game"):
        add(f"{sp} {fam}",lambda r,sp=sp,fam=fam:r["sport"]==sp and (("prop" if r["family"]=="prop" else "game")==fam))
for t in ("0-180","180-720","720+"): add("time "+t,lambda r,t=t:mb(r)==t)
for b in ("draftkings","fanatics","fanduel","betmgm","betrivers","pinnacle","bovada","betonlineag"): add("book "+b,lambda r,b=b:r["bk"]==b)
res=[]
for name,f in groups.items():
    a=se_mean([r for r in rows if r["date"]<SPLIT and f(r)],"short") if len([r for r in rows if r["date"]<SPLIT and f(r)])>=40 else None
    b=se_mean([r for r in rows if r["date"]>=SPLIT and f(r)],"short") if len([r for r in rows if r["date"]>=SPLIT and f(r)])>=40 else None
    if not a or not b: continue
    za=(a[0]-pm_tr)/a[1]; zb=(b[0]-pm_te)/b[1]
    res.append((name,a,b,za,zb))
# Holm on the TEST half (confirmation) only, m = number of tested groups
m=len(res); order=sorted(range(m),key=lambda i:z2p(res[i][4]))
holm={}
for rank,i in enumerate(order): holm[i]=min(1,z2p(res[i][4])*(m-rank))
print(f"{m} groups tested; shortfall vs pooled, TRAIN z, TEST z, Holm p on test (same sign in train required)")
for i,(name,a,b,za,zb) in enumerate(res):
    mark="HOLDS" if (holm[i]<0.05 and za*zb>0 and abs(za)>1.64) else ""
    print(f"{name:18s} train short {a[0]:+.2f} (n{a[2]},g{a[3]}) z{za:+.1f} | test short {b[0]:+.2f} (n{b[2]},g{b[3]}) z{zb:+.1f} | holm p {holm[i]:.3f} {mark}")
# paired realized - close
for r in allrows: r["gap"]=100*r["pnl"]-(r["ev_close"] if r.get("ev_close") is not None else 0)
cr=[r for r in allrows if r.get("ev_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"]<=120]
for name,f in (("all",lambda r:True),("DK+FD",lambda r:r["bk"] in("draftkings","fanatics")),("other",lambda r:r["bk"] not in("draftkings","fanatics"))):
    for half,hf in (("train",lambda r:r["date"]<SPLIT),("test",lambda r:r["date"]>=SPLIT)):
        rs=[dict(r) for r in cr if f(r) and hf(r)]
        for r in rs: r["g"]=100*r["pnl"]-r["ev_close"]
        mm=se_mean(rs,"g"); print("realized minus edge-at-close",name,half,"%+.2f se %.2f n%d g%d"%(mm[0],mm[1],mm[2],mm[3]))

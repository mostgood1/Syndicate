import json,sys,collections,random
S=sys.argv[1]
rows=[json.loads(l) for l in open(S+"/joined.jsonl")]
def dec(a): return 1+a/100 if a>0 else 1+100/abs(a)
rows=[r for r in rows if r["y"] in (0,1,0.0,1.0)]
for r in rows: r["impl"]=1/dec(r["px"])
def clus(rs,f,reps=500):
    by=collections.defaultdict(list)
    for r in rs: by[r["event"]].append(f(r))
    ev=list(by)
    if len(ev)<8: return None
    n=sum(map(len,by.values())); m=sum(sum(v) for v in by.values())/n
    rnd=random.Random(3); ms=[]
    for _ in range(reps):
        s=c=0
        for e in (rnd.choice(ev) for _ in ev): s+=sum(by[e]); c+=len(by[e])
        ms.append(s/c)
    ms.sort(); return m,ms[int(.025*reps)],ms[int(.975*reps)],n
def show(name,rs):
    a=clus(rs,lambda r:100*(r["y"]-r["fp"])); b=clus([r for r in rs if r.get("pm_close")],lambda r:100*(r["y"]-r["pm_close"]))
    c=clus(rs,lambda r:100*(r["fp"]-r["impl"]))
    f=lambda x:"n/a" if not x else f"{x[0]:+.2f}[{x[1]:+.2f},{x[2]:+.2f}]n{x[3]}"
    print(f"{name:24s} win - fair@sight {f(a)} | win - fair@close {f(b)} | fair - implied(price) {f(c)}")
show("all",rows)
print("by implied prob of the price (win chance the price implies)")
for lo,hi in ((0,.2),(.2,.35),(.35,.5),(.5,.65),(.65,.8),(.8,1.01)): show(f"impl {lo}-{hi}",[r for r in rows if lo<=r["impl"]<hi])
print("by sport")
for sp in ("nba","nhl","nfl","ncaaf","ncaab","soccer"): show(sp,[r for r in rows if r["sport"]==sp])
print("by family")
for f in ("prop","game_main","game_alt"): show(f,[r for r in rows if r["family"]==f])
print("side over/under (props)")
for sd in ("over","under","yes"):
    show("prop "+sd,[r for r in rows if r["family"]=="prop" and r["k"].split("|")[4]==sd])

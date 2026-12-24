import json,sys,random,collections,math
S=sys.argv[1]
rows=[json.loads(l) for l in open(S+"/joined.jsonl")]
for r in rows:
    r["close_ok"]= r.get("ev_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"]<=120
def boot(rs,key,reps=600,seed=1):
    by=collections.defaultdict(list)
    for r in rs:
        v=r.get(key)
        if v is not None: by[r["event"]].append(v)
    ev=list(by); 
    if len(ev)<5: return None
    tot=sum(len(by[e]) for e in ev); m=sum(sum(by[e]) for e in ev)/tot
    rnd=random.Random(seed); ms=[]
    for _ in range(reps):
        s=0;n=0
        for e in (rnd.choice(ev) for _ in ev): s+=sum(by[e]); n+=len(by[e])
        ms.append(s/n)
    ms.sort(); return m,ms[int(.025*reps)],ms[int(.975*reps)],tot,len(ev)
def fmt(x): return "n/a" if x is None else f"{x[0]:+.2f}[{x[1]:+.2f},{x[2]:+.2f}] n{x[3]} g{x[4]}"
def cell(name,rs):
    for r in rs: r["_roi"]=r["pnl"]*100
    cl=[r for r in rs if r["close_ok"]]
    print(f"{name:34s} claimed {fmt(boot(rs,'ev'))} | realized {fmt(boot(rs,'_roi'))} | @close {fmt(boot(cl,'ev_close'))}")
print("ALL"); cell("all",rows)
print("by sport"); 
for sp in sorted({r['sport'] for r in rows}): cell(sp,[r for r in rows if r['sport']==sp])
print("DK/FD vs other")
cell("DK+FD",[r for r in rows if r['bk'] in("draftkings","fanatics")]); cell("other",[r for r in rows if r['bk'] not in("draftkings","fanatics")])
for b in ("draftkings","fanatics","betmgm","fanduel","pinnacle","kalshi","novig","betrivers"):
    cell(b,[r for r in rows if r['bk']==b])
print("claimed ev band")
for lo,hi in ((2,3),(3,4),(4,6),(6,10),(10,1000)): cell(f"ev {lo}-{hi}",[r for r in rows if lo<=r['ev']<hi])
print("mins to start at sighting")
for lo,hi in ((0,60),(60,180),(180,720),(720,1440),(1440,1e9)): cell(f"mins {lo}-{hi}",[r for r in rows if lo<=r['mins']<hi])
print("book age s")
for lo,hi in ((0,60),(60,300),(300,1800),(1800,1e9)): cell(f"age {lo}-{hi}",[r for r in rows if r['ba'] is not None and lo<=r['ba']<hi])
print("books quoting")
for lo,hi in ((0,4),(4,7),(7,12),(12,99)): cell(f"bq {lo}-{hi}",[r for r in rows if r['bq'] is not None and lo<=r['bq']<hi])
print("family"); 
for f in sorted({r['family'] for r in rows if r['family']}): cell(f,[r for r in rows if r['family']==f])
print("two-sided at close vs not")
cell("two_sided",[r for r in rows if r.get('two') is True]); cell("one_sided",[r for r in rows if r.get('two') is False])

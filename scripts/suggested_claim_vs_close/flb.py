import json,sys,collections,math
S=sys.argv[1]
rows=[json.loads(l) for l in open(S+"/joined.jsonl")]
rows=[r for r in rows if r["y"] in (0,1) and r.get("pm_close") is not None and r.get("close_gap_min") is not None and r["close_gap_min"]<=120]
def dec(a): return 1+a/100 if a>0 else 1+100/abs(a)
SPLIT="2026-12-01"
B=[0,.25,.40,.50,.60,.75,1.01]
def bk(p):
    for i in range(len(B)-1):
        if B[i]<=p<B[i+1]: return i
tr=[r for r in rows if r["date"]<SPLIT]; te=[r for r in rows if r["date"]>=SPLIT]
def se(rs,f):
    by=collections.defaultdict(list)
    for r in rs: by[r["event"]].append(f(r))
    n=sum(map(len,by.values())); m=sum(sum(v) for v in by.values())/n; G=len(by)
    s=sum((sum(v)-m*len(v))**2 for v in by.values()); return m,math.sqrt(s)/n*math.sqrt(G/(G-1)),n
print("bucket by closing fair prob | train win-fair (pp) | test win-fair (pp)")
d={}
for i in range(len(B)-1):
    a=[r for r in tr if bk(r["pm_close"])==i]; b=[r for r in te if bk(r["pm_close"])==i]
    if len(a)<50 or len(b)<50: continue
    ma=se(a,lambda r:100*(r["y"]-r["pm_close"])); mb=se(b,lambda r:100*(r["y"]-r["pm_close"])); d[i]=ma[0]/100
    print(f"{B[i]:.2f}-{B[i+1]:.2f}  {ma[0]:+.2f}±{1.96*ma[1]:.2f} n{ma[2]} | {mb[0]:+.2f}±{1.96*mb[1]:.2f} n{mb[2]}")
# EV at close with calibrated fair
def ev_adj(r): 
    p=r["pm_close"]+d.get(bk(r["pm_close"]),0); return 100*(p*dec(r["px"])-1)
for name,rs in (("train",tr),("test",te)):
    m1=se(rs,lambda r:r["ev_close"]); m2=se(rs,ev_adj); m3=se(rs,lambda r:100*r["pnl"])
    print(name,"edge at close raw %+.2f ±%.2f | with train-fitted longshot correction %+.2f ±%.2f | realized %+.2f ±%.2f | n%d"%(m1[0],1.96*m1[1],m2[0],1.96*m2[1],m3[0],1.96*m3[1],m1[2]))
# realized vs prediction by implied prob buckets in test: does correction track
print("--- honest edge at SIGHTING (fair at sighting + train longshot shift) vs outcomes, test half")
allr=[json.loads(l) for l in open(S+"/joined.jsonl")]
allr=[r for r in allr if r["y"] in (0,1)]
tr2=[r for r in allr if r["date"]<SPLIT]; te2=[r for r in allr if r["date"]>=SPLIT]
d2={}
for i in range(len(B)-1):
    a=[r for r in tr2 if bk(r["fp"])==i]
    if len(a)>=50: d2[i]=sum(r["y"]-r["fp"] for r in a)/len(a)
print("train shift by fair@sighting bucket (pp):",{f"{B[i]:.2f}":round(100*v,2) for i,v in d2.items()})
def hon(r): 
    p=r["fp"]+d2.get(bk(r["fp"]),0); return 100*(p*dec(r["px"])-1)
for name,rs in (("train",tr2),("test",te2)):
    a=se(rs,lambda r:r["ev"]); b=se(rs,hon); c=se(rs,lambda r:100*r["pnl"])
    print(name,"claimed %+.2f | honest %+.2f ±%.2f | realized %+.2f ±%.2f | n%d"%(a[0],b[0],1.96*b[1],c[0],1.96*c[1],a[2]))
# by sport test
for sp in ("nba","nhl","nfl","ncaaf","ncaab","soccer"):
    rs=[r for r in te2 if r["sport"]==sp]
    if len(rs)<100: continue
    a=se(rs,lambda r:r["ev"]); b=se(rs,hon); c=se(rs,lambda r:100*r["pnl"])
    print("test",sp,"claimed %+.2f honest %+.2f realized %+.2f ±%.2f n%d"%(a[0],b[0],c[0],1.96*c[1],a[2]))

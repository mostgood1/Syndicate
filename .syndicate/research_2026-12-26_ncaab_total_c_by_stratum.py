import json,glob,math,random,collections
import numpy as np
from datetime import datetime as D
fin={}
for l in open("SCRATCH/out/mf.jsonl"):
    f=json.loads(l)
    if f.get("final_home") is not None: fin[f["event_id"]]=f["final_home"]+f["final_away"]
ts=lambda x: D.fromisoformat(x.replace(" ","T")).timestamp()
lg=lambda p: math.log(min(1-1e-4,max(1e-4,p))/(1-min(1-1e-4,max(1e-4,p))))
rows=[]
for fn in sorted(glob.glob("SCRATCH/m/ncaab_source/data/live_gameline_ledger/*.jsonl")):
  for l in open(fn):
    r=json.loads(l)
    if r.get("game_state")!="live" or r["event_id"] not in fin: continue
    pu=r.get("model_home_win_prob_uncalibrated"); pm=r.get("market_fair_prob"); a=r.get("live_state_as_of"); p=r.get("state_period")
    if pu is None or pm is None or not a or p not in (1,2): continue
    tot=fin[r["event_id"]]
    if tot==r["line"]: continue
    sage=ts(r["recorded_at"])-ts(a)
    rows.append((r["event_id"],lg(pu)-lg(pm),lg(pm),1.0 if tot>r["line"] else 0.0,sage,int(p),r.get("quote_age_seconds")))
print("rows",len(rows),"games",len({r[0] for r in rows}))
def fitc(sel):
    g=collections.Counter(r[0] for r in sel); w=np.array([1/g[r[0]] for r in sel]); x=np.array([r[1] for r in sel]); off=np.array([r[2] for r in sel]); y=np.array([r[3] for r in sel])
    c=0.3
    for _ in range(40):
        p=1/(1+np.exp(-(off+c*x))); gr=(w*(y-p)*x).sum(); h=(w*p*(1-p)*x*x).sum()
        c+=gr/(h+1e-9)
    return c,1/math.sqrt(h) if h>0 else float("nan")
def boot(sel,n=150):
    ev=sorted({r[0] for r in sel}); by=collections.defaultdict(list)
    for r in sel: by[r[0]].append(r)
    random.seed(3); cs=[]
    for _ in range(n):
        s=[(f'{e}#{i}',)+r[1:] for i,e in enumerate(random.choices(ev,k=len(ev))) for r in by[e]]
        cs.append(fitc(s)[0])
    cs.sort(); return cs[int(.025*n)],cs[int(.975*n)]
for name,f in (("all",lambda r:True),("state<=120s",lambda r:r[4]<=120),("state>120s",lambda r:r[4]>120),("state<=60s",lambda r:r[4]<=60),("half1",lambda r:r[5]==1),("half2",lambda r:r[5]==2),("half1 & state<=120",lambda r:r[5]==1 and r[4]<=120),("half2 & state<=120",lambda r:r[5]==2 and r[4]<=120),("half1 & state>120",lambda r:r[5]==1 and r[4]>120)):
    sel=[r for r in rows if f(r)]
    c,se=fitc(sel); lo,hi=boot(sel)
    print(f"{name:20s} rows {len(sel):6d} games {len({r[0] for r in sel}):4d} c {c:.3f} (info se {se:.3f}; game-boot 95% [{lo:.3f},{hi:.3f}])  c/boot-sd-ish {c/((hi-lo)/3.92):.2f}")

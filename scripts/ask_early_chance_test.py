"""Held-out test of the live prop chance at minutes 5-30 against the pregame chance and blends of the two (2024-26 query games, index rows from earlier seasons only). Run from the repo root: PYTHONPATH=. python scripts/ask_early_chance_test.py"""
import numpy as np, sys, time
sys.path.insert(0,'.')
from syndicate.features.scenario.answer import _props_index
from syndicate.features.scenario import props as P
from syndicate.features.scenario.props_answer import calibrate
idx=_props_index(); print("index rows",len(idx.stat),"seasons",np.unique(idx.season))
rng=np.random.default_rng(7)
qs=np.where((idx.season>=2024))[0]
sel=rng.choice(qs,size=min(4000,len(qs)),replace=False)
STAT=P.STATS
def ll(p,y):
    p=np.clip(p,1e-3,1-1e-3); return float(-(y*np.log(p)+(1-y)*np.log(1-p)).mean())
rows=[]
t0=time.time()
subs={}
for i in sel:
    s=int(idx.season[i]); stat=STAT[int(idx.stat[i])]
    if s not in subs: subs[s]=idx.subset(idx.season<s)
    sub=subs[s]
    prior=float(idx.prior[i]); fin=float(idx.cum[i][-1])
    line=np.floor(prior)+0.5 if stat in("rec","pass_td","rush_att","pass_att") else round(prior/5)*5+2.5 if prior>=10 else np.floor(prior)+0.5
    if stat=="pass_td": line=1.5 if prior>=1.5 else 0.5
    y=1.0 if fin>line else 0.0
    d0=P.similar_spot(sub,stat=stat,t=0,so_far=0.0,margin=0.0,expect=prior,exclude_pid=str(idx.pid[i]))
    if d0 is None: continue
    p0=calibrate(min(max(d0.p_over(line),0.01),0.99))
    for c in (5,10,15,20,30):
        sf=float(idx.cum[i][c]); mg=float(idx.margin[i][c])
        if sf>line: continue
        d=P.similar_spot(sub,stat=stat,t=c*60,so_far=sf,margin=mg,expect=prior,exclude_pid=str(idx.pid[i]))
        if d is None: continue
        pl=calibrate(min(max(d.p_over(line-sf),0.01),0.99))
        rows.append((c,stat,p0,pl,y,d.ess))
print("rows",len(rows),"secs",round(time.time()-t0))
import pandas as pd
df=pd.DataFrame(rows,columns=["c","stat","p0","pl","y","ess"])
for c,g in df.groupby("c"):
    y=g.y.values; out=[f"minute {c*1:>2} n={len(g)} base-rate-only {ll(np.full(len(y),y.mean()),y):.4f} pregame {ll(g.p0.values,y):.4f} live {ll(g.pl.values,y):.4f}"]
    best=min(((ll(w*g.pl.values+(1-w)*g.p0.values,y),w) for w in np.linspace(0,1,11)))
    out.append(f"best blend w_live={best[1]:.1f} {best[0]:.4f}")
    print(" | ".join(out))
# by stat at c<=15
e=df[df.c<=15]
for st,g in e.groupby("stat"):
    y=g.y.values; print("early",st,len(g),"pre",round(ll(g.p0.values,y),4),"live",round(ll(g.pl.values,y),4),"blend.5",round(ll(.5*g.pl.values+.5*g.p0.values,y),4))

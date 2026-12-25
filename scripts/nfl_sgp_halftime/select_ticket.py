import pandas as pd, numpy as np, itertools, json, datetime
from live import *
R=pd.read_pickle('pool.pkl')
R['age']=R.age.fillna(999)
R['shr']=0.5*R.our+0.5*R.fair
def amer(p): return -100*p/(1-p) if p>=0.5 else 100*(1-p)/p
def dec(o): return 1+o/100 if o>0 else 1+100/-o
# one best quote per (player,stat,side,line): keep best price
R=R.sort_values('best',ascending=False)
def corr(a,b):
    same=a.team==b.team
    if a.stat==b.stat and a.player==b.player: return 0.9
    if a.player==b.player: sgn=1
    c=pair_corr(a.stat,b.stat,same) if (a.stat in res and b.stat in res) else 0.0
    sa=1 if a.side=='over' else -1; sb=1 if b.side=='over' else -1
    return c*sa*sb
def joint(legs,n=200000):
    k=len(legs); C=np.eye(k)
    for i,j in itertools.combinations(range(k),2): C[i,j]=C[j,i]=np.clip(corr(legs[i],legs[j]),-0.6,0.6)
    w,v=np.linalg.eigh(C); C=v@np.diag(np.maximum(w,1e-3))@v.T
    L=np.linalg.cholesky(C); z=np.random.default_rng(1).standard_normal((n,k))@L.T
    th=np.array([norm.ppf(l.p) for l in legs]); return float(((z<th).all(axis=1)).mean()), C
def pick(col,fair_min=0.55,our_min=0.60,main_gap=0.15):
    c=R[(R.fair>=fair_min)&(R[col]>=our_min)&(R.actual.notna())].copy()
    # only one quote per player/stat/side: take the line closest to even (main) -> highest fair among those within gap
    c=c[(c.our-c.fair).abs()<=main_gap] if col=='our' else c
    c['p']=c[col]
    c=c.sort_values('p',ascending=False).drop_duplicates(['player','stat','side'])
    return c
if __name__=='__main__':
    import sys
    for col,lab in (('our','OUR model'),('shr','blend 50/50 with market')):
        c=pick(col); print('\n==',lab,len(c)); print(c[['player','team','stat','side','line','actual','prior','our','fair','best','book','dk','age']].head(14).round(3).to_string())

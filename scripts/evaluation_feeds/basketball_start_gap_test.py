import pandas as pd,numpy as np
d0=pd.read_csv('ms/minute_samples.csv');d0=d0[(d0.seg=='full')].copy()
rng=np.random.default_rng(20270101);FITEND='2026-12-05'
TOT={'nba':48.0,'ncaab':40.0,'wncaab':40.0}
out=[];P=out.append
def prep(sp):
    d=d0[d0.sport==sp].sort_values(['game','x']).drop_duplicates(['game','x'],keep='first').copy()
    T=TOT[sp]
    first=d.sort_values('x',ascending=False).groupby('game').head(1)
    first=first[first.x>=T-3.0][['game','ours','mid','x']].rename(columns={'ours':'o0','mid':'m0','x':'x0'})
    d=d.merge(first,on='game');d['g0']=d.o0-d.m0;d['g1']=d.gap-d.g0;d['y']=d.final-d.mid;d['share']=d.x/T
    d['set']=np.where(d.date<=FITEND,'fit','check');return d
def ols(x,y):
    X=np.column_stack([np.ones(len(y)),*x]);b=np.linalg.lstsq(X,y,rcond=None)[0];return b
def gboot(d,fn,n=300):
    G=d.game.unique();idx={g:np.where(d.game.values==g)[0] for g in G};res=[]
    for _ in range(n):
        pick=rng.choice(G,len(G));ii=np.concatenate([idx[g] for g in pick]);res.append(fn(d.iloc[ii]))
    return np.array(res)
B={'nba':[(36,49,'>36 min left'),(24,36,'24-36'),(12,24,'12-24'),(0,12,'<12')],'ncaab':[(30,41,'>30 min left'),(20,30,'20-30'),(10,20,'10-20'),(5,10,'5-10'),(0,5,'<5')],'wncaab':[(30,41,'>30 min left'),(20,30,'20-30'),(10,20,'10-20'),(5,10,'5-10'),(0,5,'<5')]}
for sp in ('ncaab','wncaab','nba'):
    d=prep(sp);P(f"\n########## {sp}: {d.game.nunique()} games with a start reading; fit dates<= {FITEND}, check after")
    s0=d.drop_duplicates('game')
    P(f"start gap g0 (our starting number minus the line at tip): mean {s0.g0.mean():+.2f} SD {s0.g0.std():.2f} mean|g0| {s0.g0.abs().mean():.2f}; corr(g0, final - line at tip) = {np.corrcoef(s0.g0,s0.final-s0.m0)[0,1]:.3f} (n={len(s0)})")
    P("-- (1) final - line_t = a + c0*g0 + c1*g1 ; g0 = start gap, g1 = everything since tip (our move minus the line's move). fit set, games cluster bootstrap")
    for lo,hi,nm in B[sp]:
        f=d[(d.set=='fit')&(d.x>=lo)&(d.x<hi)]
        if f.game.nunique()<40: continue
        fn=lambda z:ols([z.g0.values,z.g1.values],z.y.values)[1:]
        b=fn(f);bs=gboot(f,fn)
        ck=d[(d.set=='check')&(d.x>=lo)&(d.x<hi)];bc=fn(ck) if ck.game.nunique()>=30 else [np.nan,np.nan]
        # slope of gap_t on g0 (how much of the start gap is still in the number)
        k=ols([f.g0.values],f.gap.values)[1]
        P(f"{nm:14s} fit: c0 (start gap) {b[0]:+.2f} [{np.percentile(bs[:,0],2.5):+.2f},{np.percentile(bs[:,0],97.5):+.2f}]  c1 (since tip) {b[1]:+.2f} [{np.percentile(bs[:,1],2.5):+.2f},{np.percentile(bs[:,1],97.5):+.2f}] | check: c0 {bc[0]:+.2f} c1 {bc[1]:+.2f} | share of start gap still in our number k={k:.2f} (clock share left {f.share.mean():.2f})  readings {len(f)} games {f.game.nunique()}")
    P("-- (2) rebuild (b): number_b = ours - k(x)*g0 (start from the line; k fitted per clock bucket on the fit set). Error to final on CHECK set")
    ks={}
    for lo,hi,nm in B[sp]:
        f=d[(d.set=='fit')&(d.x>=lo)&(d.x<hi)]
        if len(f)>100: ks[(lo,hi)]=ols([f.g0.values],f.gap.values)[1]
    d['k']=[next((ks[(lo,hi)] for lo,hi,_ in B[sp] if lo<=x<hi and (lo,hi) in ks),np.nan) for x in d.x]
    d['ours_b']=d.ours-d.k*d.g0;d['gap_b']=d.ours_b-d.mid
    for lo,hi,nm in B[sp]:
        c=d[(d.set=='check')&(d.x>=lo)&(d.x<hi)].dropna(subset=['k'])
        if len(c)<100: continue
        ea=np.sqrt(((c.ours-c.final)**2).mean());eb=np.sqrt(((c.ours_b-c.final)**2).mean());el=np.sqrt(((c.mid-c.final)**2).mean())
        big=c[c.gap.abs()>=5];bigb=c[c.gap_b.abs()>=5]
        P(f"{nm:14s} CHECK RMSE to final: (a) today's {ea:.2f}  (b) from the line {eb:.2f}  line {el:.2f}   (readings {len(c)}, games {c.game.nunique()}; |gap|>=5: (a) {len(big)} (b) {len(bigb)})")
    P("-- (2b) alert return, full game, first trigger per game per direction, entry age<=120 s, reading age <=90 s, check set and fit set, middle book; ONLY rows where (b)'s direction equals the priced direction")
    for which,cols in (('CHECK','check'),('FIT','fit')):
        for lab,gcol in (('(a) today','gap'),('(b) from line','gap_b')):
            c=d[(d.set==cols)&(d.reading_age<=90)&(d.entry_age<=120)&(d.gap.abs()>=0)&(d[gcol].abs()>=5)]
            c=c[np.sign(c[gcol])==np.sign(c.gap)]
            c=c[((c.side=='over')&(c[gcol]>0))|((c.side=='under')&(c[gcol]<0))]
            c=c.sort_values('x',ascending=False).groupby(['game','side']).head(1).dropna(subset=['ret'])
            if c.game.nunique()<15: P(f"{which} {lab}: too few");continue
            g=c.groupby('game').ret.agg(['sum','count']);s=g['sum'].values;cn=g['count'].values;n=len(g);idx=rng.integers(0,n,(2000,n));m=s[idx].sum(1)/cn[idx].sum(1)
            P(f"{which} {lab:14s} games {n:4d} bets {len(c):4d} hit {(c.ret>0).mean():.3f} return {100*s.sum()/cn.sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f},{100*np.percentile(m,97.5):+.1f}]")
print("\n".join(out));open('anchor_test.txt','w').write("\n".join(out))

exec(open('both_books.py').read().split("T=d[(d.gap.abs()>=5)")[0])
base=d[(d.gap.abs()>=5)&(d.gap_b.abs()>=5)&(np.sign(d.gap)==np.sign(d.gap_b))].copy()
def first(z): return z.sort_values('x',ascending=False).groupby(['game','side']).head(1)
def stat(z,col,lab,age=120):
    a=z[col.replace('ret','age')] if col!='ret' else z['entry_age']
    z=z[(a<=age)&z[col].notna()]
    if z.game.nunique()<15: return f"{lab:58s} too few ({z.game.nunique()})"
    g=z.groupby('game')[col].agg(['sum','count']);s=g['sum'].values;c=g['count'].values;n=len(g);idx=rng.integers(0,n,(2000,n));m=s[idx].sum(1)/c[idx].sum(1)
    return f"{lab:58s} games {n:4d} hit {(z[col]>0).mean():.3f} return {100*s.sum()/c.sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f},{100*np.percentile(m,97.5):+.1f}]"
out=[];P=out.append
variants=(('NO HOLD (as tested)',first(base)),('HOLD: first trigger at or after 8:00 played',first(base[base.x<=32])),('FIRST 8 MINUTES only: first trigger before 8:00',first(base[base.x>32])))
for nm,T in variants:
    for st in ('check','all'):
        z=T if st=='all' else T[T.set==st]
        P(f"\n== {nm}, {st}: {z.game.nunique()} games")
        P(stat(z,'ret','  middle book'));
        for b,bn in (('draftkings','DraftKings'),('fanduel','FanDuel'),('fanatics','Fanatics')):
            P(stat(z,b+'_ret',f'  {bn} fresh'));P(stat(z,b+'_ret',f'  {bn} seen after',age=44))
print("\n".join(out));open('both_hold.txt','w').write("\n".join(out))

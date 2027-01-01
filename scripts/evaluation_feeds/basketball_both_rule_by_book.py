import pandas as pd,numpy as np
d_all=pd.read_csv('minute_samples_books.csv');d_sel=d_all[(d_all.seg=='full')&(d_all.reading_age<=90)].sort_values(['game','x'],ascending=[True,False]).drop_duplicates(['game','x'])
rng=np.random.default_rng(20270101)
first_all=d_sel.groupby('game').head(1);first=first_all[first_all.x>=37.0][['game','ours','mid']].rename(columns={'ours':'o0','mid':'m0'});first['g0']=first.o0-first.m0
d=d_sel.merge(first[['game','g0']],on='game');d['share']=d.x/40;d['gap_b']=d.gap-d.g0*d.share;d['set']=np.where(d.date<='2026-12-05','fit','check')
T=d[(d.gap.abs()>=5)&(d.gap_b.abs()>=5)&(np.sign(d.gap)==np.sign(d.gap_b))].copy()
T=T.sort_values('x',ascending=False).groupby(['game','side']).head(1)   # first trigger per game and direction
BK=['entry','fanatics','draftkings','betmgm','betrivers','fanduel','caesars','bovada']
out=[];P=out.append
def stat(z,col,lab,age=120):
    a=z[col.replace('ret','age')] if col!='ret' else z['entry_age']
    z=z[(a<=age)&z[col].notna()]
    if z.game.nunique()<15: return f"{lab:46s} too few ({z.game.nunique()})"
    g=z.groupby('game')[col].agg(['sum','count']);s=g['sum'].values;c=g['count'].values;n=len(g);idx=rng.integers(0,n,(2000,n));m=s[idx].sum(1)/c[idx].sum(1)
    return f"{lab:46s} games {n:4d} hit {(z[col]>0).mean():.3f} return {100*s.sum()/c.sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f},{100*np.percentile(m,97.5):+.1f}]"
for st in ('fit','check','all'):
    z=T if st=='all' else T[T.set==st]
    P(f"\n== BOTH-gaps rule triggers ({st}): {z.game.nunique()} games")
    for b,nm in (('fanatics','Fanatics'),('draftkings','DraftKings'),('betmgm','BetMGM'),('betrivers','BetRivers'),('fanduel','FanDuel'),('caesars','Caesars')):
        have=z[b+'_price'].notna().mean();fresh=((z[b+'_age']<=120)&z[b+'_price'].notna()).mean();seen=((z[b+'_age']<45)&z[b+'_price'].notna()).mean()
        P(f"{nm:11s} had a line at +45 s: {100*have:.0f}% of triggers; fresh (<=120 s): {100*fresh:.0f}%; seen after the reading (<45 s): {100*seen:.0f}%")
        P(stat(z,b+'_ret',f'  {nm} fresh'));P(stat(z,b+'_ret',f'  {nm} seen after',age=44))
    P(stat(z,'ret','  middle book (pre-existing samples)'))
print("\n".join(out));open('both_books.txt','w').write("\n".join(out))

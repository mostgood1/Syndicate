# splits of the 5-point alert season grade (input: bets_nf.csv = data_2026-12-31_gap_alert_bets_namefix.csv)
import pandas as pd,numpy as np
d=pd.read_csv('bets_nf.csv').query("phase=='live'").copy()
rng=np.random.default_rng(20270101)
def L(sub,name):
    sub=sub.dropna(subset=['ret'])
    if sub.game.nunique()<15: return f"{name:58s} too few ({sub.game.nunique()} games)"
    g=sub.groupby('game').ret.agg(['sum','count']);s=g['sum'].values;c=g['count'].values;n=len(g)
    idx=rng.integers(0,n,(2000,n));m=s[idx].sum(1)/c[idx].sum(1)
    hit=(sub.ret>0).mean()
    return f"{name:58s} games {n:4d} bets {len(sub):4d} hit {hit:.3f} return {100*s.sum()/c.sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f},{100*np.percentile(m,97.5):+.1f}]"
out=[];P=out.append
def book(df,b): return df[df.book==b]
for sp,lab in (('nba','NBA'),('ncaab',"MEN'S"),('wncaab',"WOMEN'S")):
    S=d[d.sport==sp]; P(f"\n######## {lab} — MAIN: full game, gap 5+, lead under 20, one bet per game/segment/direction")
    M=S[(S.segment=='full')&(S.lead<20)]
    books=[('middle book','median_other'),('best other book','best_other')]+([('Fanatics','fanatics')] if sp=='ncaab' else [])
    for nm,b in books:
        x=book(M,b)
        P(L(x[x.age<=120],f'{nm}, quote <=120 s old (fresh)'))
        P(L(x[x.age<45],f'{nm}, quote seen after the reading (<45 s)'))
        P(L(x,f'{nm}, all quotes <=300 s'))
    P("-- lead 20+ shown apart (blowout rule territory)")
    for nm,b in books[:1]+books[-1:]:
        x=book(S[(S.segment=='full')&(S.lead>=20)],b);P(L(x[x.age<=120],f'{nm} fresh, full game, lead 20+'))
    P("-- exploratory splits (middle book, fresh; Fanatics for men's in brackets)")
    def sp_(name,cond):
        x=book(S[cond],'median_other');x=x[x.age<=120];P(L(x,name+' [middle]'))
        if sp=='ncaab':
            y=book(S[cond],'fanatics');y=y[y.age<=120];P(L(y,name+' [Fanatics]'))
    for seg in ('full','h1','h2','q1','q2','q3','q4'):
        if (S.segment==seg).any(): sp_(f'segment {seg}, lead<20',(S.segment==seg)&(S.lead<20))
    for sd in ('over','under'): sp_(f'full, lead<20, {sd}',(S.segment=='full')&(S.lead<20)&(S.side==sd))
    for gb in ('5-7','7-10','10+'): sp_(f'full, lead<20, gap {gb}',(S.segment=='full')&(S.lead<20)&(S.gapband==gb))
    for rem in ('>75%','50-75%','25-50%','<=25%'): sp_(f'full, lead<20, clock left {rem}',(S.segment=='full')&(S.lead<20)&(S.rem==rem))
    for lo,hi,nm in ((0,10,'under 10'),(10,20,'10-19'),(20,999,'20+')): sp_(f'full, lead {nm}',(S.segment=='full')&(S.lead>=lo)&(S.lead<hi))
    sp_('ALL segments, lead<20',(S.lead<20))
open('alert_main.txt','w').write("\n".join(out));print("\n".join(out))

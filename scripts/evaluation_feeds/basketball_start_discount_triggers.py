exec(open('anchor_test.py').read().split("for sp in ('ncaab','wncaab','nba'):")[0])
out=[];P=out.append
def stat(c,lab):
    c=c.sort_values('x',ascending=False).groupby(['game','side']).head(1).dropna(subset=['ret'])
    if c.game.nunique()<15: return f"{lab:58s} too few ({c.game.nunique()} g)"
    g=c.groupby('game').ret.agg(['sum','count']);s=g['sum'].values;cn=g['count'].values;n=len(g);idx=rng.integers(0,n,(2000,n));m=s[idx].sum(1)/cn[idx].sum(1)
    return f"{lab:58s} games {n:4d} hit {(c.ret>0).mean():.3f} return {100*s.sum()/cn.sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f},{100*np.percentile(m,97.5):+.1f}]"
for sp in ('ncaab','wncaab','nba'):
    d=prep(sp);d['gap_b']=d.gap-d.g0*d.share
    P(f"\n### {sp}: simple rule gap_b = gap - g0 * (minutes left / {TOT[sp]:.0f}); full game; reading age<=90, quote age<=120, middle book; first trigger per game and direction")
    base=d[(d.reading_age<=90)&(d.entry_age<=120)]
    for st in ('fit','check'):
        b=base[base.set==st];dirok=lambda c,gc:c[((c.side=='over')&(c[gc]>0))|((c.side=='under')&(c[gc]<0))]
        a=dirok(b[b.gap.abs()>=5],'gap')
        both=a[a.gap_b.abs()>=5];onlya=a[a.gap_b.abs()<5]
        bb=dirok(b[b.gap_b.abs()>=5],'gap_b')
        P(stat(a,f'{st}: (a) today 5+'));P(stat(both,f'{st}:   of those, still 5+ after the start discount (since-tip driven)'));P(stat(onlya,f'{st}:   of those, under 5 after the discount (start driven)'));P(stat(bb,f'{st}: (b) 5+ after the discount (incl. new triggers)'))
print("\n".join(out));open('anchor_test2.txt','w').write("\n".join(out))

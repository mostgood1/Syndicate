from grade import *
def elapsed(r):
    p,c=r['state_period'],r['state_clock_seconds']
    if p is None or c is None: return None
    if p>4: return 1.0
    return min(1.0,max(0.0,((p-1)*900+(900-c))/3600))
def hit(rs,label,B=2000):
    by=collections.defaultdict(list)
    for r in rs:
        p,f,y=r['model_home_win_prob'],r['market_fair_prob'],r['y']
        over=p>f; fair=f if over else 1-f; h=(y==1.0) if over else (y==0.0)
        by[r['event_id']].append((1.0 if h else 0.0)-fair)
    g=list(by.values())
    if len(g)<8: print(f'{label:48s} games={len(g)} (too few)'); return
    m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    rng=random.Random(7); bs=sorted(m([rng.choice(g) for _ in g]) for _ in range(B))
    print(f'{label:48s} games={len(g):3d} rows={sum(len(x) for x in g):5d} hit-fair={m(g)*100:+5.1f}pp [{bs[int(B*.025)]*100:+5.1f},{bs[int(B*.975)]*100:+5.1f}]')
POST=('2026-11-09','9999'); PRE=('0000','2026-11-08')
for nm,(lo,hi) in (('PRE',PRE),('POST',POST)):
    for gn,gp,qa in (('G5 gap10 qa30',10,30),('gap10 qa120',10,120),('gap5 qa120',5,120)):
        base=sel(strict=True,qa=qa,gap=gp,lo=lo,hi=hi)
        hit(base,f'{nm} {gn} all game time')
        for a,b,lab in ((0,.25,'Q1'),(.25,.5,'Q2'),(.5,.75,'Q3'),(.75,1.01,'Q4')):
            hit([r for r in base if elapsed(r) is not None and a<=elapsed(r)<b],f'   {nm} {gn} {lab}')

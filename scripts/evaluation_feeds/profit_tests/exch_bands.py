"""Test 3 step 3: win rate vs price by band, maker and taker fees separately, game-clustered. python exch_bands.py <workdir>"""
import json,sys,collections,random
W=sys.argv[1]; R=json.load(open(f'{W}/settled.json')); RAW=len(R)
# DATA-QUALITY FILTER adopted after reading contracts by hand (placeholder 99-cent asks on empty rungs, e.g. price -9900):
# keep a contract only if its opposite side was quoted by the same venue within 10 minutes and the two prices sum to 1.00-1.12.
ALL=json.load(open(f'{W}/contracts.json'))
def gk(r): return (r['venue'],r['sp'],r['eid'],r['mk'],r['seg'],r['player'],abs(r['L']) if r['L'] is not None else None)
grp=collections.defaultdict(list)
for r in ALL: grp[gk(r)].append(r)
def ok(r):
    for o in grp[gk(r)]:
        if o['sel']!=r['sel'] and abs(o['t']-r['t'])<=600 and 1.0<=o['p']+r['p']<=1.12: return True
    return False
if '--raw' not in sys.argv: R=[r for r in R if ok(r)]
print('contracts settled',RAW,'after the two-sided filter',len(R))
def tf(r):  # taker fee per contract
    p=r['p']; return (0.0695 if r['venue']=='polymarket' else 0.07)*p*(1-p)
fees={'maker_free':lambda r:0.0,'maker_25pct':lambda r:0.25*tf(r),'taker':tf}
def clus(rows,f,B=1000):
    g=collections.defaultdict(list)
    for x in rows:
        v=f(x)
        if v is not None: g[x['game']].append(v)
    ks=list(g)
    if not ks: return None
    s={k:sum(v) for k,v in g.items()}; n={k:len(v) for k,v in g.items()}; N=sum(n.values()); tot=sum(s.values()); random.seed(7); bs=[]
    for _ in range(B):
        S=M=0
        for _ in ks:
            k=random.choice(ks); S+=s[k]; M+=n[k]
        bs.append(S/M)
    bs.sort(); return (round(tot/N,2),N,len(ks),round(bs[int(.025*B)],2),round(bs[int(.975*B)],2))
cts=sorted(r['ct'] for r in R); med=cts[len(cts)//2]
bands=[('p>=0.70',lambda r:r['p']>=.70),('  0.70-0.85',lambda r:.70<=r['p']<.85),('  0.85-0.95',lambda r:.85<=r['p']<.95),('  0.95+',lambda r:r['p']>=.95),('0.50-0.70',lambda r:.5<=r['p']<.7),('0.25-0.50',lambda r:.25<=r['p']<.5),('p<0.25',lambda r:r['p']<.25)]
def gap(r): return 100*(r['y']-r['p'])
def net(fn): return lambda r:100*(r['y']/(r['p']+fn(r))-1)
for lab,f in bands:
    S=[r for r in R if f(r)]
    print(f'== {lab}: contracts {len(S)}')
    print('   gap (win rate - price, pts)',clus(S,gap),' halves',clus([r for r in S if r['ct']<med],gap),clus([r for r in S if r['ct']>=med],gap))
    for fn,fx in fees.items(): print(f'   net return after {fn} fee, %',clus(S,net(fx)))
    for sp in sorted(set(r['sp'] for r in S)):
        T=[r for r in S if r['sp']==sp]
        if len(T)>=200: print('     ',sp,len(T),'gap',clus(T,gap),'maker_free net',clus(T,net(fees['maker_free'])))
    for v in ('kalshi','polymarket'):
        T=[r for r in S if r['venue']==v]
        if T: print('     ',v,len(T),'gap',clus(T,gap),'maker_free net',clus(T,net(fees['maker_free'])))
    for kd in ('game','prop'):
        T=[r for r in S if r['kind']==kd]
        if T: print('     ',kd,len(T),'gap',clus(T,gap))

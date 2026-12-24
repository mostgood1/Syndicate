import pickle,collections,random
d=pickle.load(open('d2.pkl','rb'))
def clus(vals):  # vals: list of (game,value) per unit
    g=collections.defaultdict(list)
    for gm,v in vals: g[gm].append(v)
    ks=list(g); s={k:sum(v) for k,v in g.items()}; n={k:len(v) for k,v in g.items()}
    N=sum(n.values()); tot=sum(s.values()); random.seed(7); bs=[]
    for _ in range(1000):
        S=M=0
        for _ in ks:
            k=random.choice(ks); S+=s[k]; M+=n[k]
        bs.append(S/M)
    bs.sort(); return round(100*tot/N,2),N,len(ks),round(100*bs[25],2),round(100*bs[975],2)
# ladders once: group by (game,market,player,segment,side) -> mean pnl
lad=collections.defaultdict(list)
for x in d:
    p=x['r']['k'].split('|'); lad[(x['game'],p[1],p[2],p[3],p[4])].append(x['pnl'])
print('per-bet',clus([(x['game'],x['pnl']) for x in d]))
print('ladders once',clus([(k[0],sum(v)/len(v)) for k,v in lad.items()]), 'multi-rung groups',sum(1 for v in lad.values() if len(v)>1))
# both sides same line
side=collections.defaultdict(list)
for x in d:
    p=x['r']['k'].split('|'); side[(p[0],p[1],p[2],p[3],p[5])].append(x)
both=[x for v in side.values() if len(v)>1 for x in v]; one=[x for v in side.values() if len(v)==1 for x in v]
print('both sides same line',len(both),clus([(x['game'],x['pnl']) for x in both]))
print('one side',len(one),clus([(x['game'],x['pnl']) for x in one]))
# by market family
fam=collections.defaultdict(list)
for x in d: fam['alt' if x['mk'].endswith('_alt') or x['mk'].startswith('alternate') else ('prop' if x['mk'] not in('h2h','spreads','totals','h2h_3_way','btts') else 'main')].append((x['game'],x['pnl']))
for k,v in fam.items(): print(k,clus(v))
# bounds
n=len(d); s=sum(x['pnl'] for x in d)
print('bound: +71 pushes at 0:',100*s/(n+71),' +69 unknown all lose:',100*(s-69)/(n+69),' +177 unsettled all lose:',100*(s-177)/(n+177))
print('--- by first-seen period')
for lab,f in [('kick<=11-18',lambda x:x['date']<='2026-11-18'),('11-19..12-23',lambda x:'2026-11-19'<=x['date']<='2026-12-23'),('before 12-01',lambda x:x['date']<'2026-12-01'),('12-01+',lambda x:x['date']>='2026-12-01')]:
    S=[x for x in d if f(x)]; print(lab,clus([(x['game'],x['pnl']) for x in S]))

import json,random,collections,statistics
R=json.load(open('leans.json'))
# one bet per (game, tick time rounded, side) to avoid counting books as separate bets: best price bet per (id,T,side)? keep both views
def roi(rs): return sum(r['ret'] for r in rs)/len(rs) if rs else float('nan')
def wr(rs): return sum(r['win'] for r in rs)/len(rs) if rs else float('nan')
def boot(rs,n=500):
    g=collections.defaultdict(list)
    for r in rs: g[r['id']].append(r['ret'])
    ids=list(g);out=[]
    random.seed(1)
    for _ in range(n):
        s=[random.choice(ids) for _ in ids]
        tot=sum(sum(g[i]) for i in s);k=sum(len(g[i]) for i in s)
        out.append(tot/k)
    out.sort();return out[int(.025*n)],out[int(.975*n)]
def show(name,rs):
    if not rs: print(f'{name:28s} none');return
    lo,hi=boot(rs) if len(rs)>30 else (float('nan'),)*2
    print(f"{name:28s} n={len(rs):5d} games={len({r['id'] for r in rs}):3d} table said {statistics.mean(r['ptab'] for r in rs)*100:5.1f}% book said {statistics.mean(r['pbook'] for r in rs)*100:5.1f}% won {wr(rs)*100:5.1f}%  ROI {roi(rs)*100:+6.1f}% [{lo*100:+.1f},{hi*100:+.1f}]")
show('ALL',R)
# one per game-tick-side: best price
best={}
for r in R:
    k=(r['id'],round(r['T']/60),r['side'])
    if k not in best or r['ret']>best[k]['ret'] and False: best[k]=r
B=list(best.values()); show('one book per tick(first)',B)
# distinct moments: one per game (first lean)
first={}
for r in sorted(R,key=lambda x:x['T']): first.setdefault(r['id'],r)
show('first lean of each game',list(first.values()))
for lo,hi in [(0.06,.1),(.1,.15),(.15,.25),(.25,.35),(.35,1)]:
    show(f'gap {lo*100:.0f}-{hi*100:.0f} pts',[r for r in R if lo<=r['gap']<hi])
show('first half of dates',[r for r in R if r['di']<6]);show('second half of dates',[r for r in R if r['di']>=6])
for lo,hi in [(0,5.01),(5.01,10),(10,15),(15,20),(20,99)]:
    show(f'lead {lo:.0f}-{hi:.0f}',[r for r in R if lo<=r['lead']<hi])
for lo,hi in [(1,3),(3,5),(5,7),(7,10.1)]:
    show(f'mins {lo}-{hi}',[r for r in R if lo<=r['mins']<hi])
show('over',[r for r in R if r['side']=='over']);show('under',[r for r in R if r['side']=='under'])
show('line moved against (L1 worse)',[r for r in R if (r['side']=='over' and r['L1']>r['L0']) or (r['side']=='under' and r['L1']<r['L0'])])
show('line same or better',[r for r in R if not((r['side']=='over' and r['L1']>r['L0']) or (r['side']=='under' and r['L1']<r['L0']))])
for b in ['draftkings','fanatics','fanduel','betmgm','caesars','betrivers']:
    show('book '+b,[r for r in R if r['b']==b])
# anchored
A=json.load(open('anch.json'))
def lg(p): p=min(.999,max(.001,p));return math.log(p/(1-p))
import math
tr=[a for a in A if a[0]<6];te=[a for a in A if a[0]>=6]
def fit(data):
    best=None
    for bb in [x/20 for x in range(0,41)]:
        ll=0
        for _,pt,pb,y,_ in data:
            p=1/(1+math.exp(-(lg(pb)+bb*(lg(pt)-lg(pb))))); ll+=-(y*math.log(p)+(1-y)*math.log(1-p))
        if best is None or ll<best[0]: best=(ll,bb)
    return best[1]
b=fit(tr)
def sc(data,bb):
    br=0;ll=0
    for _,pt,pb,y,_ in data:
        p=1/(1+math.exp(-(lg(pb)+bb*(lg(pt)-lg(pb)))));br+=(p-y)**2;ll+=-(y*math.log(p)+(1-y)*math.log(1-p))
    return br/len(data),ll/len(data)
print('anchor: fit b on first dates =',b,'n train',len(tr),'test',len(te))
for name,bb in [('book alone b=0',0),('table alone b=1',1),(f'anchored b={b}',b)]:
    print(f'{name:22s} test Brier {sc(te,bb)[0]:.4f} logloss {sc(te,bb)[1]:.4f}')

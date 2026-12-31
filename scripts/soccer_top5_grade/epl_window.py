import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import glob,gzip
from datetime import datetime
P=lambda s: datetime.fromisoformat(s.replace('Z','+00:00'))
G={}
for r in json.load(open(S+'sched/epl.json'))['matches']:
    if r.get('status_state')=='post' and r.get('home_score') not in (None,''): G[str(r['event_id'])]=(int(r['home_score']),int(r['away_score']),r['date'])
WIN=lambda d:'2026-12-26'<=d[:10]<='2026-12-30'
files=sorted(glob.glob(S+'led/*.jsonl'))
first={}; cells=defaultdict(lambda: defaultdict(list)); cellsS=defaultdict(lambda: defaultdict(list))
for f in files:
    for line in open(f):
        r=json.loads(line); g=str(r['game_pk'])
        if g not in G or r.get('segment')!='full': continue
        h,a,kd=G[g]; win=WIN(kd)
        el=(P(r['recorded_at'])-P(kd)).total_seconds()/60
        if r.get('model_total_mean') is not None and el<=20 and (g not in first or el<first[g][0]): first[g]=(el,r['model_total_mean'],win)
        m=r['market']; p=r['model_home_win_prob']; q=r['market_fair_prob']
        if p is None or q is None: continue
        if m=='h2h': y=1.0 if h>a else 0.0
        elif m=='totals':
            L=r['line']
            if L is None or (L*2)%2!=1: continue
            y=1.0 if h+a>L else 0.0
        elif m=='spreads':
            L=r['line']
            if L is None or (L*2)%2!=1: continue
            y=1.0 if (h-a)>L else 0.0
        else: continue
        row=(g,(p-y)**2-(q-y)**2)
        cells[(m,win)][g].append(row[1])
        qa=r.get('quote_age_seconds'); ls=r.get('live_state_as_of'); qu=r.get('quote_updated_at')
        try: ok=(qa is not None and qa<=120 and ls and qu and P(ls)<=P(qu))
        except Exception: ok=False
        if ok: cellsS[(m,win)][g].append(row[1])
def summ(d):
    per=[(sum(v)/len(v),) for v in d.values()]
    if len(per)<3: return None
    return len(per),sum(len(v) for v in d.values()),boot(per,0)
print('FIXTURES 12-26..12-30: 20 scheduled, 20 with finals')
print('\nGOAL LEVEL (first live tick <=20 min after KO; model total mean vs actual goals)')
for lab,sel in (('window 12-26..30',True),('earlier 12-12..22',False)):
    v=[(m-(G[g][0]+G[g][1]),m,G[g][0]+G[g][1]) for g,(el,m,w) in first.items() if w==sel]
    if len(v)>=3:
        d,lo,hi=boot(v,0); print(f'{lab:18s} games {len(v):2d} model {sum(x[1] for x in v)/len(v):.2f} actual {sum(x[2] for x in v)/len(v):.2f} bias {d:+.2f} [{lo:+.2f},{hi:+.2f}]')
v=[(m-(G[g][0]+G[g][1]),m,G[g][0]+G[g][1]) for g,(el,m,w) in first.items()]
d,lo,hi=boot(v,0); print(f'{"all":18s} games {len(v):2d} model {sum(x[1] for x in v)/len(v):.2f} actual {sum(x[2] for x in v)/len(v):.2f} bias {d:+.2f} [{lo:+.2f},{hi:+.2f}]')
for name,C in (('LIVE CELLS, all rows',cells),('LIVE CELLS, strict (quote age<=120s, state<=quote)',cellsS)):
    print('\n'+name+': Brier model - market, game-clustered; games / rows')
    for k in sorted(C):
        s=summ(C[k])
        if not s: continue
        n,nr,(d,lo,hi)=s
        print(f'  EPL {k[0]:8s} {"window" if k[1] else "earlier":8s} games {n:2d} rows {nr:5d}  {d:+.4f} [{lo:+.4f},{hi:+.4f}]')
# pooled all EPL games (window+earlier) per market
print('\nPOOLED EPL (12-12..12-30), all rows')
for m in ('h2h','totals','spreads'):
    d={}
    for w in (True,False):
        for g,v in cells[(m,w)].items(): d[g]=v
    s=summ(d)
    if s: n,nr,(x,lo,hi)=s; print(f'  {m:8s} games {n} rows {nr} {x:+.4f} [{lo:+.4f},{hi:+.4f}]')

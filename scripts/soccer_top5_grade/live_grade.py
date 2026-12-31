import json,glob,random,sys
from collections import defaultdict
S='/home/syndicate-dev/scratch_soccer/'
LG=['epl','la_liga','bundesliga','serie_a','ligue_1']
games={}
for l in LG:
    d=json.load(open(S+'sched/'+l+'.json'))
    for r in d['matches']:
        if r.get('status_state')=='post':
            games[str(r['event_id'])]=(l,int(r['home_score']),int(r['away_score']),r['date'])
rows=defaultdict(list)  # (league,market,bucket)->{game:[diffs]}
cnt=defaultdict(set)
miss=set()
from datetime import datetime
def ts(s): return datetime.fromisoformat(s.replace('Z','+00:00').replace('z','+00:00'))
for f in sorted(glob.glob(S+'led/*.jsonl')):
    for line in open(f):
        r=json.loads(line)
        g=str(r['game_pk'])
        if g not in games: miss.add(g); continue
        lg,h,a,kd=games[g]
        if r['segment']!='full': continue
        m=r['market']; p=r['model_home_win_prob']; q=r['market_fair_prob']
        if p is None or q is None: continue
        if m=='h2h': y=1.0 if h>a else 0.0
        elif m=='totals':
            L=r['line']
            if L is None or (L*2)%2!=1: continue
            y=1.0 if h+a>L else 0.0
        else: continue
        el=(ts(r['recorded_at'])-ts(kd)).total_seconds()/60
        b='<45' if el<45 else ('45-70' if el<70 else '70+')
        if el<0: b='pre'
        for bb in (b,'all'):
            rows[(lg,m,bb)].append((g,(p-y)**2-(q-y)**2,(p-y)**2,(q-y)**2,p,q,y))
        cnt[(lg,m)].add(g)
print('unmapped game_pks',len(miss))
random.seed(1)
def summ(items):
    bg=defaultdict(list)
    for g,d,bm,bq,p,q,y in items: bg[g].append((d,bm,bq,p,q,y))
    G=list(bg)
    per=[tuple(sum(x[i] for x in bg[g])/len(bg[g]) for i in range(6)) for g in G]
    n=len(G)
    mean=lambda k:sum(x[k] for x in per)/n
    ds=[]
    for _ in range(1000):
        s=[per[random.randrange(n)] for _ in range(n)]
        ds.append(sum(x[0] for x in s)/n)
    ds.sort()
    return n,len(items),mean(1),mean(2),mean(0),ds[25],ds[974]
out=[]
for k in sorted(rows):
    if k[2]=='pre': continue
    n,nr,bm,bq,d,lo,hi=summ(rows[k])
    if n<5: continue
    out.append((k,n,nr,bm,bq,d,lo,hi))
print('league market bucket | games rows | Brier model, market | model-market [95% CI game-clustered]')
for k,n,nr,bm,bq,d,lo,hi in out:
    flag='MODEL BETTER' if hi<0 else ('MODEL WORSE' if lo>0 else '')
    print(f'{k[0]:11s}{k[1]:7s}{k[2]:6s}| {n:3d} {nr:5d} | {bm:.4f} {bq:.4f} | {d:+.4f} [{lo:+.4f},{hi:+.4f}] {flag}')

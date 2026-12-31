import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import glob
from datetime import datetime
P=lambda s: datetime.fromisoformat(s.replace('Z','+00:00'))
G={}
for l in LG:
    for r in json.load(open(S+'sched/'+l+'.json'))['matches']:
        if r.get('status_state')=='post' and r.get('home_score') not in (None,''): G[str(r['event_id'])]=(l,int(r['home_score'])+int(r['away_score']),r['date'])
first={}
for f in glob.glob(S+'led/*.jsonl'):
    for line in open(f):
        r=json.loads(line); g=str(r['game_pk'])
        if g not in G or r.get('model_total_mean') is None: continue
        el=(P(r['recorded_at'])-P(G[g][2])).total_seconds()/60
        if el<=20 and (g not in first or el<first[g][0]): first[g]=(el,r['model_total_mean'])
res=defaultdict(list)
for g,(el,m) in first.items(): res[G[g][0]].append((m-G[g][1],m,G[g][1]))
for l,v in sorted(res.items()):
    d,lo,hi=boot(v,0)
    print(f'{l:11s} n={len(v):3d} model total {sum(x[1] for x in v)/len(v):.2f} actual {sum(x[2] for x in v)/len(v):.2f} bias {d:+.2f} [{lo:+.2f},{hi:+.2f}]')

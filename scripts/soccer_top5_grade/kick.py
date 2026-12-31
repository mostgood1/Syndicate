import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import glob
from datetime import datetime
P=lambda s: datetime.fromisoformat(s.replace('Z','+00:00'))
games={}
for l in LG:
    for r in json.load(open(S+'sched/'+l+'.json'))['matches']:
        if r.get('status_state')=='post' and r.get('home_score') not in (None,''): games[str(r['event_id'])]=(l,int(r['home_score']),int(r['away_score']),r['date'])
first={}
for f in glob.glob(S+'led/*.jsonl'):
    for line in open(f):
        r=json.loads(line)
        g=str(r['game_pk'])
        if g not in games or r['segment']!='full' or r['market']!='h2h' or r['model_home_win_prob'] is None or r['market_fair_prob'] is None: continue
        el=(P(r['recorded_at'])-P(games[g][3])).total_seconds()/60
        if -30<el<=15 and (g not in first or el<first[g][0]): first[g]=(el,r['model_home_win_prob'],r['market_fair_prob'])
res=defaultdict(list)
for g,(el,p,q) in first.items():
    l,h,a,_=games[g]; y=1.0 if h>a else 0.0
    res[l].append(((p-y)**2-(q-y)**2,(p-y)**2,(q-y)**2,el))
for l,per in sorted(res.items()):
    d,lo,hi=boot(per,0)
    print(f'{l:11s} n={len(per):3d} model-vs-kickoff-fair Brier {d:+.4f} [{lo:+.4f},{hi:+.4f}] median min since KO {sorted(x[3] for x in per)[len(per)//2]:.1f}')

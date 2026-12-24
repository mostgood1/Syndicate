import json,sys,random,math
from collections import defaultdict
sys.path.insert(0,'/home/syndicate-dev/repo/.claude/worktrees/bridge-cse_016tfqQNWY87BNmFag5zhbfM')
from syndicate.features.shared.team_aliases import canonical_team
S='/home/syndicate-dev/scratch_soccer/'
LG=['epl','la_liga','bundesliga','serie_a','ligue_1']
def ct(n): return canonical_team('soccer',n) or n
def load_sched():
    fin={}  # (frozenset canon teams, date) -> (league,home,away,hs,as)
    byteams=defaultdict(list)
    allm=[]
    for l in LG:
        for r in json.load(open(S+'sched/'+l+'.json'))['matches']:
            h,a=ct(r['home_team']),ct(r['away_team'])
            hs=r.get('home_score'); as_=r.get('away_score')
            ok=r.get('status_state')=='post' and hs not in (None,'') and as_ not in (None,'')
            m=dict(league=l,home=h,away=a,date=r['date'],hs=int(hs) if ok else None,as_=int(as_) if ok else None,id=str(r['event_id']))
            byteams[(h,a)].append(m); allm.append(m)
    return byteams,allm
def find_match(byteams,h,a,ctime):
    from datetime import datetime
    c=byteams.get((ct(h),ct(a)))
    if not c: return None
    t=datetime.fromisoformat(ctime.replace('Z','+00:00')) if ctime else None
    best=None
    for m in c:
        d=datetime.fromisoformat(m['date'].replace('Z','+00:00'))
        gap=abs((d-t).total_seconds()) if t else 0
        if gap<36*3600 and (best is None or gap<best[0]): best=(gap,m)
    return best[1] if best else None
def boot(per,k=0,B=2000,seed=7):
    # per: list of per-game tuples; returns mean,lo,hi of column k
    rnd=random.Random(seed); n=len(per)
    mean=sum(x[k] for x in per)/n
    ds=sorted(sum(per[rnd.randrange(n)][k] for _ in range(n))/n for _ in range(B))
    return mean,ds[int(.025*B)],ds[int(.975*B)]

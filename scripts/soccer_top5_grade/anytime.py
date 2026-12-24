import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import gzip,csv,unicodedata,re
byteams,allm=load_sched()
def nm(s):
    s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower(); return re.sub(r'[^a-z ]','',s).strip()
logs={}
for l in LG:
    for r in csv.DictReader(open(S+'logs/'+l+'.csv')): logs.setdefault(r['event_id'],{})[nm(r['player_name'])]=r
def look(eid,name):
    d=logs.get(eid,{}); n=nm(name)
    if n in d: return d[n]
    c=[v for k,v in d.items() if k.split()[-1:]==n.split()[-1:]]
    return c[0] if len(c)==1 else None
rows=[]
seen=set()
for line in gzip.open(S+'pop/props.jsonl.gz','rt'):
    r=json.loads(line)
    if r['gs']!='pregame': continue
    p=r['k'].split('|')
    if p[1]!='player_goal_scorer_anytime' or p[4]!='yes' or r['k'] in seen or r.get('me') is None or r.get('fp') is None: continue
    seen.add(r['k'])
    m=find_match(byteams,r['ht'],r['at'],r['ct'])
    if not m or m['hs'] is None: continue
    x=look(m['id'],p[2])
    if x is None or float(x['minutes'] or 0)<=0: continue
    pm=min(max(r['fp']+r['me']/100,0.001),0.99)
    rows.append((m['league'],pm,r['fp'],1 if float(x['goals'] or 0)>=1 else 0,int(float(x['starter'] or 0)),float(x['minutes'] or 0)))
print(len(rows))
def tab(name,sel):
    R=[x for x in rows if sel(x)]
    if len(R)<50: return
    print(f'{name:28s} n={len(R):5d} model {sum(x[1] for x in R)/len(R):.3f} fair {sum(x[2] for x in R)/len(R):.3f} realised {sum(x[3] for x in R)/len(R):.3f}')
tab('all',lambda x:True)
for l in LG:
    tab(l,lambda x,l=l:x[0]==l)
    tab(l+' starters',lambda x,l=l:x[0]==l and x[4]==1)
    tab(l+' subs',lambda x,l=l:x[0]==l and x[4]==0)
print('by model-p band (all top5)')
for lo,hi in [(0,.03),(.03,.06),(.06,.10),(.10,.16),(.16,.3),(.3,1)]:
    tab(f'p in [{lo},{hi})',lambda x,lo=lo,hi=hi:lo<=x[1]<hi)

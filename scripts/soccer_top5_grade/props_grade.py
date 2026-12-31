import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import gzip,csv,unicodedata,re
byteams,allm=load_sched()
def nm(s):
    s=unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()
    return re.sub(r'[^a-z ]','',s).strip()
# logs: event_id -> {normname: row}
logs={}
for l in LG:
    for r in csv.DictReader(open(S+'logs/'+l+'.csv')):
        logs.setdefault(r['event_id'],{})[nm(r['player_name'])]=r
def lookup(eid,name):
    d=logs.get(eid)
    if not d: return 'nolog'
    n=nm(name)
    if n in d: return d[n]
    sur=n.split()[-1] if n else ''
    c=[v for k,v in d.items() if k.split()[-1:]==[sur]]
    return c[0] if len(c)==1 else None
def dec(px):
    return 1+px/100 if px>0 else 1+100/-px
STAT={'player_shots':'shots','player_shots_on_target':'shots_on_target','player_goal_scorer_anytime':'goals','player_assists':'assists'}
agg=defaultdict(lambda: defaultdict(list)) # cell -> game -> list of (y,pm,fp,imp,profit,profit_edge, edge_flag)
void=defaultdict(int); nolog=defaultdict(int)
seen=set()
for line in gzip.open(S+'pop/props.jsonl.gz','rt'):
    r=json.loads(line)
    if r['gs'] not in('pregame','live'): continue
    p=r['k'].split('|')
    mkt,side=p[1],p[4]
    if side not in('yes','over'): continue
    if r.get('fp') is None or r.get('px') is None or r.get('me') is None: continue
    key=r['k']
    if key in seen: continue
    seen.add(key)
    m=find_match(byteams,r['ht'],r['at'],r['ct'])
    if not m or m['hs'] is None: continue
    row=lookup(m['id'],p[2])
    cell=(m['league'],mkt,r['gs'])
    if row=='nolog': nolog[cell]+=1; continue
    if row is None or float(row['minutes'] or 0)<=0: void[cell]+=1; continue
    stat=float(row[STAT[mkt]] or 0)
    if mkt=='player_goal_scorer_anytime': y=1 if stat>=1 else 0
    else:
        try: L=float(p[5])
        except: continue
        y=1 if stat>L else 0
    pm=min(max(r['fp']+r['me']/100,0.001),0.99); fp=r['fp']; d=dec(r['px']); imp=1/d
    profit=(d-1) if y else -1
    agg[cell][m['id']].append((y,pm,fp,imp,profit,1 if pm*d-1>0.05 else 0))
print('cell | games rows void | realised  model  fair  bookimplied | Brier model - fair | flat ROI all [CI] | ROI model-edge>5% n [CI]')
def ratio(gs,fn,B=1000):
    rnd=random.Random(3); G=list(gs.values()); n=len(G)
    num=lambda S_: sum(fn(x)[0] for g in S_ for x in g); den=lambda S_: sum(fn(x)[1] for g in S_ for x in g)
    base=num(G)/max(den(G),1e-9) if den(G) else float('nan')
    out=[]
    for _ in range(B):
        S_=[G[rnd.randrange(n)] for _ in range(n)]
        d_=den(S_)
        if d_: out.append(num(S_)/d_)
    out.sort(); 
    return base,(out[int(.025*len(out))] if out else float('nan')),(out[int(.975*len(out))] if out else float('nan'))
for cell in sorted(agg):
    gs=agg[cell]; rows=[x for g in gs.values() for x in g]; n=len(rows)
    if n<200: continue
    bm=sum((x[1]-x[0])**2 for x in rows)/n; bq=sum((x[2]-x[0])**2 for x in rows)/n
    roi,lo,hi=ratio(gs,lambda x:(x[4],1))
    e,elo,ehi=ratio(gs,lambda x:(x[4]*x[5],x[5]))
    ne=sum(x[5] for x in rows)
    print(f'{cell[0]:10s}{cell[1][7:]:20s}{cell[2]:8s}| {len(gs):3d} {n:6d} v{void[cell]:5d} | {sum(x[0] for x in rows)/n:.3f} {sum(x[1] for x in rows)/n:.3f} {sum(x[2] for x in rows)/n:.3f} {sum(x[3] for x in rows)/n:.3f} | {bm-bq:+.4f} | {roi*100:+6.1f}% [{lo*100:+.0f},{hi*100:+.0f}] | {e*100:+6.1f}% n={ne} [{elo*100:+.0f},{ehi*100:+.0f}]')
print('nolog',dict(nolog))

import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import gzip
byteams,allm=load_sched()
by=defaultdict(dict)
for line in gzip.open(S+'pop/games.jsonl.gz','rt'):
    r=json.loads(line)
    if r['gs']!='pregame' or r.get('mp') is None or r.get('fp') is None: continue
    p=r['k'].split('|')
    if p[1]!='totals' or p[3]!='full' or len(p)<6 or p[4]!='over': continue
    try: L=float(p[5])
    except: continue
    if (L*2)%2!=1: continue
    m=find_match(byteams,r['ht'],r['at'],r['ct'])
    if not m or m['hs'] is None: continue
    by[(m['id'],L)]=(m['league'],r['mp'],r['fp'],1.0 if m['hs']+m['as_']>L else 0.0,L)
agg=defaultdict(list)
for (mid,L),v in by.items(): agg[v[0]].append(v)
print('league n model_over market_over realised_over mean_line')
for l,vs in sorted(agg.items()):
    n=len(vs); print(f'{l:11s}{n:4d} {sum(v[1] for v in vs)/n:.3f} {sum(v[2] for v in vs)/n:.3f} {sum(v[3] for v in vs)/n:.3f} {sum(v[4] for v in vs)/n:.2f}')

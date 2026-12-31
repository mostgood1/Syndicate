import sys; sys.path.insert(0,__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *
import gzip
byteams,allm=load_sched()
games={}  # (match id, market, line) -> {side:(mp,fp)}
unm=0;tot=0
for line in gzip.open(S+'pop/games.jsonl.gz','rt'):
    r=json.loads(line)
    if r['gs']!='pregame': continue
    p=r['k'].split('|')
    mkt,seg,side=p[1],p[3],p[4]; ln=p[5] if len(p)>5 else ''
    if seg!='full' or mkt not in('h2h','totals'): continue
    if r.get('mp') is None or r.get('fp') is None: continue
    m=find_match(byteams,r['ht'],r['at'],r['ct']); tot+=1
    if not m: unm+=1; continue
    if m['hs'] is None: continue
    games[(m['id'],mkt,ln,side)]=(m,r['mp'],r['fp'],r.get('fm'))
print('rows',tot,'unmatched',unm,'graded keys',len(games))
by=defaultdict(dict)
for (mid,mkt,ln,side),v in games.items(): by[(mid,mkt,ln)][side]=v
res=defaultdict(list)
ll=lambda p,y: -math.log(min(max(p,1e-4),1-1e-4)) if y else -math.log(min(max(1-p,1e-4),1-1e-4))
for (mid,mkt,ln),sd in by.items():
    any_=next(iter(sd.values()))[0]; lg=any_['league']; hs,as_=any_['hs'],any_['as_']
    if mkt=='h2h':
        if set(sd)!={'home','draw','away'}: continue
        z=sum(sd[s][2] for s in sd)  # normalise fair
        out='home' if hs>as_ else ('away' if as_>hs else 'draw')
        mz=sum(sd[s][1] for s in sd)
        lm=-math.log(max(sd[out][1]/mz,1e-4)); lq=-math.log(max(sd[out][2]/z,1e-4))
        bm=sum((sd[s][1]/mz-(s==out))**2 for s in sd); bq=sum((sd[s][2]/z-(s==out))**2 for s in sd)
        res[(lg,'h2h')].append((lm-lq,bm-bq,lm,lq,bm,bq))
    else:
        try: L=float(ln)
        except: continue
        if (L*2)%2!=1 or set(sd)!={'over','under'}: continue
        y=1 if hs+as_>L else 0
        z=sd['over'][2]+sd['under'][2]; mz=sd['over'][1]+sd['under'][1]
        po=sd['over'][1]/mz; qo=sd['over'][2]/z
        lm=ll(po,y); lq=ll(qo,y)
        res[(lg,'totals')].append((lm-lq,(po-y)**2-(qo-y)**2,lm,lq,(po-y)**2,(qo-y)**2))
print('league market n_games | logloss model market | model-market [95% CI] | brier diff [CI]')
for k in sorted(res):
    per=res[k]
    d,lo,hi=boot(per,0); bd,blo,bhi=boot(per,1)
    fl='MODEL BETTER' if hi<0 else 'MODEL WORSE' if lo>0 else ''
    print(f'{k[0]:11s}{k[1]:7s}n={len(per):4d} | {sum(x[2] for x in per)/len(per):.4f} {sum(x[3] for x in per)/len(per):.4f} | {d:+.4f} [{lo:+.4f},{hi:+.4f}] {fl} | {bd:+.4f} [{blo:+.4f},{bhi:+.4f}]')

import json,random,collections,sys
sys.argv=['x']
from grade import norm,utc,final_for,dedupe
rows=[];cache={}
for l in open('ncaaf_totals_scale.jsonl'):
    r=json.loads(l)
    if r['line'] is None or r['model_home_win_prob'] is None or r['market_fair_prob'] is None: continue
    k=r['event_id']
    if k not in cache: cache[k]=final_for(r['date'],r['home_team'],r['away_team'])
    f=cache[k]
    if not f: continue
    tot=f['hs']+f['as']
    if tot==float(r['line']): continue
    sa,qu=utc(r['live_state_as_of']),utc(r['quote_updated_at'])
    if not(sa and qu and sa<=qu): continue
    r['y']=1.0 if tot>float(r['line']) else 0.0
    rows.append(r)
sv=collections.defaultdict(collections.Counter)
for r in rows: sv[r['date']][(r.get('prob_scale'),r.get('total_cal') is not None)]+=1
print('prob_scale / total_cal-present by date (first/last of each regime):')
prev=None
for d in sorted(sv):
    key=tuple(sorted(sv[d]))
    if key!=prev: print(' ',d,dict(sv[d])); prev=key
def gr(rs,label,pk,gapkey=None):
    by=collections.defaultdict(list)
    for r in rs:
        p=r[pk]; f=r['market_fair_prob']; y=r['y']
        if p is None: continue
        by[r['event_id']].append((p-y)**2-(f-y)**2)
    g=list(by.values())
    if len(g)<8: print(f'{label:70s} games={len(g)} (too few)'); return
    m=lambda gs: sum(sum(x) for x in gs)/sum(len(x) for x in gs)
    rng=random.Random(7); bs=sorted(m([rng.choice(g) for _ in g]) for _ in range(2000))
    print(f'{label:70s} games={len(g):3d} rows={sum(len(x) for x in g):5d} gap={m(g):+.4f} [{bs[50]:+.4f},{bs[1950]:+.4f}]')
for r in rows:
    u=r.get('model_home_win_prob_unscaled'); r['pu']=u if u is not None else r['model_home_win_prob']
    r['gap_s']=abs(r['model_home_win_prob']-r['market_fair_prob'])*100; r['gap_u']=abs(r['pu']-r['market_fair_prob'])*100
def reg(r):
    s=r.get('prob_scale')
    if r['date']<'2026-11-14': return 'A before 11-14'
    if s is not None and abs(s-1.0)>1e-9 : return 'B scaled k!=1 (11-14..)'
    if r['date']>='2026-12-12': return 'C current (scale 1.0, 12-12+)'
    return 'B? unscaled field absent'
for tag in sorted({reg(r) for r in rows}):
    sub=[r for r in rows if reg(r)==tag and r['quote_age_seconds'] is not None and r['quote_age_seconds']<=30]
    g5=dedupe([r for r in sub if r['gap_s']>=10]); g5u=dedupe([r for r in sub if r['gap_u']>=10])
    gr(g5,f'{tag}: G5 (gap on served), served prob','model_home_win_prob')
    gr(g5,f'{tag}: same rows, UNSCALED prob','pu')
    gr(g5u,f'{tag}: gap picked on UNSCALED, unscaled prob','pu')
    gr(g5u,f'{tag}: gap picked on UNSCALED, served prob','model_home_win_prob')
    gr(dedupe(sub),f'{tag}: all rows qa<=30, served','model_home_win_prob')
    gr(dedupe(sub),f'{tag}: all rows qa<=30, unscaled','pu')

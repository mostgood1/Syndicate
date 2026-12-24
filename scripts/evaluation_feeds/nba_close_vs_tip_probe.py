import json,glob,collections,datetime as dt,statistics
tip=json.load(open('nba_tip.json'))
def pt(v):
    try:
        t=dt.datetime.fromisoformat(str(v).replace('Z','+00:00')); return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)
    except Exception: return None
rows=[]
for f in sorted(glob.glob('nba_orders_*.jsonl')):
    for l in open(f): rows.append(json.loads(l))
print('nba order rows',len(rows))
c=collections.Counter((r['mode'],r['status'],(r['cm'] or {}).get('reason')) for r in rows)
for k,v in c.most_common(12): print(k,v)
res=[r for r in rows if (r['cm'] or {}).get('reason')=='resolved' and r['cm'].get('close_price') is not None]
print('resolved',len(res), collections.Counter(r['mode'] for r in res), collections.Counter(r['cm'].get('close_source') for r in res))
def stats(rs,label):
    n=len(rs); sch=0; tp=0; ntip=0; clvs=[]
    for r in rs:
        cap=pt(r['cm'].get('close_captured_at')); ct=pt(r['commence_time'])
        if cap and ct and cap>=ct: sch+=1
        ev=r['event_id']; tt=pt(tip['clock_moved'].get(ev))
        if tt:
            ntip+=1
            if cap and cap>=tt-dt.timedelta(seconds=60): tp+=1
    print(f'{label:28s} n={n} close>=scheduled start: {sch}; with tip estimate: {ntip}, close >= tip-60s: {tp}')
for mode in ('live','paper'):
    for src in set(r['cm'].get('close_source') for r in res):
        rs=[r for r in res if r['mode']==mode and r['cm'].get('close_source')==src]
        if rs: stats(rs,f'{mode} {src}')
# age of close before scheduled start
ages=[(pt(r['commence_time'])-pt(r['cm']['close_captured_at'])).total_seconds() for r in res if pt(r['commence_time']) and pt(r['cm'].get('close_captured_at'))]
ages.sort(); print('close age before scheduled start s: p5 %.0f p50 %.0f p95 %.0f max %.0f min %.0f'%(ages[len(ages)//20],ages[len(ages)//2],ages[19*len(ages)//20],ages[-1],ages[0]))
print('=== CLV by market, NBA paper, resolved closes (probability points, mean per bet; SE clustered by event)')
import math
def mean_se(rs):
    by=collections.defaultdict(list)
    for r in rs: by[r['event_id']].append(r['cm']['clv_pct'])
    n=sum(len(v) for v in by.values())
    if n==0: return None
    m=sum(sum(v) for v in by.values())/n
    # cluster SE
    if len(by)<2: return n,m,None
    s=sum((sum(x-m for x in v))**2 for v in by.values())
    se=math.sqrt(s*len(by)/(len(by)-1))/n
    return n,round(m,3),round(se,3)
def cls(r):
    cap=pt(r['cm'].get('close_captured_at')); ct=pt(r['commence_time']); tt=pt(tip['clock_moved'].get(r['event_id']))
    after_sched = bool(cap and ct and cap>=ct)
    after_tip = bool(cap and tt and cap>=tt-dt.timedelta(seconds=60))
    return after_sched,after_tip,tt is not None
res=[r for r in res if r['cm'].get('clv_pct') is not None]
markets=collections.Counter(r['market'] for r in res)
print(markets.most_common(8))
for mk in ['ALL']+[m for m,_ in markets.most_common(6)]:
    rs=[r for r in res if mk=='ALL' or r['market']==mk]
    a=mean_se(rs)
    b=mean_se([r for r in rs if not cls(r)[0]])
    c=mean_se([r for r in rs if not cls(r)[1]])
    nA=sum(cls(r)[0] for r in rs); nT=sum(cls(r)[1] for r in rs); nU=sum(1 for r in rs if cls(r)[0] and not cls(r)[2])
    print(f'{mk:22s} all {a} | excl >=scheduled(n={nA}) {b} | excl >=tip-60s(n={nT}) {c} | >=scheduled and no tip estimate: {nU}')

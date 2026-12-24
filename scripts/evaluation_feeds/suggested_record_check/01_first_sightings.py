import json,collections
rows=[json.loads(l) for l in open('sg_all.jsonl',errors='replace')]
pg=[r for r in rows if r['gs']=='pregame' and r.get('sg') is True]
print('pregame sg rows',len(pg))
# dedupe: per key earliest t
first={}
for r in sorted(pg,key=lambda r:r['t']):
    first.setdefault(r['k'],r)
print('unique keys',len(first))
# per (event,market,line,period,side-less)?
dates=collections.Counter(r['ct'][:10] for r in first.values())
print(sorted(dates.items())[:5],sorted(dates.items())[-5:])
c=collections.Counter((r['sport'],r['k'].split('|')[1]) for r in first.values())
for k,v in c.most_common(60): print(k,v)
print(len(pg[0]['k'].split('|')), pg[0]['k'])
# same event/market/line both sides?
ev=collections.defaultdict(set)
for r in first.values():
    p=r['k'].split('|'); ev[tuple(p[:4])].add(p[4])
print('lines with both sides',sum(1 for v in ev.values() if len(v)>1),len(ev))

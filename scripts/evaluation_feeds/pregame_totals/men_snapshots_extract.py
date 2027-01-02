import subprocess,json,sys,gzip
D='/home/mostgood/syndicate-prod/data/reports/intelligence/ncaab_w6_scaled_2025-26'
names=subprocess.run(['ssh','syndicate-ro',f'ls {D}'],capture_output=True,text=True).stdout.split()
names=sorted(n for n in names if n.startswith('snap_'))
import datetime as dt
P=lambda s:dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
best={}; series={}
allsnaps=0
for i in range(0,len(names),30):
    ch=names[i:i+30]
    r=subprocess.run(['ssh','syndicate-ro','zcat '+' '.join(f'{D}/{n}' for n in ch)],capture_output=True,text=True)
    if r.returncode: print('ERR',i,r.stderr[:100],file=sys.stderr)
    dec=json.JSONDecoder(); txt=r.stdout; pos=0; bodies=[]
    while pos<len(txt):
        while pos<len(txt) and txt[pos].isspace(): pos+=1
        if pos>=len(txt): break
        try: b0,pos=dec.raw_decode(txt,pos)
        except Exception: break
        bodies.append(b0)
    for b in bodies:
        allsnaps+=1; S=P(b['timestamp'])
        for ev in b.get('data',[]):
            ct=P(ev['commence_time'])
            if ct<=S: continue
            bks=[]
            for bk in ev.get('bookmakers',[]):
                for m in bk.get('markets',[]):
                    if m.get('key')!='totals': continue
                    o={x['name']:x for x in m.get('outcomes',[])}
                    if 'Over' in o and 'Under' in o and o['Over'].get('point')==o['Under'].get('point'):
                        bks.append([bk['key'],o['Over']['point'],o['Over']['price'],o['Under']['price'],m.get('last_update') or bk.get('last_update')])
            import statistics
            if len(bks)>=1: series.setdefault(ev['id'],[]).append([S,statistics.median([x[1] for x in bks]),len(bks)])
            e=best.get(ev['id'])
            if e is None or S>e['S']: best[ev['id']]=dict(S=S,ct=ct,h=ev['home_team'],a=ev['away_team'],bks=bks,first=(e or {}).get('first',S))
            else: pass
            if e is not None and 'first' in e and False: pass
    print(i,len(names),allsnaps,len(best),file=sys.stderr,flush=True)
json.dump(best,open('men_pre_best.json','w')); json.dump(series,open('men_pre_series.json','w'))
print('snaps',allsnaps,'events',len(best))

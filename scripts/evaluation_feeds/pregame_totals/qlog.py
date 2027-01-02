import gzip,json,glob,statistics,datetime as dt,collections,os
P=lambda s:dt.datetime.fromisoformat(s.replace(' ','T')).timestamp()
EXC={'kalshi','polymarket','pinnacle','matchbook'}
ev={}
for f in sorted(glob.glob('../gap/q/ncaab_*.jsonl.gz')):
    for l in gzip.open(f,'rt'):
        r=json.loads(l)
        if r.get('market')!='totals' or r.get('segment')!='full' or r.get('kind','game')!='game' or r['bookmaker'] in EXC or r.get('line') is None: continue
        ca=P(r['captured_at']);ct=P(r['commence_time'])
        if ca>=ct: continue
        e=ev.setdefault(r['event_id'],dict(ct=ct,h=r['home_team'],a=r['away_team'],q=[]))
        e['q'].append((ca,r['bookmaker'],float(r['line']),r['selection'].lower()[:1],float(r['price'])))
def state(q,t):
    st={}
    for ca,b,line,s,px in sorted(q):
        if ca<=t: st[(b,line,s)]=px
    mains={}
    for (b,line,s),px in st.items():
        if s!='o': continue
        u=st.get((b,line,'u'))
        if u is None: continue
        sc=abs(px+110 if px<0 else px-100)+abs(u+110 if u<0 else u-100)
        if b not in mains or sc<mains[b][0]: mains[b]=(sc,line)
    return {b:v[1] for b,v in mains.items()}
out={}
for i,e in ev.items():
    m=state(e['q'],e['ct'])
    if len(m)<3: continue
    close=statistics.median(m.values())
    first=min(x[0] for x in e['q']); ts=sorted({x[0] for x in e['q']})
    openl=None
    for t in ts:
        if e['ct']-t<3*3600: break
        mm=state(e['q'],t)
        if len(mm)>=3: openl=statistics.median(mm.values());break
    out[i]=dict(ct=e['ct'],h=e['h'],a=e['a'],close=close,n=len(m),open=openl)
json.dump(out,open('qlog_men.json','w'));print(len(ev),len(out),sum(1 for v in out.values() if v['open'] is not None))

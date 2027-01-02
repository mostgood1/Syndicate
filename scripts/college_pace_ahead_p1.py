import sys, os
sys.argv=[sys.argv[0],'ncaab']
os.environ.setdefault('ENTRY','late45p'); os.environ.setdefault('LEDGER','ledger_pbp.tsv')
_src=open('/tmp/claude-1002/x/sg/analyze.py').read().split('books = {bk for')[0]
_src=_src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40","FR = 1.0")
exec(compile(_src,'head','exec'))
books={bk for (e,bk,s) in Q}&US
def boot(rs,n=1000):
    if len(rs)<5: return (float('nan'),)*2
    m=[np.mean(random.choices(rs,k=len(rs))) for _ in range(n)]; return float(np.percentile(m,5)),float(np.percentile(m,95))
random.seed(1)
# half scores
half={}
for e,rows in ev.items():
    if e not in final: continue
    p1=[r for r in rows if r[1]==1]
    if not p1: continue
    r=max(p1,key=lambda r:(r[0]))
    half[e]=(r[3],r[4])
def habit_table():
    H={}  # team -> list of (date, 2H-1H)
    for e in half:
        d,h,a=meta[e]; hh,aa=half[e]; fh,fa=finalhs[e]
        if abs(hh-aa)<6: continue
        t1=hh+aa; t2=fh+fa-t1; lead=norm(h) if hh>aa else norm(a)
        H.setdefault(lead,[]).append((d,t2-t1))
    return H
HT=habit_table()
def habit(team,d):
    v=[x for dd,x in HT.get(team,[]) if dd<d]
    return np.mean(v) if len(v)>=3 else None
trig=[]; done=set()
for e,d,s in sorted(polls,key=lambda x:x[2]['t']):
    if e in done or s['per']!=2 or not (10<=s['lead']<20) or not (6<=s['left']<=12): continue
    fq={}
    for dirn in ('over','under'):
        for bk in books:
            q=fresh(e,bk,dirn,s['t'])
            if q: fq.setdefault(dirn,{})[bk]=q
    if len(fq.get('over',{}))<4 or len(fq.get('under',{}))<4: continue
    done.add(e)
    qs=fq['under']; meds=float(np.median([E(x)[0] for x in qs.values()]))
    bk=min(qs,key=lambda b:(abs(E(qs[b])[0]-meds),-profit(E(qs[b])[1]))); line,price=E(qs[bk])
    fv=final[e]; r=0.0 if fv==line else (profit(price) if fv<line else -1.0)
    dd,h,a=meta[e]; leader=norm(h) if s['hs']>s['as_'] else norm(a)
    trig.append(dict(e=e,d=d,r=r,hab=habit(leader,d),pace=s['pace'],lead=s['lead']))
print('triggers',len(trig))
TR=[x for x in trig if x['d']<SPLIT]; HO=[x for x in trig if x['d']>=SPLIT]
hv=[x['hab'] for x in TR if x['hab'] is not None]; hcut=float(np.median(hv)) if hv else 0
pv=sorted(x['pace'] for x in TR); pcut=pv[2*len(pv)//3]
print('habit median cut',round(hcut,2),'pace cut',round(pcut,2))
def rep(name,f):
    for lab,S in (('choose',TR),('judge',HO)):
        v=[x['r'] for x in S if f(x)]
        lo,hi=boot(v); print(f'{name} {lab}: games {len(v)} return {np.mean(v) if v else float("nan"):+.3f} [{lo:+.3f},{hi:+.3f}]')
rep('P1A',lambda x:True)
rep('P1B',lambda x:x['hab'] is not None and x['hab']<hcut)
rep('P1B-not(fast leader)',lambda x:x['hab'] is not None and x['hab']>=hcut)
rep('P1C',lambda x:x['hab'] is not None and x['hab']<hcut and x['pace']>=pcut)
json.dump(trig,open('/tmp/claude-1002/x/p1_trig.json','w'))

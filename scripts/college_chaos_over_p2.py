import sys, os, gzip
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
acc=collections.defaultdict(list)
for l in gzip.open('/tmp/claude-1002/-home-syndicate-dev-repo--claude-worktrees-bridge-cse-016tfqQPqoGyt8Xa6yzYePBn/e4c04d4d-a45f-54f2-93d7-3ced2d3df958/scratchpad/c/corpus.jsonl.gz','rt'):
    g=json.loads(l)
    b=g['box_rows']
    if len(b)!=2: continue
    for x,y in ((b[0],b[1]),(b[1],b[0])):
        if x['poss']: acc[norm(x['team'])].append((x['tov']/x['poss']+y['tov']/x['poss'])/2)
chaos={k:np.mean(v) for k,v in acc.items() if len(v)>=10}
KS=sorted(chaos,key=len,reverse=True)
def res(n):
    n=norm(n)
    for k in KS:
        if n.startswith(k): return chaos[k]
    return None
trig=[];done=set()
for e,d,s in sorted(polls,key=lambda x:x[2]['t']):
    if e in done or s['per']!=2 or not (12<=s['left']<=18): continue
    dd,h,a=meta[e]; ch=res(h); ca=res(a)
    if ch is None or ca is None: continue
    fq={}
    for dirn in ('over','under'):
        for bk in books:
            q=fresh(e,bk,dirn,s['t'])
            if q: fq.setdefault(dirn,{})[bk]=q
    if len(fq.get('over',{}))<4 or len(fq.get('under',{}))<4: continue
    done.add(e)
    qs=fq['over']; meds=float(np.median([E(x)[0] for x in qs.values()]))
    bk=min(qs,key=lambda b:(abs(E(qs[b])[0]-meds),-profit(E(qs[b])[1]))); line,price=E(qs[bk])
    fv=final[e]; r=0.0 if fv==line else (profit(price) if fv>line else -1.0)
    trig.append(dict(d=d,r=r,c=(ch+ca)/2))
TR=[x for x in trig if x['d']<SPLIT]; HO=[x for x in trig if x['d']>=SPLIT]
cs=sorted(x['c'] for x in TR); cut=cs[2*len(cs)//3]
print('triggers',len(trig),'teams',len(chaos),'cut',round(cut,4))
for name,f in (('P2 top third',lambda x:x['c']>=cut),('P2 rest',lambda x:x['c']<cut)):
    for lab,S in (('choose',TR),('judge',HO)):
        v=[x['r'] for x in S if f(x)]; lo,hi=boot(v); print(f'{name} {lab}: games {len(v)} return {np.mean(v):+.3f} [{lo:+.3f},{hi:+.3f}]')

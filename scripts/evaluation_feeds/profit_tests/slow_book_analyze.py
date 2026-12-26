import json,glob,collections,random,re,datetime as dt,sys,statistics as st
mode,WD=sys.argv[1],sys.argv[2]
fin=json.load(open(f'{WD}/finals.json'))
def norm(s): return re.sub(r'[^a-z0-9 ]','',(s or '').lower().replace('&','and')).replace(' st ',' state ')
idx=collections.defaultdict(list)
for sp,evs in fin.items():
    for e in evs: idx[(sp,norm(e['h']),norm(e['a']))].append(e)
def find(sp,h,a,ct):
    c=[e for e in idx.get((sp,norm(h),norm(a)),[]) if abs(dt.datetime.fromisoformat(e['date'].replace('Z','+00:00')).timestamp()-ct)<36*3600]
    return c[0] if c else None
def dec(p): return 1+p/100 if p>0 else 1+100/-p
R=[];AU={}
for fn in glob.glob(f'{WD}/res/*_{mode}.jsonl'):
    for l in open(fn):
        r=json.loads(l)
        if r.get('audit'): AU[(r['sp'],r['eid'],r['S'])]=r
        else: R.append(r)
print(mode,'flags',len(R),dict(collections.Counter(r['sp'] for r in R)),dict(collections.Counter(r['S'] for r in R)),dict(collections.Counter(r['nxt'] for r in R)))
def outcome(r):
    if r['sp']=='nhl': return None
    e=find(r['sp'],r['home'],r['away'],r['ct'])
    if not e or not e['done']: return None
    hs,as_=float(e['hs']),float(e['as'])
    if r['mk']=='h2h': return None if hs==as_ else float((hs>as_) if r['sel']=='home' else (as_>hs))
    if r['mk']=='spreads':
        v=((hs-as_) if r['sel']=='home' else (as_-hs))+(r['L'] if r['sel']=='home' else -r['L']); return None if v==0 else float(v>0)
    t=hs+as_; return None if t==r['L'] else float((t>r['L']) if r['sel']=='over' else (t<r['L']))
for r in R:
    r['game']=r['sp']+'|'+r['eid']; r['evA']=100*(r['fref']*dec(r['pxA'])-1)
    if r['nxt']=='same': r['pxBu']=r['pxB']
    elif r['nxt']=='none': r['pxBu']=r['pxA']
    else: r['pxBu']=None
    r['evB']=None if r['pxBu'] is None else 100*(r['fref']*dec(r['pxBu'])-1)
    y=outcome(r); r['y']=y
    r['pnlA']=None if y is None else (dec(r['pxA'])-1 if y==1 else -1.0)
    r['pnlB']=None if (y is None or r['pxBu'] is None) else (dec(r['pxBu'])-1 if y==1 else -1.0)
def clus(rows,f,B=1000):
    g=collections.defaultdict(list)
    for x in rows:
        v=f(x)
        if v is not None: g[x['game']].append(v)
    ks=list(g)
    if not ks: return None
    s={k:sum(v) for k,v in g.items()}; n={k:len(v) for k,v in g.items()}; N=sum(n.values()); tot=sum(s.values()); random.seed(7); bs=[]
    for _ in range(B):
        S=M=0
        for _ in ks:
            k=random.choice(ks); S+=s[k]; M+=n[k]
        bs.append(S/M)
    bs.sort(); return round(tot/N,2),N,len(ks),round(bs[int(.025*B)],2),round(bs[int(.975*B)],2)
cts=sorted(r['ct'] for r in R); med=cts[len(cts)//2]
print('B edge (lead)',clus(R,lambda x:x['evB'])); print('A edge       ',clus(R,lambda x:x['evA']))
print('B halves',clus([r for r in R if r['ct']<med],lambda x:x['evB']),clus([r for r in R if r['ct']>=med],lambda x:x['evB']))
print('real @A',clus(R,lambda x:None if x['pnlA'] is None else 100*x['pnlA'])); print('real @B',clus(R,lambda x:None if x['pnlB'] is None else 100*x['pnlB']))
for k in sorted(set(r['sp'] for r in R)):
    S=[r for r in R if r['sp']==k]; print(k,len(S),'B',clus(S,lambda x:x['evB']),'real',clus(S,lambda x:None if x['pnlB'] is None else 100*x['pnlB']))
for k in sorted(set(r['S'] for r in R)):
    S=[r for r in R if r['S']==k]; print(k,len(S),'B',clus(S,lambda x:x['evB']))
# AUDIT: did the slow book go silent after the flag (capture gap), or hold a price?
c=collections.Counter(); mins=[]
for r in R:
    a=AU.get((r['sp'],r['eid'],r['S']))
    if not a: continue
    c['S silent for the rest of the event (no row of any kind after the flag)' if a['last']<=r['t'] else 'S recorded other rows after the flag']+=1
    mins.append((r['ct']-r['t'])/60)
    c['S last row of any kind was >30 min before start' if r['ct']-a['last']>1800 else 'S last row within 30 min of start']+=1
print(dict(c)); print('minutes from flag to start: median',round(st.median(mins),1),'p10',round(sorted(mins)[len(mins)//10],1),'p90',round(sorted(mins)[9*len(mins)//10],1))
json.dump(R,open(f'{WD}/flags_{mode}.json','w'))

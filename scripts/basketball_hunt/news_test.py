import json,glob,gzip,collections,bisect,csv,datetime as dt,unicodedata,re,pickle,numpy as np
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
nk=lambda n: re.sub(r"\s+(jr|sr|ii|iii|iv)$","",re.sub(r"[^a-z ]","",unicodedata.normalize("NFKD",str(n or "")).encode("ascii","ignore").decode().lower().replace(".",""))).strip()
dec=lambda p: 1+p/100 if p>0 else 1+100/-p
roster=collections.defaultdict(set); teamof={}
for r in csv.DictReader(open('rosters.csv')): roster[r['TEAM_NAME']].add(nk(r['PLAYER'])); teamof[nk(r['PLAYER'])]=r['TEAM_NAME']
ev=pickle.load(open('ev.pkl','rb'))['ev']; box=pickle.load(open('box.pkl','rb'))
G={}; Qp=collections.defaultdict(list); Qg=collections.defaultdict(list)
for f in sorted(glob.glob('q_*.jsonl.gz')):
    for l in gzip.open(f,'rt'):
        try:r=json.loads(l)
        except: continue
        if r['bookmaker']!='draftkings': continue
        e=r['event_id']; t=T(r['captured_at']); G.setdefault(e,dict(home=r['home_team'],away=r['away_team'],c=T(r['commence_time'])))
        if r['kind']=='prop':
            if r['market'] in('player_points','player_rebounds','player_assists','player_points_rebounds_assists') and r['selection'] in('over','under'):
                Qp[(e,nk(r['player_name']),r['market'],r['line'])].append((t,r['selection'],r['price']))
        elif r['segment']=='full' and r['market'] in('totals','spreads'):
            Qg[(e,r['market'],r['selection'])].append((t,r['line'],r['price']))
for v in Qp.values(): v.sort()
for v in Qg.values(): v.sort()
byev=collections.defaultdict(list)
for k in Qp: byev[k[0]].append(k)
def at(rows,t0,sel,after=True):
    """latest row for sel with time <= first time >= t0 (first snapshot at/after t0)."""
    ts=[r[0] for r in rows]; i=bisect.bisect_left(ts,t0)
    if i==len(ts) or ts[i]-t0>1200: return None
    tf=ts[i]; o=[r for r in rows if r[1]=='over' and r[0]<=tf+1]; u=[r for r in rows if r[1]=='under' and r[0]<=tf+1]
    if not o or not u: return None
    return o[-1][2],u[-1][2],tf
def close(rows,c):
    o=[r for r in rows if r[1]=='over' and r[0]<c]; u=[r for r in rows if r[1]=='under' and r[0]<c]
    return (o[-1][2],u[-1][2]) if o and u else None
nv=lambda o,u:(1/dec(o))/((1/dec(o))+(1/dec(u)))
def stat(bx,player,mk):
    for nm,v in bx['players'].items():
        if nk(nm)==player:
            try:
                if float(v.get('minutes',0) or 0)==0: return None
                p,r,a=float(v['points']),float(v['rebounds']),float(v['assists'])
            except: return None
            return {'player_points':p,'player_rebounds':r,'player_assists':a,'player_points_rebounds_assists':p+r+a}[mk]
    return None
def lines_for(e,t,team=None,exclude=None):
    out=[]
    for k in byev.get(e,[]):
        _,p,mk,ln=k
        if exclude and p==exclude: continue
        if team is not None and p not in team: continue
        rows=Qp[k]
        if not any(r[0]<=t for r in rows): continue
        a=at(rows,t,'over')
        if not a: continue
        cl=close(rows,G[e]['c'])
        if not cl: continue
        out.append((k,a,cl))
    return out
aff=[];ctl=[];per_event={}
for x in ev:
    t=x['t']; tm=roster.get(x['team'],set()); L=lines_for(x['e'],t,team=tm,exclude=nk(x['a']))
    if not L: continue
    C=[]
    for e2,g in G.items():
        if e2==x['e'] or not(t+1800<=g['c']<=t+3*3600): continue
        for k,a,cl in lines_for(e2,t): C.append((e2,k,a,cl))
    cm=np.mean([nv(*cl)-nv(a[0],a[1]) for _,k,a,cl in C]) if C else None
    am=[nv(*cl)-nv(a[0],a[1]) for k,a,cl in L]
    per_event[x['e']]=(np.mean(am),cm,len(L),len(C))
    bx=box.get(x['e'])
    for k,a,cl in L:
        res=None
        if bx:
            s=stat(bx,k[1],k[2])
            if s is not None and s!=k[3]: res=1 if s>k[3] else 0
        aff.append(dict(e=x['e'],clv=nv(*cl)-nv(a[0],a[1]),qT=nv(a[0],a[1]),res=res,ret=None if res is None else (dec(a[0])-1 if res else -1)))
print('events with affected lines',len(per_event),'affected lines',len(aff),'control lines (all events)',sum(v[3] for v in per_event.values()))
rng=np.random.default_rng(20281228)
def boot(vals):  # list of (event, value)
    g=collections.defaultdict(list)
    for e,v in vals: g[e].append(v)
    ks=list(g); m=np.array([np.mean(g[k]) for k in ks]); n=np.array([len(g[k]) for k in ks]); s=np.array([sum(g[k]) for k in ks])
    ix=rng.integers(0,len(ks),(2000,len(ks))); mean=s[ix].sum(1)/n[ix].sum(1)
    return s.sum()/n.sum(),np.percentile(mean,2.5),np.percentile(mean,97.5)
d=[(e,(v[0]-v[1])*100) for e,v in per_event.items() if v[1] is not None]
# A: per-event difference, bootstrap by event
a=np.array([x[1] for x in d]); ix=rng.integers(0,len(a),(2000,len(a))); mm=a[ix].mean(1)
print(f'P-A CLV affected minus control (prob points): {a.mean():+.2f} [{np.percentile(mm,2.5):+.2f}, {np.percentile(mm,97.5):+.2f}] events {len(a)}; affected alone {np.mean([v[0] for v in per_event.values()])*100:+.2f}, control alone {np.mean([v[1] for v in per_event.values() if v[1] is not None])*100:+.2f}')
r=[x for x in aff if x['res'] is not None]
if r:
    hit=np.mean([x['res'] for x in r]); q=np.mean([x['qT'] for x in r])
    b=boot([(x['e'],x['res']-x['qT']) for x in r]); c=boot([(x['e'],x['ret']) for x in r])
    print(f"P-B hit {hit:.3f} vs price {q:.3f}: {100*b[0]:+.1f} pts [{100*b[1]:+.1f}, {100*b[2]:+.1f}] over {len(r)} lines; P-C return at over price {100*c[0]:+.1f}% [{100*c[1]:+.1f}, {100*c[2]:+.1f}] events {len({x['e'] for x in r})}")
# G: spread and total
gs=[];gt=[];bets=[];ubets=[]
for x in ev:
    t=x['t']; g=G[x['e']]; home=(x['team']==g['home']); side='home' if home else 'away'; opp='away' if home else 'home'
    def first_after(key):
        rows=Qg.get(key,[]); ts=[r[0] for r in rows]; i=bisect.bisect_left(ts,t)
        if i==len(ts) or ts[i]-t>1200 or not any(r[0]<=t for r in rows): return None
        return rows[i],[r for r in rows if r[0]<g['c']][-1]
    s=first_after((x['e'],'spreads',side)); o=first_after((x['e'],'totals','over'))
    if s: gs.append((x['e'],s[1][1]-s[0][1]))   # positive = line moved against news team
    if o: gt.append((x['e'],o[1][1]-o[0][1]))
    bx=box.get(x['e'])
    if bx and s:
        so=first_after((x['e'],'spreads',opp))
        if so:
            hs=bx['score'].get(g['home']); as_=bx['score'].get(g['away'])
            if hs is not None and as_ is not None:
                m=(hs-as_) if opp=='home' else (as_-hs); w=m+so[0][1]
                bets.append((x['e'],None if w==0 else (dec(so[0][2])-1 if w>0 else -1)))
    if bx and o:
        un=first_after((x['e'],'totals','under'))
        if un:
            tot=sum(bx['score'].values()); w=un[0][1]-tot
            ubets.append((x['e'],None if w==0 else (dec(un[0][2])-1 if w>0 else -1)))
def rep(name,vals,scale=1):
    vals=[(e,v) for e,v in vals if v is not None]
    if len(vals)<5: print(name,'n',len(vals)); return
    m,lo,hi=boot(vals); print(f'{name}: {scale*m:+.2f} [{scale*lo:+.2f}, {scale*hi:+.2f}] n {len(vals)}')
rep('G spread move against news team after T (points; + = line had not caught up)',gs)
rep('G total move after T (points; - = total fell)',gt)
rep('G bet other side of spread at price at T, return per unit',bets,100)
rep('G bet under at price at T, return per unit',ubets,100)

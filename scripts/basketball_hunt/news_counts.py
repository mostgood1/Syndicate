import json,glob,gzip,collections,bisect,csv,datetime as dt,unicodedata,re
T=lambda s: dt.datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()
nk=lambda n: re.sub(r"\s+(jr|sr|ii|iii|iv)$","",re.sub(r"[^a-z ]","",unicodedata.normalize("NFKD",str(n or "")).encode("ascii","ignore").decode().lower().replace(".",""))).strip()
roster=collections.defaultdict(set)
for r in csv.DictReader(open('rosters.csv')): roster[r['TEAM_NAME']].add(nk(r['PLAYER']))
# quotes
G={}   # event -> dict(home,away,commence)
Qp=collections.defaultdict(list)  # (event,player,market,line) -> [(t, sel, price)]
Qg=collections.defaultdict(list)  # (event,market,selection) -> [(t,line,price)]
maxpts=collections.defaultdict(list) # (event,player)-> [(t,line)]
for f in sorted(glob.glob('q_*.jsonl.gz')):
    for l in gzip.open(f,'rt'):
        try:r=json.loads(l)
        except: continue
        if r['bookmaker']!='draftkings': continue
        e=r['event_id']; t=T(r['captured_at'])
        G.setdefault(e,dict(home=r['home_team'],away=r['away_team'],c=T(r['commence_time'])))
        if r['kind']=='prop':
            p=nk(r['player_name']); 
            Qp[(e,p,r['market'],r['line'])].append((t,r['selection'],r['price']))
            if r['market']=='player_points' and r['selection']=='over': maxpts[(e,p)].append((t,r['line']))
        elif r['segment']=='full' and r['market'] in('totals','spreads'):
            Qg[(e,r['market'],r['selection'])].append((t,r['line'],r['price']))
for v in Qp.values(): v.sort()
for v in Qg.values(): v.sort()
print('events with quotes',len(G))
news=[]; seen=set()
for l in open('inj.jsonl'):
    d=json.loads(l)
    if d['event'] in('new','changed') and d.get('status')=='Out' and d.get('previous_status') not in('Out','Injured Reserve','Doubtful'):
        news.append((T(d['captured_at']),d['athlete'],d['team'],d.get('source_updated_at')))
news.sort(); ev=[]
for t,a,team,su in news:
    cands=[(g['c'],e) for e,g in G.items() if team in (g['home'],g['away']) and t+1800<=g['c']<=t+3*3600]
    if not cands: continue
    c,e=min(cands); p=nk(a)
    if (e,p) in seen: continue
    pts=[ln for tt,ln in maxpts.get((e,p),[]) if tt<=t]
    if not pts or max(pts)<14.5: continue
    seen.add((e,p)); ev.append(dict(t=t,a=a,team=team,e=e,c=c,su=su))
print('news events: Out',len(news),'matched to a game 30min-3h before tip',len(ev),'regulars (DK points line >=14.5)')
# affected prop-lines
nl=0; ne=set()
for x in ev:
    tm=roster.get(x['team'],set()); n=0
    for (e,p,mk,ln),rows in Qp.items():
        if e!=x['e'] or p==nk(x['a']) or p not in tm or mk not in('player_points','player_rebounds','player_assists','player_points_rebounds_assists'): continue
        ts=[r[0] for r in rows]
        if not any(t<=x['t'] for t in ts): continue
        i=bisect.bisect_left(ts,x['t'])
        if i<len(ts) and ts[i]-x['t']<=1200: n+=1
    nl+=n; 
    if n: ne.add(x['e'])
print('affected prop-lines',nl,'events with any',len(ne))
gl=0
for x in ev:
    k=(x['e'],'spreads',None)
    g=[kk for kk in Qg if kk[0]==x['e']]
    ok=any(r[0]<=x['t'] for kk in g for r in Qg[kk]) and any(r[0]>=x['t'] for kk in g for r in Qg[kk])
    gl+=ok
print('events with a game-line quote before and after T',gl)
import pickle; pickle.dump(dict(ev=ev),open('ev.pkl','wb'))

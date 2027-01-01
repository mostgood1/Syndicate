import pickle,json,urllib.request,time,numpy as np,collections
o=pickle.load(open('spots.pkl','rb'))
dec=lambda p: 1+p/100 if p>0 else 1+100/-p
def get(u):
    for _ in range(3):
        try: return json.load(urllib.request.urlopen(u,timeout=30))
        except Exception: time.sleep(1)
res=[]
for s in o:
    if not(s['fouls'] and max(s['fouls'].values())>=7) or s['day']>'2026-12-14': continue
    j=get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={s['espn']}")
    if not j: continue
    c=j['header']['competitions'][0]
    if not c['status']['type'].get('completed'): continue
    tot=0; 
    for t in c['competitors']:
        ls=[x['displayValue'] for x in t.get('linescores',[])]
        tot+=sum(float(x) for x in ls[1:])   # period 2 and any overtime
    w=None if tot==s['line'] else (1 if tot>s['line'] else 0)
    res.append((s['espn'],s['line'],tot,w,dec(s['po'])-1 if w==1 else (-1 if w==0 else 0)))
print('S1 DEV games read',len(res),'wins',sum(1 for r in res if r[3]==1),'losses',sum(1 for r in res if r[3]==0),'pushes',sum(1 for r in res if r[3] is None))
rng=np.random.default_rng(20281228); v=np.array([r[4] for r in res]); ix=rng.integers(0,len(v),(2000,len(v))); m=v[ix].mean(1)
print(f'S1 DEV return at DK over price {100*v.mean():+.1f}% [{100*np.percentile(m,2.5):+.1f}, {100*np.percentile(m,97.5):+.1f}]  mean actual-line {np.mean([r[2]-r[1] for r in res]):+.2f}')

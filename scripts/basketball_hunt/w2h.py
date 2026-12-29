import json,urllib.request,datetime as dt,numpy as np,collections
d=dt.date(2026,11,3); rows=[]
while d<=dt.date(2026,12,21):
    u=f'https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50'
    try: j=json.load(urllib.request.urlopen(u,timeout=30))
    except Exception as e: d+=dt.timedelta(days=1); continue
    for e in j.get('events',[]):
        c=e['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t={x['homeAway']:x for x in c['competitors']}
        h=[x.get('value') for x in t['home'].get('linescores',[])]; a=[x.get('value') for x in t['away'].get('linescores',[])]
        if len(h)==4 and len(a)==4:
            rows.append((h[0]+h[1],a[0]+a[1],h[2]+h[3],a[2]+a[3],c.get('conferenceCompetition')))
    d+=dt.timedelta(days=1)
R=np.array([r[:4] for r in rows],float); print('games',len(R))
h1=R[:,0]+R[:,1]; h2=R[:,2]+R[:,3]; lead=np.abs(R[:,0]-R[:,1])
for lo,hi in((0,9),(10,17),(18,24),(18,40),(25,60)):
    m=(lead>=lo)&(lead<=hi)
    if m.sum()>5: print(f'half lead {lo}-{hi}: n {m.sum()} h1 mean {h1[m].mean():.1f} h2 mean {h2[m].mean():.1f} h2-h1 {np.mean(h2[m]-h1[m]):+.1f} sd {np.std(h2[m]):.1f}')
m=(lead>=18)&(lead<=24)&(h1>=58)&(h1<=66)
print('lead18-24 and h1 58-66: n',m.sum(),'h2 mean',h2[m].mean().round(1) if m.sum() else None,'total mean',(h1+h2)[m].mean().round(1) if m.sum() else None)
for T in (126.5,129.5):
    mm=(lead>=17)&(lead<=26)&(h1>=56)&(h1<=68)
    print('under',T,': games lead17-26 and h1 56-68, n',mm.sum(),'P(total<T)',((h1+h2)[mm]<T).mean().round(3) if mm.sum() else None)

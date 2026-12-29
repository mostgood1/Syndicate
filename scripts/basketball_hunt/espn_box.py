import json,pickle,urllib.request,datetime as dt,re,time,sys
ev=pickle.load(open('ev.pkl','rb'))['ev']
def get(u):
    for _ in range(3):
        try: return json.load(urllib.request.urlopen(u,timeout=30))
        except Exception: time.sleep(2)
games={}
for x in ev:
    d=dt.datetime.fromtimestamp(x['c'],dt.timezone.utc)
    for off in (0,-1):
        dd=(d+dt.timedelta(days=off)).strftime('%Y%m%d')
        if dd in games: continue
        j=get(f'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={dd}'); games[dd]=j['events'] if j else []
out={}
for x in ev:
    d=dt.datetime.fromtimestamp(x['c'],dt.timezone.utc)
    for off in (0,-1):
        dd=(d+dt.timedelta(days=off)).strftime('%Y%m%d')
        for e in games[dd]:
            names=[c['team']['displayName'] for c in e['competitions'][0]['competitors']]
            if x['team'] in names and abs(dt.datetime.fromisoformat(e['date'].replace('Z','+00:00')).timestamp()-x['c'])<3600:
                out[x['e']]=e['id']
bx={}
for oe,eid in out.items():
    j=get(f'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eid}')
    if not j: continue
    pl={}
    for t in j['boxscore']['players']:
        for s in t['statistics']:
            keys=s['keys']
            for a in s['athletes']:
                st=dict(zip(keys,a['stats']))
                pl[a['athlete']['displayName']]=dict(team=t['team']['displayName'],**st)
    comp=j['header']['competitions'][0]; sc={c['team']['displayName']:int(c['score']) for c in comp['competitors']}
    bx[oe]=dict(espn=eid,players=pl,score=sc)
pickle.dump(bx,open('box.pkl','wb')); print('mapped',len(out),'of',len(ev),'boxes',len(bx))

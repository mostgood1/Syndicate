import json,urllib.request,time,datetime as dt
d0=dt.date(2025,11,3);out={}
days=[]
d=d0
while d<=dt.date(2026,3,16): days.append(d);d+=dt.timedelta(days=1)
d=dt.date(2026,11,1)
while d<=dt.date(2026,12,22): days.append(d);d+=dt.timedelta(days=1)
for d in days:
    for a in range(3):
        try:
            j=json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50',timeout=40));break
        except Exception: j={'events':[]};time.sleep(2)
    for e in j.get('events',[]):
        c=e['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t={x['homeAway']:x for x in c['competitors']}
        try: out[e['id']]=dict(d=str(d),h=t['home']['team']['displayName'],a=t['away']['team']['displayName'],hs=float(t['home']['score']),as_=float(t['away']['score']),ot=c['status'].get('period',2)>2)
        except Exception: pass
    time.sleep(0.25)
json.dump(out,open('finals.json','w'));print(len(out))

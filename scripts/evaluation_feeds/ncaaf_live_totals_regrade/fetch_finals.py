import json,datetime as dt,urllib.request,sys
dates=sorted({json.loads(l)['date'] for l in open('ncaaf_totals_raw.jsonl')})
ds=set()
for d in dates:
    x=dt.date.fromisoformat(d)
    for k in (-1,0,1): ds.add(x+dt.timedelta(days=k))
fin={}
for d in sorted(ds):
    u=f"https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={d:%Y%m%d}&limit=400&groups=80"
    try: j=json.load(urllib.request.urlopen(u,timeout=30))
    except Exception as e: print(d,e); continue
    for e in j.get('events',[]):
        c=e['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t={x['homeAway']:x for x in c['competitors']}
        fin.setdefault(str(d),[]).append({'h':t['home']['team']['displayName'],'a':t['away']['team']['displayName'],'hs':float(t['home']['score']),'as':float(t['away']['score']),'ot':c['status'].get('period')})
json.dump(fin,open('ncaaf_finals.json','w'))
print(len(dates),sum(len(v) for v in fin.values()))

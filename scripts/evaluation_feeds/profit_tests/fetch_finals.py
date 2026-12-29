import json,datetime as dt,urllib.request,sys
SP={'nba':'basketball/nba','ncaab':'basketball/mens-college-basketball&groups=50','wncaab':'basketball/womens-college-basketball&groups=50','nfl':'football/nfl','ncaaf':'football/college-football&groups=80'}
fin={}; d0=dt.date(2026,10,12)
for sp,path in SP.items():
    for i in range((dt.date(2026,12,25)-d0).days+1):
        d=d0+dt.timedelta(days=i); base,_,extra=path.partition('&')
        u=f"https://site.api.espn.com/apis/site/v2/sports/{base}/scoreboard?dates={d:%Y%m%d}&limit=500"+('&'+extra if extra else '')
        try: j=json.load(urllib.request.urlopen(u,timeout=30))
        except Exception as e: continue
        for e in j.get('events',[]):
            c=e['competitions'][0]; t={x['homeAway']:x for x in c['competitors']}
            fin.setdefault(sp,[]).append({'id':e['id'],'date':e['date'],'done':bool(c['status']['type'].get('completed')),'h':t['home']['team']['displayName'],'a':t['away']['team']['displayName'],'hs':t['home'].get('score'),'as':t['away'].get('score')})
json.dump(fin,open(sys.argv[1]+'/finals.json','w'))

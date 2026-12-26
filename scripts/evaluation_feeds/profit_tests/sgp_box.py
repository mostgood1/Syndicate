"""SGP unseen-games check, step 2: ESPN box scores with team per player. python sgp_box.py <workdir> <nba|nfl>  (needs finals.json from fetch_finals.py)"""
import json,sys,urllib.request,re,time,os
W=sys.argv[1]; sp=sys.argv[2]
fin=[x for x in json.load(open(W+'/finals.json'))[sp] if x['done']]
path={'nba':'basketball/nba','nfl':'football/nfl'}[sp]
bp=f'{W}/sgp/{sp}_box.json'; box=json.load(open(bp)) if os.path.exists(bp) else {}
def norm(s): return re.sub('[^a-z]','',s.lower())
for g in fin:
    if g['id'] in box: continue
    try: j=json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/{path}/summary?event={g['id']}",timeout=30))
    except Exception as e: box[g['id']]=None; continue
    pl={}
    for tm in j['boxscore']['players']:
        team=tm['team']['displayName']
        for grp in tm['statistics']:
            cat=(grp.get('name') or grp.get('type') or '').lower()
            for a in grp['athletes']:
                k=norm(a['athlete']['displayName']); o=pl.setdefault(k,{'team':team,'dnp':bool(a.get('didNotPlay')),'st':{}})
                lab=grp['labels']; vals=a['stats'] or []
                if sp=='nba': o['st'].update(dict(zip(lab,vals)))
                else: o['st'].update({f'{cat}:{l}':v for l,v in zip(lab,vals)})
    box[g['id']]={'h':g['h'],'a':g['a'],'date':g['date'],'pl':pl}
    time.sleep(0.15)
json.dump(box,open(bp,'w')); print(sp,len(box),sum(1 for v in box.values() if v))

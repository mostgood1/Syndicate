"""NHL goalie box scores (free ESPN): python box_fetch_nhl.py -> ~/hunt_1230/box/nhl/<id>.json {home: team id, goalies: [{team,id,name,saves,sa,toi}]}"""
import os, json, time, urllib.request
H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/box/nhl', exist_ok=True)
for f in json.load(open(f'{H}/finals_nhl.json')):
    if not f['done']: continue
    fn = f"{H}/box/nhl/{f['id']}.json"
    if os.path.exists(fn): continue
    j = None
    for k in range(3):
        try: j = json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/summary?event={f['id']}", timeout=40)); break
        except Exception: time.sleep(2)
    if not j: continue
    out = []
    for t in j.get('boxscore', {}).get('players', []):
        for grp in t.get('statistics', []):
            if 'saves' not in grp.get('keys', []) and 'saves' not in [k.lower() for k in grp.get('keys', [])]: continue
            keys = grp['keys']
            for a in grp['athletes']:
                s = dict(zip(keys, a.get('stats', []))); out.append(dict(team=t['team']['id'], id=a['athlete']['id'], name=a['athlete']['displayName'], saves=s.get('saves'), sa=s.get('shotsAgainst'), toi=s.get('timeOnIce'), keys=keys if not out else None))
    json.dump(dict(home=[c['team']['id'] for c in j['header']['competitions'][0]['competitors'] if c['homeAway'] == 'home'][0], goalies=out), open(fn, 'w')); time.sleep(0.15)
print('done')

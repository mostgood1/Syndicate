"""ESPN box scores (free): per player minutes, points, rebounds, assists, starter, team. python box_fetch.py nba|ncaab|wncaab -> ~/hunt_1230/box/SPORT/<id>.json"""
import sys, os, json, time, urllib.request
sport = sys.argv[1]; H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/box/{sport}', exist_ok=True)
LG = {'nba': 'basketball/nba', 'ncaab': 'basketball/mens-college-basketball', 'wncaab': 'basketball/womens-college-basketball'}[sport]
for f in json.load(open(f'{H}/finals_{sport}.json')):
    if not f['done']: continue
    fn = f"{H}/box/{sport}/{f['id']}.json"
    if os.path.exists(fn): continue
    j = None
    for k in range(3):
        try: j = json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/{LG}/summary?event={f['id']}", timeout=40)); break
        except Exception: time.sleep(2)
    if not j: continue
    out = []
    for t in j.get('boxscore', {}).get('players', []):
        tid = t['team']['id']
        for grp in t.get('statistics', []):
            keys = grp['keys']
            for a in grp['athletes']:
                s = dict(zip(keys, a.get('stats', []))); out.append(dict(team=tid, id=a['athlete']['id'], name=a['athlete']['displayName'], starter=a.get('starter'), min=s.get('minutes'), pts=s.get('points'), reb=s.get('rebounds'), ast=s.get('assists'), dnp=a.get('didNotPlay')))
    json.dump(dict(home=[c['team']['id'] for c in j['header']['competitions'][0]['competitors'] if c['homeAway'] == 'home'][0], players=out), open(fn, 'w')); time.sleep(0.15)
print('done')

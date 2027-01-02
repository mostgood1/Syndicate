"""Free ESPN summaries for college basketball games: per team FGA/FTA/fouls and every foul play (period, clock seconds, team id). python cbox_fetch.py ncaab|wncaab -> ~/hunt_1230/cbox/SPORT/ID.json (resumable, 0.25 s between calls, run at nice 19)."""
import sys, os, json, time, urllib.request
sp = sys.argv[1]; LG = {'ncaab': 'mens-college-basketball', 'wncaab': 'womens-college-basketball'}[sp]
H = os.path.expanduser('~/hunt_1230'); out = f'{H}/cbox/{sp}'; os.makedirs(out, exist_ok=True)
ids = [f['id'] for f in json.load(open(f'{H}/finals_{sp}.json')) if f.get('done')]
def clk(s):
    try: m, x = s.split(':'); return int(m) * 60 + int(float(x))
    except Exception: return None
n = 0
for i in ids:
    p = f'{out}/{i}.json'
    if os.path.exists(p): continue
    try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/{LG}/summary?event={i}', timeout=40))
    except Exception: time.sleep(2); continue
    try:
        teams = {}
        for c in j['header']['competitions'][0]['competitors']: teams[c['team']['id']] = c['homeAway']
        box = {}
        for t in j['boxscore']['teams']:
            st = {s['name']: s['displayValue'] for s in t['statistics']}
            fga = int(st['fieldGoalsMade-fieldGoalsAttempted'].split('-')[1]); fta = int(st['freeThrowsMade-freeThrowsAttempted'].split('-')[1])
            box[t['team']['id']] = dict(fga=fga, fta=fta, fouls=int(st.get('fouls', 0)), tov=int(st.get('totalTurnovers', 0) or 0), orb=int(st.get('offensiveRebounds', 0) or 0))
        fouls = [(x['period']['number'], clk(x['clock']['displayValue']), x['team']['id'] if x.get('team') else None) for x in j.get('plays', []) if 'foul' in (x.get('type', {}).get('text', '')).lower() and 'technical' not in x.get('type', {}).get('text', '').lower()]
        fts = [(x['period']['number'], clk(x['clock']['displayValue']), x['team']['id'] if x.get('team') else None) for x in j.get('plays', []) if 'freethrow' in (x.get('type', {}).get('text', '')).lower().replace(' ', '')]
        json.dump(dict(teams=teams, box=box, fouls=fouls, fts=fts), open(p, 'w'))
    except Exception as e: json.dump(dict(error=str(e)[:80]), open(p, 'w'))
    n += 1
    if n % 200 == 0: print(n, flush=True)
    time.sleep(0.25)
print('done', n)

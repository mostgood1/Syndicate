"""Free ESPN summaries: every shooting play (period, clock seconds, team id, points attempted, made) per men's college game. python cshots_fetch.py -> ~/hunt_1230/cshots/ncaab/ID.json (resumable, nice 19)."""
import sys, os, json, time, urllib.request
H = os.path.expanduser('~/hunt_1230'); out = f'{H}/cshots/ncaab'; os.makedirs(out, exist_ok=True)
ids = [f['id'] for f in json.load(open(f'{H}/finals_ncaab.json')) if f.get('done')]
def clk(s):
    try: m, x = s.split(':'); return int(m) * 60 + int(float(x))
    except Exception: return None
n = 0
for i in ids:
    p = f'{out}/{i}.json'
    if os.path.exists(p): continue
    try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/summary?event={i}', timeout=40))
    except Exception: time.sleep(2); continue
    try:
        teams = {c['team']['id']: c['homeAway'] for c in j['header']['competitions'][0]['competitors']}
        sh = [(x['period']['number'], clk(x['clock']['displayValue']), x['team']['id'] if x.get('team') else None, x.get('pointsAttempted'), bool(x.get('scoringPlay'))) for x in j.get('plays', []) if x.get('shootingPlay') and (x.get('pointsAttempted') or 0) in (2, 3)]
        json.dump(dict(teams=teams, shots=sh), open(p, 'w'))
    except Exception as e: json.dump(dict(error=str(e)[:80]), open(p, 'w'))
    n += 1
    if n % 300 == 0: print(n, flush=True)
    time.sleep(0.2)
print('done', n)

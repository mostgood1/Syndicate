"""Foul counts per team per half from ESPN core play-by-play (free). python foul_join.py SPORT  -> ~/hunt_1230/pbp_foul/SPORT/<id>.json
Each play: [wallclock, period, clock, team_id, is_foul, homeScore, awayScore]. Team id of home = team id of plays where homeScore rose."""
import sys, os, json, datetime as dt, urllib.request, time
from concurrent.futures import ThreadPoolExecutor
sport = sys.argv[1]; H = os.path.expanduser('~/hunt_1230')
LG = {'ncaab': 'basketball/leagues/mens-college-basketball', 'wncaab': 'basketball/leagues/womens-college-basketball', 'nba': 'basketball/leagues/nba'}[sport]
os.makedirs(f'{H}/pbp_foul/{sport}', exist_ok=True)
ids = [f[:-5] for f in os.listdir(f'{H}/pbp/{sport}') if f.endswith('.json')]
def get(i):
    fn = f'{H}/pbp_foul/{sport}/{i}.json'
    if os.path.exists(fn): return 0
    out = []; page = 1
    while True:
        u = f'https://sports.core.api.espn.com/v2/sports/{LG}/events/{i}/competitions/{i}/plays?limit=1000&page={page}'
        j = None
        for k in range(3):
            try: j = json.load(urllib.request.urlopen(u, timeout=40)); break
            except Exception: time.sleep(2)
        if not j: return 0
        for it in j.get('items', []):
            w = it.get('wallclock')
            if not w or not it.get('period') or 'clock' not in it: continue
            tm = ((it.get('team') or {}).get('$ref') or '').split('/teams/')[-1].split('?')[0]
            tx = ((it.get('type') or {}).get('text') or '').lower()
            out.append([dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), it['period']['number'], float(it['clock'].get('value', 0)), tm, int('foul' in tx), it.get('homeScore'), it.get('awayScore')])
        if page >= j.get('pageCount', 1): break
        page += 1
    out.sort(); json.dump(out, open(fn, 'w')); time.sleep(0.2); return 1
n = sum(ThreadPoolExecutor(4).map(get, ids)); print(sport, 'fetched', n, 'of', len(ids))

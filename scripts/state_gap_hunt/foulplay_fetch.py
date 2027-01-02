"""NBA player fouls with time (free ESPN summary). python foulplay_fetch.py -> ~/hunt_1230/foulplay/nba/<id>.json = [[wallclock, period, clock, athlete_id, team_id, text]] for foul plays."""
import os, json, time, urllib.request, datetime as dt
H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/foulplay/nba', exist_ok=True)
for f in json.load(open(f'{H}/finals_nba.json')):
    if not f['done']: continue
    fn = f"{H}/foulplay/nba/{f['id']}.json"
    if os.path.exists(fn): continue
    j = None
    for k in range(3):
        try: j = json.load(urllib.request.urlopen(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={f['id']}", timeout=40)); break
        except Exception: time.sleep(2)
    if not j: continue
    out = []
    for p in j.get('plays', []):
        tx = ((p.get('type') or {}).get('text') or ''); 
        if 'foul' not in tx.lower(): continue
        w = p.get('wallclock'); pa = p.get('participants') or []
        if not w or not pa: continue
        out.append([dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), p['period']['number'], float(p['clock'].get('value', 0)), (pa[0].get('athlete') or {}).get('id'), (p.get('team') or {}).get('id'), tx])
    json.dump(out, open(fn, 'w')); time.sleep(0.15)
print('done')

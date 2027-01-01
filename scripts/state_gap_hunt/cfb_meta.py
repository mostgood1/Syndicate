"""ESPN college football scoreboard meta (free): rank (<=25) and conference-game flag -> ~/hunt_1230/cfb_meta.json keyed by ESPN id. python cfb_meta.py"""
import os, json, time, urllib.request, datetime as dt
H = os.path.expanduser('~/hunt_1230'); fin = json.load(open(f'{H}/finals_ncaaf.json'))
days = sorted({f['start'][:10].replace('-', '') for f in fin}); out = {}
for d in days:
    j = None
    for k in range(3):
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?dates={d}&groups=80&limit=300', timeout=40)); break
        except Exception: time.sleep(2)
    for e in (j or {}).get('events', []):
        c = e['competitions'][0]
        out[e['id']] = dict(conf=bool(c.get('conferenceCompetition')), ranks=[(x.get('curatedRank') or {}).get('current', 99) for x in c['competitors']])
    time.sleep(0.2)
json.dump(out, open(f'{H}/cfb_meta.json', 'w')); print(len(out))

"""ESPN scoreboard finals for the state-gap hunt. python fetch_finals.py SPORT START END -> ~/hunt_1230/finals_SPORT.json"""
import json, sys, os, time, datetime as dt, urllib.request
sport, s, e = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3])
P = {'nba': ('basketball/nba', ''), 'ncaab': ('basketball/mens-college-basketball', '&groups=50'), 'wncaab': ('basketball/womens-college-basketball', '&groups=50'),
     'nhl': ('hockey/nhl', ''), 'nfl': ('football/nfl', ''), 'ncaaf': ('football/college-football', '&groups=80'),
     'soccer': ('soccer/' + (sys.argv[4] if len(sys.argv) > 4 else 'eng.1'), '')}[sport]
out = []; d = s
while d <= e:
    u = f'https://site.api.espn.com/apis/site/v2/sports/{P[0]}/scoreboard?dates={d:%Y%m%d}&limit=500{P[1]}'
    for k in range(3):
        try: j = json.load(urllib.request.urlopen(u, timeout=30)); break
        except Exception as ex: j = {}; time.sleep(2)
    for ev in j.get('events', []):
        c = ev['competitions'][0]; t = {x['homeAway']: x for x in c['competitors']}
        out.append({'id': ev['id'], 'start': ev['date'], 'done': bool(c['status']['type'].get('completed')), 'ot': c['status'].get('period'),
                    'h': t['home']['team'].get('displayName'), 'a': t['away']['team'].get('displayName'), 'hs': t['home'].get('score'), 'as': t['away'].get('score'),
                    'hl': [x.get('value') for x in t['home'].get('linescores', [])], 'al': [x.get('value') for x in t['away'].get('linescores', [])], 'cat': ev.get('season', {}).get('slug')})
    d += dt.timedelta(days=1)
json.dump(out, open(os.path.expanduser(f'~/hunt_1230/finals_{sport}{"_" + sys.argv[4] if len(sys.argv) > 4 else ""}.json'), 'w')); print(sport, len(out))

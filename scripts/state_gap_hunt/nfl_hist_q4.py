"""Free history check (no prices): NFL Q4 points after a lead of 17+ vs the game's own pace, from ESPN scoreboard linescores. python nfl_hist_q4.py [Y0 Y1]"""
import sys, os, json, time, urllib.request, datetime as dt, collections
import numpy as np, random
Y0, Y1 = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (2010, 2025)
H = os.path.expanduser('~/hunt_1230'); fn = f'{H}/nfl_hist_games.json'
games = json.load(open(fn)) if os.path.exists(fn) else {}
for y in range(Y0, Y1 + 1):
    for st, weeks in ((2, range(1, 19)), (3, range(1, 5))):
        for w in weeks:
            key = f'{y}-{st}-{w}'
            if key in games: continue
            j = None
            for k in range(3):
                try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={y}&seasontype={st}&week={w}&limit=100', timeout=40)); break
                except Exception: time.sleep(2)
            out = []
            for ev in (j or {}).get('events', []):
                c = ev['competitions'][0]
                if not c['status']['type'].get('completed'): continue
                t = {x['homeAway']: x for x in c['competitors']}
                hl = [l['value'] for l in t['home'].get('linescores', [])]; al = [l['value'] for l in t['away'].get('linescores', [])]
                if len(hl) >= 4 and len(al) >= 4: out.append(dict(id=ev['id'], hl=hl[:4], al=al[:4], ot=len(hl) > 4))
            games[key] = out; time.sleep(0.15)
    json.dump(games, open(fn, 'w'))
rows = []
for k, v in games.items():
    for g in v:
        h3, a3 = sum(g['hl'][:3]), sum(g['al'][:3]); lead = abs(h3 - a3); q4 = g['hl'][3] + g['al'][3]; pace = (h3 + a3) / 3
        rows.append((lead, q4, pace, k[:4]))
print('games', len(rows), 'seasons', len({r[3] for r in rows}))
random.seed(1)
def boot(x, n=1000):
    m = [np.mean(random.choices(x, k=len(x))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
for lab, f in (('lead 0-9', lambda r: r[0] <= 9), ('lead 10-16', lambda r: 10 <= r[0] <= 16), ('lead 17-23', lambda r: 17 <= r[0] <= 23), ('lead 24+', lambda r: r[0] >= 24), ('lead 17+', lambda r: r[0] >= 17)):
    g = [r for r in rows if f(r)]
    if len(g) < 10: continue
    diff = [r[1] - r[2] for r in g]; lo, hi = boot(diff)
    print(f'{lab:<11} games {len(g):4d}  Q4 points {np.mean([r[1] for r in g]):5.2f}  game-pace per quarter {np.mean([r[2] for r in g]):5.2f}  Q4 minus pace {np.mean(diff):+.2f} [{lo:+.2f}, {hi:+.2f}]')

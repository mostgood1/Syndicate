"""Free play-by-play -> trigger list for the women's blowout under, last full season. python wncaab_past_triggers.py 2025-11-03 2026-04-06
Trigger (upper bound: the 3.8 points/min pace condition needs the line, which is not free): first Q4 play with 2:00-6:00 left and lead >= 20, wallclock + 30 s. One snapshot per trigger: D = ceil((T+45)/300)*300 + 300."""
import sys, os, json, time, math, urllib.request, datetime as dt
d0, d1 = dt.date.fromisoformat(sys.argv[1]), dt.date.fromisoformat(sys.argv[2]); H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/past', exist_ok=True)
def get(u):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=40))
        except Exception: time.sleep(2)
games = []; d = d0
while d <= d1:
    j = get(f'https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard?dates={d:%Y%m%d}&groups=50&limit=300') or {}
    for ev in j.get('events', []):
        c = ev['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t = {x['homeAway']: x for x in c['competitors']}
        hl = [l['value'] for l in t['home'].get('linescores', [])]; al = [l['value'] for l in t['away'].get('linescores', [])]
        if len(hl) >= 4 and len(al) >= 4: games.append(dict(id=ev['id'], d=str(d), start=ev['date'], lead3=abs(sum(hl[:3]) - sum(al[:3]))))
    d += dt.timedelta(days=1); time.sleep(0.12)
print('completed games', len(games), flush=True)
cand = [g for g in games if g['lead3'] >= 14]; out = []
print('candidates (lead after Q3 >= 14)', len(cand), flush=True)
for n, g in enumerate(cand):
    i = g['id']; plays = []; page = 1
    while True:
        j = get(f'https://sports.core.api.espn.com/v2/sports/basketball/leagues/womens-college-basketball/events/{i}/competitions/{i}/plays?limit=1000&page={page}')
        if not j: break
        for it in j.get('items', []):
            w = it.get('wallclock')
            if not w or not it.get('period') or it['period']['number'] != 4 or it.get('homeScore') is None: continue
            plays.append((dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), float(it['clock'].get('value', 0)), abs(int(it['homeScore']) - int(it['awayScore']))))
        if page >= j.get('pageCount', 1): break
        page += 1
    plays.sort(); rec = dict(g, trig=None)
    for t, clk, lead in plays:
        if 120 <= clk <= 360 and lead >= 20: rec['trig'] = dict(T=t + 30, lead=lead, clk=clk); break
    out.append(rec); time.sleep(0.1)
    if n % 100 == 0: print(n, flush=True)
D = lambda T: math.ceil((T + 45) / 300) * 300 + 300
tr = [r for r in out if r['trig']]
band = lambda r: '20-29' if r['trig']['lead'] < 30 else '30+'
res = {}
for nm, f in (('all 20+', lambda r: True), ('20-29 only', lambda r: band(r) == '20-29'), ('30+ only', lambda r: band(r) == '30+')):
    sub = [r for r in tr if f(r)]; res[nm] = dict(games=len(sub), snapshots=len({D(r['trig']['T']) for r in sub}))
json.dump(dict(games=out, cost=res), open(f'{H}/past/wncaab_triggers_{d0.year}_{d1.year}.json', 'w'))
for nm, v in res.items(): print(f"{nm}: {v['games']} triggered games, {v['snapshots']} snapshots = {v['snapshots'] * 10:,} credits")

"""Free play-by-play -> trigger list for the past-season NFL blowout Q4 under proof. python nfl_past_triggers.py SEASON  -> ~/hunt_1230/past/nfl_triggers_SEASON.json
Triggers (all from ESPN free data, wallclock of the play + 30 s state lag = T): Q4 = first Q4 play with lead >= 17; E4 = first Q4 play with <= 300 s left and lead >= 17; C = first Q4 play with lead 10-16 (comparison set, only if the game never reached 17 in Q4... recorded separately).
Snapshot to buy for a trigger: the Odds API 'date' D = ceil((T + 45) / 300) * 300 + 300, which returns the latest stored snapshot at or before D, i.e. one with timestamp > D - 300 >= T + 45 (never earlier than 45 s after the trigger, never later than about 6 min)."""
import sys, os, json, time, math, urllib.request, datetime as dt
Y = int(sys.argv[1]); H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/past', exist_ok=True)
def get(u):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=40))
        except Exception: time.sleep(2)
games = []
for st, weeks in ((2, range(1, 19)), (3, range(1, 5))):
    for w in weeks:
        j = get(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={Y}&seasontype={st}&week={w}&limit=100') or {}
        for ev in j.get('events', []):
            c = ev['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t = {x['homeAway']: x for x in c['competitors']}
            hl = [l['value'] for l in t['home'].get('linescores', [])]; al = [l['value'] for l in t['away'].get('linescores', [])]
            if len(hl) < 4 or len(al) < 4: continue
            games.append(dict(id=ev['id'], home=t['home']['team']['displayName'], away=t['away']['team']['displayName'], start=ev['date'], lead3=abs(sum(hl[:3]) - sum(al[:3]))))
        time.sleep(0.15)
print('completed games', len(games))
out = []
for g in games:
    if g['lead3'] < 10: continue          # a game 10+ down... a 17+ lead inside Q4 needs a start of at least about 10 (a 7-point swing in one quarter is rare)
    i = g['id']; plays = []; page = 1
    while True:
        j = get(f'https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{i}/competitions/{i}/plays?limit=1000&page={page}')
        if not j: break
        for it in j.get('items', []):
            w = it.get('wallclock')
            if not w or not it.get('period') or it['period']['number'] != 4 or it.get('homeScore') is None: continue
            plays.append((dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), float(it['clock'].get('value', 0)), abs(int(it['homeScore']) - int(it['awayScore']))))
        if page >= j.get('pageCount', 1): break
        page += 1
    plays.sort(); rec = dict(g, Q4=None, E4=None, C=None)
    for t, clk, lead in plays:
        if lead >= 17 and rec['Q4'] is None: rec['Q4'] = dict(T=t + 30, lead=lead, clk=clk)
        if lead >= 17 and clk <= 300 and rec['E4'] is None: rec['E4'] = dict(T=t + 30, lead=lead, clk=clk)
        if 10 <= lead <= 16 and rec['C'] is None: rec['C'] = dict(T=t + 30, lead=lead, clk=clk)
    out.append(rec); time.sleep(0.15)
D = lambda T: math.ceil((T + 45) / 300) * 300 + 300
slots = {k: sorted({D(r[k]['T']) for r in out if r[k]}) for k in ('Q4', 'E4', 'C')}
allm = sorted(set(slots['Q4']) | set(slots['E4'])); allc = sorted(set(allm) | set(slots['C']))
res = dict(season=Y, games=out, snapshot_dates_main=allm, snapshot_dates_with_comparison=allc)
json.dump(res, open(f'{H}/past/nfl_triggers_{Y}.json', 'w'))
n = lambda k: sum(1 for r in out if r[k])
print(f"season {Y}: candidates (lead after Q3 >= 10) {len(out)}; triggered Q4 17+ {n('Q4')}, E4 {n('E4')}, comparison 10-16 {n('C')}")
print(f"snapshots: main rule (Q4 and E4 triggers) {len(allm)} = {len(allm) * 10:,} credits; with the 10-16 comparison set {len(allc)} = {len(allc) * 10:,} credits")

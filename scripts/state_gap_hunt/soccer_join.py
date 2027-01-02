"""Soccer state from ESPN keyEvents wallclock -> ~/hunt_1230/soccer/ledger_pbp.tsv (+ finals_soccer.json). python soccer_join.py
Minute = since the wallclock of kickoff (period 1) / second-half start (period 2); score = goals counted from scoringPlay key events by team id. State at t uses events with wallclock <= t - 30 s."""
import sys, os, json, re, difflib, collections, bisect, time, datetime as dt, urllib.request
from concurrent.futures import ThreadPoolExecutor
H = os.path.expanduser('~/hunt_1230'); DELAY = 30; STEP = 30
LEAGUES = 'eng.1 eng.2 eng.3 eng.4 esp.1 esp.2 ger.1 ger.2 ita.1 ita.2 fra.1 fra.2 ned.1 por.1 bel.1 usa.1 mex.1 tur.1 sco.1 arg.1 bra.1 aut.1 sui.1 gre.1 den.1 nor.1 swe.1 uefa.champions uefa.europa uefa.europa.conf eng.fa eng.league_cup'.split()
def get(u):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=40))
        except Exception: time.sleep(2)
def norm(s):
    s = (s or '').lower().replace('&', ' and ').replace('-', ' ').replace('.', ' ').replace("'", '')
    for a, b in ((r'\bfc\b|\bcf\b|\bsc\b|\bafc\b|\bthe\b|\bkv\b|\bksv\b|\bsv\b', ''),): s = re.sub(a, b, s)
    return re.sub(r'[^a-z0-9]', '', s)
ev = {}
for l in open(f'{H}/soccer/ledger.tsv'):
    p = l.split('\t'); ev.setdefault(p[2], (p[0], p[3], p[4], float(p[1])))
d0 = dt.date.fromisoformat(min(v[0] for v in ev.values())) - dt.timedelta(days=1); d1 = dt.date.fromisoformat(max(v[0] for v in ev.values())) + dt.timedelta(days=1)
jobs = [(lg, d0 + dt.timedelta(days=i)) for lg in LEAGUES for i in range((d1 - d0).days + 1)]
def sb(job):
    lg, d = job
    j = get(f'https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard?dates={d:%Y%m%d}&limit=300') or {}
    out = []
    for e in j.get('events', []):
        c = e['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t = {x['homeAway']: x for x in c['competitors']}
        out.append({'lg': lg, 'id': e['id'], 'start': e['date'], 'h': t['home']['team']['displayName'], 'a': t['away']['team']['displayName'], 'hid': t['home']['team']['id'], 'aid': t['away']['team']['id'], 'hs': int(float(t['home']['score'])), 'as': int(float(t['away']['score']))})
    return out
fin = collections.defaultdict(list); n = 0
for r in ThreadPoolExecutor(8).map(sb, jobs):
    for f in r: fin[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f)); n += 1
json.dump([dict(id=f['id'], start=f['start'], done=True, ot=None, h=f['h'], a=f['a'], hs=f['hs'], **{'as': f['as']}) for l in fin.values() for _, f in l], open(f'{H}/finals_soccer.json', 'w'))
print('scoreboard games', n, flush=True)
def match(h, a, t0):
    c = list(fin.get((norm(h), norm(a)), []))
    if not c:
        for (fh, fa), lst in fin.items():
            if difflib.SequenceMatcher(None, fh, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa, norm(a)).ratio() >= .8: c += lst
    c = [x for x in c if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
os.makedirs(f'{H}/pbp/soccer', exist_ok=True)
def keyev(f):
    fn = f"{H}/pbp/soccer/{f['id']}.json"
    if os.path.exists(fn): return json.load(open(fn))
    j = get(f"https://site.api.espn.com/apis/site/v2/sports/soccer/{f['lg']}/summary?event={f['id']}") or {}
    out = [[(k.get('wallclock') or ''), (k.get('period') or {}).get('number'), (k.get('type') or {}).get('type', ''), bool(k.get('scoringPlay')), (k.get('team') or {}).get('id'), (k.get('type') or {}).get('text', '')] for k in j.get('keyEvents', [])]
    json.dump(out, open(fn, 'w')); return out
def work(item):
    e, (d, h, a, t0) = item; m = match(h, a, t0)
    return e, m, (keyev(m) if m else None)
res = list(ThreadPoolExecutor(6).map(work, ev.items()))
W = open(f'{H}/soccer/ledger_pbp.tsv', 'w'); nok = nbad = nmiss = 0
T = lambda w: dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp()
for e, m, ke in res:
    d, h, a, t0 = ev[e]
    if not m or not ke: nmiss += 1; continue
    k1 = [T(k[0]) for k in ke if k[0] and k[1] == 1]; k2 = [T(k[0]) for k in ke if k[0] and k[1] == 2]
    if not k1: nmiss += 1; continue
    kick1 = min(k1); kick2 = min(k2) if k2 else kick1 + 62 * 60
    goals = sorted((T(k[0]), 1 if str(k[4]) == m['hid'] else 0 if str(k[4]) == m['aid'] else -1) for k in ke if k[3] and k[0] and k[1] in (1, 2))
    if sum(1 for g in goals if g[1] == -1) or len(goals) != m['hs'] + m['as']: nbad += 1; continue
    gh = [g[0] for g in goals if g[1] == 1]; ga = [g[0] for g in goals if g[1] == 0]
    if len(gh) != m['hs'] or len(ga) != m['as']: nbad += 1; continue
    nok += 1; t = kick1 + DELAY; end = kick2 + 50 * 60
    while t <= end:
        ts = t - DELAY
        if ts < kick2: per, el = 1, ts - kick1
        else: per, el = 2, ts - kick2
        if per == 1 and el > 50 * 60: t += STEP; continue   # halftime
        if per == 2 and ts < kick2: t += STEP; continue
        hs = bisect.bisect_right(gh, ts); as_ = bisect.bisect_right(ga, ts)
        W.write('\t'.join(str(x) for x in (d, f'{t:.1f}', e, h, a, 'live', per, int(max(0, 2700 - el)), hs, as_, '', '', f'{ts:.1f}')) + '\n')
        t += STEP
print('soccer events', len(ev), 'joined ok', nok, 'goal-count or final mismatch', nbad, 'no match/events', nmiss)

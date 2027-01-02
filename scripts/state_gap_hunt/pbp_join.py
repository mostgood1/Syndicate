"""Build ~/hunt_1230/SPORT/ledger_pbp.tsv (ledger.tsv format) from ESPN core-API play-by-play wallclock. python pbp_join.py SPORT
State at grid time t = latest play with wallclock <= t - DELAY (30 s), so a rule never sees a play before a book could react."""
import sys, os, json, re, difflib, collections, datetime as dt, urllib.request, time
from concurrent.futures import ThreadPoolExecutor
sport = sys.argv[1]; H = os.path.expanduser('~/hunt_1230'); DELAY = 30; STEP = 30
LG = {'nba': 'basketball/leagues/nba', 'ncaab': 'basketball/leagues/mens-college-basketball', 'wncaab': 'basketball/leagues/womens-college-basketball', 'nhl': 'hockey/leagues/nhl', 'nfl': 'football/leagues/nfl', 'ncaaf': 'football/leagues/college-football'}[sport]
os.makedirs(f'{H}/pbp/{sport}', exist_ok=True)
def norm(s):
    s = (s or '').lower().replace('&', ' and ').replace('-', ' ').replace('.', ' ').replace("'", '')
    s = re.sub(r'\bstate\b', 'st', s); s = re.sub(r'\bsaint\b', 'st', s); s = re.sub(r'\bmount\b', 'mt', s); s = re.sub(r'\buniversity\b|\bthe\b', '', s)
    return re.sub(r'[^a-z0-9]', '', s)
fin = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_{sport}.json')):
    if f['done']: fin[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f))
ev = {}
for l in open(f'{H}/{sport}/ledger.tsv'):
    p = l.split('\t'); ev.setdefault(p[2], (p[0], p[3], p[4], float(p[1])))
def match(h, a, t0):
    c = list(fin.get((norm(h), norm(a)), []))
    if not c:
        for (fh, fa), lst in fin.items():
            if difflib.SequenceMatcher(None, fh, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa, norm(a)).ratio() >= .8: c += lst
    c = [x for x in c if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else None
def plays(i):
    fn = f'{H}/pbp/{sport}/{i}.json'
    if os.path.exists(fn): return json.load(open(fn))
    out = []; page = 1
    while True:
        u = f'https://sports.core.api.espn.com/v2/sports/{LG}/events/{i}/competitions/{i}/plays?limit=1000&page={page}'
        for k in range(3):
            try: j = json.load(urllib.request.urlopen(u, timeout=40)); break
            except Exception: j = None; time.sleep(2)
        if not j: break
        for it in j.get('items', []):
            w = it.get('wallclock')
            if not w or not it.get('period') or 'clock' not in it: continue
            out.append([dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), it['period']['number'], float(it['clock'].get('value', 0)), it.get('homeScore'), it.get('awayScore')])
        if page >= j.get('pageCount', 1): break
        page += 1
    out.sort(); json.dump(out, open(fn, 'w')); return out
def work(item):
    e, (d, h, a, t0) = item
    m = match(h, a, t0)
    if not m: return e, None, None
    return e, m, plays(m['id'])
res = list(ThreadPoolExecutor(6).map(work, ev.items()))
W = open(f'{H}/{sport}/ledger_pbp.tsv', 'w'); nok = nbad = nmiss = 0
for e, m, pl in res:
    d, h, a, t0 = ev[e]
    if not m or not pl: nmiss += 1; continue
    last = pl[-1]
    if last[3] is None or int(last[3]) + int(last[4]) != int(float(m['hs'])) + int(float(m['as'])): nbad += 1; continue
    nok += 1; ts = [p[0] for p in pl]; import bisect
    t = pl[0][0] + DELAY
    while t <= pl[-1][0] + 120:
        i = bisect.bisect_right(ts, t - DELAY) - 1
        if i >= 0:
            p = pl[i]
            if p[3] is not None: W.write('\t'.join(str(x) for x in (d, f'{t:.1f}', e, h, a, 'live', p[1], int(p[2]), p[3], p[4], '', '', f'{t - DELAY:.1f}')) + '\n')
        t += STEP
print(sport, 'events', len(ev), 'joined ok', nok, 'final mismatch', nbad, 'no match/plays', nmiss)

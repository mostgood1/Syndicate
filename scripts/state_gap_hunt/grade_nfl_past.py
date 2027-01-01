"""Grade the 2025 past-season NFL big-lead Q4 under EXACTLY as written in prereg_2027-01-01_nfl_past_season_proof.md. python grade_nfl_past.py SEASON [SNAPDIR]
SNAPDIR default: fetched one file per call over `ssh syndicate-ro` from production's data/reports/intelligence/nfl_past_SEASON into ~/hunt_1230/past/snap_SEASON (cached).
Prints: data cleanliness (criteria 1-4), then the returns for Q4 / E4 / 10-16 comparison at the median-line book, each book, Fanatics, and the subset with a snapshot within 3 minutes."""
import sys, os, re, json, gzip, math, random, subprocess, statistics, urllib.request, datetime as dt, collections
import numpy as np
SEASON = int(sys.argv[1]); H = os.path.expanduser('~/hunt_1230')
SD = sys.argv[2] if len(sys.argv) > 2 else f'{H}/past/snap_{SEASON}'; os.makedirs(SD, exist_ok=True)
FLEET = f'/home/mostgood/syndicate-prod/data/reports/intelligence/nfl_past_{SEASON}'
TR = json.load(open(f'{H}/past/nfl_triggers_{SEASON}.json'))
norm = lambda s: re.sub(r'[^a-z0-9]', '', (s or '').lower())
def parse(s): return dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
def load_snap(D):
    fn = f'{SD}/snap_{D}.json.gz'
    if not os.path.exists(fn):
        p = subprocess.run(['ssh', 'syndicate-ro', f'cat {FLEET}/snap_{D}.json.gz'], capture_output=True)
        if p.returncode != 0 or not p.stdout: return None
        open(fn, 'wb').write(p.stdout)
    try: return json.load(gzip.open(fn, 'rt'))
    except Exception: return None
# finals from the free scoreboard (total points incl. overtime)
fin = {}
for st, weeks in ((2, range(1, 19)), (3, range(1, 5))):
    for w in weeks:
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates={SEASON}&seasontype={st}&week={w}&limit=100', timeout=40))
        except Exception: continue
        for e in j.get('events', []):
            c = e['competitions'][0]
            if c['status']['type'].get('completed'): fin[e['id']] = sum(int(float(x['score'])) for x in c['competitors'])
rows = collections.defaultdict(list); cover = collections.Counter(); delays = []; nbooks = []; fan = 0; usable_n = 0; trig_n = 0; below = []
EXH = lambda g: len(g['home'].split()) < 2 or len(g['away'].split()) < 2 or g['home'] in ('AFC', 'NFC') or g['away'] in ('AFC', 'NFC')   # Pro Bowl / all-star: not a franchise game
excluded = [g['id'] for g in TR['games'] if EXH(g)]
if excluded: print('EXCLUDED exhibition games (Pro Bowl style):', excluded)
for g in TR['games']:
    if g['id'] not in fin or EXH(g): continue
    for key in ('Q4', 'E4', 'C'):
        r = g.get(key)
        if not r: continue
        if key == 'Q4': trig_n += 1
        D = math.ceil((r['T'] + 45) / 300) * 300 + 300
        s = load_snap(D)
        if not s or not s.get('data'): cover[key + '_nosnap'] += 1; continue
        ts = parse(s['timestamp'])
        if not (r['T'] + 45 <= ts <= r['T'] + 420): cover[key + '_timing'] += 1; continue
        ev = next((x for x in s['data'] if norm(x['home_team']) == norm(g['home']) and norm(x['away_team']) == norm(g['away'])), None)
        if not ev: cover[key + '_nogame'] += 1; continue
        ko = parse(ev['commence_time']); lines = {}
        for b in ev['bookmakers']:
            for m in b['markets']:
                if m['key'] != 'totals': continue
                lu = parse(m.get('last_update') or b['last_update'])
                if lu < ko or ts - lu > 600: continue
                u = next((o for o in m['outcomes'] if o['name'] == 'Under'), None)
                if u: lines[b['key']] = (float(u['point']), int(u['price']))
        if len(lines) < 4: cover[key + '_under4books'] += 1; continue
        cover[key + '_usable'] += 1
        if key == 'Q4':
            usable_n += 1; delays.append(ts - r['T']); nbooks.append(len(lines)); fan += 'fanatics' in lines
        tot = fin[g['id']]; med = statistics.median(v[0] for v in lines.values())
        def ret(line, price): return 0.0 if tot == line else ((price / 100 if price > 0 else 100 / -price) if tot < line else -1.0)
        bk = min(lines, key=lambda b: (abs(lines[b][0] - med), -(lines[b][1] / 100 if lines[b][1] > 0 else 100 / -lines[b][1])))
        band = '17-23' if 17 <= r['lead'] <= 23 else '24+' if r['lead'] >= 24 else '10-16'
        rows[(key, 'median')].append((g['id'], ret(*lines[bk]), ts - r['T'], band, med, len(lines), tot))
        for b, (l, p) in lines.items(): rows[(key, b)].append((g['id'], ret(l, p), ts - r['T'], band))
random.seed(1)
def boot(x, n=2000):
    m = [np.mean(random.choices(x, k=len(x))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
print(f'CLEANLINESS  triggered Q4 games {trig_n}; usable {usable_n} = {usable_n / max(trig_n, 1):.0%} (need 80%); coverage counters {dict(cover)}')
if nbooks: print(f'  median books in usable games {statistics.median(nbooks)} (need 6); Fanatics listed in {fan}/{usable_n} = {fan / max(usable_n, 1):.0%} (need 50%); median delay trigger->snapshot {statistics.median(delays):.0f} s, share within 180 s {np.mean([d <= 180 for d in delays]):.0%}')
def show(label, v):
    if len(v) < 5: print(f'  {label:<34} games {len(v)}'); return
    g = [x[1] for x in v]; lo, hi = boot(g); print(f'  {label:<34} games {len(g):3d} win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')
for key, nm in (('Q4', 'Q4 17+ first trigger'), ('E4', 'last 5 min, 17+'), ('C', '10-16 comparison')):
    print(f'{nm}')
    v = rows.get((key, 'median'), []); show('median-line book, all', v)
    show('  within 180 s of the trigger', [x for x in v if x[2] <= 180])
    for band in ('17-23', '24+', '10-16'):
        vb = [x for x in v if x[3] == band]
        if vb: show(f'  band {band}', vb)
    for b in sorted({k[1] for k in rows if k[0] == key and k[1] != 'median'}):
        vb = rows[(key, b)]
        if len(vb) >= 20 or b == 'fanatics': show(f'  book {b}', vb)

if os.environ.get('DUMP'): json.dump({f'{k[0]}|{k[1]}': v for k, v in rows.items()}, open(os.environ['DUMP'], 'w'))

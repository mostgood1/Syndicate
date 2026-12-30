"""NBA timelines for batch 3 -> ~/hunt_1230/nba3_tl.json: event -> {final, plays[[t, per, clock_s, hs, as, athlete_id, pts]], names{id: name}, final_pts{name: pts}} from ESPN site summary (read-only)."""
import os, json, re, difflib, collections, datetime as dt, urllib.request, time
from concurrent.futures import ThreadPoolExecutor
H = os.path.expanduser('~/hunt_1230')
def norm(s):
    s = (s or '').lower().replace('&', ' and ').replace('-', ' ').replace('.', ' ').replace("'", '')
    s = re.sub(r'\bstate\b', 'st', s); return re.sub(r'[^a-z0-9]', '', s)
fin = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_nba.json')):
    if f['done']: fin[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f))
ev = {}
for l in open(f'{H}/nba/ledger.tsv'):
    p = l.split('\t'); ev.setdefault(p[2], (p[0], p[3], p[4], float(p[1])))
os.makedirs(f'{H}/pbp/nbasum', exist_ok=True)
def get(i):
    fn = f'{H}/pbp/nbasum/{i}.json'
    if os.path.exists(fn): return json.load(open(fn))
    for k in range(3):
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={i}', timeout=40)); break
        except Exception: j = None; time.sleep(2)
    if not j: return None
    clk = lambda c: (lambda m, s: int(m) * 60 + float(s))(*(c.split(':') if ':' in c else ('0', c)))
    plays = []
    for p in j.get('plays', []):
        w = p.get('wallclock')
        if not w or p.get('homeScore') is None or not p.get('period'): continue
        plays.append([dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), p['period']['number'], clk(p['clock']['displayValue']), p['homeScore'], p['awayScore'],
                      (p.get('participants') or [{}])[0].get('athlete', {}).get('id') if p.get('scoringPlay') else None, p.get('scoreValue') if p.get('scoringPlay') else 0])
    plays.sort(key=lambda x: x[0]); names = {}; fp = {}
    for team in j.get('boxscore', {}).get('players', []):
        for st in team.get('statistics', []):
            idx = st['names'].index('PTS') if 'PTS' in st['names'] else None
            for a in st['athletes']:
                names[a['athlete']['id']] = a['athlete']['displayName']
                if idx is not None and a.get('stats') and a['stats'][idx] not in ('', '--'): fp[a['athlete']['displayName']] = int(a['stats'][idx])
    out = dict(plays=plays, names=names, final_pts=fp); json.dump(out, open(fn, 'w')); return out
def work(item):
    e, (d, h, a, t0) = item
    c = list(fin.get((norm(h), norm(a)), []))
    if not c:
        for (fh, fa), lst in fin.items():
            if difflib.SequenceMatcher(None, fh, norm(h)).ratio() >= .8 and difflib.SequenceMatcher(None, fa, norm(a)).ratio() >= .8: c += lst
    c = [x for x in c if abs(x[0] - t0) < 86400]
    if not c: return e, None
    f = min(c, key=lambda x: abs(x[0] - t0))[1]; g = get(f['id'])
    return e, (dict(g, final=[int(float(f['hs'])), int(float(f['as']))], d=d) if g else None)
res = {e: g for e, g in ThreadPoolExecutor(6).map(work, ev.items()) if g and len(g['plays']) > 100}
json.dump(res, open(f'{H}/nba3_tl.json', 'w')); print('events', len(ev), 'with timeline', len(res))

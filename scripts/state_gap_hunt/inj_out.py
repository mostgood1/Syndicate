"""NBA: a regular is first marked OUT within 6 h of tip (captured_at, never ESPN's printed time) -> remaining teammates' OVER on points/rebounds/assists at captured_at+45 s.
python inj_out.py gaps|counts|earlier|later. Regular = from the team's games BEFORE that day: >=5 prior games, avg minutes >=24, started >=60%. Split 12-08."""
import sys, os, json, gzip, random, collections, datetime as dt, bisect
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from props_common import *
MODE = sys.argv[1]; SPL = '2026-12-08'
inj = [json.loads(l) for l in gzip.open(f'{H}/inj_all.jsonl.gz', 'rt') if l.strip()]
TS = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
if MODE == 'gaps':
    byd = collections.Counter(r['captured_at'][:10] for r in inj); days = sorted(byd)
    d = dt.date.fromisoformat(days[0]); miss = []
    while d <= dt.date.fromisoformat(days[-1]):
        if str(d) not in byd: miss.append(str(d))
        d += dt.timedelta(days=1)
    print('first', days[0], 'last', days[-1], 'days with rows', len(days), 'days with no rows', miss)
    ts = sorted(TS(r['captured_at']) for r in inj); gaps = sorted(((b - a) / 3600, dt.datetime.fromtimestamp(a, dt.timezone.utc).strftime('%m-%d %H:%M')) for a, b in zip(ts, ts[1:]))[-8:]
    print('longest gaps between rows (h, from):', gaps)
    print('rows per day median', sorted(byd.values())[len(byd) // 2]); sys.exit()
# season box scores per game
games = sorted([(dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f) for f in fin], key=lambda x: x[0])
team_games = collections.defaultdict(list)
for t, f in games:
    bn = f"{H}/box/nba/{f['id']}.json"
    if not os.path.exists(bn): continue
    team_games[f['h']].append((t, f, 'home')); team_games[f['a']].append((t, f, 'away'))
BX = {}
def box(f):
    if f['id'] not in BX: BX[f['id']] = json.load(open(f"{H}/box/nba/{f['id']}.json"))
    return BX[f['id']]
def is_regular(team, aid, t):
    mins = []; st = 0; lastplayed = False
    for tt, f, side in team_games[team]:
        if tt >= t - 12 * 3600: break
        b = box(f); p = [x for x in b['players'] if norm(x['name']) == aid and not x.get('dnp') and x['min'] not in ('', None)]
        lastplayed = bool(p) and float(p[0]['min']) >= 10
        if p: mins.append(float(p[0]['min'])); st += 1 if p[0]['starter'] else 0
    return len(mins) >= 5 and np.mean(mins) >= 24 and st / len(mins) >= .6 and lastplayed
sp, pr, meta = load()
# index props by event
pe = collections.defaultdict(list)
for (e, mk, pl), b in pr.items(): pe[e].append((mk, pl, b))
ev_by_game = {}
for e, (h, a, cm) in meta.items():
    f = find_final(h, a, cm)
    if f: ev_by_game[f['id']] = (e, cm, f)
trig = {}; DBG = collections.Counter()
for r in inj:
    if r.get('event') not in ('new', 'changed') or r.get('status') != 'Out': continue
    DBG['out'] += 1
    c = TS(r['captured_at'])
    cand = [(t, f, side) for t, f, side in team_games.get(r['team'], []) if c < t <= c + 6 * 3600]
    if not cand: continue
    DBG['cand'] += 1
    t, f, side = cand[0]
    k = (f['id'], r['team'])
    if k in trig and trig[k]['c'] <= c: continue
    if not is_regular(r['team'], norm(r['athlete']), t): continue
    DBG['regular'] += 1
    trig[k] = dict(c=c, aid=norm(r['athlete']), f=f, side=side, t=t)
print(dict(DBG)); print('first-Out regulars within 6 h before tip:', len(trig), 'team-games;', len({k[0] for k in trig}), 'games')
rows = []
for (gid, team), tg in trig.items():
    if gid not in ev_by_game: continue
    e, cm, f = ev_by_game[gid]; T = tg['c'] + 45
    if T >= cm: continue
    b = box(f); out_p = [x for x in b['players'] if norm(x['name']) == tg['aid']]
    d = dt.datetime.fromtimestamp(cm, dt.timezone.utc).strftime('%Y-%m-%d')
    myids = {x['id']: x for x in b['players'] if x['team'] == (b['home'] if tg['side'] == 'home' else [t for t in {x['team'] for x in b['players']} if t != b['home']][0])}
    byname = {norm(x['name']): x for x in myids.values()}
    for mk in ('player_points', 'player_rebounds', 'player_assists'):
        best = None
        for m2, pl, books in pe[e]:
            if m2 != mk or pl not in byname or pl == tg['aid']: continue
            ov = {bk: confirmed(e, bk, sorted(v), T) for (bk, s), v in books.items() if s == 'over'}; ov = {k: v for k, v in ov.items() if v}
            if len(ov) < 3: continue
            med = float(np.median([v[0] for v in ov.values()]))
            if best is None or med > best[0]: best = (med, pl, ov)
        if not best: continue
        p = byname[best[1]]; val = {'player_points': p['pts'], 'player_rebounds': p['reb'], 'player_assists': p['ast']}[mk]
        rows.append(dict(e=e, gid=gid, d=d, mk=mk, med=best[0], ov=best[2], val=None if p.get('dnp') or val in ('', None) else float(val), outplayed=not (out_p and out_p[0].get('dnp'))))
if MODE == 'counts':
    for lab, fn in (('earlier', lambda r: r['d'] < SPL), ('later', lambda r: r['d'] >= SPL)):
        for mk in ('player_points', 'player_rebounds', 'player_assists'):
            s = [r for r in rows if fn(r) and r['mk'] == mk]; print(f'{lab:<8} {mk:<16} games {len({r["gid"] for r in s}):3d} priced over quotes {sum(len(r["ov"]) for r in s)}')
    sys.exit()
random.seed(1)
def boot(x, n=1000):
    m = [np.mean(random.choices(x, k=len(x))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
def profit(p): return p / 100 if p > 0 else 100 / -p
print(MODE.upper())
for mk in ('player_points', 'player_rebounds', 'player_assists'):
    s = [r for r in rows if ((r['d'] < SPL) == (MODE == 'earlier')) and r['mk'] == mk and r['val'] is not None]; g = []; fa = []
    for r in s:
        bk = min(r['ov'], key=lambda b: (abs(r['ov'][b][0] - r['med']), -profit(r['ov'][b][1]))); line, price = r['ov'][bk]
        g.append(0.0 if r['val'] == line else (profit(price) if r['val'] > line else -1.0))
        if 'fanatics' in r['ov']: l2, p2 = r['ov']['fanatics']; fa.append(0.0 if r['val'] == l2 else (profit(p2) if r['val'] > l2 else -1.0))
    if len(g) < 5: print(mk, len(g)); continue
    lo, hi = boot(g); t = f'{mk:<16} games {len(g):3d} win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    if len(fa) >= 5: lo2, hi2 = boot(fa); t += f' | Fanatics {len(fa)} {np.mean(fa):+.3f} [{lo2:+.3f}, {hi2:+.3f}]'
    print(t)

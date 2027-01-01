"""Round 5 F6: NBA pregame, road team on the second night of a back-to-back -> game total under at the median book, priced at the quote standing 60 min before start (+45 s).
Control: the same under for all other games. python analyze6.py [--holdout]. Needs extract_pre.py output."""
import sys, os, json, re, bisect, collections, datetime as dt, random, difflib
import numpy as np
HOLD = '--holdout' in sys.argv; H = os.path.expanduser('~/hunt_1230'); SPLIT = '2026-12-15'
US = {'fanatics', 'draftkings', 'fanduel', 'betmgm', 'betrivers', 'caesars', 'williamhill_us', 'espnbet', 'hardrockbet', 'bet365'}
def norm(s): return re.sub(r'[^a-z0-9]', '', (s or '').lower())
fin = json.load(open(f'{H}/finals_nba.json'))
games = [(dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), norm(f['h']), norm(f['a']), int(float(f['hs'])) + int(float(f['as'])), f) for f in fin if f['done'] and f['hs'] not in (None, '') and f.get('cat', 'regular-season') == 'regular-season']
last = collections.defaultdict(list)
for t, h, a, tot, f in games: last[h].append(t); last[a].append(t)
for v in last.values(): v.sort()
def b2b(team, t):
    v = last[team]; i = bisect.bisect_left(v, t) - 1
    return i >= 0 and 16 * 3600 <= t - v[i] <= 40 * 3600
idx = {}
for t, h, a, tot, f in games: idx[(h, a, int(t // 3600))] = (t, tot)
Q = collections.defaultdict(lambda: collections.defaultdict(list))   # event -> (book, sel) -> [(captured, bu, line, price)]
meta = {}
for l in open(f'{H}/nba/pre_totals.tsv'):
    c, bu, e, h, a, cm, bk, sel, line, price = l.rstrip('\n').split('\t')
    if line in ('', 'nan') or bk not in US: continue
    Q[e][(bk, sel)].append((float(c), float(bu) if bu else float(c), float(line), int(float(price)))); meta[e] = (norm(h), norm(a), float(cm))
def profit(p): return p / 100 if p > 0 else 100 / -p
def boot(rs, n=1000):
    if len(rs) < 5: return (float('nan'),) * 2
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
random.seed(1); out = []; ne = 0
for e, (h, a, cm) in meta.items():
    g = [x for x in games if x[1] == h and x[2] == a and abs(x[0] - cm) < 6 * 3600]
    if not g: continue
    t0, tot = g[0][0], g[0][3]; d = dt.datetime.fromtimestamp(t0, dt.timezone.utc).strftime('%Y-%m-%d')
    if (d < SPLIT) == HOLD: continue
    T = cm - 3600 + 45   # poll 45 s after the 60-minutes-before trigger
    res = {}
    for (bk, sel), v in Q[e].items():
        if sel != 'under': continue
        i = bisect.bisect_right(v, (T, 1e18, 0, 0)) - 1
        if i < 0: continue
        c, bu, line, price = v[i]
        if os.environ.get("FRESH") and T - bu > float(os.environ["FRESH"]): continue   # default: change-only log, so the latest quote inside the 90-min window is taken as standing
        res[bk] = (line, price)
    if len(res) < 4: continue
    meds = float(np.median([x[0] for x in res.values()]))
    bk = min(res, key=lambda b: (abs(res[b][0] - meds), -profit(res[b][1]))); line, price = res[bk]
    r = 0.0 if tot == line else (profit(price) if tot < line else -1.0)
    road_b2b = b2b(a, t0); home_b2b = b2b(h, t0)
    out.append(dict(e=e, d=d, ret=r, road=road_b2b, home=home_b2b, fan=None if 'fanatics' not in res else (0.0 if tot == res['fanatics'][0] else (profit(res['fanatics'][1]) if tot < res['fanatics'][0] else -1.0))))
print(f'--- NBA pregame {"HELD-OUT" if HOLD else "TRAIN"}; games with >=4 fresh books at 60 min: {len(out)}')
for nm, f in (('F6 road team on back-to-back, under', lambda b: b['road']), ('control: neither team on back-to-back, under', lambda b: not b['road'] and not b['home']), ('all games under', lambda b: True)):
    g = [b['ret'] for b in out if f(b)]
    if len(g) < 3: print(nm, len(g)); continue
    lo, hi = boot(g); print(f'{nm:<48} games {len(g):4d} win {np.mean([r > 0 for r in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')
g = [b['fan'] for b in out if b['road'] and b['fan'] is not None]
if len(g) >= 3: lo, hi = boot(g); print(f'F6 Fanatics own quote games {len(g)} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]')

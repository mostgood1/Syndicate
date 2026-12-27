"""Batch 3 test D: NBA alternate over rungs at DraftKings/Fanatics, hit rate and return by price band.  python ... WORKDIR"""
import sys, os, json, glob, csv, re, unicodedata, collections, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import college_exec as C, numpy as np
W = sys.argv[1]
def nm(s): s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower(); s = re.sub(r"[^a-z ]", '', s.replace('-', ' ')); return ' '.join(x for x in s.split() if x not in ('jr', 'sr', 'ii', 'iii', 'iv'))
box = {}
for f in glob.glob(os.path.expanduser('~/espn_nba_box/box_2026-1*.csv')):
    d = f[-14:-4]
    if d > '2026-12-10': continue
    for r in csv.DictReader(open(f)): box[(d, nm(r['player_name']))] = r
P = {'points': 'pts', 'rebounds': 'reb', 'assists': 'ast', 'threes': 'threes', 'steals': 'stl', 'blocks': 'blk'}
best = {}; seen = collections.Counter()
for l in open(W + '/alt.jsonl'):
    d, e, b, m, p, ln, at, px, ct, h, a = json.loads(l); k = (e, m, p, ln); v = C.dec(float(px))
    if k not in best or v > best[k][0]: best[k] = (v, ct, b, at)
rows = []; miss = collections.Counter()
for (e, m, p, ln), (v, ct, b, at) in best.items():
    d = (dt.datetime.fromisoformat(ct.replace('Z', '+00:00')) - dt.timedelta(hours=5)).date().isoformat(); r = box.get((d, nm(p)))
    if r is None: miss['no_box'] += 1; continue
    if r['dnp'] == '1' or not float(r['min'] or 0): miss['dnp'] += 1; continue
    x = sum(float(r[P[q]]) for q in m.replace('player_', '').split('_'))
    if x == ln: continue
    rows.append((e, m, p, ln, v, x > ln, b, d))
print('rungs', len(rows), 'games', len({r[0] for r in rows}), dict(miss))
B = ((0, .2), (.2, .4), (.4, .6), (.6, .75), (.75, .85), (.85, .92), (.92, 1))
def show(n, v):
    if len(v) < 50: return
    q = C.boot([(r[0], (r[4] if r[5] else 0) - 1) for r in v]); print(f'{n:44s} {len(v):6d}/{len({r[0] for r in v}):3d}g hit {np.mean([r[5] for r in v]):.3f} price {np.mean([1 / r[4] for r in v]):.3f} return {100 * np.mean([(r[4] if r[5] else 0) - 1 for r in v]):+6.1f}% [{100 * q[0]:+.1f}, {100 * q[1]:+.1f}]')
for lo, hi in B: show(f'price chance {lo:.0%}-{hi:.0%}', [r for r in rows if lo <= 1 / r[4] < hi])
for m in sorted({r[1] for r in rows}): show('  75%+ ' + m, [r for r in rows if r[1] == m and 1 / r[4] >= .75])
for b in ('draftkings', 'fanatics'): show('  75%+ best price at ' + b, [r for r in rows if r[6] == b and 1 / r[4] >= .75])
top = {}
for r in rows:
    if .75 <= 1 / r[4] < .92: top.setdefault((r[0], r[2]), r)
show('  75-92%, one rung per player per game', list(top.values()))

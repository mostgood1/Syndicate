"""Addendum H: NBA pregame prop unders. python analyze8.py [--holdout]. Earlier = dates < 2026-12-08. Bootstrap over games."""
import sys, random
sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from props_common import *
HOLD = '--holdout' in sys.argv; SPL = '2026-12-08'
recs = [r for r in build() if (r['d'] >= SPL) == HOLD]
def profit(p): return p / 100 if p > 0 else 100 / -p
def top(rs):
    g = collections.defaultdict(list)
    for r in rs: g[(r['e'], r['side'], r['mk'])].append(r)
    return [max(v, key=lambda r: r['med']) for v in g.values()]
def ret(r, bk):
    line, price = r['under'][bk]; v = r['val']
    return 0.0 if v == line else (profit(price) if v < line else -1.0)
def pick(r): return min(r['under'], key=lambda b: (abs(r['under'][b][0] - r['med']), -profit(r['under'][b][1])))
SC = {'H1 fav6+ points under': lambda r: r['mk'] == 'player_points' and r['fav'] and r['size'] >= 6,
      'H2 fav6+ rebounds under': lambda r: r['mk'] == 'player_rebounds' and r['fav'] and r['size'] >= 6,
      'H3 fav6+ assists under': lambda r: r['mk'] == 'player_assists' and r['fav'] and r['size'] >= 6,
      'H4 underdog6+ points under': lambda r: r['mk'] == 'player_points' and (not r['fav']) and r['size'] >= 6,
      'H5 control home top scorer points under': lambda r: r['mk'] == 'player_points' and r['side'] == 'home'}
random.seed(1)
def boot(rs, n=1000):
    m = [np.mean(random.choices(rs, k=len(rs))) for _ in range(n)]; return float(np.percentile(m, 5)), float(np.percentile(m, 95))
print('HELD-OUT' if HOLD else 'EARLIER')
for nm, f in SC.items():
    sel = [r for r in top([r for r in recs if f(r)]) if not r['dnp']]; voids = sum(1 for r in top([r for r in recs if f(r)]) if r['dnp'])
    g = [ret(r, pick(r)) for r in sel]
    fa = [ret(r, 'fanatics') for r in sel if 'fanatics' in r['under']]
    if len(g) < 5: print(nm, len(g)); continue
    lo, hi = boot(g); s = f'{nm:<42} games {len(g):3d} void {voids} win {np.mean([x > 0 for x in g]):.3f} return {np.mean(g):+.3f} [{lo:+.3f}, {hi:+.3f}]'
    if len(fa) >= 5: lo2, hi2 = boot(fa); s += f' | Fanatics {len(fa)} {np.mean(fa):+.3f} [{lo2:+.3f}, {hi2:+.3f}]'
    print(s)

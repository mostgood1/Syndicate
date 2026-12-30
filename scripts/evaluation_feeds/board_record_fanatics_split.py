"""Fanatics re-cut split: game lines vs props, and live totals, from board_quote_join.py output. Same line is guaranteed by the join key (event, market, segment, side, player, line to 2 dp).
  python board_record_fanatics_split.py joined_*.json"""
import sys, json, collections
import numpy as np
J = []
for p in sys.argv[1:]: J += json.load(open(p))
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
fp = lambda o: (dec(o['fan_q']['price']) - 1) if o['y'] == 1 else -1.0
age = lambda q: q['age'] if q['age'] is not None else q['cap_age']
def st(rows, name, pnl):
    if not rows: print(f'{name:58s} none'); return
    g = collections.defaultdict(lambda: [0.0, 0])
    for o in rows: g[o['game']][0] += pnl(o); g[o['game']][1] += 1
    a = np.array(list(g.values())); n = a[:, 1].sum(); r = a[:, 0].sum() / n
    lo = hi = float('nan')
    if len(a) >= 5:
        idx = np.random.default_rng(20261230).integers(0, len(a), (2000, len(a))); s = a[idx].sum(1); m = s[:, 0] / s[:, 1]; lo, hi = np.percentile(m, [2.5, 97.5])
    print(f'{name:58s} bets {int(n):6d} games {len(a):5d} return {100*r:+6.2f}% [{100*lo:+6.2f}, {100*hi:+6.2f}]')
GL = {'h2h', 'h2h_3_way', 'spreads', 'totals', 'alternate_spreads', 'alternate_totals', 'spreads_alt', 'totals_alt'}
isgl = lambda o: o['market'] in GL or o['market'].startswith(('alternate_spreads', 'alternate_totals', 'team_totals'))
F = [o for o in J if o['fan_q']]
print('Fanatics quote age (s) among quoted rows: median %.0f, share <=120 s %.1f%%, <=600 s %.1f%%' % (np.median([age(o['fan_q']) for o in F]), 100 * np.mean([age(o['fan_q']) <= 120 for o in F]), 100 * np.mean([age(o['fan_q']) <= 600 for o in F])))
for lim, nm in ((1e12, 'any age'), (600, 'age <=600 s'), (120, 'age <=120 s')):
    print('\n== Fanatics quote', nm)
    S = [o for o in F if age(o['fan_q']) <= lim]
    for lab, rows in (('game lines', [o for o in S if isgl(o)]), ('props', [o for o in S if not isgl(o)]), ('live totals (market totals, live)', [o for o in S if o['market'] == 'totals' and o['phase'] == 'live']), ('live game lines', [o for o in S if isgl(o) and o['phase'] == 'live']), ('pregame game lines', [o for o in S if isgl(o) and o['phase'] == 'pregame']), ('live props', [o for o in S if not isgl(o) and o['phase'] == 'live'])):
        st(rows, lab + ' at FANATICS price', fp); st(rows, lab + ' at original price', lambda o: o['pnl'])
print('\nlive totals by sport (Fanatics quoted, any age)')
for sp in sorted({o['sport'] for o in F}):
    st([o for o in F if o['sport'] == sp and o['market'] == 'totals' and o['phase'] == 'live'], '  ' + sp, fp)

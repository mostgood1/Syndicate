"""Reads board_quote_join.py output: started-game check, price freshness, and the record re-cut at Fanatics' own price.
  python board_record_join_report.py joined_*.json
Flat 1 unit per bet; game-clustered bootstrap, 2,000 draws, seed 20261230, 95%. Age = the line's own update age when the log has it (book_updated_at),
else the poll age (NHL and some books carry no book_updated_at). A row 'in force' means the latest record at or before the sighting has the row's price."""
import sys, json, collections
import numpy as np

J = []
for p in sys.argv[1:]: J += json.load(open(p))
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
age = lambda q: None if q is None else (q['age'] if q['age'] is not None else q['cap_age'])


def st(rows, name, pnl=lambda o: o['pnl']):
    if not rows: print(f'{name:62s} none'); return None
    g = collections.defaultdict(lambda: [0.0, 0])
    for o in rows: g[o['game']][0] += pnl(o); g[o['game']][1] += 1
    a = np.array(list(g.values())); n = a[:, 1].sum(); r = a[:, 0].sum() / n
    if len(a) >= 5:
        idx = np.random.default_rng(20261230).integers(0, len(a), (2000, len(a))); s = a[idx].sum(1); m = s[:, 0] / s[:, 1]; lo, hi = np.percentile(m, [2.5, 97.5])
    else: lo = hi = float('nan')
    print(f'{name:62s} bets {int(n):6d} games {len(a):5d} return {100*r:+6.2f}% [{100*lo:+6.2f}, {100*hi:+6.2f}]'); return dict(bets=int(n), games=len(a), ret=r, lo=lo, hi=hi)


print('rows joined:', len(J), dict(collections.Counter(o['sport'] for o in J)))
print('\n=== A. Started-game check ===')
for sp in sorted({o['sport'] for o in J}):
    S = [o for o in J if o['sport'] == sp and o['commence']]
    pg = [o for o in S if o['phase'] == 'pregame']; lv = [o for o in S if o['phase'] == 'live']
    late = [o for o in pg if o['t_epoch'] >= o['commence']]; early = [o for o in lv if o['t_epoch'] < o['commence']]
    print(f'{sp:8s} with a start time {len(S)}/{sum(1 for o in J if o["sport"]==sp)}; pregame rows sighted AT/AFTER the start: {len(late)}/{len(pg)}; live rows sighted BEFORE the start: {len(early)}/{len(lv)}')
PG = [o for o in J if o['phase'] == 'pregame' and o['commence']]
st([o for o in PG if o['t_epoch'] < o['commence']], 'pregame, sighted before the start')
st([o for o in PG if o['t_epoch'] >= o['commence']], 'pregame, sighted at/after the start (leak)')
LV = [o for o in J if o['phase'] == 'live' and o['commence']]
st([o for o in LV if o['t_epoch'] >= o['commence']], 'live, sighted after the start')
st([o for o in LV if o['t_epoch'] < o['commence']], 'live, sighted before the start (mislabelled)')

print('\n=== B. Was the price there? (row\'s own book, line in force at the sighting) ===')
M = [o for o in J if o['bk_q']]
print(f'rows with a quote at the row\'s book at/before the sighting: {len(M)}/{len(J)}')
bysm = collections.Counter(); tot = collections.Counter()
for o in J: tot[(o['sport'], o['market'])] += 1; bysm[(o['sport'], o['market'])] += bool(o['bk_q'])
print('coverage by sport|market (rows with a quote / rows), only <50% shown:', {f'{k[0]}|{k[1]}': f'{bysm[k]}/{tot[k]}' for k in tot if bysm[k] / tot[k] < .5 and tot[k] >= 100})
same = [o for o in M if o['bk_q']['price'] == o['price']]
print(f'price in force == row price: {len(same)}/{len(M)} = {100*len(same)/len(M):.1f}%')
st(M, 'all rows with a quote'); st(same, '  price in force equals the row price')
st([o for o in M if o['bk_q']['price'] != o['price']], '  price in force DIFFERS from the row price (graded at the row price)')
st([o for o in M if o['bk_q']['price'] != o['price']], '  ...the same rows graded at the price in force', pnl=lambda o: (dec(o['bk_q']['price']) - 1) if o['y'] == 1 else -1.0)
for lo, hi, nm in ((0, 30, '<=30 s'), (30, 60, '30-60 s'), (60, 120, '60-120 s')):
    st([o for o in same if age(o['bk_q']) is not None and lo <= age(o['bk_q']) < hi], f'  in force, line age {nm}')
st([o for o in same if age(o['bk_q']) is not None and age(o['bk_q']) >= 120], '  in force, line age >120 s')
for ph in ('pregame', 'live'):
    st([o for o in same if o['phase'] == ph and age(o['bk_q']) is not None and age(o['bk_q']) <= 120], f'  {ph}: in force and age <=120 s')

print('\n=== C. Re-cut at Fanatics\' own price (Fanatics quoted the same bet at the sighting) ===')
F = [o for o in J if o['fan_q']]
print(f'rows where Fanatics had a quote at/before the sighting: {len(F)}/{len(J)}  by sport:', dict(collections.Counter(o['sport'] for o in F)))
fp = lambda o: (dec(o['fan_q']['price']) - 1) if o['y'] == 1 else -1.0
def fresh(o, lim=120): a = age(o['fan_q']); return a is not None and a <= lim
FF = [o for o in F if fresh(o)]
st(F, 'Fanatics quoted: graded at the ORIGINAL book price'); st(F, 'Fanatics quoted: graded at FANATICS price', fp)
st(FF, f'Fanatics quote age <=120 s: at the original price'); st(FF, 'Fanatics quote age <=120 s: at FANATICS price', fp)
st([o for o in FF if o['bk'] == 'fanatics'], 'rows whose own book IS Fanatics (age <=120 s)')
better = [o for o in FF if o['fan_q']['price'] > o['price']]; worse = [o for o in FF if o['fan_q']['price'] < o['price']]
print(f'Fanatics price better than the row price {len(better)}, equal {len(FF)-len(better)-len(worse)}, worse {len(worse)}')
st(FF, 'Fanatics (age <=120 s): bet only where Fanatics price >= the row price', fp) if False else None
st([o for o in FF if o['fan_q']['price'] >= o['price']], '  Fanatics price at or better than the row: at FANATICS price', fp)
st([o for o in FF if o['fan_q']['price'] < o['price']], '  Fanatics price worse than the row: at FANATICS price', fp)
for ph in ('pregame', 'live'): st([o for o in FF if o['phase'] == ph], f'  {ph}: at FANATICS price', fp)
print('\nby sport (Fanatics price, age <=120 s):')
for sp in sorted({o['sport'] for o in FF}): st([o for o in FF if o['sport'] == sp], f'  {sp}', fp)
print('\nthe six leads at Fanatics (age <=120 s):')
LEADS = [('nba', 'h2h', 'pregame'), ('nhl', 'h2h', 'live'), ('nfl', 'passing tds', 'pregame'), ('ncaab', 'spreads', 'pregame'), ('nba', 'player_rebounds_assists', 'pregame'), ('nba', 'h2h', 'live')]
for sp, mk, ph in LEADS:
    c = [o for o in J if (o['sport'], o['market'], o['phase']) == (sp, mk, ph)]; cf = [o for o in c if o['fan_q'] and fresh(o)]
    print(f'{sp}|{mk}|{ph}: rows {len(c)}, Fanatics-quoted {len(cf)}'); st(c, '   all rows at their own price'); st(cf, '   Fanatics-quoted rows at Fanatics price', fp)

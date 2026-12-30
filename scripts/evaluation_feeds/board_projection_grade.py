"""Grade the pre-registered projection-agreement test (.syndicate/prereg_2026-12-30_projection_agreement.md). Run once.
  python board_projection_grade.py STATE.json SHEETDIR JOINED_DIR_GLOB... """
import sys, json, glob, os, collections
import numpy as np
state, sheetdir, joined = sys.argv[1], sys.argv[2], sys.argv[3:]
exec(open(os.path.join(os.path.dirname(__file__), 'board_projection_join.py')).read().split('cand = {}')[0].replace('a = ap.parse_args()', 'a = ap.parse_args(["x","y"])'))
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
SH = {}
for f in glob.glob(f'{sheetdir}/cs_*_12-*.json'):
    if not os.path.getsize(f): continue
    sp = f.split('cs_')[1][:3]; day = '2026-' + f[-10:-5]
    for r in json.load(open(f))['rows']:
        SH[(sp, day, ident(r['event_id'], r['market'], 'full', r['side'], r['player'], r['line']))] = r.get('projected')
FQ = {}
for p in joined:
    for o in json.load(open(p)):
        if o['fan_q']: FQ[(o['sport'], o['game'], o['market'], o['side'], (o['player'] or '').lower(), o['line'], o['phase'])] = o['fan_q']
R = []; cnt = collections.Counter()
for key, r in rows_of(state):
    if r['sport'] not in ('nba', 'nhl', 'nfl') or not ('2026-12-07' <= r['date'] <= '2026-12-21') or not r.get('player'): continue
    if r['side'] in ('yes', 'no') or r.get('line') is None: cnt['no numeric line'] += 1; continue
    k = ident(r['game'].split('|')[1], r['market'], r['segment'], r['side'], r['player'], r['line'])
    pj = SH.get((r['sport'], r['date'], k))
    if not isinstance(pj, (int, float)): cnt['no stored projection'] += 1; continue
    gap = (pj - r['line']) * (1 if r['side'] == 'over' else -1)
    if gap == 0: cnt['gap zero'] += 1; continue
    r = dict(r); r['gap'] = gap; r['gsize'] = abs(gap) / max(abs(r['line']), 1.0); r['agree'] = gap > 0
    r['fq'] = FQ.get((r['sport'], r['game'], r['market'], r['side'], r['player'].lower(), r['line'], r['phase']))
    R.append(r)
print('excluded:', dict(cnt), ' graded rows with a stored projection:', len(R))
fp = lambda o: (dec(o['fq']['price']) - 1) if o['y'] == 1 else -1.0


def boot(rows, pnl, name, rng_seed=20261231):
    if not rows: print(f'  {name:54s} none'); return None
    g = collections.defaultdict(lambda: [0.0, 0])
    for o in rows: g[o['game']][0] += pnl(o); g[o['game']][1] += 1
    a_ = np.array(list(g.values())); n = a_[:, 1].sum(); r_ = a_[:, 0].sum() / n
    lo = hi = float('nan')
    if len(a_) >= 5:
        idx = np.random.default_rng(rng_seed).integers(0, len(a_), (2000, len(a_))); s = a_[idx].sum(1); m = s[:, 0] / s[:, 1]; lo, hi = np.percentile(m, [2.5, 97.5])
    print(f'  {name:54s} bets {int(n):5d} games {len(a_):4d} return {100*r_:+6.1f}% [{100*lo:+6.1f}, {100*hi:+6.1f}]'); return r_


def diff(A, B, pnl, name):
    games = sorted({o['game'] for o in A + B}); ga = collections.defaultdict(list); gb = collections.defaultdict(list)
    for o in A: ga[o['game']].append(pnl(o))
    for o in B: gb[o['game']].append(pnl(o))
    nA = len({o['game'] for o in A}); nB = len({o['game'] for o in B})
    sa = np.array([[sum(ga[g]), len(ga[g])] for g in games], float); sb = np.array([[sum(gb[g]), len(gb[g])] for g in games], float)
    rng = np.random.default_rng(20261231); d = []
    for _ in range(2000):
        i = rng.integers(0, len(games), len(games)); a_ = sa[i].sum(0); b_ = sb[i].sum(0)
        if a_[1] and b_[1]: d.append(a_[0] / a_[1] - b_[0] / b_[1])
    lo, hi = np.percentile(d, [2.5, 97.5]); pt = sa[:, 0].sum() / sa[:, 1].sum() - sb[:, 0].sum() / sb[:, 1].sum()
    verdict = 'TOO FEW' if min(nA, nB) < 100 else ('DIFFERENCE' if lo > 0 or hi < 0 else 'NO DIFFERENCE')
    print(f'  {name:54s} agree - against = {100*pt:+6.1f} pts [{100*lo:+6.1f}, {100*hi:+6.1f}]  games {nA}/{nB}  -> {verdict}')


own = lambda o: o['pnl']
for lab, rows in (('PRIMARY: pregame, all three sports', [o for o in R if o['phase'] == 'pregame']), ('secondary: live (stored projection is pre-game)', [o for o in R if o['phase'] == 'live'])):
    print('\n==', lab, ' rows', len(rows))
    A = [o for o in rows if o['agree']]; B = [o for o in rows if not o['agree']]
    print('share against our projection:', f'{100*len(B)/max(len(rows),1):.0f}% of rows')
    boot(A, own, 'AGREE at the row price'); boot(B, own, 'AGAINST at the row price'); diff(A, B, own, 'difference at the row price')
    for sp in ('nba', 'nhl', 'nfl'):
        a2 = [o for o in A if o['sport'] == sp]; b2 = [o for o in B if o['sport'] == sp]
        print(f'  -- {sp}'); boot(a2, own, '  agree'); boot(b2, own, '  against')
    print('  -- size of the gap (share of the line)')
    for nm, lo_, hi_ in (('under 5%', 0, .05), ('5-10%', .05, .10), ('over 10%', .10, 9)):
        boot([o for o in A if lo_ <= o['gsize'] < hi_], own, f'agree, gap {nm}'); boot([o for o in B if lo_ <= o['gsize'] < hi_], own, f'against, gap {nm}')
    print('  -- at FANATICS price (quote log has Fanatics on the same bet)')
    Af = [o for o in A if o['fq']]; Bf = [o for o in B if o['fq']]
    boot(Af, fp, 'agree, Fanatics price'); boot(Bf, fp, 'against, Fanatics price'); boot(Af, own, 'agree, same rows at row price'); boot(Bf, own, 'against, same rows at row price')
    if Af and Bf: diff(Af, Bf, fp, 'difference at Fanatics price')

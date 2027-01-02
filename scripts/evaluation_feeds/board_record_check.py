"""Independent recount of the board's "Suggested by the board" record from the grader's saved per-bet rows (read-only, no loads).
Source: suggested_set_state.json (one graded row per sport|game|market|player|segment|side|line|phase identity; fields price, pnl, y, phase, date, bk, t). I do NOT use the grader's rolled-up rows.
  python board_record_check.py STATE.json [--lo 2026-12-02 --hi 2026-12-29] [--commence commence.tsv] [--out cells.csv]
Held back until 01-05 (never read here): men's college spreads (any spread market) and women's college totals (any total market) on board dates 2026-12-22 and later.
Flat 1 unit per bet at the recorded price; pushes count as a bet with 0 units (and are shown with them removed); bootstrap over games, 2,000 draws, seed 20261230."""
import sys, json, argparse, collections, datetime as dt
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument('state'); ap.add_argument('--lo', default='2026-12-02'); ap.add_argument('--hi', default='2026-12-29'); ap.add_argument('--commence'); ap.add_argument('--out'); a = ap.parse_args()
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p


def rows_of(path):
    """Stream the 90 MB state file one graded row at a time (no full json.load)."""
    txt = open(path).read(); d = json.JSONDecoder(); i = txt.index('"graded"') + len('"graded"'); i = txt.index('{', i) + 1
    while True:
        while txt[i] in ', \n': i += 1
        if txt[i] == '}': return
        key, i = d.raw_decode(txt, i); i = txt.index(':', i) + 1
        while txt[i] in ' \n': i += 1
        val, i = d.raw_decode(txt, i); yield key, val['row']


HELD = lambda r: r['date'] >= '2026-12-22' and ((r['sport'] == 'ncaab' and 'spread' in r['market']) or (r['sport'] == 'wncaab' and 'total' in r['market']))
R = []; seen_keys = collections.Counter(); skipped_held = 0; outside = 0; ys = collections.Counter()
for key, r in rows_of(a.state):
    if not (a.lo <= r['date'] <= a.hi): outside += 1; continue
    if HELD(r): skipped_held += 1; continue
    seen_keys[key] += 1; ys[r.get('y')] += 1
    R.append(r)
print(f'rows read in {a.lo}..{a.hi}: {len(R)} (outside the window {outside}; held-back slates NOT read: {skipped_held}); duplicate identities: {sum(1 for v in seen_keys.values() if v > 1)}; y values {dict(ys)}')
bad = [r for r in R if r['pnl'] is None or r['price'] is None]; print('rows with no price or no pnl:', len(bad))
# the stored pnl must agree with price and outcome
mis = 0
for r in R:
    if r['y'] == 1.0 and abs(r['pnl'] - (dec(r['price']) - 1)) > 1e-6: mis += 1
    elif r['y'] == 0.0 and abs(r['pnl'] + 1) > 1e-6: mis += 1
    elif r['y'] not in (0.0, 1.0) and abs(r['pnl']) > 1e-6 and r['y'] != 0.5: mis += 1
print('rows where pnl disagrees with price and outcome:', mis)
push = [r for r in R if abs(r['pnl']) < 1e-9]; print(f'pushes / zero-pnl rows: {len(push)} ({100*len(push)/len(R):.2f}%); y values among them {dict(collections.Counter(r["y"] for r in push))}')


def stat(rows, name, minp=1, quiet=False):
    if not rows: return None
    g = collections.defaultdict(lambda: [0.0, 0])
    for r in rows: g[r['game']][0] += r['pnl']; g[r['game']][1] += 1
    arr = np.array(list(g.values())); n = arr[:, 1].sum(); ret = arr[:, 0].sum() / n
    if len(arr) >= 5:
        idx = np.random.default_rng(20261230).integers(0, len(arr), (2000, len(arr))); s = arr[idx].sum(1); m = s[:, 0] / s[:, 1]; lo, hi = np.percentile(m, [2.5, 97.5])
    else: lo = hi = float('nan')
    hit = np.mean([r['pnl'] > 0 for r in rows if abs(r['pnl']) > 1e-9]) if rows else float('nan')
    mev = np.mean([r['p_market'] * dec(r['price']) - 1 for r in rows if r.get('p_market') is not None]) if any(r.get('p_market') is not None for r in rows) else float('nan')
    if not quiet: print(f'{name:56s} bets {int(n):6d} games {len(arr):5d} return {100*ret:+6.2f}% [{100*lo:+.2f}, {100*hi:+.2f}] hit {100*hit:.1f}% market-ev {100*mev:+.2f}%')
    return dict(bets=int(n), games=len(arr), ret=ret, lo=lo, hi=hi, hit=hit, mev=mev)


print('\n=== 1. The headline, recounted ===')
stat(R, 'ALL, one row per identity (as the grader)')
stat([r for r in R if abs(r['pnl']) > 1e-9], 'ALL, pushes removed')
# ladders: each alt ladder once at its rungs' mean (game, phase, market without _alt/_alternate, segment, player, side)
lad = collections.defaultdict(list)
for r in R: lad[(r['game'], r['phase'], r['market'].replace('_alternate', '').replace('_alt', ''), r['segment'], r['player'], r['side'])].append(r['pnl'])
lr = [np.mean(v) for v in lad.values()]; print(f'{"ladders once (mean over rungs)":56s} ladders {len(lr):6d} mean {100*np.mean(lr):+6.2f}%   (rows per ladder: mean {np.mean([len(v) for v in lad.values()]):.1f}, max {max(len(v) for v in lad.values())})')
print('rows by phase:', dict(collections.Counter(r['phase'] for r in R)))
for ph in ('pregame', 'live'): stat([r for r in R if r['phase'] == ph], f'  phase {ph}')
alt = lambda r: r['market'].endswith('_alt') or r['market'].endswith('_alternate')
stat([r for r in R if alt(r)], '  alternate lines (all phases)'); stat([r for r in R if not alt(r)], '  main lines (all phases)')
# one bet per game, at the first sighting
first = {}
for r in sorted(R, key=lambda r: r['t']): first.setdefault(r['game'], r)
stat(list(first.values()), 'ONE row per game (the earliest suggested line)')
bygm = collections.Counter(r['game'] for r in R); print('rows per game: mean %.1f, median %d, max %d; share of games with 10+ rows %.2f' % (np.mean(list(bygm.values())), np.median(list(bygm.values())), max(bygm.values()), np.mean([v >= 10 for v in bygm.values()])))
tot = sum(r['pnl'] for r in R); ntop = sum(1 for v in bygm.values() if v >= 50)
print('promise: mean market EV (p_market x price - 1) over rows: %+.2f%%' % (100 * np.mean([r['p_market'] * dec(r['price']) - 1 for r in R if r.get('p_market') is not None])))

if a.commence:
    cm = {}
    for l in open(a.commence):
        sp, day, kv = l.rstrip('\n').split('\t'); import re; m = re.search(r'event_id":"([0-9a-f]+)","commence_time":"([^"]*)"', kv)
        if m:
            try: cm[m.group(1)] = dt.datetime.fromisoformat(m.group(2).replace('Z', '+00:00').replace(' ', 'T')).timestamp()
            except ValueError: pass
    print('\n=== 2. Pregame rows sighted after the game started (in-play rows graded as pregame) ===')
    n_known = n_late = 0; late = []
    for r in R:
        if r['phase'] != 'pregame': continue
        ev = r['game'].split('|')[-1]
        if ev not in cm: continue
        n_known += 1; t = dt.datetime.fromisoformat(r['t'].replace('Z', '+00:00')).timestamp()
        if t >= cm[ev]: n_late += 1; late.append(r)
    print(f'pregame rows with a known start time: {n_known}; sighted at or after the start: {n_late} ({100*n_late/max(n_known,1):.2f}%)')
    if late: stat(late, '  the late "pregame" rows'); stat([r for r in R if r['phase'] == 'pregame' and r not in late], '  pregame rows sighted before the start')
    n_live_early = 0
    for r in R:
        if r['phase'] != 'live': continue
        ev = r['game'].split('|')[-1]
        if ev in cm and dt.datetime.fromisoformat(r['t'].replace('Z', '+00:00')).timestamp() < cm[ev]: n_live_early += 1
    print(f'live rows sighted BEFORE the start: {n_live_early}')

print('\n=== 3. Sport x phase ===')
for sp in sorted({r['sport'] for r in R}):
    for ph in ('pregame', 'live'): stat([r for r in R if r['sport'] == sp and r['phase'] == ph], f'  {sp} {ph}')

# cells: sport x market(base, collapsing _alt) x phase, both halves of the window
mid = (dt.date.fromisoformat(a.lo) + (dt.date.fromisoformat(a.hi) - dt.date.fromisoformat(a.lo)) / 2).isoformat()
print(f'\n=== 4. Cells (sport x market x phase), halves split at {mid}: first half <= it ===')
cells = collections.defaultdict(list)
for r in R: cells[(r['sport'], r['market'].replace('_alternate', '').replace('_alt', ''), r['phase'])].append(r)
out = []
for k, v in sorted(cells.items()):
    s = stat(v, '', quiet=True)
    if not s or s['games'] < 30: continue
    h1 = stat([r for r in v if r['date'] <= mid], '', quiet=True); h2 = stat([r for r in v if r['date'] > mid], '', quiet=True)
    out.append((k, s, h1, h2))
f = lambda s: f"{100*s['ret']:+.1f}% ({s['games']}g)" if s else 'n/a'
print(f"{'cell':44s} {'bets':>6s} {'games':>6s} {'return':>8s} {'95% low':>8s} {'95% high':>8s}  {'half 1':>16s} {'half 2':>16s}")
for k, s, h1, h2 in sorted(out, key=lambda x: -x[1]['ret']):
    print(f"{'|'.join(k):44s} {s['bets']:6d} {s['games']:6d} {100*s['ret']:+7.1f}% {100*s['lo']:+7.1f}% {100*s['hi']:+7.1f}%  {f(h1):>16s} {f(h2):>16s}")
print(f'\ncells shown: {len(out)} (>= 30 games). At 95% about {0.025*len(out):.1f} cells would show a lower bound above 0 by luck alone.')
good = [(k, s, h1, h2) for k, s, h1, h2 in out if s['lo'] > 0]
print('cells with the lower 95% bound above 0:', [('|'.join(k), s['games'], round(100 * s['ret'], 1), 'both halves positive' if h1 and h2 and h1['ret'] > 0 and h2['ret'] > 0 else 'not both halves') for k, s, h1, h2 in good])
if a.out:
    import csv
    with open(a.out, 'w', newline='') as fh:
        w = csv.writer(fh); w.writerow(['sport', 'market', 'phase', 'bets', 'games', 'return_pct', 'ci95_lo_pct', 'ci95_hi_pct', 'hit_pct', 'market_ev_pct', 'half1_return_pct', 'half1_games', 'half2_return_pct', 'half2_games', 'both_halves_positive'])
        for k, s, h1, h2 in sorted(out, key=lambda x: -x[1]['ret']):
            w.writerow([*k, s['bets'], s['games'], round(100 * s['ret'], 2), round(100 * s['lo'], 2), round(100 * s['hi'], 2), round(100 * s['hit'], 1), round(100 * s['mev'], 2), round(100 * h1['ret'], 2) if h1 else '', h1['games'] if h1 else '', round(100 * h2['ret'], 2) if h2 else '', h2['games'] if h2 else '', 'yes' if h1 and h2 and h1['ret'] > 0 and h2['ret'] > 0 else 'no'])

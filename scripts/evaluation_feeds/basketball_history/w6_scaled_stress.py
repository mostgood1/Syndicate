"""EXPLORATORY stress checks on the clock-scaled blowout under, men's 2025-26 snapshots. Does NOT change the registered verdict (w6_scaled_grade.py).
  python w6_scaled_stress.py extract TIMELINES.json SNAPDIR CACHE.json     (one pass over the snapshots over ssh; saves every book total on live games with 1:00-7:00 left and margin >= 10 at the snapshot)
  python w6_scaled_stress.py analyze TIMELINES.json CACHE.json
Same rule as the grader: 2nd half, 3:00-7:00 left, margin >= 20, line - score >= 4.2 x minutes left, under, first qualifying moment per game and book, push void, ESPN official final."""
import sys, json, bisect, collections, datetime as dt, importlib.util
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('g', str(HERE / 'w6_scaled_grade.py')); G = importlib.util.module_from_spec(spec); spec.loader.exec_module(G)
tp, dec, slc = G.tp, G.dec, G.slc; RATE = 4.2


def games(tlf):
    out = [dict(g, hn=slc.norm(g['h']), an=slc.norm(g['a'])) for g in json.load(open(tlf))]
    for g in out: g['ts'] = [x[0] for x in g['tl']]
    return out


def st(g, t):
    i = bisect.bisect_right(g['ts'], t) - 1
    return tuple(g['tl'][i][1:]) if i >= 0 else None


def extract(tlf, sd, out):
    Gs = games(tlf); gm = {g['id']: g for g in Gs}; by = collections.defaultdict(list)
    for g in Gs: by[g['d']].append(g)
    match = {}; rows = []
    for name, get in G.snaps(sd, False):
        body = get(); S = tp(body['timestamp'])
        for ev in body.get('data', []):
            ct = tp(ev['commence_time'])
            if not (ct < S < ct + 4 * 3600): continue
            if ev['id'] not in match:
                hn, an = slc.norm(ev['home_team']), slc.norm(ev['away_team']); day = dt.datetime.fromtimestamp(ct - 6 * 3600, dt.timezone.utc).date(); best = None
                for dd in (-1, 0, 1):
                    for g in by.get(str(day + dt.timedelta(days=dd)), []):
                        if slc.name_match(g['hn'], hn) and slc.name_match(g['an'], an):
                            sc = (1000 if g['hn'] == hn and g['an'] == an else 0) + min(len(g['hn']), len(hn)); best = best if best and best[0] >= sc else (sc, g)
                match[ev['id']] = best[1]['id'] if best else None
            gid = match[ev['id']]
            if not gid: continue
            s0 = st(gm[gid], S)
            if not s0 or not (60 <= s0[0] <= 420) or abs(s0[1] - s0[2]) < 10: continue   # wide enough for the state-at-last-update variants
            lines = []
            for bk in ev.get('bookmakers', []):
                for m in bk.get('markets', []):
                    if m.get('key') != 'totals': continue
                    o = {x['name']: x for x in m.get('outcomes', [])}
                    if 'Over' in o and 'Under' in o: lines.append([bk['key'], tp(m.get('last_update') or body['timestamp']), o['Under']['point'], o['Under']['price'], o['Over']['price']])
            rows.append([S, ev['id'], gid, ct, lines])
    json.dump(rows, open(out, 'w')); print('saved', len(rows), 'live game-snapshots')


def bets(Gs, rows, mode='S', maxage=120, need_cons=None):
    """mode S: state at the snapshot (the registered grader); mode lu: state at the book's own last-update time."""
    gm = {g['id']: g for g in Gs}; seen = set(); out = []
    for S, evid, gid, ct, lines in sorted(rows, key=lambda r: r[0]):
        g = gm[gid]
        for bk, lu, line, px, pxo in lines:
            if (evid, bk) in seen or lu <= ct or S - lu > maxage: continue
            t = S if mode == 'S' else lu; s = st(g, t)
            if not s: continue
            left, hs, as_ = s
            if not (180 <= left <= 420) or abs(hs - as_) < 20 or line - (hs + as_) < RATE * left / 60: continue
            others = [l[2] for l in lines if l[0] != bk and S - l[1] <= 120]
            seen.add((evid, bk)); fin = g['hs'] + g['as_']
            out.append(dict(ev=gid, book=bk, S=S, age=S - lu, margin=abs(hs - as_), left=left, rate=(line - hs - as_) / (left / 60), line=line, px=px, win=None if fin == line else fin < line, final=fin, n_oth=len(others), n_close=sum(abs(o - line) <= 2 for o in others), dev=line - (np.median(others) if others else line), day=g['d']))
    return out


def rep(rows, name, sel=lambda r: True):
    v = [r for r in rows if sel(r) and r['win'] is not None]; gg = collections.defaultdict(lambda: [0.0, 0])
    for r in v: gg[r['ev']][0] += (dec(r['px']) - 1) if r['win'] else -1.0; gg[r['ev']][1] += 1
    if len(gg) < 5: print(f'{name:50s} bets {len(v):4d} games {len(gg):4d} (too few)'); return None
    a = np.array(list(gg.values())); m = a[np.random.default_rng(20261229).integers(0, len(a), (2000, len(a)))].sum(1); m = m[:, 0] / m[:, 1]
    lo, hi = np.percentile(m, [2.5, 97.5]); ret = a[:, 0].sum() / a[:, 1].sum()
    print(f'{name:50s} bets {len(v):4d} games {len(a):4d} win {np.mean([r["win"] for r in v]):.3f} px {np.mean([r["px"] for r in v]):+5.0f} return {100*ret:+6.1f}% [{100*lo:+.1f}, {100*hi:+.1f}]'); return ret


def analyze(tlf, cache):
    Gs = games(tlf); rows = json.load(open(cache)); FB = lambda r: r['book'] == 'fanatics'
    base = bets(Gs, rows, 'S', 120); print('=== baseline (registered grader reproduced) ==='); rep(base, 'all books, age<=120, state at snapshot'); rep(base, 'FANATICS', FB)
    print('\n=== 1. look-ahead: state at the book\'s own last-update time / fresher lines ===')
    for mode, age in (('lu', 120), ('S', 30), ('lu', 30)):
        b = bets(Gs, rows, mode, age); rep(b, f'all books, state at {"last update" if mode=="lu" else "snapshot"}, age<={age}'); rep(b, f'  FANATICS, same', FB)
    print('\n=== 2. large gaps / stale or suspended lines ===')
    R = [r for r in base if r['win'] is not None]; rates = np.array([r['rate'] for r in R]); cut = np.percentile(rates, 90); print(f'top 10% of rate starts at {cut:.2f} points/min')
    rep(base, 'all books, top 10% of gaps removed', lambda r: r['rate'] < cut); rep(base, 'all books, ONLY the top 10% of gaps', lambda r: r['rate'] >= cut)
    rep(base, 'FANATICS, top 10% removed', lambda r: FB(r) and r['rate'] < cut)
    tot = sum((dec(r['px']) - 1) if r['win'] else -1 for r in R); top = sum((dec(r['px']) - 1) if r['win'] else -1 for r in R if r['rate'] >= cut); print(f'share of total profit (units) from the top-10% gaps: {top/tot:.2f} (bets share 0.10)')
    for lo, hi in ((-99, -2), (-2, 0), (0, 2), (2, 99)): rep(base, f'line minus median of other books in [{lo},{hi})', lambda r, lo=lo, hi=hi: lo <= r['dev'] < hi and r['n_oth'] >= 2)
    print('\n=== 3. consensus: >= 2 other books within 2 points ===')
    rep(base, 'all books, >=2 others within 2', lambda r: r['n_close'] >= 2); rep(base, 'FANATICS, >=2 others within 2', lambda r: FB(r) and r['n_close'] >= 2); rep(base, 'FANATICS, fewer than 2 others within 2', lambda r: FB(r) and r['n_close'] < 2)
    print('\n=== 5. Fanatics hit rate and price ===')
    F = [r for r in base if FB(r) and r['win'] is not None]; w = np.array([r['win'] for r in F]); px = np.array([r['px'] for r in F]); print(f'bets {len(F)} hit rate {w.mean():.3f} mean american price {px.mean():+.0f} median {np.median(px):+.0f}; share priced -125 or better {np.mean(px >= -125):.2f}, -140 or better {np.mean(px >= -140):.2f}')
    lo95 = np.percentile([w[np.random.default_rng(i).integers(0, len(w), len(w))].mean() for i in range(2000)], 2.5); print(f'hit rate 95% lower bound {lo95:.3f}: break-even price at the lower bound {-100*lo95/(1-lo95):.0f}; price giving +5% at the observed rate {-100*(1.05/ (1/w.mean()) ) / (1-1.05/(1/w.mean())) if False else 0}')
    d_be = 1 / w.mean(); d5 = 1.05 / w.mean(); am = lambda d: -100 / (d - 1) if d < 2 else 100 * (d - 1); print(f'break-even at the observed rate {am(d_be):+.0f}; for +5% return {am(d5):+.0f}; for +5% at the lower-bound rate {am(1.05/lo95):+.0f}')
    for lo, hi in ((-99999, -135), (-135, -120), (-120, -109), (-109, 99999)): rep(F, f'Fanatics price {lo}..{hi}', lambda r, lo=lo, hi=hi: lo <= r['px'] < hi)
    print('\n=== 6. one bet per game, first qualifying moment ===')
    first = {}
    for r in sorted(base, key=lambda r: (r['S'], r['book'] != 'fanatics')): first.setdefault(r['ev'], r)
    rep(list(first.values()), 'first qualifying moment, any book (Fanatics wins ties)')
    FF = {}
    for r in sorted(base, key=lambda r: r['S']):
        if FB(r): FF.setdefault(r['ev'], r)
    rep(list(FF.values()), 'FANATICS only, first qualifying moment, one per game')
    rep(list(FF.values()), 'FANATICS first moment, lead 20-29', lambda r: r['margin'] < 30); rep(list(FF.values()), 'FANATICS first moment, lead 30+', lambda r: r['margin'] >= 30)
    rep(list(FF.values()), 'FANATICS first moment, rate >= 4.5', lambda r: r['rate'] >= 4.5); rep(list(FF.values()), 'FANATICS first moment, left <= 6:00', lambda r: r['left'] <= 360)
    rep(list(FF.values()), 'FANATICS first moment, consensus >=2', lambda r: r['n_close'] >= 2)


if __name__ == '__main__':
    if sys.argv[1] == 'extract': extract(*sys.argv[2:5])
    else: analyze(*sys.argv[2:4])

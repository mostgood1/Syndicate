"""Validate the clock-scaled blowout under (R1) the way W6 was checked. Decision at a moment t from state and line AT t; the bet is placed at that book's first poll >= t + 30 s (price after vig). Own code; read-only.
R1: at a moment with 3:00 to 7:00 left in the 2nd half, margin >= 20, and the book's main total at least RATE points a minute above the score  (line - score >= RATE x minutes left, RATE = 4.2: the registered W6 rule's own 21 over 5:00), bet the UNDER at that book.
Moments: the 5-minute marks (history phase), and three shifted grids (random phases, fixed seed) to show it does not hang on one moment. One bet per (game, book). The first qualifying moment counts.
python w6_scaled_validate.py WORKDIR [--rate 4.2] [--age 120]     (WORKDIR from `W6_WIDE=1 w6_independent_check.py pull`)\nA game-book gets at most one bet: the first qualifying moment. If it cannot be priced (no poll within 5 min, stale), no later moment is tried."""
import sys, json, argparse, collections, bisect, datetime as dt
import numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import w6_independent_check as W6
T, dec, BOOKS, books_at = W6.T, W6.dec, W6.BOOKS, W6.books_at


def load(Wd):
    E = json.load(open(f'{Wd}/espn.json')); Q = collections.defaultdict(lambda: collections.defaultdict(list))
    for l in open(f'{Wd}/q.tsv'):
        t, ev, b, sel, line, px = l.rstrip('\n').split('\t'); Q[(ev, b)][(float(line), sel)].append((float(t), float(line), float(px)))
    for r in Q.values():
        for v in r.values(): v.sort()
    polls = collections.defaultdict(list)
    for l in open(f'{Wd}/hb.tsv'):
        t, ev, bk = l.rstrip('\n').split('\t')
        for e in ev.split(','):
            for b in set(bk.split(',')) & set(BOOKS): polls[(e, b)].append(float(t))
    for v in polls.values(): v.sort()
    tl = {}
    for ev, plays in E['pbp'].items():
        L = []
        for per, clk, hs, as_, wc in plays:
            if per != W6.PERIOD or hs is None or not wc: continue
            m, s = clk.split(':') if ':' in clk else ('0', clk); L.append((T(wc), int(m) * 60 + float(s), hs, as_))
        tl[ev] = L
    return E, Q, polls, tl


def state(L, TS, t):
    i = bisect.bisect_right(TS, t) - 1
    return L[i][1:] if i >= 0 else None


def run(Wd, rate, age, phases, delay=30, books=BOOKS):
    E, Q, polls, tl = load(Wd); rows = []; cand = json.load(open(f'{Wd}/cand.json')); TSs = {e: [x[0] for x in L] for e, L in tl.items()}
    rng = np.random.default_rng(20261229)
    for ph in phases:
        for ev, f in E['match'].items():
            L = tl.get(ev); 
            if not L: continue
            t0 = L[0][0]; t1 = L[-1][0]; off = 0 if ph == 0 else rng.uniform(0, 300)
            marks = [m for m in np.arange(np.ceil((t0 - off) / 300) * 300 + off, t1 + 1, 300)]
            for b in books:
                for t in marks:
                    st = state(L, TSs[ev], t)
                    if not st or not (180 <= st[0] <= 420) or abs(st[1] - st[2]) < 20: continue
                    ln = books_at(Q, ev, b, t)                                                  # lines this book had at t (recorded within 120 s)
                    if not ln: continue
                    line = min(ln, key=lambda x: abs(dec(ln[x]['over'][2]) - dec(ln[x]['under'][2])))
                    left, hs, as_ = st
                    if line - (hs + as_) < rate * left / 60: continue
                    P = next((p for p in polls.get((ev, b), []) if p >= t + delay), None)       # execution: first poll >= `delay` s later
                    if P is None or P - (t + delay) > 300: break
                    L2 = books_at(Q, ev, b, P)
                    if not L2: break
                    l2 = min(L2, key=lambda x: abs(dec(L2[x]['over'][2]) - dec(L2[x]['under'][2])))
                    fresh = P - max(L2[l2]['over'][0], L2[l2]['under'][0]) <= 20
                    named = any(P - 20 <= T(x[0]) <= P + 75 and b in (x[6] or '').split(',') and x[5] == l2 for x in cand[ev]['rows'])
                    if not (fresh or named): break                                           # same guard as the W6 rebuild
                    fin = f['hs'] + f['as_']; win = None if fin == l2 else fin < l2
                    rows.append(dict(ph=ph, ev=ev, book=b, day=f['d'], margin=abs(hs - as_), left=left, rate=(line - hs - as_) / (left / 60), line_q=line, line=l2, px=L2[l2]['under'][2], win=win, final=fin))
                    break
    return rows


def rep(rows, name, sel):
    v = [r for r in rows if sel(r) and r['win'] is not None]
    g = collections.defaultdict(lambda: [0.0, 0])
    for r in v: x = (dec(r['px']) - 1) if r['win'] else -1.0; g[r['ev']][0] += x; g[r['ev']][1] += 1
    if len(g) < 5: print(f'{name:40s} bets {len(v):4d} games {len(g):4d} (too few)'); return
    arr = np.array(list(g.values())); m = arr[np.random.default_rng(20261229).integers(0, len(arr), (2000, len(arr)))].sum(1); m = m[:, 0] / m[:, 1]
    print(f'{name:40s} bets {len(v):4d} games {len(g):4d} win {np.mean([r["win"] for r in v]):.3f} px {np.mean([r["px"] for r in v]):+5.0f} return {100*arr[:,0].sum()/arr[:,1].sum():+6.1f}% [{100*np.percentile(m,2.5):+.1f}, {100*np.percentile(m,97.5):+.1f}]')


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('workdir'); ap.add_argument('--delay', type=int, default=30); ap.add_argument('--books', default=','.join(BOOKS)); ap.add_argument('--rate', type=float, default=4.2); a = ap.parse_args()
    rows = run(a.workdir, a.rate, 0, [0, 1, 2, 3], a.delay, tuple(a.books.split(','))); json.dump(rows, open(f'{a.workdir}/r1_rows_d{a.delay}.json', 'w'))
    print(f'rate {a.rate}/min: bets {len(rows)}')
    for ph, nm in ((0, '5-minute marks'), (1, 'shifted grid 1'), (2, 'shifted grid 2'), (3, 'shifted grid 3')): rep(rows, nm, lambda r, ph=ph: r['ph'] == ph)
    R = [r for r in rows if r['ph'] == 0]
    print('-- by week / lead / book / rate / time left (5-minute marks) --')
    for w in sorted({dt.date.fromisoformat(r['day']).isocalendar()[1] for r in R}): rep(R, f'week {w}', lambda r, w=w: dt.date.fromisoformat(r['day']).isocalendar()[1] == w)
    for lo, hi in ((20, 24), (25, 29), (30, 99)): rep(R, f'margin {lo}-{hi}', lambda r, lo=lo, hi=hi: lo <= r['margin'] <= hi)
    for b in BOOKS: rep(R, f'book {b}', lambda r, b=b: r['book'] == b)
    for lo, hi in ((4.2, 4.8), (4.8, 5.5), (5.5, 99)): rep(R, f'rate {lo}-{hi}', lambda r, lo=lo, hi=hi: lo <= r['rate'] < hi)
    for lo, hi in ((180, 240), (240, 300), (300, 360), (360, 420)): rep(R, f'left {lo//60}:{lo%60:02d}-{hi//60}:{hi%60:02d}', lambda r, lo=lo, hi=hi: lo <= r['left'] < hi)
    print('mean (final - executed line):', np.mean([r['final'] - r['line'] for r in R]), ' line moved between decision and bet:', np.mean([r['line'] != r['line_q'] for r in R]))


if __name__ == '__main__': main()

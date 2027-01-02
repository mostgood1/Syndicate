"""How the W6 rule would look if the prices arrived only at 5-minute snapshots (coordinator 12-29). Free: emulates the historical feed from this season's saved quote log.
For every blowout game of the 11-05..12-21 window (spots from w6_independent_check's pull in WORKDIR) and every book: at each 5-minute mark S the book's main line is the last quote of each line at or before S, counted only if re-recorded within AGE seconds of S (a stand-in for the feed's own last_update age); the SCORE and CLOCK are the ESPN play at or before S (so the price and the state are lined up at S, never at the earlier trigger).
  R0 (the registered rule moved to the snapshot): first mark S >= T + 30 s; bet the under if, AT S, clock left <= 300 s, margin >= 20 and line - score_S >= 21.
  R1 (scaled to the clock, a NEW rule chosen on this season): first mark S with 180 <= left <= 420 s, margin >= 20 and (line - score_S) / (left / 60) >= 4.2 points a minute (21 over 5:00, the registered rule's own implied rate); bet the under at that snapshot's price.
python w6_snapshot_emulation.py WORKDIR [--age 120]"""
import sys, json, math, collections, argparse, bisect
import numpy as np
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import w6_independent_check as W6
T, dec, BOOKS, books_at = W6.T, W6.dec, W6.BOOKS, W6.books_at


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('workdir'); ap.add_argument('--age', type=int, default=120); a = ap.parse_args(); Wd = a.workdir
    E = json.load(open(f'{Wd}/espn.json')); cand = json.load(open(f'{Wd}/cand.json')); S0 = W6.spots(Wd)
    Q = collections.defaultdict(lambda: collections.defaultdict(list))
    for l in open(f'{Wd}/q.tsv'):
        t, ev, b, sel, line, px = l.rstrip('\n').split('\t'); Q[(ev, b)][(float(line), sel)].append((float(t), float(line), float(px)))
    for r in Q.values():
        for v in r.values(): v.sort()
    def state(ev, S):
        best = None
        for per, clk, hs, as_, wc in E['pbp'][ev]:
            if per != 2 or hs is None or not wc: continue
            if T(wc) <= S: m, s = clk.split(':') if ':' in clk else ('0', clk); best = (int(m) * 60 + float(s), hs, as_)
            else: break
        return best
    def line_at(ev, b, S):
        # main line at S counted only if both sides re-recorded within AGE seconds
        r = Q.get((ev, b)); L = {}
        if not r: return None
        for (line, sel), rows in r.items():
            ts = [x[0] for x in rows]; i = bisect.bisect_right(ts, S) - 1
            if i >= 0 and S - ts[i] <= a.age: L.setdefault(line, {})[sel] = rows[i]
        L = {ln: v for ln, v in L.items() if 'over' in v and 'under' in v}
        if not L: return None
        ln = min(L, key=lambda x: abs(dec(L[x]['over'][2]) - dec(L[x]['under'][2]))); return ln, L[ln]['under'][2]
    out = {'R0': [], 'R1': [], 'R0_gapAtTrigger': []}; surv = collections.Counter()
    for ev, sp in S0.items():
        fin = sp['final']; tot_T = sp['home'] + sp['away']
        grid = [int(math.ceil((sp['t'] + 30) / 300) * 300 + 300 * k) for k in range(-4, 12)]
        for b in BOOKS:
            # R0 and the "gap at the trigger" variant the shipped slot list implies
            S = next((g for g in grid if g >= sp['t'] + 30), None); st = state(ev, S) if S else None
            if st:
                la = line_at(ev, b, S)
                if la:
                    ln, px = la; left, hs, as_ = st
                    surv['R0 line at snapshot'] += 1
                    if left <= 300 and abs(hs - as_) >= 20:
                        surv['R0 still in window with margin>=20 at S'] += 1
                        if ln - (hs + as_) >= 21: out['R0'].append((ev, b, ln, px, fin)); surv['R0 gap>=21 at S'] += 1
                    if ln - tot_T >= 21: out['R0_gapAtTrigger'].append((ev, b, ln, px, fin)); surv['gap>=21 at trigger (stale score)'] += 1
            # R1: first snapshot with 3:00..7:00 left
            for S in grid:
                st = state(ev, S)
                if not st: continue
                left, hs, as_ = st
                if not (180 <= left <= 420) or abs(hs - as_) < 20: continue
                la = line_at(ev, b, S)
                if not la: continue
                ln, px = la
                if (ln - (hs + as_)) / (left / 60) >= 4.2: out['R1'].append((ev, b, ln, px, fin)); surv['R1 qualifying'] += 1; break
    print('blowout games with a spot:', len(S0), ' (book rows tried:', len(S0) * len(BOOKS), ')'); [print(' ', k, v) for k, v in surv.items()]
    rng = np.random.default_rng(20261229)
    for name, rows in out.items():
        v = [(e, (dec(px) - 1) if fin < ln else -1.0) for e, b, ln, px, fin in rows if fin != ln]
        if len({e for e, _ in v}) < 5: print(f'{name:18s} bets {len(v)} games {len({e for e, _ in v})} (too few)'); continue
        g = collections.defaultdict(lambda: [0.0, 0])
        for e, x in v: g[e][0] += x; g[e][1] += 1
        arr = np.array(list(g.values())); m = arr[rng.integers(0, len(arr), (2000, len(arr)))].sum(1); m = m[:, 0] / m[:, 1]
        print(f'{name:18s} bets {len(v):4d} games {len(arr):4d} win {np.mean([x > 0 for _, x in v]):.3f} return {100*np.mean([x for _, x in v]):+6.1f}% [{100*np.percentile(m,2.5):+.1f}, {100*np.percentile(m,97.5):+.1f}]')


if __name__ == '__main__': main()

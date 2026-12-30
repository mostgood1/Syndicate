"""Highest qualifying book vs agreement (exploratory; men's 2025-26 snapshots). Rule as shown (3:00-6:00 left, lead 20+, 4.2/min, line age < 60 s, any sportsbook, price >= -125). One row per game: at the game's first snapshot where ANY book qualifies, take the qualifying book with the highest total (ties: best under price, then name). dev = that line minus the median of the OTHER books' totals at that snapshot.  python w6_top_book.py TIMELINES CACHE"""
import sys, json, numpy as np, collections
sys.path.insert(0, '.'); import w6_scaled_stress as X
Gs = X.games(sys.argv[1]); rows = json.load(open(sys.argv[2])); gm = {g['id']: g for g in Gs}
done = set(); out = []
for S, evid, gid, ct, lines in sorted(rows, key=lambda r: r[0]):
    if gid in done: continue
    g = gm[gid]; s = X.st(g, S)
    if not s: continue
    left, hs, as_ = s
    if not (180 <= left <= 360) or abs(hs - as_) < 20: continue
    q = [(l[2], l[3], l[0]) for l in lines if S - l[1] < 60 and l[1] > ct and l[3] >= -125 and l[2] - (hs + as_) >= 4.2 * left / 60 and l[0] not in ('kalshi', 'polymarket')]
    if not q: continue
    done.add(gid); line, px, bk = sorted(q, key=lambda x: (-x[0], -x[1], x[2]))[0]; oth = [l[2] for l in lines if l[0] != bk and S - l[1] <= 120]; fin = g['hs'] + g['as_']
    out.append(dict(ev=gid, book=bk, margin=abs(hs - as_), line=line, px=px, win=None if fin == line else fin < line, dev=(line - np.median(oth)) if len(oth) >= 2 else None, n_q=len(q)))
print('games with at least one qualifying book:', len(out))
X.rep(out, 'highest qualifying book, all')
for lo, hi, nm in ((-99, 1, 'line at or below the median of others'), (1, 3, 'line 1 to under 3 above the others'), (3, 99, 'line 3+ above the others')): X.rep(out, f'  {nm}', lambda r, lo=lo, hi=hi: r['dev'] is not None and lo <= r['dev'] < hi)
X.rep(out, '  books agree (within 1)', lambda r: r['dev'] is not None and abs(r['dev']) <= 1)
for nm, f in (('lead 20-29', lambda r: r['margin'] < 30), ('lead 30+', lambda r: r['margin'] >= 30)): X.rep(out, f'  {nm}', f); X.rep(out, f'    {nm}, 3+ above others', lambda r, f=f: f(r) and r['dev'] is not None and r['dev'] >= 3); X.rep(out, f'    {nm}, books agree (<3)', lambda r, f=f: f(r) and r['dev'] is not None and r['dev'] < 3)
print('which books were the highest:', collections.Counter(r['book'] for r in out).most_common(6))
print('rows with fewer than 2 other books to compare (dev not defined):', sum(r['dev'] is None for r in out), '; bins below are a partition: dev<1, 1<=dev<3, dev>=3 (+ the undefined rows); the "agree within 1" row OVERLAPS the first two bins')

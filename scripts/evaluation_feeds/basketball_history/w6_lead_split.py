"""Lead-size split (20-29 vs 30+), found AFTER the fact, so exploratory. Men's 2025-26 snapshots (stress cache).  python w6_lead_split.py TIMELINES CACHE"""
import sys, json
sys.path.insert(0, '.'); import w6_scaled_stress as X
Gs = X.games(sys.argv[1]); rows = json.load(open(sys.argv[2])); gm = {g['id']: g for g in Gs}


def run(book=None, lo=180, hi=360, age=60, minpx=-125, state='S'):
    seen = set(); out = []
    for S, evid, gid, ct, lines in sorted(rows, key=lambda r: r[0]):
        g = gm[gid]
        for bk, lu, line, px, pxo in lines:
            if (book and bk != book) or (evid, bk) in seen or lu <= ct or S - lu >= age or px < minpx: continue
            s = X.st(g, S if state == 'S' else lu)
            if not s: continue
            left, hs, as_ = s
            if not (lo <= left <= hi) or abs(hs - as_) < 20 or line - (hs + as_) < 4.2 * left / 60: continue
            seen.add((evid, bk)); fin = g['hs'] + g['as_']
            out.append(dict(ev=gid, book=bk, margin=abs(hs - as_), line=line, px=px, win=None if fin == line else fin < line))
    return out


print('=== A. Fanatics, rule as shown (3:00-6:00, price >= -125), line age < 60 s ===')
for st in ('S', 'lu'):
    b = run('fanatics', state=st); print(f'  score taken at {"the snapshot" if st == "S" else "the line own update time"}:')
    X.rep(b, '    ALL', lambda r: True); X.rep(b, '    lead 20-29', lambda r: r['margin'] < 30); X.rep(b, '    lead 30+', lambda r: r['margin'] >= 30)
print('\n=== B. Does the gap appear at the other books? registered rule (3:00-7:00, age<=120, any price), score at snapshot ===')
base = X.bets(Gs, rows, 'S', 120)
for bk in ['ALL'] + sorted({r['book'] for r in base}):
    sel = (lambda r: True) if bk == 'ALL' else (lambda r, bk=bk: r['book'] == bk)
    print(f'  {bk}'); X.rep(base, '    lead 20-29', lambda r, sel=sel: sel(r) and r['margin'] < 30); X.rep(base, '    lead 30+', lambda r, sel=sel: sel(r) and r['margin'] >= 30)
print('\n=== C. Non-Fanatics books pooled, rule as shown (3:00-6:00, age<60), any price ===')
oth = [r for r in run(None, minpx=-99999) if r['book'] != 'fanatics']
X.rep(oth, '  lead 20-29', lambda r: r['margin'] < 30); X.rep(oth, '  lead 30+', lambda r: r['margin'] >= 30)

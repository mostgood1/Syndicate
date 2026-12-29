"""Rule-as-shown check for the Ask blowout-under flag (PR 555): Fanatics, 2nd half, margin >= 20, 3:00-6:00 left, (line - score)/minutes left >= 4.2, line updated < 90 s before the snapshot, under price -125 or better.
One bet per game, first snapshot that meets ALL limits. Official final incl. overtime. Uses the stress cache (men's 2025-26 snapshots).  python w6_flag_check.py TIMELINES CACHE"""
import sys, json, numpy as np
sys.path.insert(0, '.'); import w6_scaled_stress as X
Gs = X.games(sys.argv[1]); rows = json.load(open(sys.argv[2])); gm = {g['id']: g for g in Gs}


def run(lo=180, hi=360, age=90, minpx=-125, book='fanatics', state='S'):
    seen = set(); out = []
    for S, evid, gid, ct, lines in sorted(rows, key=lambda r: r[0]):
        g = gm[gid]
        for bk, lu, line, px, pxo in lines:
            if bk != book or (evid, bk) in seen or lu <= ct or S - lu >= age or px < minpx: continue
            s = X.st(g, S if state == 'S' else lu)
            if not s: continue
            left, hs, as_ = s
            if not (lo <= left <= hi) or abs(hs - as_) < 20 or line - (hs + as_) < 4.2 * left / 60: continue
            seen.add((evid, bk)); end2h = g['tl'][-1][2] + g['tl'][-1][3]; fin = g['hs'] + g['as_']
            out.append(dict(ev=gid, book=bk, S=S, age=S - lu, margin=abs(hs - as_), left=left, rate=(line - hs - as_) / (left / 60), line=line, px=px, win=None if fin == line else fin < line, final=fin, ot=fin > end2h + 0.5, day=g['d']))
    return out


for name, kw in (('AS SHOWN: 3:00-6:00, age<90 s, price >= -125', {}), ('same, any price', dict(minpx=-99999)), ('window 3:00-7:00 (registered), age<=120, any price (baseline)', dict(hi=420, age=121, minpx=-99999)), ('3:00-7:00, age<90, price >= -125', dict(hi=420)), ('3:00-6:00, age<90, any price', dict(minpx=-99999)), ('AS SHOWN, state at the line\'s own update time', dict(state='lu'))):
    b = run(**kw); X.rep(b, name)
    if name.startswith('AS SHOWN: '):
        ot = [r for r in b if r['ot']]; print(f'    games that went to overtime: {len(ot)} of {len(b)}; their win share {np.mean([r["win"] for r in ot if r["win"] is not None]) if ot else 0:.2f}')
        X.rep(b, '    excluding games that went to overtime', lambda r: not r['ot'])
        X.rep(b, '    lead 20-29', lambda r: r['margin'] < 30); X.rep(b, '    lead 30+', lambda r: r['margin'] >= 30)
        print('    ages of the bets: median %.0f s, share < 60 s %.2f' % (np.median([r['age'] for r in b]), np.mean([r['age'] < 60 for r in b])))
print('\n-- line-age cutoff, rule as shown otherwise --')
for a in (30, 60, 90, 121):
    X.rep(run(age=a), f'age < {a} s'); X.rep(run(age=a, state='lu'), f'age < {a} s, state at own update time')

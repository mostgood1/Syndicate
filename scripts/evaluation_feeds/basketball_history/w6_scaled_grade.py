"""FROZEN grader for the clock-scaled blowout under (R1) on Odds API historical snapshots. Written and committed before any price arrived. Read-only; no credits.
Rule (prereg_2026-12-29_w6_clock_scaled_rule.md): at a snapshot S, a game qualifies for a book when, from ESPN play-by-play at S, the 2nd half has 180-420 s left, the margin is >= 20, and that book's full-game total (live, last_update after tip-off and within AGE s of S)
is >= 4.2 x minutes-left above the combined score. Bet the UNDER at that book at the snapshot price (one bet per game and book: the first qualifying snapshot). Push void. Final = ESPN official final.
Verdict age limit AGE=120 s (primary); 60 and 300 are shown only for information.
  python w6_scaled_grade.py TIMELINES.json SNAPDIR  [--local]     SNAPDIR on the live box via `ssh syndicate-ro` unless --local"""
import sys, json, gzip, bisect, subprocess, datetime as dt, collections, importlib.util, os
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('slc', str(HERE.parent / 'strict_live_cells.py')); slc = importlib.util.module_from_spec(s); sys.modules['slc'] = slc; s.loader.exec_module(slc)
RATE = 4.2; PRIMARY_AGE = 120
tp = lambda x: dt.datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp()
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p


def snaps(d, local):
    if local: return [(f, lambda f=f: json.load(gzip.open(f'{d}/{f}', 'rt'))) for f in sorted(os.listdir(d)) if (f.startswith('snap_') or f.startswith('check_')) and f.endswith('.json.gz')]
    names = subprocess.run(['ssh', 'syndicate-ro', f'ls {d}'], capture_output=True, text=True).stdout.split()
    def get(f):                                  # I/O only: retry a dropped ssh; fail loudly rather than skip a snapshot
        for k in range(4):
            out = subprocess.run(['ssh', 'syndicate-ro', f'zcat {d}/{f}'], capture_output=True, text=True).stdout
            if out.strip(): return json.loads(out)
        raise SystemExit(f'unreadable snapshot {f} after 4 tries')
    return [(f, lambda f=f: get(f)) for f in names if (f.startswith('snap_') or f.startswith('check_')) and f.endswith('.json.gz')]


def build(timelines, sd, local):
    G = [dict(g, hn=slc.norm(g['h']), an=slc.norm(g['a'])) for g in json.load(open(timelines))]
    by_day = collections.defaultdict(list)
    for g in G: by_day[g['d']].append(g)
    for g in G: g['ts'] = [x[0] for x in g['tl']]
    match = {}; rows = []; seen = set(); n_snap = 0; n_live_ev = 0
    for name, get in snaps(sd, local):
        body = get(); S = tp(body['timestamp']); n_snap += 1
        for ev in body.get('data', []):
            ct = tp(ev['commence_time'])
            if not (ct < S < ct + 4 * 3600): continue
            n_live_ev += 1
            if ev['id'] not in match:
                hn, an = slc.norm(ev['home_team']), slc.norm(ev['away_team']); day = dt.datetime.fromtimestamp(ct - 6 * 3600, dt.timezone.utc).date(); best = None
                for dd in (-1, 0, 1):
                    for g in by_day.get(str(day + dt.timedelta(days=dd)), []):
                        if slc.name_match(g['hn'], hn) and slc.name_match(g['an'], an):
                            sc = (1000 if g['hn'] == hn and g['an'] == an else 0) + min(len(g['hn']), len(hn)); best = best if best and best[0] >= sc else (sc, g)
                match[ev['id']] = best[1] if best else None
            g = match[ev['id']]
            if not g: continue
            i = bisect.bisect_right(g['ts'], S) - 1
            if i < 0: continue
            left, hs, as_ = g['tl'][i][1:]
            if not (180 <= left <= 420) or abs(hs - as_) < 20: continue
            for bk in ev.get('bookmakers', []):
                if (ev['id'], bk['key']) in seen: continue
                for m in bk.get('markets', []):
                    if m.get('key') != 'totals': continue
                    lu = tp(m.get('last_update') or bk.get('last_update') or body['timestamp']); o = {x['name']: x for x in m.get('outcomes', [])}
                    if 'Over' not in o or 'Under' not in o or lu <= ct: continue
                    line = o['Under']['point']
                    if line - (hs + as_) < RATE * left / 60: continue
                    seen.add((ev['id'], bk['key'])); fin = g['hs'] + g['as_']
                    rows.append(dict(ev=ev['id'], book=bk['key'], day=g['d'], snap=S, age=S - lu, margin=abs(hs - as_), left=left, rate=(line - hs - as_) / (left / 60), line=line, px=o['Under']['price'], win=None if fin == line else fin < line, final=fin))
    print(f'snapshots read {n_snap}; live game-snapshots {n_live_ev}; games matched to ESPN {sum(1 for v in match.values() if v)} of {len(match)}; qualifying bets (any age) {len(rows)}')
    return rows


def rep(rows, name, sel):
    v = [r for r in rows if sel(r) and r['win'] is not None]; g = collections.defaultdict(lambda: [0.0, 0])
    for r in v: g[r['ev']][0] += (dec(r['px']) - 1) if r['win'] else -1.0; g[r['ev']][1] += 1
    if len(g) < 5: print(f'{name:36s} bets {len(v):4d} games {len(g):4d} (too few)'); return None
    a = np.array(list(g.values())); m = a[np.random.default_rng(20261229).integers(0, len(a), (2000, len(a)))].sum(1); m = m[:, 0] / m[:, 1]
    lo, hi = np.percentile(m, [2.5, 97.5]); ret = a[:, 0].sum() / a[:, 1].sum()
    print(f'{name:36s} bets {len(v):4d} games {len(a):4d} win {np.mean([r["win"] for r in v]):.3f} return {100*ret:+6.1f}% [{100*lo:+.1f}, {100*hi:+.1f}]'); return len(a), ret, lo


def main():
    rows = build(sys.argv[1], sys.argv[2], '--local' in sys.argv)
    ages = sorted(r['age'] for r in rows)
    if ages: print('update age of qualifying lines: median %.0f s, share <=60 %.2f, <=120 %.2f, <=300 %.2f' % (np.median(ages), *(np.mean([x <= c for x in ages]) for c in (60, 120, 300))))
    for age in (60, 300): rep(rows, f'(information) age <= {age} s', lambda r, age=age: r['age'] <= age)
    R = [r for r in rows if r['age'] <= PRIMARY_AGE]; print(f'\n=== VERDICT SET: age <= {PRIMARY_AGE} s ===')
    res = rep(R, 'ALL books pooled', lambda r: True)
    for b in sorted({r['book'] for r in R}): rep(R, f'book {b}', lambda r, b=b: r['book'] == b)
    for w in sorted({dt.date.fromisoformat(r['day']).isocalendar()[:2] for r in R}): rep(R, f'week {w[0]}-{w[1]}', lambda r, w=w: dt.date.fromisoformat(r['day']).isocalendar()[:2] == w)
    for lo, hi in ((20, 24), (25, 29), (30, 99)): rep(R, f'margin {lo}-{hi}', lambda r, lo=lo, hi=hi: lo <= r['margin'] <= hi)
    for lo, hi in ((180, 240), (240, 300), (300, 360), (360, 421)): rep(R, f'left {lo//60}:{lo%60:02d}-{hi//60}:{hi%60:02d}', lambda r, lo=lo, hi=hi: lo <= r['left'] < hi)
    for lo, hi in ((4.2, 4.8), (4.8, 5.5), (5.5, 99)): rep(R, f'rate {lo}-{hi}', lambda r, lo=lo, hi=hi: lo <= r['rate'] < hi)
    if res: n, ret, lo = res; print(f'\nPASS MARK (>=300 games, lower bound > 0, return >= +5%): games {n}, return {100*ret:+.1f}%, lower {100*lo:+.1f}% -> {"PASS" if n >= 300 and lo > 0 and ret >= 0.05 else "FAIL"}')
    else: print('\nPASS MARK: FAIL (too few games)')


if __name__ == '__main__': main()

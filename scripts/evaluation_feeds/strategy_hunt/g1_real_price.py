"""G1 at DraftKings/Fanatics prices (prereg_2026-12-25_g1_real_price.md). One slate at a time, so memory stays small.
ulimit -v 1200000; python g1_real_price.py"""
import sys, os, json, bisect, collections, subprocess, urllib.request, datetime as dt
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], '.']
import college_exec as C, numpy as np
B = '/home/mostgood/syndicate-prod/data/ncaab_source'; BK = ('draftkings', 'fanatics')
TS = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()


def lines(cmd):
    p = subprocess.Popen(['nice', 'ssh', 'syndicate-ro', cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for l in p.stdout:
        try: yield json.loads(l)
        except ValueError: pass
    p.wait()


def finals(d):
    out = []
    for k in (0, 1):
        u = f'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d + dt.timedelta(days=k):%Y%m%d}&limit=500&groups=50'
        for e in json.load(urllib.request.urlopen(u, timeout=30)).get('events', []):
            c = e['competitions'][0]; t = {x['homeAway']: x for x in c['competitors']}
            if c['status']['type'].get('completed'): out.append((TS(e['date']), C.norm(t['home']['team']['displayName']), C.norm(t['away']['team']['displayName']), float(t['home']['score']), float(t['away']['score'])))
    return out


def day(d, price):
    batch, meta, run = {}, {}, {}
    for r in lines(f'cat {B}/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl'):
        if r.get('market') != 'totals' or r.get('segment') != 'full': continue
        e = r['event_id']; t = TS(r['recorded_at']); meta.setdefault(e, (r['home_team'], r['away_team'], t))
        if r.get('state_home_score') is not None:
            a, b = run.get(e, (0, 0)); run[e] = (max(a, float(r['state_home_score'])), max(b, float(r['state_away_score'])))
        f = r.get('market_fair_prob')
        if f is None or r.get('line') is None: continue
        k = (e, t)
        if k not in batch or abs(f - .5) < abs(batch[k][1] - .5): batch[k] = (float(r['line']), f, r.get('model_home_win_prob'), r.get('edge_pp'), r.get('priceable'), r.get('quote_age_seconds'))
    fl, seen = [], set()
    for (e, t), (L, f, m, ed, pr, qa) in sorted(batch.items(), key=lambda x: x[0][1]):
        if ed is None or m is None or not pr or qa is None or qa > 120 or abs(ed) < 10 or (e, L, ed > 0) in seen: continue
        seen.add((e, L, ed > 0)); up = ed > 0; fl.append(dict(e=e, t=t, L=L, up=up, mk='totals', pm=m if up else 1 - m, pf=f if up else 1 - f, day=str(d)))
    F = finals(d); sim = lambda a, b: C.difflib.SequenceMatcher(None, a, b).ratio(); fin = {}
    for e in {x['e'] for x in fl}:
        h, a, t0 = meta[e]; h, a = C.norm(h), C.norm(a); best = (0, None)
        for t, fh, fa, hs, as_ in F:
            if not -2 * 3600 <= t0 - t <= 6 * 3600: continue
            for s, v in ((min(sim(h, fh), sim(a, fa)), (hs, as_)), (min(sim(h, fa), sim(a, fh)), (as_, hs))):
                if s > best[0]: best = (s, v)
        if best[0] >= .72 and run.get(e, (0, 0))[0] <= best[1][0] and run.get(e, (0, 0))[1] <= best[1][1]: fin[e] = best[1]
    res = [dict(f, tot=sum(fin[f['e']])) for f in fl if f['e'] in fin]
    if not price: return fl, res
    ev = set(fin); q = collections.defaultdict(lambda: ([], [], [])); polls = collections.defaultdict(list); names = subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/tracking/book_quotes'], capture_output=True, text=True).stdout.split()
    fn = next((x for x in (f'{d}.jsonl.gz', f'{d}.jsonl') if x in names), None)
    if fn:
        g = ' '.join(f"-e 'bookmaker.:.{b}.,.market.:.totals.,.segment.:.full'" for b in BK)
        for r in lines(f'zcat -f {B}/tracking/book_quotes/{fn} | grep -a {g}'):
            if r['event_id'] in ev: h = q[(r['event_id'], r['bookmaker'], r['selection'])]; h[0].append(TS(r['captured_at'])); h[1].append(float(r['line'])); h[2].append(float(r['price']))
    for r in lines(f'cat {B}/tracking/book_quotes_heartbeat/{d}.jsonl'):
        for e in ev.intersection(r['events']):
            for b in BK:
                if b in r['books']: polls[(e, b)].append(TS(r['captured_at']))
    for f in res:
        for tag, age in (('fresh', 20), ('loose', 180)):
            best = None
            for b in BK:
                P = polls[(f['e'], b)]; i = bisect.bisect_left(P, f['t'] + 30)
                if i == len(P) or P[i] - f['t'] > 330: continue
                s = []
                for sel in ('over', 'under'):
                    h = q.get((f['e'], b, sel)); k = bisect.bisect_right(h[0], P[i] + 1) - 1 if h else -1
                    if k >= 0: s.append((h[1][k], h[2][k], P[i] - h[0][k]))
                if len(s) < 2 or s[0][0] != s[1][0] or min(s[0][2], s[1][2]) > age: continue
                me, op = (s[0], s[1]) if f['up'] else (s[1], s[0]); k = (-me[0] if f['up'] else me[0], C.dec(me[1]))
                if best is None or k > best[0]: best = (k, me[0], C.dec(me[1]), C.dec(op[1]))
            if best:
                _, L, a, o = best; w = C.settle('totals', f['up'], L, f['tot'], 0)
                if w is not None: f[tag] = (w, (1 / a) / (1 / a + 1 / o), (a if w else 0) - 1, (0 if w else o) - 1)
    return fl, res


def ci(v):
    g = collections.defaultdict(lambda: [0.0, 0])
    for e, x in v: g[e][0] += x; g[e][1] += 1
    a = np.array(list(g.values())); r = np.random.default_rng(20261225); s = a[r.integers(0, len(a), (2000, len(a)))].sum(1); m = s[:, 0] / s[:, 1]; return np.mean([x for _, x in v]), np.percentile(m, 5), np.percentile(m, 95), len(a)


def show(n, v):
    if len(v) < 10: print(f'{n:44s}{len(v)} too few'); return
    m, lo, hi, g = ci(v); print(f'{n:44s}{len(v):5d}/{g:4d}g {100 * m:+6.1f} [{100 * lo:+.1f}, {100 * hi:+.1f}]')


def main():
    n = g = 0
    for k in range(10):
        fl, _ = day(dt.date(2026, 12, 1) + dt.timedelta(days=k), False); n += len(fl); g += len({f['e'] for f in fl})
    print(f'rebuild check 12-01..12-10: {n} flags / {g} games (published 755 / 222)', flush=True); R = []; tot = 0
    for k in range(14):
        d = dt.date(2026, 12, 11) + dt.timedelta(days=k); fl, res = day(d, True); tot += len(fl); R += res; print(d, len(fl), 'flags', len(res), 'graded', sum('fresh' in r for r in res), 'with a fresh price', flush=True)
    print(f'flags {tot}, joined {len(R)}')
    reg = [(r['e'], C.settle('totals', r['up'], r['L'], r['tot'], 0) - r['pf']) for r in R if r['tot'] != r['L']]; show('hit minus ledger fair at the flag (points)', reg)
    for tag in ('fresh', 'loose'):
        X = [r for r in R if tag in r]
        if not X: continue
        print(f"-- {tag}: win {np.mean([r[tag][0] for r in X]):.3f} price {np.mean([r[tag][1] for r in X]):.3f} model {np.mean([r['pm'] for r in X]):.3f}"); one = {}
        for r in X: one.setdefault(r['e'], r)
        for nm, S in (('all', X), ('12-11..12-17', [r for r in X if r['day'] <= '2026-12-17']), ('12-18..12-24', [r for r in X if r['day'] > '2026-12-17']), ('one per game', list(one.values()))):
            show(f'{tag} {nm}: hit minus price chance', [(r['e'], r[tag][0] - r[tag][1]) for r in S]); show(f'{tag} {nm}: return %', [(r['e'], r[tag][2]) for r in S])
        show(f'{tag} control, other side: return %', [(r['e'], r[tag][3]) for r in X])
    X = [(r['e'], r['fresh'][0] - r['fresh'][1]) for r in R if 'fresh' in r]; m, lo, hi, gm = ci(X)
    print('VERDICT (real-price version):', 'PASS' if gm >= 150 and lo > 0 else 'FAIL' if hi < .03 else 'HOLD to 01-07')


main()

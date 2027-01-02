"""W1 rule at the other books' women's live totals (W1-ALT). Rule, pass mark and sample size: .syndicate/prereg_2026-12-28_wncaab_live_totals_other_books.md
(committed before this script was run on outcomes). Research-only, read-only, betting change: no.
  python wncaab_other_books.py pull  WORKDIR [--start 2026-11-02 --end 2026-12-28]   # ssh read-only: ledger totals rows (with books_key), in-play quotes of 6 books, polls, ESPN finals
  python wncaab_other_books.py count WORKDIR     # clean / final game counts and qualifying bets per book; reads NO outcome
  python wncaab_other_books.py grade WORKDIR     # the registered read: clean set per book; the final set only for a book that passed
Run under `ulimit -v 1200000`, nice, one job at a time."""
import argparse, bisect, collections, datetime as dt, json, math, os, subprocess, sys, urllib.request
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
B = '/home/mostgood/syndicate-prod/data'; SP = 'wncaab'
BOOKS = ('betrivers', 'betmgm', 'fanduel', 'bovada', 'caesars'); ALL = BOOKS + ('draftkings',)
CLEAN = ('2026-11-08', '2026-12-21'); FINAL = ('2026-12-22', '2026-12-28'); SEED = 20261229
T = lambda s: f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
F = lambda x: float(x) if x not in ('', 'None', None) else None


def cat(path):
    p = subprocess.Popen(['nice', 'ssh', 'syndicate-ro', f'zcat -f {path}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for line in p.stdout:
        try: yield json.loads(line)
        except ValueError: pass
    p.wait()


def tsv(f, *x): f.write('\t'.join('' if v is None else str(v) for v in x) + '\n')


def pull(W, start, end):
    os.makedirs(W, exist_ok=True)
    L, Q, H = (open(f'{W}/{k}_{SP}.tsv', 'w') for k in ('led', 'dkfa', 'hb'))
    names = subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{SP}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split()
    d = start
    while d <= end:
        for r in cat(f'{B}/{SP}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl'):
            if r.get('segment') != 'full' or r.get('market') != 'totals': continue
            tsv(L, d, T(r['recorded_at']), r['event_id'], r['home_team'], r['away_team'], r['market'], r['line'], r['model_home_win_prob'], r['market_fair_prob'], r['edge_pp'], int(bool(r.get('priceable'))),
                r.get('quote_age_seconds'), T(r.get('live_state_as_of')), r.get('state_period'), r.get('state_clock_seconds'), r.get('state_home_score'), r.get('state_away_score'),
                r.get('home_score'), r.get('away_score'), r.get('model_margin_mean'), r.get('model_total_mean'), r.get('withheld_reason'), r.get('books_key'))
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{d}.{ext}' not in names: continue
            for r in cat(f'{B}/{SP}_source/tracking/book_quotes/{d}.{ext}'):
                if r.get('kind') != 'game' or r.get('segment') != 'full' or r.get('market') != 'totals' or r.get('bookmaker') not in ALL: continue
                if T(r['captured_at']) < T(r['commence_time']): continue
                tsv(Q, T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], T(r['commence_time']), r['home_team'], r['away_team'], r['bookmaker'], r['market'], r['segment'], r['selection'], r.get('line'), r['price'])
            break
        for r in cat(f'{B}/{SP}_source/tracking/book_quotes_heartbeat/{d}.jsonl'):
            tsv(H, T(r['captured_at']), ','.join(r['events']), ','.join(r['books']))
        d += dt.timedelta(days=1); print(d, flush=True)
    for f in (L, Q, H): f.close()
    fin = []; d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        u = f'https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50'
        try: j = json.load(urllib.request.urlopen(u, timeout=30))
        except Exception as e: print('espn', d, e); d += dt.timedelta(days=1); continue
        for e in j.get('events', []):
            c = e['competitions'][0]; t = {x['homeAway']: x for x in c['competitors']}
            fin.append({'id': e['id'], 't': T(e['date']), 'done': bool(c['status']['type'].get('completed')), 'h': t['home']['team'].get('displayName'), 'a': t['away']['team'].get('displayName'), 'hs': t['home'].get('score'), 'as': t['away'].get('score')})
        d += dt.timedelta(days=1)
    json.dump({SP: fin}, open(f'{W}/finals.json', 'w')); print('finals', len(fin))


def load_exec(W):
    sys.argv = ['college_exec', W]; import college_exec as C; return C


def quotes_b(W, evs):
    """college_exec.quotes with the book filter widened to all six books."""
    q = collections.defaultdict(lambda: ([], [], [])); anyrow = collections.defaultdict(list)
    for line in open(f'{W}/dkfa_{SP}.tsv'):
        p = line.rstrip('\n').split('\t')
        if p[2] not in evs: continue
        t = float(p[0]); anyrow[(p[2], p[6])].append(t)
        h = q[(p[2], p[6], p[7], p[9])]; h[0].append(t); h[1].append(F(p[10])); h[2].append(float(p[11]))
    for h in q.values():
        o = np.argsort(np.array(h[0]), kind='stable'); h[0][:], h[1][:], h[2][:] = [[c[i] for i in o] for c in h]
    for v in anyrow.values(): v.sort()
    polls = collections.defaultdict(list)
    for line in open(f'{W}/hb_{SP}.tsv'):
        t, ev, bk = line.rstrip('\n').split('\t'); bs = set(bk.split(',')) & set(ALL)
        for e in ev.split(','):
            if e in evs:
                for b in bs: polls[(e, b)].append(float(t))
    for v in polls.values(): v.sort()
    return q, anyrow, polls


def named(rows, book, line, c):
    for p in rows:
        t = float(p[1])
        if c - 20 <= t <= c + 75 and len(p) > 22 and book in (p[22] or '').split(',') and F(p[6]) == line: return True
    return False


def snaps(led):
    out = []
    for e, rows in led.items():
        seen = set()
        for p in sorted(rows, key=lambda p: float(p[1])):
            mean, st, clk, per = F(p[20]), F(p[12]), F(p[14]), F(p[13])
            if None in (mean, st, clk, per) or float(p[1]) - st > 120: continue
            left = (4 - per) * 10 + clk / 60
            if left <= 0.5 or left > 40: continue
            k = int(left // 4)
            if k in seen: continue
            seen.add(k); out.append(dict(e=e, day=p[0], t=float(p[1]), mean=mean, left=left))
    return out


def ci(items, a=0.5, n=2000):
    g = collections.defaultdict(lambda: [0.0, 0])
    for e, x in items: g[e][0] += x; g[e][1] += 1
    v = np.array(list(g.values()))
    if len(v) < 5: return float('nan'), float('nan')
    ix = np.random.default_rng(SEED).integers(0, len(v), (n, len(v))); s = v[ix].sum(1); m = s[:, 0] / s[:, 1]
    return float(np.percentile(m, a)), float(np.percentile(m, 100 - a))


def run(W, grade):
    C = load_exec(W)
    led = collections.defaultdict(list); meta = {}
    for line in open(f'{W}/led_{SP}.tsv'):
        p = line.rstrip('\n').split('\t'); meta.setdefault(p[2], (p[3], p[4], float(p[1]), p[0])); led[p[2]].append(p)
    dk = {l.split('\t')[2] for l in open(f'{W}/dkfa_{SP}.tsv') if l.split('\t')[6] == 'draftkings'}
    day = {e: m[3] for e, m in meta.items()}
    clean = {e for e in led if CLEAN[0] <= day[e] <= CLEAN[1] and e not in dk}
    final = {e for e in led if FINAL[0] <= day[e] <= FINAL[1]}
    print(f'ledger games {len(led)}; clean (no DraftKings in-play quote, {CLEAN[0]}..{CLEAN[1]}): {len(clean)}; final ({FINAL[0]}..{FINAL[1]}): {len(final)}')
    S = snaps(led); Q = quotes_b(W, clean | final)
    fin, bad = (C.join(SP, led, meta) if grade else ({}, {}))
    res = {}
    for b in BOOKS:
        bets = {'clean': [], 'final': []}
        for s in S:
            grp = 'clean' if s['e'] in clean else 'final' if s['e'] in final else None
            if grp is None: continue
            r = C.price(Q, s['e'], b, 'totals', s['t'] + 30, live=1e9)
            if not r: continue
            c, ov, un = r
            if C.price(Q, s['e'], b, 'totals', s['t'] + 30, live=20) is None and not named(led[s['e']], b, ov[0], c): continue
            x = max(-3, min(3, (s['mean'] - ov[0]) / (13 * math.sqrt(s['left'] / 40))))
            if abs(x) < 0.5: continue
            bets[grp].append((s, x > 0, ov if x > 0 else un))
        res[b] = bets
        print(f'{b:10s} qualifying bets clean {len(bets["clean"]):5d} in {len({s["e"] for s,_,_ in bets["clean"]}):4d} games | final {len(bets["final"]):5d} in {len({s["e"] for s,_,_ in bets["final"]}):4d} games')
    if not grade: return
    unm = len([e for e in clean | final if e not in fin]); print(f'finals unmatched: {unm} of {len(clean | final)} games {dict(bad)}')
    for b in BOOKS:
        out = {}
        for grp in ('clean', 'final'):
            rets = []
            for s, up, me in res[b][grp]:
                if s['e'] not in fin: continue
                w = C.settle('totals', up, me[0], *fin[s['e']][:2]); rets.append((s['e'], 0.0 if w is None else C.dec(me[1]) - 1 if w else -1.0))
            out[grp] = rets
        r = out['clean']; g = len({e for e, _ in r})
        if r:
            lo, hi = ci(r); m = float(np.mean([x for _, x in r]))
            v = 'PASS' if g >= 100 and lo > 0 else 'FAIL' if g >= 100 and hi < 0.02 else 'OPEN'
        else: m = lo = hi = float('nan'); v = 'OPEN'
        print(f'{b:10s} CLEAN bets {len(r):4d} games {g:4d} return {100*m:+6.1f}% [{100*lo:+.1f}, {100*hi:+.1f}] (99%) -> {v}')
        if v == 'PASS':
            f = out['final']; gf = len({e for e, _ in f}); mf = float(np.mean([x for _, x in f])) if f else float('nan')
            print(f'{"":10s} FINAL bets {len(f)} games {gf} return {100*mf:+.1f}% -> {"CONFIRMED" if gf >= 40 and mf > 0 else "not confirmed"}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('mode', choices=['pull', 'count', 'grade']); ap.add_argument('workdir')
    ap.add_argument('--start', default='2026-11-02'); ap.add_argument('--end', default='2026-12-28'); a = ap.parse_args()
    if a.mode == 'pull': pull(a.workdir, dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end))
    else: run(a.workdir, a.mode == 'grade')

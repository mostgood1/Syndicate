"""Forward grader for .syndicate/prereg_2026-12-29_ncaab_tight_halftime_unders.md (men's college, UNDER at DraftKings at the start of the 2nd half, halftime lead <= 4). Research-only.
  python ncaab_tight_under_forward.py pull  WORKDIR --start 2026-12-29 --end <date>    # read-only ssh: ledger rows of the spot, DK/FanDuel/Fanatics in-play totals, polls; ESPN finals (not in count mode)
  python ncaab_tight_under_forward.py count WORKDIR                                    # qualifying games per book; reads NO outcome
  python ncaab_tight_under_forward.py grade WORKDIR [--allow-early]                    # refused below 150 distinct DraftKings games (the registered read point), unless --allow-early (tests on old slates only)
Run under ulimit -v 1200000, nice, one job at a time."""
import argparse, bisect, collections, datetime as dt, json, os, subprocess, sys, urllib.request
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
B = '/home/mostgood/syndicate-prod/data'; SP = 'ncaab'; BOOKS = ('draftkings', 'fanduel', 'fanatics'); NEED = 150; SEED = 20261229
T = lambda s: f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
F = lambda x: float(x) if x not in ('', 'None', None) else None


def cat(cmd):
    p = subprocess.Popen(['nice', 'ssh', 'syndicate-ro', cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for line in p.stdout:
        try: yield json.loads(line)
        except ValueError: pass
    p.wait()


def tsv(f, *x): f.write('\t'.join('' if v is None else str(v) for v in x) + '\n')


def pull(W, start, end, finals=True):
    os.makedirs(W, exist_ok=True)
    L, Q, H = (open(f'{W}/{k}_{SP}.tsv', 'w') for k in ('led', 'dkfa', 'hb'))
    names = subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{SP}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split()
    d = start
    while d <= end:
        for r in cat(f'grep -a -E .state_period.:2,.state_clock_seconds.:1[12][0-9][0-9] {B}/{SP}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl | grep -a totals | grep -a full'):
            tsv(L, d, T(r['recorded_at']), r['event_id'], r['home_team'], r['away_team'], r['market'], r['line'], r['model_home_win_prob'], r['market_fair_prob'], r['edge_pp'], int(bool(r.get('priceable'))), r.get('quote_age_seconds'),
                T(r.get('live_state_as_of')), r.get('state_period'), r.get('state_clock_seconds'), r.get('state_home_score'), r.get('state_away_score'), r.get('home_score'), r.get('away_score'), r.get('model_margin_mean'), r.get('model_total_mean'), r.get('withheld_reason'), r.get('books_key'))
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{d}.{ext}' not in names: continue
            for r in cat(f'zcat -f {B}/{SP}_source/tracking/book_quotes/{d}.{ext} | grep -a totals'):
                if r.get('kind') != 'game' or r.get('segment') not in ('full', 'full_game') or r.get('market') != 'totals' or r.get('bookmaker') not in BOOKS: continue
                if T(r['captured_at']) < T(r['commence_time']): continue
                tsv(Q, T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], T(r['commence_time']), r['home_team'], r['away_team'], r['bookmaker'], r['market'], r['segment'], r['selection'], r.get('line'), r['price'])
            break
        for r in cat(f'cat {B}/{SP}_source/tracking/book_quotes_heartbeat/{d}.jsonl'):
            tsv(H, T(r['captured_at']), ','.join(r['events']), ','.join(r['books']))
        d += dt.timedelta(days=1)
    for f in (L, Q, H): f.close()
    if not finals: return
    fin = []; d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50', timeout=30))
        except Exception as e: print('espn', d, e); d += dt.timedelta(days=1); continue
        for e in j.get('events', []):
            c = e['competitions'][0]; t = {x['homeAway']: x for x in c['competitors']}
            fin.append({'id': e['id'], 't': T(e['date']), 'done': bool(c['status']['type'].get('completed')), 'h': t['home']['team'].get('displayName'), 'a': t['away']['team'].get('displayName'), 'hs': t['home'].get('score'), 'as': t['away'].get('score')})
        d += dt.timedelta(days=1)
    json.dump({SP: fin}, open(f'{W}/finals.json', 'w'))


def bets(W):
    import college_exec as C   # reads W from argv
    led = collections.defaultdict(list); meta = {}
    for line in open(f'{W}/led_{SP}.tsv'):
        p = line.rstrip('\n').split('\t'); led[p[2]].append(p); meta.setdefault(p[2], (p[3], p[4], float(p[1]), p[0]))
    spots = {}
    for e, rows in led.items():
        for p in sorted(rows, key=lambda p: float(p[1])):
            st, hs, as_ = F(p[12]), F(p[16]), F(p[17])
            if st is None or float(p[1]) - st > 120 or hs is None or as_ is None or abs(hs - as_) > 4: continue
            spots[e] = float(p[1]); break
    # the registered "first strict row": the first row of the game in the window must itself be a tight, fresh-state row
    first = {}
    for e, rows in led.items():
        p = min(rows, key=lambda p: float(p[1])); st = F(p[12])
        if st is not None and float(p[1]) - st <= 120 and F(p[16]) is not None and abs(F(p[16]) - F(p[17])) <= 4: first[e] = float(p[1])
    Q = quotes(C, W, set(first)); out = {b: [] for b in BOOKS}
    for e, t in first.items():
        for b in BOOKS:
            r = C.price(Q, e, b, 'totals', t + 30, live=1e9)
            if not r: continue
            c, ov, un = r
            fresh = C.price(Q, e, b, 'totals', t + 30, live=20) is not None
            if not fresh and not any(c - 20 <= float(p[1]) <= c + 75 and b in (p[22] or '').split(',') and F(p[6]) == ov[0] for p in led[e]): continue
            out[b].append((e, ov[0], un[1]))
    return C, led, meta, out


def quotes(C, W, evs):
    q = collections.defaultdict(lambda: ([], [], [])); anyrow = collections.defaultdict(list)
    for line in open(f'{W}/dkfa_{SP}.tsv'):
        p = line.rstrip('\n').split('\t')
        if p[2] not in evs: continue
        t = float(p[0]); anyrow[(p[2], p[6])].append(t); h = q[(p[2], p[6], p[7], p[9])]; h[0].append(t); h[1].append(F(p[10])); h[2].append(float(p[11]))
    for h in q.values():
        o = np.argsort(np.array(h[0]), kind='stable'); h[0][:], h[1][:], h[2][:] = [[c[i] for i in o] for c in h]
    for v in anyrow.values(): v.sort()
    polls = collections.defaultdict(list)
    for line in open(f'{W}/hb_{SP}.tsv'):
        t, ev, bk = line.rstrip('\n').split('\t'); bs = set(bk.split(',')) & set(BOOKS)
        for e in ev.split(','):
            if e in evs:
                for b in bs: polls[(e, b)].append(float(t))
    for v in polls.values(): v.sort()
    return q, anyrow, polls


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('mode', choices=['pull', 'count', 'grade']); ap.add_argument('workdir'); ap.add_argument('--start', default='2026-12-29'); ap.add_argument('--end', default=str(dt.date.today())); ap.add_argument('--allow-early', action='store_true'); a = ap.parse_args()
    if a.mode == 'pull': return pull(a.workdir, dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end), finals=a.allow_early or True)
    sys.argv = ['college_exec', a.workdir]; sys.path.insert(0, HERE)
    C, led, meta, out = bets(a.workdir)
    for b in BOOKS: print(f'{b:10s} qualifying games {len({e for e, _, _ in out[b]}):4d}')
    n = len({e for e, _, _ in out['draftkings']})
    if a.mode == 'count': return
    if n < NEED and not a.allow_early: sys.exit(f'refused: {n} DraftKings games, the registered read is at {NEED}')
    fin, bad = C.join(SP, led, meta)
    for b in BOOKS:
        rets = []
        for e, line, px in out[b]:
            if e not in fin: continue
            H, A = fin[e][:2]; w = C.settle('totals', False, line, H, A); rets.append((e, 0.0 if w is None else C.dec(px) - 1 if w else -1.0))
        g = collections.defaultdict(lambda: [0.0, 0])
        for e, x in rets: g[e][0] += x; g[e][1] += 1
        v = np.array(list(g.values()))
        if len(v) < 5: print(b, 'too few'); continue
        m = v[np.random.default_rng(SEED).integers(0, len(v), (2000, len(v)))].sum(1); m = m[:, 0] / m[:, 1]; lo, hi = np.percentile(m, 2.5), np.percentile(m, 97.5); mean = np.mean([x for _, x in rets])
        verdict = ('PASS' if lo > 0 else 'FAIL' if hi < 0.02 else 'OPEN') if (len(v) >= NEED and b == 'draftkings') else ('secondary' if b != 'draftkings' else 'OPEN (too few)')
        print(f'{b:10s} bets {len(rets):4d} games {len(v):4d} return {100*mean:+6.1f}% [{100*lo:+.1f}, {100*hi:+.1f}] -> {verdict}')


if __name__ == '__main__': main()

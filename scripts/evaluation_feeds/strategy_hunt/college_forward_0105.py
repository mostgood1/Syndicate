"""Forward grades due 2027-01-05, weekly to 02-01: S2X (men's spreads), B1X (women's totals), W1-DK (women's live totals at DraftKings).
Research-only, read-only, betting change: no. Written 2026-12-27 from the written rules (`.syndicate/prereg_2026-12-25_strategy_hunt_batch2.md`,
`.syndicate/handover_2026-12-26_strategy_hunt.md`) before any counted game was read; tested only on slates before 12-22.

  S2X  ncaab full spreads: an S2 flag (|edge| >= 10 pp, priceable, quote <= 30 s, first sighting of that side/line) where DraftKings or Fanatics, at the
       first poll >= 30 s later, shows the flagged line or better for the flagged team. Bet at that price.        PASS: return lower 95% > 0 on >= 60 games.
  B1X  wncaab full totals, the same with |edge| >= 12 pp.                                                          FAIL: return upper 95% < +2%.  Else OPEN.
  W1-DK wncaab full totals: first ledger row per 4-minute block (minutes left // 4) with state age <= 120 s and 0.5 < minutes left <= 40;
       x = (model total - DraftKings line) / (13 * sqrt(minutes left / 40)), clipped +-3, |x| >= 0.5; bet the model's side at DraftKings at the first
       poll >= 30 s later, only if DraftKings' line was re-recorded within 20 s of that poll ("fresh") or is named for that line in `books_key` of a
       ledger row from 20 s before to 75 s after the poll.  PASS: lower 95% > 0 on >= 100 games.  FAIL: upper 95% < +2%.  Else OPEN.
Return = per-bet return at the book's decimal price; interval = game-clustered bootstrap of the mean, 2,000 draws, seed 20270105, 2.5/97.5 percentiles.
(The 12-25 strategy script used 1.25/98.75; the rule says 95%, so this reads 95%.)  A game whose final cannot be matched is dropped and counted;
more than 10% of flagged games unmatched voids the read.  Pushes count 0.

  python college_forward_0105.py pull  WORKDIR --start 2026-12-22 --end 2027-01-04   # read-only ssh pull; ledger rows carry books_key (col 22)
  python college_forward_0105.py count WORKDIR [--start --end]                      # flags and snapshots only, reads NO outcome, any time
  python college_forward_0105.py grade WORKDIR [--start --end]                      # needs finals.json (pull fetches it); refused before 2027-01-05 without --allow-early
Memory: the pull streams by day and keeps only ncaab spreads / wncaab totals; run grade under `ulimit -v 1200000`, one job at a time.
"""
import argparse, bisect, collections, datetime as dt, json, math, os, subprocess, sys, urllib.request
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
B = '/home/mostgood/syndicate-prod/data'
BOOKS = ('draftkings', 'fanatics')
T = lambda s: f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
SEEDN = 20270105


def cat(path):
    p = subprocess.Popen(['nice', 'ssh', 'syndicate-ro', f'zcat -f {path}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for line in p.stdout:
        try:
            yield json.loads(line)
        except ValueError:
            pass
    p.wait()


def tsv(f, *x):
    f.write('\t'.join('' if v is None else str(v) for v in x) + '\n')


def pull(W, start, end, with_finals=True):
    os.makedirs(W, exist_ok=True)
    keep = {'ncaab': 'spreads', 'wncaab': 'totals'}
    for sp, mk in keep.items():
        L, Q, H = (open(f'{W}/{k}_{sp}.tsv', 'w') for k in ('led', 'dkfa', 'hb'))
        names = subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sp}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split()
        d, n = start, [0, 0, 0]
        while d <= end:
            for r in cat(f'{B}/{sp}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl'):
                if r.get('segment') != 'full' or r.get('market') != mk:
                    continue
                tsv(L, d, T(r['recorded_at']), r['event_id'], r['home_team'], r['away_team'], r['market'], r['line'], r['model_home_win_prob'], r['market_fair_prob'], r['edge_pp'],
                    int(bool(r.get('priceable'))), r.get('quote_age_seconds'), T(r.get('live_state_as_of')), r.get('state_period'), r.get('state_clock_seconds'),
                    r.get('state_home_score'), r.get('state_away_score'), r.get('home_score'), r.get('away_score'), r.get('model_margin_mean'), r.get('model_total_mean'),
                    r.get('withheld_reason'), r.get('books_key'))
                n[0] += 1
            for ext in ('jsonl.gz', 'jsonl'):
                if f'{d}.{ext}' not in names:
                    continue
                for r in cat(f'{B}/{sp}_source/tracking/book_quotes/{d}.{ext}'):
                    if r.get('kind') != 'game' or r.get('segment') != 'full' or r.get('bookmaker') not in BOOKS or r.get('market') != mk:
                        continue
                    if T(r['captured_at']) < T(r['commence_time']):
                        continue
                    tsv(Q, T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], T(r['commence_time']), r['home_team'], r['away_team'], r['bookmaker'], r['market'], r['segment'],
                        r['selection'], r.get('line'), r['price'])
                    n[1] += 1
                break
            for r in cat(f'{B}/{sp}_source/tracking/book_quotes_heartbeat/{d}.jsonl'):
                tsv(H, T(r['captured_at']), ','.join(r['events']), ','.join(r['books']))
                n[2] += 1
            d += dt.timedelta(days=1)
        for f in (L, Q, H):
            f.close()
        print(sp, 'rows ledger/quotes/polls', n, flush=True)
    if not with_finals:
        return
    fin = {}
    for sp, path in (('ncaab', 'mens-college-basketball'), ('wncaab', 'womens-college-basketball')):
        d = start - dt.timedelta(days=1)
        while d <= end + dt.timedelta(days=1):
            u = f'https://site.api.espn.com/apis/site/v2/sports/basketball/{path}/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50'
            try:
                j = json.load(urllib.request.urlopen(u, timeout=30))
            except Exception as e:  # noqa: BLE001
                print('espn', sp, d, e)
                d += dt.timedelta(days=1)
                continue
            for e in j.get('events', []):
                c = e['competitions'][0]
                t = {x['homeAway']: x for x in c['competitors']}
                fin.setdefault(sp, []).append({'id': e['id'], 't': T(e['date']), 'done': bool(c['status']['type'].get('completed')), 'h': t['home']['team'].get('displayName'),
                                               'a': t['away']['team'].get('displayName'), 'hs': t['home'].get('score'), 'as': t['away'].get('score')})
            d += dt.timedelta(days=1)
    json.dump(fin, open(f'{W}/finals.json', 'w'))
    print({k: len(v) for k, v in fin.items()})


def load_exec(W):
    sys.argv = ['college_exec', W]      # college_exec reads W from argv at import
    sys.path.insert(0, HERE)
    import college_exec as C
    return C


def load(C, W, sp, start, end):
    led = collections.defaultdict(list); meta = {}
    for line in open(f'{W}/led_{sp}.tsv'):
        p = line.rstrip('\n').split('\t')
        if not (start <= p[0] <= end):
            continue
        meta.setdefault(p[2], (p[3], p[4], float(p[1]), p[0]))
        led[p[2]].append(p)
    return led, meta


def quotes_dk(C, W, sp, evs):
    """Same as college_exec.quotes but reads dkfa_/hb_ files by their pull names."""
    C.W = W
    return C.quotes(sp, evs)


def w1_snaps(led):
    out = []
    for e, rows in led.items():
        seen = set()
        for p in sorted(rows, key=lambda p: float(p[1])):
            mean, st, clk, per = C_F(p[20]), C_F(p[12]), C_F(p[14]), C_F(p[13])
            if None in (mean, st, clk, per) or float(p[1]) - st > 120:
                continue
            left = (4 - per) * 10 + clk / 60
            if left <= 0.5 or left > 40:
                continue
            k = int(left // 4)
            if k in seen:
                continue
            seen.add(k)
            out.append(dict(e=e, day=p[0], t=float(p[1]), mean=mean, left=left))
    return out


C_F = lambda x: float(x) if x not in ('', 'None', None) else None


def named(led_rows, line, c):
    """DraftKings named for `line` in books_key of a ledger row from 20 s before to 75 s after the poll c."""
    for p in led_rows:
        t = float(p[1])
        if c - 20 <= t <= c + 75 and len(p) > 22 and 'draftkings' in (p[22] or '').split(',') and C_F(p[6]) == line:
            return True
    return False


def bootci(items, n=2000):
    g = collections.defaultdict(lambda: [0.0, 0])
    for e, x in items:
        g[e][0] += x; g[e][1] += 1
    v = np.array(list(g.values()))
    if len(v) < 5:
        return float('nan'), float('nan')
    rng = np.random.default_rng(SEEDN)
    ix = rng.integers(0, len(v), (n, len(v))); s = v[ix].sum(1); m = s[:, 0] / s[:, 1]
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def verdict(name, rets, need):
    games = len({e for e, _ in rets})
    if not rets:
        print(f'{name:8s} no bets'); return
    lo, hi = bootci(rets); m = float(np.mean([x for _, x in rets]))
    v = 'PASS' if games >= need and lo > 0 else 'FAIL' if games >= need and hi < 0.02 else 'OPEN'
    print(f'{name:8s} bets {len(rets):4d} games {games:4d} (need {need})  return {100*m:+6.1f}% [{100*lo:+.1f}, {100*hi:+.1f}]  -> {v}' + ('' if games >= need else '  (too few games)'))


def run(W, start, end, grade):
    C = load_exec(W)
    for sp, name, mk, gap, need in (('ncaab', 'S2X', 'spreads', 10, 60), ('wncaab', 'B1X', 'totals', 12, 60), ('wncaab', 'W1-DK', 'totals', None, 100)):
        led, meta = load(C, W, sp, start, end)
        if not led:
            print(name, 'no ledger rows in window'); continue
        fin, bad = ({}, {})
        if grade:
            fin, bad = C.join(sp, led, meta)
        if name == 'W1-DK':
            S = w1_snaps(led)
            ev = {s['e'] for s in S}
            Q = quotes_dk(C, W, sp, ev)
            items = []; fresh = nam = nodk = 0
            for s in S:
                r = C.price(Q, s['e'], 'draftkings', 'totals', s['t'] + 30, live=1e9)
                if not r:
                    nodk += 1; continue
                c, ov, un = r
                is_fresh = C.price(Q, s['e'], 'draftkings', 'totals', s['t'] + 30, live=20) is not None
                if not is_fresh and not named(led[s['e']], ov[0], c):
                    continue
                x = max(-3, min(3, (s['mean'] - ov[0]) / (13 * math.sqrt(s['left'] / 40))))
                if abs(x) < 0.5:
                    continue
                fresh += is_fresh; nam += (not is_fresh)
                items.append((s, x > 0, ov if x > 0 else un))
            print(f'\n#### {name} ({sp}) {start}..{end}: snapshots {len(S)} in {len(ev)} games; DK price missing {nodk}; qualifying bets {len(items)} ({fresh} fresh, {nam} via books_key) in {len({s["e"] for s, _, _ in items})} games / {len({s["day"] for s, _, _ in items})} dates')
            if grade:
                rets = []; unm = 0
                for s, up, me in items:
                    if s['e'] not in fin:
                        unm += 1; continue
                    wn = C.settle('totals', up, me[0], *fin[s['e']][:2])
                    if wn is None:
                        rets.append((s['e'], 0.0))
                    else:
                        rets.append((s['e'], C.dec(me[1]) - 1 if wn else -1.0))
                g_all = len({s['e'] for s, _, _ in items}); g_un = len({s['e'] for s, _, _ in items if s['e'] not in fin})
                print(f'   finals unmatched: {g_un} of {g_all} bet games' + ('  VOID (> 10%)' if g_all and g_un / g_all > 0.10 else ''))
                verdict(name, rets, need)
            continue
        fl = C.flags(sp, led, meta)
        print(f'\n#### {name} ({sp}) {start}..{end}: ledger games {len(meta)}, flags {len(fl)} in {len({f["e"] for f in fl})} games / {len({f["day"] for f in fl})} dates')
        if not grade:
            continue
        g_all = len({f['e'] for f in fl}); g_un = len({f['e'] for f in fl if f['e'] not in fin})
        print(f'   finals unmatched: {g_un} of {g_all} flagged games {dict(bad)}' + ('  VOID (> 10%)' if g_all and g_un / g_all > 0.10 else ''))
        fl = [f for f in fl if f['e'] in fin]
        Q = C.quotes(sp, {f['e'] for f in fl})
        rets = []
        for f in sorted(fl, key=lambda f: f['t']):
            b = C.bet(Q, f, BOOKS, 30, False, fin[f['e']], True)
            if b and b['w'] is not None:
                rets.append((f['e'], b['ret']))
        verdict(name, rets, need)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('mode', choices=['pull', 'count', 'grade']); ap.add_argument('workdir')
    ap.add_argument('--start', default='2026-12-22'); ap.add_argument('--end', default='2027-01-04'); ap.add_argument('--allow-early', action='store_true')
    a = ap.parse_args()
    today = dt.datetime.now(dt.timezone.utc).date()
    if a.mode == 'grade' and today < dt.date(2027, 1, 5) and not a.allow_early:
        sys.exit('refused: graded read is for 2027-01-05 or later; use `count` (reads no outcome) or --allow-early on a window before 2026-12-22')
    s, e = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
    if a.mode == 'pull':
        pull(a.workdir, s, e, with_finals=(today >= dt.date(2027, 1, 5) or a.allow_early))
    else:
        run(a.workdir, a.start, a.end, a.mode == 'grade')

"""Join the board's graded suggested rows to the quote log (read-only), one pass per sport.
For every graded row (12-02..12-29, held-back slates never read) find, at the row's own sighting time t:
  - the event's start time (to test pregame rows sighted after the start, and live rows sighted before it),
  - the quote at the row's book (price, age = t - book_updated_at) and whether its price equals the row's price,
  - Fanatics' quote on the same bet (price, age).
The log is change-only, so the latest record at or before t is the line in force at t.
  python board_quote_join.py STATE.json OUT.json [--sports nba,nhl,...]
Quote files are read through `ssh syndicate-ro "zcat -f FILE"` and streamed; nothing is written on the fleet."""
import sys, json, argparse, subprocess, datetime as dt, collections

ap = argparse.ArgumentParser(); ap.add_argument('state'); ap.add_argument('out'); ap.add_argument('--sports', default='nhl,ncaab,wncaab,ncaaf,soccer,nba,nfl'); ap.add_argument('--lo', default='2026-12-02'); ap.add_argument('--hi', default='2026-12-29')
a = ap.parse_args()
B = '/home/mostgood/syndicate-prod/data'
ts = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
HELD = lambda r: r['date'] >= '2026-12-22' and ((r['sport'] == 'ncaab' and 'spread' in r['market']) or (r['sport'] == 'wncaab' and 'total' in r['market']))


def rows_of(path):
    txt = open(path).read(); d = json.JSONDecoder(); i = txt.index('"graded"') + len('"graded"'); i = txt.index('{', i) + 1
    while True:
        while txt[i] in ', \n': i += 1
        if txt[i] == '}': return
        key, i = d.raw_decode(txt, i); i = txt.index(':', i) + 1
        while txt[i] in ' \n': i += 1
        val, i = d.raw_decode(txt, i); yield key, val['row']


def ident(ev, market, seg, side, player, line):
    try: ln = None if line is None or line != line else round(float(line), 2)
    except Exception: ln = None
    return (ev, market, seg, side, (player or '').strip().lower(), ln)


want = collections.defaultdict(dict)  # sport -> ident -> row
for key, r in rows_of(a.state):
    if not (a.lo <= r['date'] <= a.hi) or HELD(r): continue
    want[r['sport']][ident(r['game'].split('|')[1], r['market'], r['segment'], r['side'], r['player'], r['line'])] = r
out = []
for sp in a.sports.split(','):
    W = want.get(sp, {})
    if not W: continue
    events = {k[0] for k in W}; T = {k: ts(r['t']) for k, r in W.items()}
    best = {}  # (ident, book) -> (captured, updated, price)
    comm = {}; nrec = 0; nmatch = 0
    for day in range(1, 31):
        d = '2026-12-%02d' % day
        cmd = f'zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.jsonl.gz 2>/dev/null || zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.jsonl'
        p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.jsonl.gz'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
        got = 0
        for line in p.stdout:
            got += 1
            i = line.find('"event_id":"')
            if i < 0: continue
            ev = line[i + 12:i + 44]
            if ev not in events: continue
            try: q = json.loads(line)
            except Exception: continue
            nrec += 1
            comm[ev] = q.get('commence_time')
            bk = q['bookmaker']
            if bk != 'fanatics' and True:
                pass
            k = ident(ev, q['market'], q['segment'], q['selection'], q.get('player_name'), q.get('line'))
            r = W.get(k)
            if r is None: continue
            nmatch += 1
            if bk != r['bk'] and bk != 'fanatics': continue
            cap = ts(q['captured_at'])
            if cap > T[k]: continue
            upd = ts(q['book_updated_at']) if q.get('book_updated_at') else None
            cur = best.get((k, bk))
            if cur is None or cap >= cur[0]: best[(k, bk)] = (cap, upd, q['price'])
        p.wait()
        if got == 0:  # file may be plain jsonl
            p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.jsonl'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
            for line in p.stdout:
                i = line.find('"event_id":"')
                if i < 0: continue
                ev = line[i + 12:i + 44]
                if ev not in events: continue
                try: q = json.loads(line)
                except Exception: continue
                nrec += 1; comm[ev] = q.get('commence_time'); bk = q['bookmaker']
                k = ident(ev, q['market'], q['segment'], q['selection'], q.get('player_name'), q.get('line')); r = W.get(k)
                if r is None: continue
                nmatch += 1
                if bk != r['bk'] and bk != 'fanatics': continue
                cap = ts(q['captured_at'])
                if cap > T[k]: continue
                upd = ts(q['book_updated_at']) if q.get('book_updated_at') else None
                cur = best.get((k, bk))
                if cur is None or cap >= cur[0]: best[(k, bk)] = (cap, upd, q['price'])
            p.wait()
        print(sp, d, 'lines', got, 'event recs', nrec, 'matched', nmatch, flush=True)
    for k, r in W.items():
        o = {f: r.get(f) for f in ('sport', 'game', 'market', 'phase', 'date', 'bk', 'price', 'pnl', 'y', 'side', 'segment', 'player', 'line', 'p_market', 't')}
        o['commence'] = ts(comm[k[0]]) if comm.get(k[0]) else None; o['t_epoch'] = T[k]
        b = best.get((k, r['bk'])); f = best.get((k, 'fanatics'))
        o['bk_q'] = None if b is None else dict(price=b[2], age=None if b[1] is None else T[k] - b[1], cap_age=T[k] - b[0])
        o['fan_q'] = None if f is None else dict(price=f[2], age=None if f[1] is None else T[k] - f[1], cap_age=T[k] - f[0])
        out.append(o)
    json.dump(out, open(a.out, 'w'))
print('rows joined', len(out))

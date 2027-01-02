"""Independent rebuild of the 'W6' men's blowout under from the raw quote log (coordinator 12-29). Own code; read-only; no credits.
Spot (their rule, ESPN clock): first play of the 2nd half with <= 5:00 left and a margin >= 20; T = that play's wallclock. Condition: line - score at T >= 21 (line = that book's MAIN full-game total).
Bet the UNDER at ONE book at a time at the first recorder poll of that book >= T + delay (delay 30 by default; 15 and 60 shown), only if the book's line was re-recorded within 20 s of the poll or is named in `books_key`
of a ledger row from 20 s before to 75 s after it; the main line = the line whose over and under prices are closest together among lines last recorded within 120 s. Price after vig; push void; ESPN final incl. overtime.
  python w6_independent_check.py pull WORKDIR [--start 2026-11-05 --end 2026-12-21]
  python w6_independent_check.py read WORKDIR"""
import os, sys, json, subprocess, datetime as dt, collections, argparse, bisect, urllib.request, importlib.util
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('slc', str(HERE.parent / 'strict_live_cells.py')); slc = importlib.util.module_from_spec(s); sys.modules['slc'] = slc; s.loader.exec_module(slc)
B = '/home/mostgood/syndicate-prod/data'; SP = os.environ.get('W6_SPORT', 'ncaab'); PERIOD = int(os.environ.get('W6_PERIOD', '2')); LEAGUE = 'womens-college-basketball' if SP == 'wncaab' else 'mens-college-basketball'   # wncaab: 4th quarter
BOOKS = ('draftkings', 'fanduel', 'betmgm', 'williamhill_us', 'caesars', 'betrivers', 'bovada', 'espnbet', 'hardrockbet', 'fanatics')
T = lambda x: dt.datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp() if x else None
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
import os
CLK = ['[0-4][0-9][0-9][.]', '[0-9][0-9][.]', '[0-9][.]'] if os.environ.get('W6_WIDE') else ['[0-2][0-9][0-9][.]', '[0-9][0-9][.]', '[0-9][.]', '300[.]']   # W6_WIDE: clock <= 499 s (for the clock-scaled rule)


def ssh(cmd):
    p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for l in p.stdout:
        try: yield json.loads(l)
        except ValueError: pass
    p.wait()


def pull(W, start, end):
    Path(W).mkdir(parents=True, exist_ok=True)
    cand = {}   # event -> dict(first strict row with lead >= 18 at <= 300 s)
    d = start
    while d <= end:
        pats = ' '.join(f'-e .state_period.:{PERIOD},.state_clock_seconds.:{c}' for c in CLK)
        for r in ssh(f'grep -a {pats} {B}/{SP}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl | grep -a totals | grep -a full'):
            if r.get('game_state') != 'live' or not slc.strict_ok(r): continue
            hs, a_s = r.get('state_home_score'), r.get('state_away_score')
            if hs is None or a_s is None or abs(hs - a_s) < 18: continue
            e = cand.setdefault(r['event_id'], dict(home=r['home_team'], away=r['away_team'], day=str(d), rows=[]))
            e['rows'].append([r['recorded_at'], r.get('live_state_as_of'), r.get('state_clock_seconds'), hs, a_s, r['line'], r.get('books_key')])
        d += dt.timedelta(days=1)
    print('candidate games', len(cand), flush=True)
    json.dump(cand, open(f'{W}/cand.json', 'w'))
    # ESPN scoreboard for ids + finals
    fin = []; d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/{LEAGUE}/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50', timeout=30))
        except Exception as e: print('espn', d, e); d += dt.timedelta(days=1); continue
        for e in j.get('events', []):
            c = e['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t = {x['homeAway']: x for x in c['competitors']}
            fin.append(dict(id=e['id'], d=str(d), h=slc.norm(t['home']['team']['displayName']), a=slc.norm(t['away']['team']['displayName']), hs=float(t['home']['score']), as_=float(t['away']['score'])))
        d += dt.timedelta(days=1)
    json.dump(fin, open(f'{W}/finals.json', 'w'))
    # match + PBP
    pbp = {}; match = {}
    for ev, g in cand.items():
        hn, an = slc.norm(g['home']), slc.norm(g['away']); day = dt.date.fromisoformat(g['day']); best = None
        for f in fin:
            if abs((dt.date.fromisoformat(f['d']) - day).days) <= 1 and slc.name_match(f['h'], hn) and slc.name_match(f['a'], an):
                sc = min(len(f['h']), len(hn)) + min(len(f['a']), len(an)) + (1000 if f['h'] == hn and f['a'] == an else 0)
                if best is None or sc > best[0]: best = (sc, f)
        if best: match[ev] = best[1]
    print('matched', len(match), 'of', len(cand), flush=True)
    import time
    for ev, f in match.items():
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/{LEAGUE}/summary?event={f["id"]}', timeout=30))
        except Exception as e: print('pbp', f['id'], e); continue
        pbp[ev] = [[p['period']['number'], p['clock']['displayValue'], p.get('homeScore'), p.get('awayScore'), p.get('wallclock')] for p in j.get('plays', []) if p.get('wallclock')]
        time.sleep(0.3)
    json.dump({'match': match, 'pbp': pbp}, open(f'{W}/espn.json', 'w'))
    # quotes + polls for candidate-days/events
    q = open(f'{W}/q.tsv', 'w'); h = open(f'{W}/hb.tsv', 'w'); names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{SP}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
    evs = set(match); days = sorted({cand[e]['day'] for e in evs})
    for day in days:
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{day}.{ext}' not in names: continue
            for r in ssh(f'zcat -f {B}/{SP}_source/tracking/book_quotes/{day}.{ext} | grep -a totals'):
                if r.get('kind') != 'game' or r.get('market') != 'totals' or r.get('segment') not in ('full', 'full_game') or r['event_id'] not in evs or r.get('line') is None: continue
                q.write('\t'.join(map(str, [T(r['captured_at']), r['event_id'], r['bookmaker'], r['selection'], r['line'], r['price']])) + '\n')
            break
        for r in ssh(f'cat {B}/{SP}_source/tracking/book_quotes_heartbeat/{day}.jsonl'):
            ev = [x for x in r['events'] if x in evs]
            if ev: h.write('\t'.join([str(T(r['captured_at'])), ','.join(ev), ','.join(r['books'])]) + '\n')
        print('day', day, flush=True)
    q.close(); h.close()


def spots(W):
    import os
    lo, hi = os.environ.get('W6_GAME_DATES', '0000-00-00,9999-99-99').split(',')   # US (ESPN scoreboard) game date, not the UTC file date
    cand = json.load(open(f'{W}/cand.json')); E = json.load(open(f'{W}/espn.json')); out = {}
    for ev, f in E['match'].items():
        if not (lo <= f['d'] <= hi): continue
        plays = E['pbp'].get(ev, []); sp = None
        for per, clk, hs, as_, wc in plays:
            if per != PERIOD or hs is None or as_ is None: continue
            m, s = clk.split(':') if ':' in clk else ('0', clk); left = int(m) * 60 + float(s)
            if left <= 300 and abs(hs - as_) >= 20: sp = dict(t=T(wc), left=left, home=hs, away=as_, margin=abs(hs - as_)); break
        if sp: sp.update(final=f['hs'] + f['as_'], day=cand[ev]['day'], ledger=cand[ev]['rows']); out[ev] = sp
    return out


def books_at(Q, ev, book, P):
    """Lines of `book` for event with both selections last recorded <= P within 120 s -> {line: (t_over, p_over, t_under, p_under)}."""
    r = Q.get((ev, book)); lines = {}
    if not r: return lines
    for (line, sel), rows in r.items():
        ts = [x[0] for x in rows]; i = bisect.bisect_right(ts, P) - 1
        if i >= 0 and P - ts[i] <= 120: lines.setdefault(line, {})[sel] = rows[i]
    return {ln: v for ln, v in lines.items() if 'over' in v and 'under' in v}


def read(W):
    S = spots(W); print('spots (first 2H play <= 5:00 with margin >= 20), ESPN clock:', len(S), 'games')
    Q = collections.defaultdict(lambda: collections.defaultdict(list))
    for l in open(f'{W}/q.tsv'):
        t, ev, b, sel, line, px = l.rstrip('\n').split('\t'); Q[(ev, b)][(float(line), sel)].append((float(t), float(line), float(px)))
    for r in Q.values():
        for v in r.values(): v.sort()
    polls = collections.defaultdict(list)
    for l in open(f'{W}/hb.tsv'):
        t, ev, bk = l.rstrip('\n').split('\t'); bs = set(bk.split(','))
        for e in ev.split(','):
            for b in bs & set(BOOKS): polls[(e, b)].append(float(t))
    for v in polls.values(): v.sort()
    # ledger-vs-ESPN alignment: compare ledger state clock at its state time with ESPN clock at the same wallclock
    lag = []
    for ev, sp in S.items():
        pl = json.load(open(f'{W}/espn.json'))['pbp'][ev]
        ws = [(T(p[4]), p) for p in pl if p[0] == 2]
        for rec, st, clk, hs, as_, line, bk in sp['ledger'][:12]:
            if st is None or clk is None: continue
            ts = T(st); k = max((i for i, (w, _) in enumerate(ws) if w <= ts), default=None)
            if k is None: continue
            p = ws[k][1]; m, s = p[1].split(':'); lag.append((float(clk) - (int(m) * 60 + float(s)), hs + as_ - (p[2] + p[3])))
    if lag:
        a = np.array(lag); print(f'ledger state vs ESPN play at the same wallclock: n {len(a)}  clock diff (ledger - ESPN, s) median {np.median(a[:,0]):+.0f} IQR [{np.percentile(a[:,0],25):+.0f}, {np.percentile(a[:,0],75):+.0f}]  score-total diff median {np.median(a[:,1]):+.0f}  share ledger behind (more points to go in ESPN) {np.mean(a[:,1] < 0):.2f}')
    rows = []; ledger_by_ev = {ev: sp['ledger'] for ev, sp in S.items()}
    for delay in (15, 30, 60):
        for ev, sp in S.items():
            tot = sp['home'] + sp['away']
            for b in BOOKS:
                P = next((p for p in polls.get((ev, b), []) if p >= sp['t'] + delay), None)
                if P is None or P - (sp['t'] + delay) > 300: continue
                L = books_at(Q, ev, b, P)
                if not L: continue
                line = min(L, key=lambda ln: abs(dec(L[ln]['over'][2]) - dec(L[ln]['under'][2])))
                fresh = P - max(L[line]['over'][0], L[line]['under'][0]) <= 20
                named = any(P - 20 <= T(r[0]) <= P + 75 and b in (r[6] or '').split(',') and r[5] == line for r in ledger_by_ev[ev])
                if not (fresh or named): continue
                # still offered later: book polled again and re-recorded/named within 60 s after P
                gap = line - tot; px = L[line]['under'][2]
                res = None if sp['final'] == line else sp['final'] < line
                rows.append(dict(delay=delay, ev=ev, book=b, day=sp['day'], lead=sp['margin'], gap=gap, line=line, px=px, win=res, final=sp['final'], fresh=fresh))
    json.dump(rows, open(f'{W}/rows.json', 'w'))
    return rows


def rep(rows, name, sel):
    v = [r for r in rows if sel(r) and r['win'] is not None]
    if not v: print(f'{name:44s} none'); return
    ret = [(r['ev'], (dec(r['px']) - 1) if r['win'] else -1.0) for r in v]; g = collections.defaultdict(lambda: [0.0, 0])
    for e, x in ret: g[e][0] += x; g[e][1] += 1
    a = np.array(list(g.values()))
    if len(a) < 5: print(f'{name:44s} bets {len(v)} games {len(a)} (too few)'); return
    m = a[np.random.default_rng(20261229).integers(0, len(a), (2000, len(a)))].sum(1); m = m[:, 0] / m[:, 1]
    print(f'{name:44s} bets {len(v):4d} games {len(a):4d} win {np.mean([r["win"] for r in v]):.3f} px {np.mean([r["px"] for r in v]):+6.0f} return {100*np.mean([x for _, x in ret]):+6.1f}% [{100*np.percentile(m,2.5):+.1f}, {100*np.percentile(m,97.5):+.1f}]')


def report(W):
    rows = json.load(open(f'{W}/rows.json'))
    for dl in (30, 15, 60):
        R = [r for r in rows if r['delay'] == dl]; print(f'\n=== delay {dl} s ===')
        rep(R, 'ALL blowouts, any gap, every book', lambda r: True)
        rep(R, 'gap >= 21, every book pooled (bets)', lambda r: r['gap'] >= 21)
        if dl == 30:
            for b in BOOKS: rep(R, f'gap>=21 {b}', lambda r, b=b: r['gap'] >= 21 and r['book'] == b)
            for lo, hi in ((20, 24), (25, 29), (30, 99)): rep(R, f'gap>=21 lead {lo}-{hi}', lambda r, lo=lo, hi=hi: r['gap'] >= 21 and lo <= r['lead'] <= hi)
            for lo, hi in ((21, 23), (24, 26), (27, 99)): rep(R, f'gap {lo}-{hi}', lambda r, lo=lo, hi=hi: lo <= r['gap'] <= hi)
            for lo, hi in ((-99, 5), (6, 14), (15, 20)): rep(R, f'gap {lo}..{hi} (below rule)', lambda r, lo=lo, hi=hi: lo <= r['gap'] <= hi)
            wk = sorted({dt.date.fromisoformat(r['day']).isocalendar()[1] for r in R})
            for w in wk: rep(R, f'gap>=21 week {w}', lambda r, w=w: r['gap'] >= 21 and dt.date.fromisoformat(r['day']).isocalendar()[1] == w)
            print('mean (final - line) gap>=21:', np.mean([r['final'] - r['line'] for r in R if r['gap'] >= 21]))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('mode', choices=['pull', 'read', 'report']); ap.add_argument('workdir'); ap.add_argument('--start', default='2026-11-05'); ap.add_argument('--end', default='2026-12-21'); a = ap.parse_args()
    if a.mode == 'pull': pull(a.workdir, dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end))
    elif a.mode == 'read': read(a.workdir); report(a.workdir)
    else: report(a.workdir)

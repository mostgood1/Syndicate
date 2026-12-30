"""Independent rebuild, step 2 (read): NBA outlier-book under, or women's college blowout under, on our own saved quotes. Own code; read-only; no credits.
  python late_rebuild_analyze.py nba|wncaab WORKDIR [--split 2026-12-15] [--lag 0]
State: ESPN play-by-play at the poll time (wallclock <= poll - lag). Fresh line: the recorder polled the book at that moment and its book_updated_at is <= 60 s old, both sides at the same line.
Entry: (a) at the trigger poll, and (b) EXECUTABLE: at the book's first listed poll >= 45 s later, at the line and price then standing (a MISS if the book is gone within 5 min).
One bet per game, first qualifying poll. Push void. ESPN official final incl. overtime. Game-clustered bootstrap, 2,000 draws, seed 20261230; 90% and 95% ranges."""
import sys, json, bisect, collections, statistics, argparse
import datetime as dt
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument('sport'); ap.add_argument('work'); ap.add_argument('--split', default='2026-12-15'); ap.add_argument('--lag', type=float, default=0); ap.add_argument('--emulate', action='store_true'); a = ap.parse_args()
W = a.work; QLEN = {'nba': 720, 'wncaab': 600, 'ncaab': 1200}[a.sport]; NPER = 2 if a.sport == 'ncaab' else 4
dec = lambda p: 1 + p / 100 if p > 0 else 1 + 100 / -p
EV = json.load(open(f'{W}/ev.json')); E = json.load(open(f'{W}/espn.json')); MATCH = E['match']
def clk(c):
    m, s = c.split(':') if ':' in c else ('0', c); return int(m) * 60 + float(s)


TL = {}
for ev, plays in E['pbp'].items():
    L = []
    for per, c, hs, as_, wc in plays:
        if hs is None or as_ is None or not wc: continue
        L.append((dt.datetime.fromisoformat(wc.replace('Z', '+00:00')).timestamp(), per, (NPER - per) * QLEN + clk(c) if per <= NPER else -1, hs, as_))
    L.sort(key=lambda x: x[0]); TL[ev] = (L, [x[0] for x in L])

LO = {}   # keep only quote rows from shortly before the late game (men's has ~2,000 games; the rule only needs the last 10 minutes)
if a.sport == 'ncaab':
    for ev, (L, ts) in TL.items():
        w = [x[0] for x in L if 0 <= x[2] <= 700]
        if w: LO[ev] = min(w) - 180
Q = collections.defaultdict(lambda: {'Over': [], 'Under': []})
for l in open(f'{W}/q.tsv'):
    t, ev, bk, sel, line, px, bua = l.rstrip('\n').split('\t'); s = sel.capitalize()
    if ev in MATCH and s in ('Over', 'Under') and (a.sport != 'ncaab' or (ev in LO and float(t) >= LO[ev])): Q[(ev, bk)][s].append((float(t), float(line), float(px), float(bua) if bua else None))
for v in Q.values():
    for s in v.values(): s.sort()
QT = {k: {s: [x[0] for x in r] for s, r in v.items()} for k, v in Q.items()}
POLL = collections.defaultdict(list)
for l in open(f'{W}/hb.tsv'):
    t, ev, bk = l.rstrip('\n').split('\t'); bs = frozenset(bk.split(','))
    for e in ev.split(','):
        if e in MATCH and (a.sport != 'ncaab' or (e in LO and float(t) >= LO[e])): POLL[e].append((float(t), bs))
for v in POLL.values(): v.sort(key=lambda x: x[0])
POLL = {e: v for e, v in POLL.items() if v}
PT = {e: [x[0] for x in v] for e, v in POLL.items()}


def state(ev, P):
    if ev not in TL: return None
    L, ts = TL[ev]; i = bisect.bisect_right(ts, P - a.lag) - 1
    if i < 0: return None
    _, per, left, hs, as_ = L[i]
    return None if left < 0 else (left, hs, as_)


def cur(ev, book, P):
    """(line, over_px, under_px, age) of the book at time P, or None."""
    q = QT.get((ev, book))
    if not q or not q['Over'] or not q['Under']: return None
    io = bisect.bisect_right(q['Over'], P) - 1; iu = bisect.bisect_right(q['Under'], P) - 1
    if io < 0 or iu < 0: return None
    o, u = Q[(ev, book)]['Over'][io], Q[(ev, book)]['Under'][iu]
    if o[1] != u[1]: return None
    ages = [P - x for x in (o[3], u[3]) if x]
    return (o[1], o[2], u[2], min(ages) if ages else 1e9)


def fresh(ev, P, books, maxage=60):
    out = {}
    for b in books:
        c = cur(ev, b, P)
        if c and c[3] <= maxage: out[b] = c
    return out


def execute(ev, book, P, delay=45):
    """Executable entry at the first poll >= P+delay where the book is listed (within 5 min)."""
    ts = PT[ev]; i = bisect.bisect_left(ts, P + delay)
    while i < len(ts) and ts[i] <= P + 300:
        if book in POLL[ev][i][1]:
            c = cur(ev, book, ts[i])
            if c: return c
        i += 1
    return None


def grade(ev, line, px):
    f = MATCH[ev]; fin = f['hs'] + f['as_']
    return None if fin == line else fin < line


def first_trigger(ev, pick):
    """pick(P, state, fresh_dict, books) -> (book, extra) or None; first poll that returns something."""
    for P, bks in POLL[ev]:
        s = state(ev, P)
        if not s: continue
        r = pick(P, s, bks)
        if r: return P, s, r
    return None


def row(ev, P, s, book, c0, extra=None):
    ex = execute(ev, book, P); w0 = grade(ev, c0[0], c0[2]); r = dict(ev=ev, day=MATCH[ev]['d'], book=book, P=P, left=s[0], lead=abs(s[1] - s[2]), line0=c0[0], px0=c0[2], win0=w0, ex=ex is not None)
    if ex: r.update(line1=ex[0], px1=ex[2], win1=grade(ev, ex[0], ex[2]), same=(ex[0] == c0[0]))
    r.update(extra or {}); return r


def rep(rows, name, sel=lambda r: True, entry='1'):
    v = [r for r in rows if sel(r) and (r['ex'] if entry == '1' else True) and r['win' + entry] is not None]; miss = sum(1 for r in rows if sel(r) and not r['ex'])
    if len(v) < 5: print(f'{name:58s} games {len(v):4d} (too few)  [miss {miss}]'); return None
    g = collections.defaultdict(lambda: [0.0, 0])
    for r in v: g[r['ev']][0] += (dec(r['px' + entry]) - 1) if r['win' + entry] else -1.0; g[r['ev']][1] += 1
    arr = np.array(list(g.values()))
    idx = np.random.default_rng(20261230).integers(0, len(arr), (2000, len(arr))); s = arr[idx].sum(1); m = s[:, 0] / s[:, 1]
    ret = arr[:, 0].sum() / arr[:, 1].sum(); p90 = np.percentile(m, [5, 95]); p95 = np.percentile(m, [2.5, 97.5])
    print(f'{name:58s} games {len(arr):4d} win {np.mean([r["win" + entry] for r in v]):.3f} return {100*ret:+6.1f}% 90% [{100*p90[0]:+.1f}, {100*p90[1]:+.1f}] 95% [{100*p95[0]:+.1f}, {100*p95[1]:+.1f}]  [miss {miss}]'); return ret


def diff(rows_a, rows_b, name, entry='1'):
    """Return of A minus return of B, bootstrap over games (games in both are paired)."""
    def per(rows):
        g = collections.defaultdict(lambda: [0.0, 0])
        for r in rows:
            if r['ex'] and r['win' + entry] is not None: g[r['ev']][0] += (dec(r['px' + entry]) - 1) if r['win' + entry] else -1.0; g[r['ev']][1] += 1
        return g
    ga, gb = per(rows_a), per(rows_b); ids = sorted(set(ga) | set(gb))
    if len(ids) < 8: print(f'{name:58s} (too few)'); return
    rng = np.random.default_rng(20261230); best = []
    for _ in range(2000):
        pick = [ids[i] for i in rng.integers(0, len(ids), len(ids))]
        sa = np.sum([ga.get(i, [0, 0]) for i in pick], 0); sb = np.sum([gb.get(i, [0, 0]) for i in pick], 0)
        if sa[1] and sb[1]: best.append(sa[0] / sa[1] - sb[0] / sb[1])
    ra = sum(v[0] for v in ga.values()) / sum(v[1] for v in ga.values()); rb = sum(v[0] for v in gb.values()) / sum(v[1] for v in gb.values())
    print(f'{name:58s} A {100*ra:+.1f}% minus B {100*rb:+.1f}% = {100*(ra-rb):+.1f}%  90% [{100*np.percentile(best,5):+.1f}, {100*np.percentile(best,95):+.1f}]')


def split(rows):
    return [r for r in rows if r['day'] < a.split], [r for r in rows if r['day'] >= a.split]


def median_book(f, maxbooks=None):
    ls = sorted(f.items(), key=lambda kv: (kv[1][0], kv[0])); med = statistics.median([v[0] for v in f.values()])
    return min(f.items(), key=lambda kv: (abs(kv[1][0] - med), kv[0])), med


def run_nba():
    O, OF, C, CM = [], [], [], []
    for ev in POLL:
        def pick_o(P, s, bks):
            if not (90 <= s[0] <= 1152): return None
            f = fresh(ev, P, bks)
            if len(f) < 4: return None
            c = []
            for b, v in f.items():
                oth = [x[0] for k, x in f.items() if k != b]
                if len(oth) >= 3 and v[0] >= statistics.median(oth) + 2.0: c.append((-(v[0] - statistics.median(oth)), -v[2], b, v))
            if not c: return None
            c.sort(key=lambda x: x[:3]); return dict(book=c[0][2], c=c[0][3], f=f, all=c)

        def pick_of(P, s, bks):
            r = pick_o(P, s, bks)
            if r is None: return None
            for x in r['all']:
                if x[2] == 'fanatics': return dict(book='fanatics', c=x[3], f=r['f'])
            return None
        t = first_trigger(ev, pick_o)
        if t:
            P, s, r = t; O.append(row(ev, P, s, r['book'], r['c'], dict(lead=abs(s[1] - s[2]))))
            (mb, med), _ = median_book(r['f']), None
            CM.append(row(ev, P, s, mb[0], mb[1], dict(lead=abs(s[1] - s[2]))))
        t = first_trigger(ev, pick_of)
        if t: P, s, r = t; OF.append(row(ev, P, s, 'fanatics', r['c'], dict(lead=abs(s[1] - s[2]))))

        def pick_c(P, s, bks):
            if not (90 <= s[0] <= 1152): return None
            f = fresh(ev, P, bks)
            return dict(f=f) if len(f) >= 4 else None
        t = first_trigger(ev, pick_c)
        if t: P, s, r = t; mb, med = median_book(r['f']); C.append(row(ev, P, s, mb[0], mb[1], dict(lead=abs(s[1] - s[2]))))
    for nm, rows in (('ALL dates', O), ('TRAIN (< split)', split(O)[0]), ('HELD OUT (>= split)', split(O)[1])):
        print(f'\n=== NBA outlier-book under: {nm} ===')
        for ent, en in (('trigger moment', '0'), ('EXECUTABLE (45 s later)', '1')): rep(rows, f'  {ent}', entry=en)
        rep(rows, '  trigger moment, lead < 20', lambda r: r['lead'] < 20, entry='0'); rep(rows, '  trigger moment, lead >= 20', lambda r: r['lead'] >= 20, entry='0'); rep(rows, '  executable, lead < 20', lambda r: r['lead'] < 20); rep(rows, '  executable, lead >= 20', lambda r: r['lead'] >= 20)
        rep(rows, '  executable, ONLY where the line is unchanged at 45 s (a real rule: bet then, only if still there)', lambda r: r['ex'] and r['same'])
        rep(rows, '  executable, where the line CHANGED by 45 s', lambda r: r['ex'] and not r['same'])
        print(f'  executed rows where the line was the same: {np.mean([r["same"] for r in rows if r["ex"]]):.2f}; MISS share {np.mean([not r["ex"] for r in rows]):.2f}')
    for nm, rows in (('Fanatics is the outlier, ALL', OF), ('Fanatics outlier, HELD OUT', split(OF)[1])): rep(rows, f'  {nm}, executable'); rep(rows, f'  {nm}, trigger', entry='0')
    print('\n=== Control: under at the MEDIAN book at the same poll (same games) vs the outlier ===')
    for nm, o, c in (('ALL', O, CM), ('HELD OUT', split(O)[1], split(CM)[1])):
        rep(c, f'  median-book under, {nm}'); diff(o, c, f'  outlier minus median, {nm}')
    print('\n=== Control C: first late poll per game, under at the median book (>= 4 fresh books) ===')
    for nm, rows in (('ALL', C), ('TRAIN', split(C)[0]), ('HELD OUT', split(C)[1])): rep(rows, f'  {nm}')
    return O, OF, C, CM


def run_wncaab():
    B, GB, M, N, A = [], [], [], [], []
    for ev in POLL:
        def pick_b(P, s, bks):
            if not (120 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
            f = fresh(ev, P, bks); c = []
            for b, v in f.items():
                if (v[0] - (s[1] + s[2])) / (s[0] / 60) >= 3.8 and v[2] >= -125: c.append((-v[0], -v[2], b, v))
            if not c: return None
            c.sort(key=lambda x: x[:3]); return dict(book=c[0][2], c=c[0][3], f=f)
        t = first_trigger(ev, pick_b)
        if t:
            P, s, r = t; B.append(row(ev, P, s, r['book'], r['c'], dict(lead=abs(s[1] - s[2])))); mb, med = median_book(r['f']); M.append(row(ev, P, s, mb[0], mb[1], dict(lead=abs(s[1] - s[2]))))

        def pick_nb(P, s, bks):    # blowout state, but no book meets the gap
            if not (120 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
            f = fresh(ev, P, bks)
            if len(f) < 4: return None
            if any((v[0] - (s[1] + s[2])) / (s[0] / 60) >= 3.8 for v in f.values()): return None
            return dict(f=f)
        t = first_trigger(ev, pick_nb)
        if t: P, s, r = t; mb, med = median_book(r['f']); N.append(row(ev, P, s, mb[0], mb[1], dict(lead=abs(s[1] - s[2]))))

        def pick_late(P, s, bks):  # late and NOT a blowout
            if not (120 <= s[0] <= 360) or abs(s[1] - s[2]) >= 20: return None
            f = fresh(ev, P, bks); return dict(f=f) if len(f) >= 4 else None
        t = first_trigger(ev, pick_late)
        if t: P, s, r = t; mb, med = median_book(r['f']); A.append(row(ev, P, s, mb[0], mb[1], dict(lead=abs(s[1] - s[2]))))
    for nm, rows in (('ALL dates', B), ('TRAIN', split(B)[0]), ('HELD OUT', split(B)[1])):
        print(f'\n=== Women\'s blowout under (lead 20+, 2-6 min left, 3.8/min, -125 or better, highest qualifying line): {nm} ===')
        rep(rows, '  trigger moment', entry='0'); rep(rows, '  EXECUTABLE (45 s later)')
        rep(rows, '  executable, lead 20-29', lambda r: r['lead'] < 30); rep(rows, '  executable, lead 30+', lambda r: r['lead'] >= 30)
        if rows: rep(rows, '  executable, ONLY where the line is unchanged at 45 s', lambda r: r['ex'] and r['same']); rep(rows, '  executable, where the line CHANGED by 45 s', lambda r: r['ex'] and not r['same'])
        if rows: print(f'  executed rows where the line was the same: {np.mean([r["same"] for r in rows if r["ex"]]):.2f}; MISS share {np.mean([not r["ex"] for r in rows]):.2f}')
    print('\n=== Separating the blowout from late unders in general (executable entry) ===')
    for nm, rows in (('same poll, MEDIAN book under (blowout games)', M), ('blowout state, gap NOT met, median book under', N), ('late, lead < 20, median book under', A)):
        for sp, rr in (('ALL', rows), ('HELD OUT', split(rows)[1])): rep(rr, f'  {nm}, {sp}')
    for sp, i in (('ALL', 0), ('HELD OUT', 1)):
        bb = B if sp == 'ALL' else split(B)[1]; mm = M if sp == 'ALL' else split(M)[1]; aa = A if sp == 'ALL' else split(A)[1]
        diff(bb, mm, f'  blowout rule minus median-book under, {sp}'); diff(bb, aa, f'  blowout rule minus late non-blowout under, {sp}')
    return B, M, N, A


def emulate_w():
    """What 5-minute history snapshots would have seen: evaluate the women's blowout rule only at :00/:05/... marks (nearest recorder poll within 150 s), first qualifying mark per game, graded at the mark's price (the executable 45 s entry does not exist in history)."""
    out = []
    for ev in POLL:
        ts = PT[ev]
        for g in np.arange(np.ceil(ts[0] / 300) * 300, ts[-1], 300):
            i = bisect.bisect_left(ts, g); cand = [j for j in (i - 1, i) if 0 <= j < len(ts) and abs(ts[j] - g) <= 150]
            if not cand: continue
            j = min(cand, key=lambda j: abs(ts[j] - g)); P, bks = POLL[ev][j]; s = state(ev, P)
            if not s or not (120 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: continue
            f = fresh(ev, P, bks); c = sorted([(-v[0], -v[2], b, v) for b, v in f.items() if (v[0] - (s[1] + s[2])) / (s[0] / 60) >= 3.8 and v[2] >= -125], key=lambda x: x[:3])
            if c:
                r = row(ev, P, s, c[0][2], c[0][3], dict(lead=abs(s[1] - s[2]), books=[x[2] for x in c], n_books=len(c))); out.append(r); break
    print(f'\nHISTORY-SNAPSHOT EMULATION (marks every 5 min): qualifying games {len(out)} of {len(POLL)} games with live quotes ({len(out)/len(POLL):.3f})')
    rep(out, '  graded at the mark price (no 45 s entry)', entry='0'); rep(out, '  lead 20-29', lambda r: r['lead'] < 30, entry='0'); rep(out, '  lead 30+', lambda r: r['lead'] >= 30, entry='0')
    v = [r for r in out if {'betrivers', 'betmgm'} & set(r['books'])]; print(f'  games where BetRivers or BetMGM qualifies: {len(v)}; DraftKings or FanDuel: {sum(1 for r in out if {"draftkings", "fanduel"} & set(r["books"]))}; Fanatics: {sum(1 for r in out if "fanatics" in r["books"])}')
    rep(v, '  BetRivers/BetMGM qualifying games, mark price', entry='0')
    d0 = min(MATCH[e]['d'] for e in POLL); d1 = max(MATCH[e]['d'] for e in POLL); print(f'  log window {d0}..{d1}')


def run_ncaab():
    """Men's blowout under at the 45 s entry, split by how far the chosen book sat above the others and by lead; Fanatics separate."""
    B, FB = [], []
    for ev in POLL:
        def pick_b(P, s, bks, only=None):
            if not (180 <= s[0] <= 360) or abs(s[1] - s[2]) < 20: return None
            f = fresh(ev, P, bks); c = []
            for b, v in f.items():
                if only and b != only: continue
                if (v[0] - (s[1] + s[2])) / (s[0] / 60) >= 4.2 and v[2] >= -125: c.append((-v[0], -v[2], b, v))
            if not c: return None
            c.sort(key=lambda x: x[:3]); return dict(book=c[0][2], c=c[0][3], f=f)
        for rows, only in ((B, None), (FB, 'fanatics')):
            t = first_trigger(ev, lambda P, s, bks, only=only: pick_b(P, s, bks, only))
            if t:
                P, s, r = t; b = r['book']; oth = [x[0] for k, x in r['f'].items() if k != b]
                rows.append(row(ev, P, s, b, r['c'], dict(lead=abs(s[1] - s[2]), dev=(r['c'][0] - statistics.median(oth)) if len(oth) >= 2 else None)))
    for nm, rows in (('ALL dates', B), ('TRAIN', split(B)[0]), ('HELD OUT (>= split)', split(B)[1])):
        print(f'\n=== Men\'s blowout under (lead 20+, 3-6 min left, 4.2/min, -125 or better, highest qualifying line): {nm} ===')
        rep(rows, '  trigger moment', entry='0'); rep(rows, '  EXECUTABLE (45 s later)')
        print(f'  line unchanged at 45 s: {np.mean([r["same"] for r in rows if r["ex"]]):.2f}; MISS share {np.mean([not r["ex"] for r in rows]):.2f}')
        rep(rows, '  executable, ONLY where the line is unchanged', lambda r: r['ex'] and r['same']); rep(rows, '  executable, where the line CHANGED', lambda r: r['ex'] and not r['same'])
        for lo, hi, ld in ((20, 29, '20-29'), (30, 999, '30+')): rep(rows, f'  executable, lead {ld}', lambda r, lo=lo, hi=hi: lo <= r['lead'] <= hi)
    print('\n=== By how far the chosen book sat above the others (executable, ALL dates) ===')
    for nm, f in (('under 1 above', lambda r: r['dev'] is not None and r['dev'] < 1), ('1 to under 3 above', lambda r: r['dev'] is not None and 1 <= r['dev'] < 3), ('3 or more above', lambda r: r['dev'] is not None and r['dev'] >= 3)):
        for entry, en in (('trigger', '0'), ('EXECUTABLE', '1')):
            rep(B, f'  {nm}, {entry}', f, entry=en)
        rep(B, f'  {nm}, executable, lead 20-29', lambda r, f=f: f(r) and r['lead'] < 30); rep(B, f'  {nm}, executable, lead 30+', lambda r, f=f: f(r) and r['lead'] >= 30)
        sel = [r for r in B if f(r) and r['ex']]
        if sel: print(f'      line unchanged at 45 s: {np.mean([r["same"] for r in sel]):.2f}; mean change in line by 45 s: {np.mean([r["line1"] - r["line0"] for r in sel]):+.2f}; mean price change {np.mean([r["px1"] - r["px0"] for r in sel]):+.1f}')
    print('\n=== Which book was the highest qualifying line (ALL dates) ===')
    cnt = collections.Counter(r['book'] for r in B)
    for bk, n in cnt.most_common():
        rep(B, f'  {bk} (n={n}), executable', lambda r, bk=bk: r['book'] == bk)
        sel = [r for r in B if r['book'] == bk and r['ex']]
        if sel: print(f'      line unchanged at 45 s: {np.mean([r["same"] for r in sel]):.2f}')
    print('\n=== FANATICS separate: first poll where Fanatics itself qualifies ===')
    for nm, rows in (('ALL', FB), ('HELD OUT', split(FB)[1])):
        rep(rows, f'  {nm}, trigger', entry='0'); rep(rows, f'  {nm}, EXECUTABLE'); rep(rows, f'  {nm}, executable lead 20-29', lambda r: r['lead'] < 30); rep(rows, f'  {nm}, executable lead 30+', lambda r: r['lead'] >= 30)
        sel = [r for r in rows if r['ex']]
        if sel: print(f'      line unchanged at 45 s: {np.mean([r["same"] for r in sel]):.2f}')
    return B, FB


if __name__ == '__main__':
    print(f'sport {a.sport}; events with a final and quotes: {len(POLL)}; split {a.split}; lag {a.lag}s')
    {'nba': run_nba, 'wncaab': run_wncaab, 'ncaab': run_ncaab}[a.sport]()
    if a.emulate and a.sport == 'wncaab': emulate_w()

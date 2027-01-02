"""Per-game rows of the men's blowout under as run in analyze20.py (cell 'all'): trigger = first poll, 2nd half, lead >= 20, 2:00-6:00 left; every book line shown. python analyze21.py OUT.csv   (no split filter; column split = train|later)."""
import sys, os, csv
OUT = sys.argv[1]; sys.argv = [sys.argv[0], 'ncaab']
os.environ.setdefault('ENTRY', 'late45p'); os.environ.setdefault('LEDGER', 'ledger_pbp.tsv'); os.environ.setdefault('NOS', '1')
_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'analyze.py')).read().split('books = {bk for')[0]
_src = _src.replace("FR = .56 if sport in ('nfl', 'ncaaf') else .40", "FR = 1.0")
exec(compile(_src, 'analyze_head', 'exec'))
books = {bk for (e, bk, s) in Q} & US
fl = collections.defaultdict(list)
for f in json.load(open(f'{H}/finals_{sport}.json')): fl[(norm(f['h']), norm(f['a']))].append((dt.datetime.fromisoformat(f['start'].replace('Z', '+00:00')).timestamp(), f['id']))
def eid(e):
    d, h, a = meta[e]; t0 = ev[e][0][0]; c = [x for x in fl.get((norm(h), norm(a)), []) if abs(x[0] - t0) < 86400]
    return min(c, key=lambda x: abs(x[0] - t0))[1] if c else ''
rows = []; done = set()
for e, d, s in sorted(polls, key=lambda x: x[2]['t']):
    if s['per'] != NP or s['lead'] < 20 or not (2 <= s['left'] <= 6) or e in done: continue
    fq = {}; fresh_now = {}
    for dirn in ('over', 'under'):
        for bk in books:
            q = fresh(e, bk, dirn, s['t'])
            if q: fq.setdefault(dirn, {})[bk] = q
    if len(fq.get('over', {})) < 4 or len(fq.get('under', {})) < 4: continue
    done.add(e); fv = final[e]; qs = fq['under']
    meds = float(np.median([E(x)[0] for x in qs.values()]))
    bk = min(qs, key=lambda b: (abs(E(qs[b])[0] - meds), -profit(E(qs[b])[1]))); line, price = E(qs[bk])
    ret = lambda l, p: 0.0 if fv == l else (profit(p) if fv < l else -1.0)
    fan = E(qs['fanatics']) if 'fanatics' in qs else None
    rows.append(dict(split='train' if d < SPLIT else 'later', date=d, event=e, espn_id=eid(e), home=meta[e][1], away=meta[e][2], trigger_ts=f"{s['t']:.0f}", period=s['per'], clock_s=s['clk'], mins_left=f"{s['left']:.2f}", lead=s['lead'], score_home=s['hs'], score_away=s['as_'],
        pts_per_min=f"{s['pace']:.2f}", n_fresh_books=len(qs), median_book=bk, median_line=line, median_price=price, median_ret=f'{ret(line, price):+.3f}',
        fanatics_fresh_at_trigger='yes' if fan else 'no', fanatics_line=fan[0] if fan else '', fanatics_price=fan[1] if fan else '', fanatics_ret=f'{ret(*fan):+.3f}' if fan else '',
        final_total=fv, book_lines_delayed=';'.join(f'{b}:{E(q)[0]}@{E(q)[1]}' for b, q in sorted(qs.items()))))
with open(OUT, 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
print('rows', len(rows), 'fanatics rows', sum(r['fanatics_fresh_at_trigger'] == 'yes' for r in rows))
for sp in ('train', 'later'):
    r = [x for x in rows if x['split'] == sp]; m = [float(x['median_ret']) for x in r]; fa = [float(x['fanatics_ret']) for x in r if x['fanatics_ret'] != '']
    print(sp, len(r), f'median-line book {np.mean(m):+.3f}', f'Fanatics {len(fa)} {np.mean(fa):+.3f}' if fa else '')

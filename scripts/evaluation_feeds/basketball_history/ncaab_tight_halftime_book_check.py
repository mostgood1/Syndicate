"""Men's college, start of the second half, halftime lead < 5: does the BOOK's live total run high like our model does? (coordinator 12-29, step 1; read-only, no credits)
Compares, for the same games as Table B (`halftime_shape_table_b.py`): our model's total, each book's live total at that moment, and the final. Also counts our live OVER/UNDER calls (gap >= 10 pp, quote <= 30 s) issued at that spot and how they did.
python ncaab_tight_halftime_book_check.py WORKDIR [--start 2026-11-02 --end 2026-12-28] [--lead-max 4]"""
import sys, json, subprocess, datetime as dt, collections, argparse, bisect, importlib.util
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
def _load(name):
    s = importlib.util.spec_from_file_location(name, str(HERE / f'{name}.py')); m = importlib.util.module_from_spec(s); sys.modules[name] = m; s.loader.exec_module(m); return m
tb = _load('halftime_shape_table_b'); slc = tb.slc
B = '/home/mostgood/syndicate-prod/data'
T = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp() if s else None


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('workdir'); ap.add_argument('--start', default='2026-11-02'); ap.add_argument('--end', default='2026-12-28'); ap.add_argument('--lead-max', type=int, default=4); a = ap.parse_args()
    s0, e0 = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end); sp = 'ncaab'
    fin = tb.finals(sp, s0, e0); first = {}; calls = []
    d = s0
    while d <= e0:
        for r in tb.rows(sp, d, '2', '1[12][0-9][0-9]'):
            if r.get('game_state') != 'live' or not slc.strict_ok(r): continue
            lead = abs((r.get('state_home_score') or 0) - (r.get('state_away_score') or 0))
            if lead > a.lead_max: continue
            if r.get('model_total_mean') is not None:
                k = r['event_id']
                if k not in first or r['recorded_at'] < first[k]['recorded_at']: first[k] = dict(r, _d=str(d))
            if r.get('model_home_win_prob') is not None and r.get('market_fair_prob') is not None and r.get('quote_age_seconds') is not None and float(r['quote_age_seconds']) <= 30:
                calls.append(dict(r, _d=str(d)))
        d += dt.timedelta(days=1)
    G = {}
    for k, r in first.items():
        f = slc.final_for(fin, r['_d'], r['home_team'], r['away_team'], loose=True)
        if f: G[k] = dict(t=T(r['recorded_at']), d=r['_d'], model=float(r['model_total_mean']), final=f[0] + f[1], hs=f[0], as_=f[1], line=r['line'])
    print(f'tight games (lead <= {a.lead_max}) with a start-of-2H row: {len(first)}; matched regulation finals: {len(G)}')
    # book quotes at that moment
    q = collections.defaultdict(lambda: collections.defaultdict(list))   # event -> book -> [(captured, line)] totals full
    days = sorted({g['d'] for g in G.values()}); names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sp}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
    for day in days:
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{day}.{ext}' not in names: continue
            p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {B}/{sp}_source/tracking/book_quotes/{day}.{ext} | grep -a totals'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
            for l in p.stdout:
                try: r = json.loads(l)
                except ValueError: continue
                if r.get('kind') != 'game' or r.get('market') != 'totals' or r.get('segment') not in ('full', 'full_game') or r['event_id'] not in G or r.get('selection') != 'over' or r.get('line') is None: continue
                q[r['event_id']][r['bookmaker']].append((T(r['captured_at']), float(r['line'])))
            p.wait(); break
    res = collections.defaultdict(list)
    for k, g in G.items():
        for b, rows in q.get(k, {}).items():
            rows.sort(); ts = [x[0] for x in rows]; i = bisect.bisect_right(ts, g['t']) - 1
            if i < 0: continue
            age = g['t'] - ts[i]
            if age <= 20: res[(b, 'fresh<=20s')].append((k, rows[i][1], g))
            if age <= 120: res[(b, 'recent<=120s')].append((k, rows[i][1], g))
    print('\n## book live total vs final, tight games at the start of the 2nd half (line - final; positive = book too high)')
    print(f'our model: games {len(G)}  model-final {np.mean([g["model"] - g["final"] for g in G.values()]):+.2f}  (model line - final of the ledger\'s own first line {np.mean([float(g["line"]) - g["final"] for g in G.values()]):+.2f})')
    rng = np.random.default_rng(20261229)
    for (b, kind), v in sorted(res.items(), key=lambda x: (x[0][1], -len(x[1]))):
        if len(v) < 20: continue
        err = np.array([ln - g['final'] for _, ln, g in v]); m = err[rng.integers(0, len(err), (2000, len(err)))].mean(1)
        gap = np.mean([g['model'] - ln for _, ln, g in v])
        print(f'{kind:13s} {b:14s} games {len(v):4d}  line - final {err.mean():+5.2f} [{np.percentile(m, 2.5):+.2f}, {np.percentile(m, 97.5):+.2f}]   model - line {gap:+5.2f}')
    # our calls at that spot
    seen = set(); rows = []
    for r in sorted(calls, key=lambda r: (r['recorded_at'], str(r['event_id']), str(r['line']))):
        if r['event_id'] not in G: continue
        key = (r['event_id'], r['line'], r.get('state_home_score'), r.get('state_away_score'))
        if key in seen: continue
        gap = (float(r['model_home_win_prob']) - float(r['market_fair_prob'])) * 100
        if abs(gap) < 10: continue
        seen.add(key); g = G[r['event_id']]
        y = slc.outcome('totals', g['hs'], g['as_'], r['line'])
        if y is None: continue
        rows.append((r['event_id'], gap > 0, y, float(r['market_fair_prob'])))
    print('\n## our live calls at that spot (gap >= 10 pp, quote <= 30 s, deduped per game-line-score)')
    for side, name in ((True, 'OVER'), (False, 'UNDER')):
        v = [x for x in rows if x[1] == side]
        if not v: print(name, 'none'); continue
        win = np.array([x[2] if side else 1 - x[2] for x in v]); fair = np.array([x[3] if side else 1 - x[3] for x in v])
        gm = collections.defaultdict(list)
        for x, w, f in zip(v, win, fair): gm[x[0]].append(w - f)
        gv = [np.mean(z) for z in gm.values()]
        print(f'{name:5s} calls {len(v):4d} in {len(gm):3d} games   hit {win.mean():.3f}  fair {fair.mean():.3f}  hit - fair {100 * (win.mean() - fair.mean()):+5.1f} pp (game-mean {100 * np.mean(gv):+.1f})')
    json.dump({k: {**g, 'books': {b: [x for x in rows_] for b, rows_ in []}} for k, g in G.items()}, open(f'{a.workdir}/tight_games.json', 'w'))


if __name__ == '__main__': main()

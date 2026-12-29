"""Table B of .syndicate/prereg_2026-12-28_halftime_shape_tables.md: our live model's total at the START of the second half against the final, by halftime lead, this season's ledger.
python halftime_shape_table_b.py WORKDIR [--start 2026-11-02 --end 2026-12-28]      read-only ssh (server-side grep keeps the transfer small); ESPN finals; regulation games only."""
import sys, json, subprocess, datetime as dt, urllib.request, collections, importlib.util, argparse
from pathlib import Path
import numpy as np
spec = importlib.util.spec_from_file_location('slc', Path(__file__).resolve().parents[1] / 'strict_live_cells.py'); slc = importlib.util.module_from_spec(spec); sys.modules['slc'] = slc; spec.loader.exec_module(slc)
B = '/home/mostgood/syndicate-prod/data'
CFG = {'wncaab': ('womens-college-basketball', 4, '&groups=50', '3', '5[89][0-9]'), 'ncaab': ('mens-college-basketball', 2, '&groups=50', '2', '1[12][0-9][0-9]'), 'nba': ('nba', 4, '', '3', '(69|70|71)[0-9]')}
BINS = [(0, 4), (5, 9), (10, 14), (15, 19), (20, 999)]


def rows(sp, d, per, clk):
    cmd = f'grep -a -E .state_period.:{per},.state_clock_seconds.:{clk} {B}/{sp}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl | grep -a totals | grep -a full'
    p = subprocess.run(['nice', 'ssh', 'syndicate-ro', cmd], capture_output=True, text=True, errors='replace')
    for l in p.stdout.splitlines():
        try: yield json.loads(l)
        except ValueError: pass


def finals(sp, start, end):
    path, per, extra = CFG[sp][:3]; fin = {}; d = start - dt.timedelta(days=1)
    while d <= end + dt.timedelta(days=1):
        try: j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/{path}/scoreboard?dates={d:%Y%m%d}&limit=500{extra}', timeout=30))
        except Exception: d += dt.timedelta(days=1); continue
        for e in j.get('events', []):
            c = e['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t = {x['homeAway']: x for x in c['competitors']}
            if len(t['home'].get('linescores', [])) != per: continue          # overtime dropped
            fin.setdefault(str(d), []).append((slc.norm(t['home']['team']['displayName']), slc.norm(t['away']['team']['displayName']), float(t['home']['score']), float(t['away']['score'])))
        d += dt.timedelta(days=1)
    return fin


def main():
    ap = argparse.ArgumentParser(); ap.add_argument('workdir'); ap.add_argument('--start', default='2026-11-02'); ap.add_argument('--end', default='2026-12-28'); a = ap.parse_args()
    s, e = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end); out = {}
    for sp, (_, per, _, p3, clk) in CFG.items():
        fin = finals(sp, s, e); first = {}
        d = s
        while d <= e:
            for r in rows(sp, d, p3, clk):
                if r.get('game_state') != 'live' or r.get('model_total_mean') is None or not slc.strict_ok(r): continue
                k = r['event_id']
                if k not in first or r['recorded_at'] < first[k]['recorded_at']: first[k] = dict(r, _d=str(d))
            d += dt.timedelta(days=1)
        recs = []; unm = 0
        for k, r in first.items():
            f = slc.final_for(fin, r['_d'], r['home_team'], r['away_team'], loose=True)
            if f is None: unm += 1; continue
            lead = abs((r.get('state_home_score') or 0) - (r.get('state_away_score') or 0))
            recs.append((r['_d'], lead, float(r['model_total_mean']), f[0] + f[1], float(r['model_total_mean']) - (f[0] + f[1]), (r.get('state_home_score') or 0) + (r.get('state_away_score') or 0)))
        print(f'\n## {sp}: games with a start-of-second-half row {len(first)}, matched regulation finals {len(recs)}, unmatched/OT {unm}')
        out[sp] = recs
        rng = np.random.default_rng(20261229)
        for lo, hi in BINS:
            sel = [r for r in recs if lo <= r[1] <= hi]
            if len(sel) < 5: print(f'lead {lo}-{hi}: {len(sel)} games'); continue
            err = np.array([r[4] for r in sel]); m = err[rng.integers(0, len(err), (2000, len(err)))].mean(1)
            wk = collections.defaultdict(list)
            for r in sel: wk[dt.date.fromisoformat(r[0]).isocalendar()[1]].append(r[4])
            blocks = [(w, len(v), float(np.mean(v))) for w, v in sorted(wk.items()) if len(v) >= 15]
            print(f'lead {lo:>2}-{hi if hi < 999 else "+":<3} games {len(sel):4d}  model total at 2H start {np.mean([r[2] for r in sel]):6.1f}  final {np.mean([r[3] for r in sel]):6.1f}  error {err.mean():+5.2f} [{np.percentile(m, 2.5):+.2f}, {np.percentile(m, 97.5):+.2f}]  weekly blocks(>=15 g) ' + ' '.join(f'{x:+.1f}' for _, _, x in blocks))
    json.dump(out, open(f'{a.workdir}/table_b.json', 'w'))


if __name__ == '__main__': main()

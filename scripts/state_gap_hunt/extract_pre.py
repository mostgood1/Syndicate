"""Pregame totals (full game) in the last 90 min before start. python extract_pre.py SPORT START END -> ~/hunt_1230/SPORT/pre_totals.tsv
cols: captured_at, book_updated_at, event, home, away, commence, book, sel, line, price. Fleet read-only, nice 19, one file per call."""
import subprocess, json, sys, os, datetime as dt
sport, start, end = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3])
B = '/home/mostgood/syndicate-prod/data'; out = os.path.expanduser(f'~/hunt_1230/{sport}'); os.makedirs(out, exist_ok=True)
def T(s): return f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sport}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
F = open(f'{out}/pre_totals.tsv', 'a'); seen = set(); d = start; n = 0
while d <= end:
    for ext in ('jsonl.gz', 'jsonl'):
        if f'{d}.{ext}' not in names: continue
        p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {B}/{sport}_source/tracking/book_quotes/{d}.{ext}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
        for l in p.stdout:
            try: r = json.loads(l)
            except ValueError: continue
            if r.get('kind') != 'game' or r.get('market') != 'totals' or r.get('segment') != 'full': continue
            c, cm = T(r['captured_at']), T(r['commence_time'])
            if not c or not cm or not (float(cm) - 5400 <= float(c) < float(cm)): continue
            k = (c, r['event_id'], r['bookmaker'], r['selection'])
            if k in seen: continue
            seen.add(k)
            F.write('\t'.join(str(x) for x in (c, T(r.get('book_updated_at')), r['event_id'], r['home_team'], r['away_team'], cm, r['bookmaker'], r['selection'], r.get('line'), r['price'])) + '\n'); n += 1
        p.wait(); break
    print(sport, d, n, flush=True); d += dt.timedelta(days=1)

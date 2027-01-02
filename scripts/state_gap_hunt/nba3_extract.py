"""Batch 3 extract (NBA): live quarter totals and player_points props -> ~/hunt_1230/nba/{q3,props}.tsv. Reads the fleet only via ssh syndicate-ro, nice 19. Dates 10-20..12-24 (12-25+ is left to the scouting prereg's forward window)."""
import subprocess, json, os, datetime as dt, sys
B = '/home/mostgood/syndicate-prod/data'; out = os.path.expanduser('~/hunt_1230/nba')
T = lambda s: f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/nba_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
START = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 2 else dt.date(2026, 10, 20); END = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date(2026, 12, 24)
Q = open(f'{out}/q3.tsv', 'w' if len(sys.argv) < 3 else 'a'); P = open(f'{out}/props.tsv', 'w' if len(sys.argv) < 3 else 'a'); d = START
while d <= END:
    n = [0, 0]
    for dd in (d, d + dt.timedelta(days=1)):
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{dd}.{ext}' not in names: continue
            p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {B}/nba_source/tracking/book_quotes/{dd}.{ext}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
            for l in p.stdout:
                if '"totals"' not in l and 'player_points"' not in l: continue
                try: r = json.loads(l)
                except ValueError: continue
                if r.get('date') != str(d) or r['captured_at'] < r['commence_time'] or r.get('line') is None or r['line'] != r['line']: continue
                if r['kind'] == 'game' and r['market'] == 'totals' and r['segment'] in ('q1', 'q2', 'q3', 'q4'):
                    Q.write('\t'.join(str(x) for x in (T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], r['bookmaker'], r['segment'], r['selection'], r['line'], r['price'], d)) + '\n'); n[0] += 1
                elif r['kind'] == 'prop' and r['market'] == 'player_points' and r['segment'] == 'full':
                    P.write('\t'.join(str(x) for x in (T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], r['bookmaker'], r['player_name'], r['selection'], r['line'], r['price'], d)) + '\n'); n[1] += 1
            p.wait(); break
    print(d, n, flush=True); d += dt.timedelta(days=1)

"""Read-only extract for the 2026-12-30 state-gap hunt. python extract.py SPORT START END  -> ~/hunt_1230/SPORT/{ledger,quotes,hb}.tsv
Reads the fleet only through `ssh syndicate-ro`, one file per call, nice 19. Totals / full only (spreads later)."""
import subprocess, json, sys, os, datetime as dt
sport, start, end = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3])
MKT = sys.argv[4] if len(sys.argv) > 4 else 'totals'; SEG = sys.argv[5] if len(sys.argv) > 5 else 'full'; EXTRA = len(sys.argv) > 4
B = '/home/mostgood/syndicate-prod/data'
out = os.path.expanduser(f'~/hunt_1230/{sport}'); os.makedirs(out, exist_ok=True)
def T(s):
    if not s: return ''
    return f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}"
def cat(path):
    p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {path}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for l in p.stdout:
        try: yield json.loads(l)
        except ValueError: pass
    p.wait()
def w(f, *x): f.write('\t'.join('' if v is None else str(v) for v in x) + '\n')
names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sport}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
sfx = f'_{MKT}_{SEG}' if EXTRA else ''
L = open(f'{out}/ledger{sfx}.tsv' if not EXTRA else os.devnull, 'a'); Q = open(f'{out}/quotes{sfx}.tsv', 'a'); H = open(f'{out}/hb{sfx}.tsv' if not EXTRA else os.devnull, 'a')
d = start; n = [0, 0, 0]
while d <= end:
    for r in ([] if EXTRA else cat(f'{B}/{sport}_source/data/live_gameline_ledger/live_gameline_ledger_{d}.jsonl')):
        if r.get('segment') != 'full' or r.get('market') != 'totals': continue
        w(L, d, T(r['recorded_at']), r['event_id'], r['home_team'], r['away_team'], r.get('game_state'), r.get('state_period'), r.get('state_clock_seconds'),
          r.get('state_home_score'), r.get('state_away_score'), r.get('home_score'), r.get('away_score'), T(r.get('live_state_as_of'))); n[0] += 1
    for dd in (d, d + dt.timedelta(days=1)):   # UTC file of the next day holds the late games
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{dd}.{ext}' not in names: continue
            for r in cat(f'{B}/{sport}_source/tracking/book_quotes/{dd}.{ext}'):
                if r.get('kind') != 'game' or r.get('market') != MKT or r.get('segment') != SEG: continue
                if r['captured_at'] < r['commence_time']: continue
                if r.get('date') != str(d): continue
                w(Q, T(r['captured_at']), T(r.get('book_updated_at')), r['event_id'], r['bookmaker'], r['selection'], r.get('line'), r['price'], d); n[1] += 1
            for r in ([] if EXTRA else cat(f'{B}/{sport}_source/tracking/book_quotes_heartbeat/{dd}.jsonl')):
                if r.get('date') != str(d): continue
                w(H, T(r['captured_at']), ','.join(r['events']), ','.join(r['books']), d); n[2] += 1
            break
    print(sport, d, n, flush=True); d += dt.timedelta(days=1)

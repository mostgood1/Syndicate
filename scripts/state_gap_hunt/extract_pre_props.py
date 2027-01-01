"""Pregame player props (points, rebounds, assists) plus full-game spreads, last 90 min before start. python extract_pre_props.py SPORT START END MARKETS(comma) -> ~/hunt_1230/SPORT/pre_props.tsv, pre_spreads.tsv
cols props: captured_at, book_updated_at, event, home, away, commence, book, market, player, sel, line, price. Fleet read-only, nice 19."""
import subprocess, json, sys, os, datetime as dt
sport, start, end = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3]); MK = set(sys.argv[4].split(','))
B = '/home/mostgood/syndicate-prod/data'; out = os.path.expanduser(f'~/hunt_1230/{sport}'); os.makedirs(out, exist_ok=True)
def T(s): return f"{dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp():.1f}" if s else ''
names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sport}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
FP = open(f'{out}/pre_props.tsv', 'a'); FS = open(f'{out}/pre_spreads.tsv', 'a'); d = start; n = [0, 0]
while d <= end:
    for ext in ('jsonl.gz', 'jsonl'):
        if f'{d}.{ext}' not in names: continue
        p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', f'zcat -f {B}/{sport}_source/tracking/book_quotes/{d}.{ext}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
        for l in p.stdout:
            try: r = json.loads(l)
            except ValueError: continue
            isp = r.get('kind') == 'prop' and r.get('market') in MK and r.get('segment') == 'full'
            iss = r.get('kind') == 'game' and r.get('market') == os.environ.get('GAMEMKT', 'spreads') and r.get('segment') == 'full'
            if not (isp or iss): continue
            c, cm = T(r['captured_at']), T(r['commence_time'])
            if not c or not cm or not (float(cm) - float(os.environ.get('WIN', 5400)) <= float(c) < float(cm)): continue
            if r.get('date') != str(d): continue
            row = [c, T(r.get('book_updated_at')), r['event_id'], r['home_team'], r['away_team'], cm, r['bookmaker']]
            if isp: FP.write('\t'.join(str(x) for x in row + [r['market'], r.get('player_name'), r['selection'], r.get('line'), r['price']]) + '\n'); n[0] += 1
            else: FS.write('\t'.join(str(x) for x in row + [r['selection'], r.get('line'), r['price']]) + '\n'); n[1] += 1
        p.wait(); break
    print(sport, d, n, flush=True); d += dt.timedelta(days=1)

"""Count in-play (captured at or after commence) game-line quotes in the fleet quote log, per sport, book, market, segment. Read-only, streams one day at a time.
python count_live_quotes.py OUT.json [--sports nba,ncaab,wncaab] [--start 2026-11-01]   Output: per sport -> per (market,segment,book): games, rows; plus games per segment+market with any book / with a non-DraftKings book only."""
import sys, json, subprocess, collections, datetime as dt, argparse
B = '/home/mostgood/syndicate-prod/data'
ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--sports', default='nba,ncaab,wncaab'); ap.add_argument('--start', default='2026-11-01'); a = ap.parse_args()
T = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp() if s else None
res = {}
for sp in a.sports.split(','):
    names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sp}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
    per = collections.defaultdict(lambda: [set(), 0]); games = collections.defaultdict(lambda: collections.defaultdict(set)); days = set()
    d = dt.date.fromisoformat(a.start)
    while d <= dt.date.today():
        for ext in ('jsonl.gz', 'jsonl'):
            if f'{d}.{ext}' not in names: continue
            p = subprocess.Popen(['nice', '-n', '15', 'ssh', 'syndicate-ro', f'zcat -f {B}/{sp}_source/tracking/book_quotes/{d}.{ext}'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
            for l in p.stdout:
                if '"game"' not in l: continue
                try: r = json.loads(l)
                except ValueError: continue
                if r.get('kind') != 'game' or r.get('market') not in ('totals', 'spreads'): continue
                c, s0 = T(r.get('captured_at')), T(r.get('commence_time'))
                if c is None or s0 is None or c < s0 or c > s0 + 5 * 3600: continue
                k = f"{r['market']}|{r.get('segment')}|{r['bookmaker']}"
                per[k][0].add(r['event_id']); per[k][1] += 1; games[f"{r['market']}|{r.get('segment')}"][r['event_id']].add(r['bookmaker']); days.add(str(d))
            p.wait(); break
        d += dt.timedelta(days=1)
    seg = {}
    for k, g in games.items():
        seg[k] = dict(games_any_book=len(g), games_non_dk_only=sum(1 for b in g.values() if 'draftkings' not in b), games_dk=sum(1 for b in g.values() if 'draftkings' in b), games_2plus_books=sum(1 for b in g.values() if len(b) >= 2))
    res[sp] = dict(days=len(days), per_book={k: dict(games=len(v[0]), rows=v[1]) for k, v in sorted(per.items())}, per_segment=seg)
    json.dump(res, open(a.out, 'w'), indent=1); print(sp, 'done', len(days), 'days', flush=True)

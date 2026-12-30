"""Independent rebuild, step 1 (pull): saved in-play full-game totals, recorder polls and ESPN play-by-play for NBA or women's college, read-only, no credits.
  python late_rebuild_pull.py nba|wncaab OUTDIR START END
Writes OUTDIR/q.tsv (captured, event, book, side, line, price, book_updated), hb.tsv (poll time, events, books), ev.json (event -> teams, commence), espn.json (official finals + play-by-play wallclock)."""
import os, sys, json, subprocess, time, datetime as dt, urllib.request, importlib.util
from pathlib import Path
HERE = Path(__file__).resolve().parent
s = importlib.util.spec_from_file_location('slc', str(HERE.parent / 'strict_live_cells.py')); slc = importlib.util.module_from_spec(s); sys.modules['slc'] = slc; s.loader.exec_module(slc)
B = '/home/mostgood/syndicate-prod/data'
BOOKS = {'draftkings', 'fanduel', 'betmgm', 'williamhill_us', 'caesars', 'betrivers', 'bovada', 'espnbet', 'hardrockbet', 'fanatics'}
T = lambda x: dt.datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp() if x else None
sport, W, start, end = sys.argv[1], Path(sys.argv[2]), dt.date.fromisoformat(sys.argv[3]), dt.date.fromisoformat(sys.argv[4])
LEAGUE = {'nba': ('nba', ''), 'wncaab': ('womens-college-basketball', '&groups=50'), 'ncaab': ('mens-college-basketball', '&groups=50')}[sport]
W.mkdir(parents=True, exist_ok=True)


def ssh(cmd):
    p = subprocess.Popen(['nice', '-n', '19', 'ssh', 'syndicate-ro', cmd], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
    for l in p.stdout:
        try: yield json.loads(l)
        except ValueError: pass
    p.wait()


names = set(subprocess.run(['ssh', 'syndicate-ro', f'ls {B}/{sport}_source/tracking/book_quotes'], capture_output=True, text=True).stdout.split())
q = open(W / 'q.tsv', 'w'); h = open(W / 'hb.tsv', 'w'); evs = {}
d = start
while d <= end:
    day = str(d)
    for ext in ('jsonl.gz', 'jsonl'):
        if f'{day}.{ext}' not in names: continue
        n = 0
        for r in ssh(f'zcat -f {B}/{sport}_source/tracking/book_quotes/{day}.{ext} | grep -a totals'):
            if r.get('kind') != 'game' or r.get('market') != 'totals' or r.get('segment') not in ('full', 'full_game') or r.get('bookmaker') not in BOOKS or r.get('line') is None or r['line'] != r['line']: continue
            ct = T(r['commence_time']); cap = T(r['captured_at'])
            if not (ct < cap < ct + 5 * 3600): continue
            evs.setdefault(r['event_id'], dict(home=r['home_team'], away=r['away_team'], ct=ct, day=day))
            q.write('\t'.join(map(str, [cap, r['event_id'], r['bookmaker'], r['selection'], r['line'], r['price'], T(r.get('book_updated_at')) or ''])) + '\n'); n += 1
        break
    for r in ssh(f'cat {B}/{sport}_source/tracking/book_quotes_heartbeat/{day}.jsonl'):
        e = r['events']
        if e: h.write('\t'.join([str(T(r['captured_at'])), ','.join(e), ','.join(r['books'])]) + '\n')
    print('day', day, flush=True); d += dt.timedelta(days=1)
q.close(); h.close(); json.dump(evs, open(W / 'ev.json', 'w'))
# ESPN: finals and play-by-play for the matched events
base = f'https://site.api.espn.com/apis/site/v2/sports/basketball/{LEAGUE[0]}/'
fin = []; d = start - dt.timedelta(days=1)
while d <= end + dt.timedelta(days=1):
    try: j = json.load(urllib.request.urlopen(base + f'scoreboard?dates={d:%Y%m%d}&limit=500{LEAGUE[1]}', timeout=30))
    except Exception as e: print('espn', d, e); d += dt.timedelta(days=1); continue
    for e in j.get('events', []):
        c = e['competitions'][0]
        if not c['status']['type'].get('completed'): continue
        t = {x['homeAway']: x for x in c['competitors']}
        fin.append(dict(id=e['id'], d=str(d), h=slc.norm(t['home']['team']['displayName']), a=slc.norm(t['away']['team']['displayName']), hs=float(t['home']['score']), as_=float(t['away']['score'])))
    d += dt.timedelta(days=1)
match = {}
for ev, g in evs.items():
    hn, an = slc.norm(g['home']), slc.norm(g['away']); day = dt.datetime.fromtimestamp(g['ct'] - 6 * 3600, dt.timezone.utc).date(); best = None
    for f in fin:
        if abs((dt.date.fromisoformat(f['d']) - day).days) <= 1 and slc.name_match(f['h'], hn) and slc.name_match(f['a'], an):
            sc = min(len(f['h']), len(hn)) + min(len(f['a']), len(an)) + (1000 if f['h'] == hn and f['a'] == an else 0)
            if best is None or sc > best[0]: best = (sc, f)
    if best: match[ev] = best[1]
print('events', len(evs), 'matched to a final', len(match), flush=True)
pbp = {}
for ev, f in match.items():
    try: j = json.load(urllib.request.urlopen(base + f'summary?event={f["id"]}', timeout=30))
    except Exception as e: print('pbp', f['id'], e); continue
    pbp[ev] = [[p['period']['number'], p['clock']['displayValue'], p.get('homeScore'), p.get('awayScore'), p.get('wallclock')] for p in j.get('plays', []) if p.get('wallclock')]
    time.sleep(0.3)
json.dump({'match': match, 'pbp': pbp}, open(W / 'espn.json', 'w')); print('done', len(pbp), flush=True)

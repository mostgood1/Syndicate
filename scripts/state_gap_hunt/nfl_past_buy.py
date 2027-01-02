#!/usr/bin/env python3
"""Buy the NFL live-total snapshots for ONE past season's big-lead Q4 proof. Run through nfl_past_buy.sh (it checks hashes, reads the key, asks for a typed YES).
  python3 nfl_past_buy.py SEASON plan|buy     plan = prints the exact snapshot count and cost, spends nothing, needs no key.
Only the snapshots listed in nfl_triggers_SEASON.json are bought (one per 5-minute slot needed for a trigger, US region, totals only, 10 credits each).
Hard cap CAP credits in total, counting everything already spent (ledger); resumable: a snapshot already saved is never bought again; stops if the balance would fall below RESERVE.
Env: ODDS_API_KEY (from the wrapper, never printed), ODDS_API_BASE (offline tests only), CAP, RESERVE, OUT, WHICH=main|comparison (default comparison = main + the 10-16 comparison set)."""
import os, sys, json, gzip, time, hashlib, urllib.request, urllib.error, urllib.parse, datetime as dt
SEASON, MODE = sys.argv[1], sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
TRIG = json.load(open(f'{HERE}/nfl_triggers_{SEASON}.json'))
WHICH = os.environ.get('WHICH', 'comparison')
dates = TRIG['snapshot_dates_with_comparison'] if WHICH == 'comparison' else TRIG['snapshot_dates_main']
PER = 10; CAP = int(os.environ.get('CAP', 2200)); RESERVE = int(os.environ.get('RESERVE', 4000000))
OUT = os.environ.get('OUT', os.path.expanduser(f'~/syndicate-prod/data/reports/intelligence/nfl_past_{SEASON}'))
BASE = os.environ.get('ODDS_API_BASE', 'https://api.the-odds-api.com')
iso = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
os.makedirs(OUT, exist_ok=True)
LED = f'{OUT}/credits_ledger.json'; led = json.load(open(LED)) if os.path.exists(LED) else {'calls': []}
have = {c['date'] for c in led['calls'] if c.get('saved')}
todo = [d for d in dates if d not in have]
spent = sum(int(c.get('last') or 0) for c in led['calls'])
print(f'season {SEASON} [{WHICH}]: {len(dates)} snapshots = {len(dates) * PER:,} credits; already bought {len(have)}; still to buy {len(todo)} = {len(todo) * PER:,} credits; cap {CAP:,} (ledger says {spent:,} already spent)')
if MODE == 'plan': print(f'COST={len(todo) * PER}'); print('plan only: nothing spent.'); sys.exit(0)
KEY = os.environ.get('ODDS_API_KEY', '')
if not KEY: sys.exit('no key in the environment (run through nfl_past_buy.sh)')
scrub = lambda s: str(s).replace(KEY, '***')
def call(D):
    q = urllib.parse.urlencode({'apiKey': KEY, 'regions': 'us', 'markets': 'totals', 'oddsFormat': 'american', 'date': iso(D)})
    r = urllib.request.urlopen(f'{BASE}/v4/historical/sports/americanfootball_nfl/odds?{q}', timeout=90)
    return json.load(r), dict(r.headers)
def probe_dates():
    """About 5 planned snapshots spread evenly across the season (always the same ones)."""
    k = min(5, len(dates))
    return [dates[round(i * (len(dates) - 1) / max(k - 1, 1))] for i in range(k)] if k else []
D_OF = lambda T: __import__('math').ceil((T + 45) / 300) * 300 + 300
def probe_ok():
    """Reads the SAVED probe snapshots. A triggered game counts as covered when the snapshot was taken after its kickoff and still lists it with a totals quote (a pregame-only history drops started games). Needs at least 5 triggered games checked and 60% covered."""
    chk = cov = 0
    for D in probe_dates():
        p = f'{OUT}/snap_{D}.json.gz'
        if not os.path.exists(p): continue
        snap = json.load(gzip.open(p, 'rt')); ts = dt.datetime.fromisoformat(snap['timestamp'].replace('Z', '+00:00')).timestamp()
        ev = snap.get('data') or []
        for g in TRIG['games']:
            if not any(g.get(k) and D_OF(g[k]['T']) == D for k in ('Q4', 'E4', 'C')): continue
            st = dt.datetime.fromisoformat(g['start'].replace('Z', '+00:00')).timestamp(); chk += 1
            if ts <= st: continue
            hw = g['home'].split()[-1].lower()
            for e in ev:
                et = dt.datetime.fromisoformat(e['commence_time'].replace('Z', '+00:00')).timestamp()
                if abs(et - st) < 900 and e.get('home_team', '').split()[-1].lower() == hw and any(m.get('key') == 'totals' for b in e.get('bookmakers', []) for m in b.get('markets', [])):
                    cov += 1; break
    return chk, cov
PROBE = os.environ.get('PROBE', '1') != '0'
PD = set(probe_dates()) if PROBE else set()
todo = [d for d in todo if d in PD] + [d for d in todo if d not in PD]   # probe snapshots first
skipped = False; checked = False
n = 0
for D in todo:
    if PROBE and D not in PD and not checked and PD:
        checked = True; chk, cov = probe_ok()
        if chk < 5 or cov < 0.6 * chk:
            print(f'SEASON {SEASON} SKIPPED: probe found {cov} of {chk} triggered games listed after kickoff with totals (need 60% of at least 5); no in-play totals in this season, so the remaining snapshots are NOT bought'); skipped = True
        else: print(f'season {SEASON} probe OK: {cov} of {chk} triggered games have in-play totals')
    if skipped: break
    if spent + PER > CAP: print(f'CAP reached at {spent:,} credits: stopping (resume later with a higher cap)'); break
    try: body, h = call(D)
    except urllib.error.HTTPError as e:
        print('HTTP', e.code, scrub(e.read()[:200])); led['calls'].append({'date': D, 'error': e.code}); json.dump(led, open(LED, 'w')); break
    except Exception as e: print('error', scrub(e)); break
    rem = h.get('x-requests-remaining')
    with gzip.open(f'{OUT}/snap_{D}.json.gz', 'wt') as f: json.dump(body, f)
    led['calls'].append({'date': D, 'saved': True, 'last': h.get('x-requests-last') or PER, 'remaining': rem, 'snapshot_ts': body.get('timestamp')})
    json.dump(led, open(LED, 'w')); spent += int(h.get('x-requests-last') or PER); n += 1
    if n % 25 == 0: print(f'  {n} bought, {spent:,} credits spent, {rem} remaining', flush=True)
    if rem is not None and float(rem) < RESERVE: print(f'balance {rem} under the reserve {RESERVE:,}: stopping'); break
    time.sleep(float(os.environ.get('SLEEP', 2)))
print(f'done this run: {n} snapshots bought; total spent here {spent:,} credits; saved in {OUT}')

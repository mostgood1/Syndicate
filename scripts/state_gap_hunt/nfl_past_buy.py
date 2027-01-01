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
n = 0
for D in todo:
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

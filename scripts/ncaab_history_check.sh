#!/usr/bin/env bash
# SEPARATE MEN'S CHECK for the 2025-26 men's start-of-second-half totals test (the women's step-1 yes does not cover it; run only after Amyn approves): ONE paid check, at most 2 calls = at most 20 credits. Run as the laptop user `mostgood`.
# What it does: asks The Odds API for the historical snapshot of the men's college slate at 2026-02-08 01:15Z (a Saturday evening, 8:15 pm ET, many games in the second half),
#   `us` region, `totals` market, 10 credits a call. If that call shows no live game it makes ONE more call at 02:30Z. Then it prints, from the response:
#   credits used and left, how many games were live, how many had totals, which books, and how many totals were updated after tip-off (the sign of a live price).
# Never prints the key (it is read from the env file into this process only, and scrubbed from any error text). Touches nothing under ~/Syndicate, ~/inplay_runner, ~/inplay.
# Output: $OUT/check_<UTC time>.json (+ the raw snapshots, gzipped) and $OUT/credits_ledger.json, which step 2's 100,000-credit cap also counts. World-readable.
# Hard limits: refuses a second run only if the ledger already holds a response that was billed (a network error or an HTTP error before any response leaves no entry, so a retry is allowed); stops if the account's remaining credits are under RESERVE (default 500000).
set -eu
SRC_ENV="${SRC_ENV:-$HOME/inplay/.env}"
OUT="${OUT:-$HOME/syndicate-prod/data/reports/intelligence/wncaab_history_probe}"
[ -f "$SRC_ENV" ] || { echo "no $SRC_ENV: set SRC_ENV=/path/to/env"; exit 1; }
umask 022; mkdir -p "$OUT"; chmod 755 "$OUT"
export SRC_ENV OUT RESERVE="${RESERVE:-500000}"
nice -n 15 python3 - <<'PY'
import os, sys, json, gzip, time, datetime as dt, urllib.request, urllib.error, urllib.parse, collections
OUT, SRC, RESERVE = os.environ['OUT'], os.environ['SRC_ENV'], int(os.environ['RESERVE'])
BASE = os.environ.get('ODDS_API_BASE', 'https://api.the-odds-api.com')   # override is for offline tests only
KEY = ''
for line in open(SRC, encoding='utf-8', errors='replace'):
    if line.startswith('ODDS_API_KEY='):
        KEY = line.split('=', 1)[1].strip().strip('"\'')
if not KEY:
    sys.exit('no ODDS_API_KEY line in the env file')
scrub = lambda s: str(s).replace(KEY, '***')
LED = f'{OUT}/credits_ledger.json'
led = json.load(open(LED)) if os.path.exists(LED) else {'calls': []}
if any(c.get('step') == 'check_men' for c in led['calls']):
    sys.exit('the men check already ran (ledger holds it): not spending again. Results are in ' + OUT)
SPORT, SNAPS = 'basketball_ncaab', ['2026-02-08T01:15:00Z', '2026-02-08T02:30:00Z']
tparse = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
result = {'sport': SPORT, 'region': 'us', 'market': 'totals', 'calls': [], 'verdict': None}
for snap in SNAPS:
    q = urllib.parse.urlencode({'apiKey': KEY, 'regions': 'us', 'markets': 'totals', 'oddsFormat': 'american', 'date': snap})
    try:
        r = urllib.request.urlopen(f'{BASE}/v4/historical/sports/{SPORT}/odds?{q}', timeout=60)
        raw, hd = r.read(), r.headers
    except urllib.error.HTTPError as e:
        result['calls'].append({'snap': snap, 'error': f'HTTP {e.code} {scrub(e.read()[:200])}'}); break
    except Exception as e:  # noqa: BLE001
        result['calls'].append({'snap': snap, 'error': scrub(e)}); break
    used, last, rem = (hd.get(h) for h in ('x-requests-used', 'x-requests-last', 'x-requests-remaining'))
    led['calls'].append({'step': 'check_men', 'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'snap': snap, 'last': last, 'used': used, 'remaining': rem})
    json.dump(led, open(LED, 'w'), indent=1)      # written as soon as a billed response arrives, before parsing
    open(f"{OUT}/check_men_raw_{snap.replace(':', '')}.json", 'wb').write(raw)
    body = json.loads(raw)
    gzip.open(f"{OUT}/check_men_snapshot_{snap.replace(':', '')}.json.gz", 'wt').write(json.dumps(body))
    ts = tparse(body.get('timestamp', snap)); live = []; books = collections.Counter(); upd = collections.Counter(); dkage = []
    for ev in body.get('data', []):
        ct = tparse(ev['commence_time'])
        if not (ct < ts and ts - ct < dt.timedelta(hours=4)):
            continue
        has = False
        for bk in ev.get('bookmakers', []):
            for m in bk.get('markets', []):
                if m.get('key') == 'totals' and m.get('outcomes'):
                    has = True; books[bk['key']] += 1
                    lu = m.get('last_update') or bk.get('last_update')
                    if lu and tparse(lu) > ct:
                        upd[bk['key']] += 1
                    if lu and bk['key'] == 'draftkings':
                        dkage.append((ts - tparse(lu)).total_seconds())
        live.append((ev['id'], has))
    c = {'snap': snap, 'snapshot_timestamp': body.get('timestamp'), 'events_in_snapshot': len(body.get('data', [])), 'live_games': len(live), 'live_games_with_totals': sum(h for _, h in live),
         'books_with_live_totals': dict(books), 'totals_updated_after_tipoff_by_book': dict(upd), 'draftkings_totals_update_age_s': ({'n': len(dkage), 'median': sorted(dkage)[len(dkage)//2], 'share_le_60': round(sum(a <= 60 for a in dkage)/len(dkage), 2), 'share_le_120': round(sum(a <= 120 for a in dkage)/len(dkage), 2), 'share_le_300': round(sum(a <= 300 for a in dkage)/len(dkage), 2)} if dkage else None), 'credits_this_call': last, 'credits_used_total': used, 'credits_remaining': rem}
    result['calls'].append(c)
    print(json.dumps(c, indent=1), flush=True)
    try:
        if rem is not None and int(rem) < RESERVE:
            print(f'remaining {rem} is under RESERVE {RESERVE}: stopping'); break
    except ValueError:
        pass
    if c['live_games_with_totals'] > 0 and sum(upd.values()) > 0:
        break
    time.sleep(2)
ok = any(c.get('live_games_with_totals', 0) > 0 and sum(c.get('totals_updated_after_tipoff_by_book', {}).values()) > 0 for c in result['calls'])
result['verdict'] = 'LIVE TOTALS PRESENT' if ok else 'NO LIVE TOTALS SEEN (or call failed)'
fn = f"{OUT}/check_men_{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}.json"
json.dump(result, open(fn, 'w'), indent=1)
print('\nVERDICT:', result['verdict'], '\nwritten:', fn, '\ncredits ledger:', LED)
PY
chmod -R a+rX "$OUT" 2>/dev/null || true

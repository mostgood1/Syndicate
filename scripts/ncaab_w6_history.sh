#!/usr/bin/env bash
# Men's college W6 (blowout under) past-season test: 20-credit CHECK, then a capped PULL behind a typed yes. Run as the laptop user `mostgood`.
#   bash ncaab_w6_history.sh plan    # prints the exact snapshot count and credit cost from the committed trigger lists; spends nothing
#   bash ncaab_w6_history.sh check   # at most 2 calls = at most 20 credits: is live in-play totals data there, and how old are the update times?
#   bash ncaab_w6_history.sh pull    # asks you to TYPE the exact cost; hard cap CAP credits in total (the check counts); resumable; stops if live prices are not there
# Rule, pass mark and sample size: .syndicate/prereg_2026-12-29_w6_confirmation_and_past_seasons.md (part B), committed before any pull.
# Never prints the key (read from the env file into this process only; scrubbed from errors). Touches nothing under ~/Syndicate, ~/inplay_runner, ~/inplay.
# Light: nice 15, one request every 2 s, no database, small files. It stops by itself if the account's remaining credits fall under RESERVE.
# The women's check (wncaab_history_check.sh) is separate and is NOT run by this script.
set -eu
MODE="${1:-plan}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_ENV="${SRC_ENV:-$HOME/inplay/.env}"
OUT="${OUT:-$HOME/syndicate-prod/data/reports/intelligence/ncaab_w6_history}"
TRIG_DIR="${TRIG_DIR:-$HERE}"
CAP="${CAP:-35000}"; RESERVE="${RESERVE:-500000}"
[ -f "$SRC_ENV" ] || { echo "no $SRC_ENV: set SRC_ENV=/path/to/env"; exit 1; }
umask 022; mkdir -p "$OUT"; chmod 755 "$OUT"
export MODE SRC_ENV OUT TRIG_DIR CAP RESERVE
PYF="$(mktemp)"; trap 'rm -f "$PYF"' EXIT
cat > "$PYF" <<'PY'
import os, sys, json, gzip, time, math, hashlib, datetime as dt, urllib.request, urllib.error, urllib.parse, collections
MODE, OUT, SRC, TD, CAP, RESERVE = os.environ['MODE'], os.environ['OUT'], os.environ['SRC_ENV'], os.environ['TRIG_DIR'], int(os.environ['CAP']), int(os.environ['RESERVE'])
BASE = os.environ.get('ODDS_API_BASE', 'https://api.the-odds-api.com')   # override is for offline tests only
SPORT = 'basketball_ncaab'; SEASONS = ('2025-26', '2024-25'); PER = 10
tparse = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
iso = lambda t: dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
trig = {}
for s in SEASONS:
    fn = f'{TD}/w6_triggers_{s}.json'
    if not os.path.exists(fn): sys.exit(f'missing {fn}')
    trig[s] = json.load(open(fn)); print(f'{s}: {len(trig[s])} triggers, file sha256 {hashlib.sha256(open(fn, "rb").read()).hexdigest()[:16]}')
slots = {s: sorted({math.ceil((r['t'] + 30) / 300) * 300 for r in trig[s]}) for s in SEASONS}
per_slot = {s: collections.Counter(math.ceil((r['t'] + 30) / 300) * 300 for r in trig[s]) for s in SEASONS}
total_calls = sum(len(v) for v in slots.values()); total_cost = total_calls * PER
LED = f'{OUT}/credits_ledger.json'
led = json.load(open(LED)) if os.path.exists(LED) else {'calls': []}
spent = sum(int(c['last'] or 0) for c in led['calls'] if c.get('last'))
print(f'snapshots {total_calls} ({", ".join(f"{s} {len(slots[s])}" for s in SEASONS)}) x {PER} credits = {total_cost:,} credits; cap {CAP:,}; already spent here {spent:,}')
if MODE == 'plan':
    print('plan only: nothing spent.'); sys.exit(0)
KEY = ''
for line in open(SRC, encoding='utf-8', errors='replace'):
    if line.startswith('ODDS_API_KEY='): KEY = line.split('=', 1)[1].strip().strip('"\'')
if not KEY: sys.exit('no ODDS_API_KEY line in the env file')
scrub = lambda s: str(s).replace(KEY, '***')


def call(ts):
    q = urllib.parse.urlencode({'apiKey': KEY, 'regions': 'us', 'markets': 'totals', 'oddsFormat': 'american', 'date': iso(ts)})
    r = urllib.request.urlopen(f'{BASE}/v4/historical/sports/{SPORT}/odds?{q}', timeout=60)
    raw, hd = r.read(), r.headers
    last, used, rem = (hd.get(h) for h in ('x-requests-last', 'x-requests-used', 'x-requests-remaining'))
    led['calls'].append({'step': MODE, 'at': dt.datetime.now(dt.timezone.utc).isoformat(), 'snap': iso(ts), 'last': last, 'used': used, 'remaining': rem})
    json.dump(led, open(LED, 'w'), indent=1)       # written as soon as a billed response arrives
    return json.loads(raw), last, rem


def live_stats(body):
    ts = tparse(body.get('timestamp')); live = withtot = upd = 0; ages = []
    for ev in body.get('data', []):
        ct = tparse(ev['commence_time'])
        if not (ct < ts and ts - ct < dt.timedelta(hours=4)): continue
        live += 1
        for bk in ev.get('bookmakers', []):
            for m in bk.get('markets', []):
                if m.get('key') == 'totals' and m.get('outcomes'):
                    withtot += 1; lu = m.get('last_update') or bk.get('last_update')
                    if lu and tparse(lu) > ct: upd += 1; ages.append((ts - tparse(lu)).total_seconds())
    return live, withtot, upd, ages


if MODE == 'check':
    if any(c.get('step') == 'check' for c in led['calls']): sys.exit('the check already ran (ledger holds a billed call): not spending again')
    cs = sorted(per_slot['2025-26'].items(), key=lambda x: -x[1])[:2]   # the two busiest trigger slots of 2025-26
    res = []
    for ts, n in cs:
        try: body, last, rem = call(ts)
        except Exception as e: print('call failed:', scrub(e)); break
        live, wt, upd, ages = live_stats(body); ages.sort()
        row = {'slot': iso(ts), 'triggers_in_slot': n, 'live_games': live, 'book_totals_on_live_games': wt, 'updated_after_tipoff': upd, 'update_age_s': {'median': ages[len(ages)//2] if ages else None, 'share_le_60': round(sum(a <= 60 for a in ages)/len(ages), 2) if ages else None, 'share_le_120': round(sum(a <= 120 for a in ages)/len(ages), 2) if ages else None, 'share_le_300': round(sum(a <= 300 for a in ages)/len(ages), 2) if ages else None}, 'credits_this_call': last, 'remaining': rem}
        gzip.open(f'{OUT}/check_{iso(ts).replace(":", "")}.json.gz', 'wt').write(json.dumps(body)); print(json.dumps(row, indent=1)); res.append(row)
        if upd > 0: break
        time.sleep(2)
    ok = any(r['updated_after_tipoff'] > 0 for r in res)
    json.dump({'rows': res, 'verdict': 'LIVE TOTALS PRESENT' if ok else 'NO LIVE TOTALS SEEN'}, open(f'{OUT}/check_result.json', 'w'), indent=1)
    print('VERDICT:', 'LIVE TOTALS PRESENT' if ok else 'NO LIVE TOTALS SEEN (do not pull)'); sys.exit(0)

# pull
cr = f'{OUT}/check_result.json'
if not os.path.exists(cr) or json.load(open(cr)).get('verdict') != 'LIVE TOTALS PRESENT': sys.exit('refused: run `check` first and it must say LIVE TOTALS PRESENT')
done = {c['snap'] for c in led['calls'] if c.get('step') == 'pull'}
todo = [(s, ts) for s in SEASONS for ts in slots[s] if iso(ts) not in done]
cost = len(todo) * PER
print(f'remaining to pull: {len(todo)} snapshots = {cost:,} credits. Hard cap {CAP:,} credits in total (spent so far {spent:,}).')
if spent + cost > CAP: print(f'NOTE: the cap is reached after about {(CAP - spent) // PER} snapshots; the pull will stop there.')
print(f'Type exactly   PULL {cost}   to start (anything else cancels): ', end='', flush=True)
if sys.stdin.readline().strip() != f'PULL {cost}': sys.exit('cancelled: nothing spent.')
nolive = 0; seen_live = False
for k, (s, ts) in enumerate(todo):
    spent = sum(int(c['last'] or 0) for c in led['calls'] if c.get('last'))
    if spent + PER > CAP: print(f'CAP {CAP:,} reached ({spent:,} spent): stopping. Run pull again only with a new cap.'); break
    try: body, last, rem = call(ts)
    except urllib.error.HTTPError as e: print('HTTP', e.code, scrub(e.read()[:200])); break
    except Exception as e: print('call failed:', scrub(e)); break
    gzip.open(f'{OUT}/snap_{iso(ts).replace(":", "")}.json.gz', 'wt').write(json.dumps(body))
    live, wt, upd, _ = live_stats(body)
    if upd > 0: seen_live = True
    else: nolive += 1
    if not seen_live and nolive >= 6: print('no live totals in the first 6 snapshots: stopping (live prices are not there).'); break
    try:
        if rem is not None and int(rem) < RESERVE: print(f'remaining {rem} is under RESERVE {RESERVE}: stopping.'); break
    except ValueError: pass
    if k % 25 == 0: print(f'{k+1}/{len(todo)} done, last cost {last}, remaining {rem}', flush=True)
    time.sleep(2)
print('pull finished or stopped; folder', OUT)
PY
nice -n 15 python3 "$PYF"
chmod -R a+rX "$OUT" 2>/dev/null || true

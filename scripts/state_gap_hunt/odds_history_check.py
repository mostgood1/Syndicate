#!/usr/bin/env python3
"""ONE-SNAPSHOT CHECK: does The Odds API historical data hold IN-PLAY NFL totals? Costs 10 credits (1 snapshot x 1 market x 1 region).
Run by Amyn on the laptop:   bash odds_history_check.sh   (it reads the key from ~/inplay/.env, checks this file's hash, and asks for a typed YES 10)
  or directly:                ODDS_API_KEY=<key> python3 odds_history_check.py --yes
What it does, and ONLY this:
  1. GET /v4/sports (costs nothing) to read your credit balance BEFORE.
  2. ONE call: GET /v4/historical/sports/americanfootball_nfl/odds?regions=us&markets=totals&date=2026-11-01T20:00:00Z   (10 credits)
  3. Reads the balance AFTER (from the same response header) and prints the difference.
  4. Finds the Bengals-Titans game (kickoff 2026-11-01 17:00 UTC, in the 3rd quarter at that timestamp, score 21-13; our own recorder had the live total at 54.5 from 18 books) and says plainly whether the history shows a LIVE total or only a pre-game one.
It never prints or stores the key, makes no other paid call, and refuses to run without --yes.
The script's SHA-256 is printed first; compare it with the hash you were given before running (`sha256sum odds_history_check.py`)."""
import sys, os, json, hashlib, urllib.request, urllib.error, statistics
SELF = open(__file__, 'rb').read()
print('SHA-256 of this script:', hashlib.sha256(SELF).hexdigest())
if '--yes' not in sys.argv:
    print('Dry run: nothing sent. Add --yes to make the one 10-credit call.'); sys.exit(0)
key = os.environ.get('ODDS_API_KEY')
if not key: print('Set ODDS_API_KEY in the environment first.'); sys.exit(1)
B = os.environ.get('ODDS_API_BASE', 'https://api.the-odds-api.com') + '/v4'   # override is for offline tests only
def get(path, **q):
    q['apiKey'] = key
    url = B + path + '?' + '&'.join(f'{k}={v}' for k, v in q.items())
    try:
        r = urllib.request.urlopen(url, timeout=60); return json.load(r), dict(r.headers)
    except urllib.error.HTTPError as e:
        print('HTTP error', e.code, e.read()[:200]); sys.exit(1)
_, h0 = get('/sports')
before = h0.get('x-requests-remaining'); print('Credits remaining BEFORE:', before, '(used so far this period:', h0.get('x-requests-used'), ')')
j, h1 = get('/historical/sports/americanfootball_nfl/odds', regions='us', markets='totals', oddsFormat='american', date='2026-11-01T20:00:00Z')
after = h1.get('x-requests-remaining'); print('Credits remaining AFTER: ', after, '| last call cost:', h1.get('x-requests-last'))
try: print('Credits spent by this script:', int(float(before)) - int(float(after)))
except Exception: pass
print('Snapshot timestamp returned:', j.get('timestamp'), '| games in snapshot:', len(j.get('data', [])))
found = None
for g in j.get('data', []):
    if 'Bengals' in g['home_team'] + g['away_team'] and 'Titans' in g['home_team'] + g['away_team']: found = g
if not found: print('RESULT: the Bengals-Titans game is NOT in the snapshot (no usable answer from this call).'); sys.exit(0)
lines = [o['point'] for b in found['bookmakers'] for m in b['markets'] if m['key'] == 'totals' for o in m['outcomes'] if o['name'] == 'Over']
print('Game:', found['away_team'], 'at', found['home_team'], '| commence:', found['commence_time'], '| books:', len(found['bookmakers']), '| median total in snapshot:', statistics.median(lines) if lines else None, 'range', min(lines), max(lines))
print('Our live recorder at the same minute: median total 54.5 (18 books). A pre-game total for this game would be near 44.')
if lines and statistics.median(lines) >= 50: print('RESULT: LIVE in-play totals ARE in the history (snapshot total is near the live 54.5).')
elif lines: print('RESULT: the history shows the PRE-GAME total only (snapshot total is near 44, not the live 54.5).')

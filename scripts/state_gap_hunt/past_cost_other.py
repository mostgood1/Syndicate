"""Exact credit cost (1 snapshot per trigger, D = ceil((T+45)/300)*300+300) from free ESPN data. python past_cost_other.py nfl_turnover|soccer_red
nfl_turnover: 2025 NFL, first turnover (interception or fumble recovered by the other team) per game, T = wallclock + 30.
soccer_red: 2025-26, 5 big leagues, first red card per game before the 80th minute, one snapshot per (league, slot). Costs: 10 credits per snapshot for one market in one region."""
import sys, os, json, time, math, urllib.request, datetime as dt
MODE = sys.argv[1]; H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/past', exist_ok=True)
def get(u):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=40))
        except Exception: time.sleep(2)
D = lambda T: math.ceil((T + 45) / 300) * 300 + 300
ts = lambda w: dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp()
if MODE == 'nfl_turnover':
    games = []
    for st, weeks in ((2, range(1, 19)), (3, range(1, 5))):
        for w in weeks:
            j = get(f'https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard?dates=2025&seasontype={st}&week={w}&limit=100') or {}
            games += [e['id'] for e in j.get('events', []) if e['competitions'][0]['status']['type'].get('completed')]
    print('games', len(games), flush=True); slots = set(); n = 0
    for i in games:
        best = None; page = 1
        while True:
            j = get(f'https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/events/{i}/competitions/{i}/plays?limit=1000&page={page}')
            if not j: break
            for it in j.get('items', []):
                tx = ((it.get('type') or {}).get('text') or '').lower(); w = it.get('wallclock')
                if w and ('interception' in tx or 'fumble recovery (opponent)' in tx):
                    t = ts(w)
                    if best is None or t < best: best = t
            if page >= j.get('pageCount', 1): break
            page += 1
        if best: n += 1; slots.add(D(best + 30))
        time.sleep(0.1)
    print(f'NFL 2025 first turnover: {n} games with a turnover, {len(slots)} snapshots = {len(slots)*10:,} credits')
else:
    tot = 0; allg = 0
    for lg in ('eng.1', 'esp.1', 'ger.1', 'ita.1', 'fra.1'):
        slots = set(); g = 0; d = dt.date(2025, 8, 1)
        while d <= dt.date(2026, 5, 31):
            j = get(f'https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/scoreboard?dates={d:%Y%m%d}') or {}
            for e in j.get('events', []):
                if not e['competitions'][0]['status']['type'].get('completed'): continue
                s = get(f'https://site.api.espn.com/apis/site/v2/sports/soccer/{lg}/summary?event={e["id"]}') or {}
                reds = []
                for k in s.get('keyEvents', []) or []:
                    if 'red card' in ((k.get('type') or {}).get('text') or '').lower() or k.get('redCard'):
                        m = (k.get('clock') or {}).get('value'); w = k.get('wallclock')
                        if w and m is not None and m < 80 * 60: reds.append(ts(w))
                if reds: g += 1; slots.add(D(min(reds) + 30))
                time.sleep(0.05)
            d += dt.timedelta(days=7 if False else 1)
        print(f'{lg}: {g} games, {len(slots)} snapshots', flush=True); tot += len(slots); allg += g
    print(f'soccer red card 2025-26, 5 leagues: {allg} games, {tot} snapshots = {tot*10:,} credits')

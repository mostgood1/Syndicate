"""Exact historical-snapshot slot lists from saved/free ESPN play-by-play wallclock (spends nothing). python hist_slots.py nba|wncaab START END
Snapshot grid = 5 minutes (Odds API historical cadence). Outputs ~/hunt_1230/slots_<sport>_<START>.json and prints counts and credits at 10 per snapshot (1 market x 1 region)."""
import sys, os, json, time, bisect, datetime as dt, urllib.request
from concurrent.futures import ThreadPoolExecutor
sport, s, e = sys.argv[1], dt.date.fromisoformat(sys.argv[2]), dt.date.fromisoformat(sys.argv[3])
H = os.path.expanduser('~/hunt_1230'); os.makedirs(f'{H}/pbp/hist_{sport}', exist_ok=True)
P, G, NP, PL, LEAD, BLO = {'nba': ('basketball/nba', '', 4, 720, 20, (3, 8)), 'wncaab': ('basketball/womens-college-basketball', '&groups=50', 4, 600, 20, (2, 6))}[sport]
def get(u):
    for k in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=40))
        except Exception: time.sleep(2)
def day(d):
    j = get(f'https://site.api.espn.com/apis/site/v2/sports/{P}/scoreboard?dates={d:%Y%m%d}&limit=500{G}') or {}
    return [ev['id'] for ev in j.get('events', []) if ev['competitions'][0]['status']['type'].get('completed')]
days = [s + dt.timedelta(days=i) for i in range((e - s).days + 1)]
ids = sorted({i for r in ThreadPoolExecutor(8).map(day, days) for i in r}); print('games', len(ids), flush=True)
def plays(i):
    fn = f'{H}/pbp/hist_{sport}/{i}.json'
    if os.path.exists(fn): return json.load(open(fn))
    out = []; page = 1
    while True:
        j = get(f'https://sports.core.api.espn.com/v2/sports/{P.split("/")[0]}/leagues/{P.split("/")[1]}/events/{i}/competitions/{i}/plays?limit=1000&page={page}')
        if not j: break
        for it in j.get('items', []):
            w = it.get('wallclock')
            if not w or not it.get('period') or 'clock' not in it or it.get('homeScore') is None: continue
            out.append([dt.datetime.fromisoformat(w.replace('Z', '+00:00')).timestamp(), it['period']['number'], float(it['clock'].get('value', 0)), it['homeScore'], it['awayScore']])
        if page >= j.get('pageCount', 1): break
        page += 1
    out.sort(); json.dump(out, open(fn, 'w')); return out
G_ = NP * PL
late, late_q4, blow = set(), set(), set(); ng = nok = 0
for i, pl in zip(ids, ThreadPoolExecutor(8).map(plays, ids)):
    ng += 1
    if len(pl) < 50: continue
    nok += 1
    t_end = pl[-1][0] + 60
    for k, (t, per, clk, hs, as_) in enumerate(pl):
        if per > NP: continue
        left = (NP - per) * PL + clk; t_next = pl[k + 1][0] if k + 1 < len(pl) else t_end
        slots = range(int(t // 300 * 300) + 300 if t % 300 else int(t), int(t_next) + 1, 300)
        for sl in slots:
            if left <= .40 * G_: late.add(sl)
            if per == NP: late_q4.add(sl)
            if abs(hs - as_) >= LEAD and BLO[0] * 60 <= left <= BLO[1] * 60: blow.add(sl)
json.dump({'late': sorted(late), 'q4': sorted(late_q4), 'blowout': sorted(blow), 'games': ng, 'with_pbp': nok}, open(f'{H}/slots_{sport}_{s}.json', 'w'))
print(sport, 'games', ng, 'with play-by-play', nok)
for k, v in (('late (left <= 40% of game; the tested outlier / late-under gate)', late), ('fourth quarter only', late_q4), (f'blowout windows (lead {LEAD}+, {BLO[0]}-{BLO[1]} min left)', blow)):
    print(f'{k}: {len(v):,} snapshots = {len(v) * 10:,} credits (10 per snapshot, 1 market, 1 region)')

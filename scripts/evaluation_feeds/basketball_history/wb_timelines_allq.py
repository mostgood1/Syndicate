"""ALL-PERIODS variant for the women's lead-20 rule (Q1-Q4): each play is (wallclock, period, seconds left in the period, home, away). Free. W6_LEAGUE=womens W6_MINMARGIN=0 python wb_timelines_allq.py WORKDIR 2025-26. Saves timelines_<season>_w_allq.json.
Original docstring: Free ESPN play-by-play timelines for the past-season W6 pull: for every men's regular-season game with final margin >= 14, the last 10 minutes of the 2nd half as (wallclock, seconds left, home, away). Spends no credits.
From these the EXACT 5-minute snapshot slots can be computed for any rule that is decided from score and clock at the snapshot (see w6_slots.py).
python w6_timelines.py WORKDIR 2025-26 2024-25"""
import sys, json, time, datetime as dt, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import os
import w6_trigger_list as TL
PERIOD = int(os.environ.get('W6_PERIOD', '2'))    # women's: W6_LEAGUE=womens W6_PERIOD=4 (4th quarter; timelines saved to timelines_<season>_w.json)
WOMENS = os.environ.get('W6_LEAGUE') == 'womens'
URL = TL.URL.replace('mens-college-basketball', 'womens-college-basketball') if WOMENS else TL.URL


def season(W, sea):
    a, b = (dt.date.fromisoformat(x) for x in TL.SEASONS[sea]); games = []; d = a
    while d <= b:
        j = TL.get(URL + f'scoreboard?dates={d:%Y%m%d}&limit=500&groups=50')
        for e in (j or {}).get('events', []):
            if (e.get('season') or {}).get('type') != 2: continue
            c = e['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t = {x['homeAway']: x for x in c['competitors']}
            games.append(dict(id=e['id'], d=str(d), h=t['home']['team']['displayName'], a=t['away']['team']['displayName'], hs=float(t['home']['score']), as_=float(t['away']['score'])))
        d += dt.timedelta(days=1); time.sleep(0.25)
    MINM = float(os.environ.get('W6_MINMARGIN', '14')); big = [g for g in games if abs(g['hs'] - g['as_']) >= MINM]; out = []   # W6_MINMARGIN=0 for the women's blowout test: no look-ahead on the final margin
    print(sea, 'games', len(games), 'big', len(big), flush=True)
    for g in big:
        j = TL.get(URL + f'summary?event={g["id"]}'); time.sleep(0.3)
        if not j: continue
        tl = []
        for p in j.get('plays', []):
            if p.get('homeScore') is None or not p.get('wallclock') or not p['period']['number'] <= 4: continue
            cl = p['clock']['displayValue']; m, s = cl.split(':') if ':' in cl else ('0', cl); left = int(m) * 60 + float(s)
            tl.append([TL.T(p['wallclock']), left, p['homeScore'], p['awayScore'], p['period']['number']])
        out.append(dict(g, tl=tl))
    json.dump(out, open(f'{W}/timelines_{sea}{'_w_allq' if WOMENS else '_allq'}.json', 'w')); print(sea, 'saved', len(out), flush=True)


if __name__ == '__main__':
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    for sea in sys.argv[2:]: season(sys.argv[1], sea)

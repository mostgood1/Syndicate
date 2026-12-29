"""Trigger list for the past-season W6 test (prereg_2026-12-29_w6_confirmation_and_past_seasons.md, part B), from FREE ESPN scoreboards and play-by-play. Spends no credits.
For each season: every men's regular-season game with final margin >= 14 (a 20-point lead at 5:00 left almost always ends >= 14), play-by-play fetched; trigger = first 2nd-half play with <= 5:00 left and margin >= 20 (T = its wallclock).
Output: WORKDIR/triggers_<season>.json (one row per trigger) and the snapshot slots (first 5-minute grid time >= T + 30 s, de-duplicated) with the exact credit cost at 10 credits per snapshot (totals, one region).
python w6_trigger_list.py WORKDIR 2025-26 2024-25"""
import sys, json, time, math, datetime as dt, urllib.request
from pathlib import Path
SEASONS = {'2025-26': ('2025-11-03', '2026-03-15'), '2024-25': ('2024-11-04', '2025-03-16')}
URL = 'https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/'
T = lambda x: dt.datetime.fromisoformat(x.replace('Z', '+00:00')).timestamp()


def get(u):
    for i in range(3):
        try: return json.load(urllib.request.urlopen(u, timeout=30))
        except Exception: time.sleep(1 + i)
    return None


def season(W, sea):
    a, b = (dt.date.fromisoformat(x) for x in SEASONS[sea]); games = []; d = a
    while d <= b:
        j = get(URL + f'scoreboard?dates={d:%Y%m%d}&limit=500&groups=50')
        for e in (j or {}).get('events', []):
            if (e.get('season') or {}).get('type') != 2: continue
            c = e['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t = {x['homeAway']: x for x in c['competitors']}
            games.append(dict(id=e['id'], d=str(d), h=t['home']['team']['displayName'], a=t['away']['team']['displayName'], hs=float(t['home']['score']), as_=float(t['away']['score'])))
        d += dt.timedelta(days=1); time.sleep(0.25)
    big = [g for g in games if abs(g['hs'] - g['as_']) >= 14]
    print(sea, 'games', len(games), 'with final margin >= 14:', len(big), flush=True)
    out = []
    for g in big:
        j = get(URL + f'summary?event={g["id"]}'); time.sleep(0.3)
        if not j: continue
        for p in j.get('plays', []):
            if p['period']['number'] != 2 or p.get('homeScore') is None or not p.get('wallclock'): continue
            m, s = p['clock']['displayValue'].split(':') if ':' in p['clock']['displayValue'] else ('0', p['clock']['displayValue']); left = int(m) * 60 + float(s)
            if left <= 300 and abs(p['homeScore'] - p['awayScore']) >= 20:
                out.append(dict(g, t=T(p['wallclock']), left=left, margin=abs(p['homeScore'] - p['awayScore']), score=p['homeScore'] + p['awayScore'], final=g['hs'] + g['as_'])); break
    json.dump(out, open(f'{W}/triggers_{sea}.json', 'w'))
    slots = sorted({math.ceil((r['t'] + 30) / 300) * 300 for r in out})
    print(f'{sea}: triggers {len(out)} in {len({r["d"] for r in out})} game days; distinct 5-minute snapshot slots {len(slots)} => {10 * len(slots):,} credits (10 per snapshot, totals, one region)', flush=True)
    json.dump(slots, open(f'{W}/slots_{sea}.json', 'w'))


if __name__ == '__main__':
    Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    for sea in sys.argv[2:]: season(sys.argv[1], sea)

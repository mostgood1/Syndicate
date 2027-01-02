"""ESPN conference-game flag and top-25 rank per college basketball game. python cbb_meta.py ncaab|wncaab -> ~/hunt_1230/cbb_meta_SPORT.json {espn id: {conf: bool, ranks: [..]}}"""
import sys, os, json, time, datetime as dt, urllib.request
sp = sys.argv[1]; LG = {'ncaab': 'mens-college-basketball', 'wncaab': 'womens-college-basketball'}[sp]
H = os.path.expanduser('~/hunt_1230'); out = {}
d = dt.date(2026, 10, 31)
while d <= dt.date(2026, 12, 30):
    for k in range(3):
        try:
            j = json.load(urllib.request.urlopen(f'https://site.api.espn.com/apis/site/v2/sports/basketball/{LG}/scoreboard?dates={d:%Y%m%d}&groups=50&limit=400', timeout=40)); break
        except Exception: j = {}; time.sleep(2)
    for e in j.get('events', []):
        c = e['competitions'][0]; rk = [(t.get('curatedRank') or {}).get('current', 99) for t in c['competitors']]
        out[e['id']] = dict(conf=bool(c.get('conferenceCompetition')), ranks=rk)
    d += dt.timedelta(days=1); time.sleep(0.2)
json.dump(out, open(f'{H}/cbb_meta_{sp}.json', 'w')); print(sp, len(out), 'games;', sum(v['conf'] for v in out.values()), 'conference games;', sum(min(v['ranks']) <= 25 for v in out.values()), 'with a ranked team')

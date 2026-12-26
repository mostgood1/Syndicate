"""ESPN finals for nba/nfl/ncaaf 10-12..12-22 -> WORKDIR/finals_other.json (8 threads)."""
import json, sys, datetime as dt, urllib.request, concurrent.futures as cf
SP = {'nba': ('basketball/nba', ''), 'nfl': ('football/nfl', ''), 'ncaaf': ('football/college-football', '&groups=80'), 'ncaaf2': ('football/college-football', '&groups=81')}
def g(a):
    sp, d = a; p, x = SP[sp]; u = f'https://site.api.espn.com/apis/site/v2/sports/{p}/scoreboard?dates={d:%Y%m%d}&limit=500{x}'
    for _ in range(3):
        try: j = json.load(urllib.request.urlopen(u, timeout=30)); break
        except Exception: j = {}
    o = []
    for e in j.get('events', []):
        c = e['competitions'][0]; t = {q['homeAway']: q for q in c['competitors']}
        if c['status']['type'].get('completed'): o.append({'t': dt.datetime.fromisoformat(e['date'].replace('Z', '+00:00')).timestamp(), 'h': t['home']['team']['displayName'], 'a': t['away']['team']['displayName'], 'hs': float(t['home']['score']), 'as': float(t['away']['score'])})
    return sp.rstrip('2'), o
days = [dt.date(2026, 10, 1) + dt.timedelta(days=i) for i in range(82)]; out = {}
with cf.ThreadPoolExecutor(8) as ex:
    for sp, o in ex.map(g, [(s, d) for s in SP for d in days]): out.setdefault(sp, []).extend(o)
json.dump(out, open(sys.argv[1] + '/finals_other.json', 'w')); print({k: len(v) for k, v in out.items()})

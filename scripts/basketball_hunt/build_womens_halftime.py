"""Women's college quarter-score lookup rows from ESPN's public scoreboard (2026-27 season, 2026-11-03..2026-12-21 by default).
Output: womens_quarter_scores.csv. Only completed games with exactly 4 period scores: games that went to OVERTIME are EXCLUDED (they have 5+).
So half/total lookups are regulation-only; an overtime game would add about 6-8 points and is left out."""
import json, urllib.request, datetime as dt, csv, sys
out = sys.argv[1]; d = dt.date(2026, 11, 3); end = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date(2026, 12, 21)
with open(out, 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['date','event_id','home','away','conference_game','h_q1','h_q2','h_q3','h_q4','a_q1','a_q2','a_q3','a_q4'])
    while d <= end:
        u = f'https://site.api.espn.com/apis/site/v2/sports/basketball/womens-college-basketball/scoreboard?dates={d:%Y%m%d}&limit=500&groups=50'
        try: j = json.load(urllib.request.urlopen(u, timeout=30))
        except Exception: d += dt.timedelta(days=1); continue
        for e in j.get('events', []):
            c = e['competitions'][0]
            if not c['status']['type'].get('completed'): continue
            t = {x['homeAway']: x for x in c['competitors']}
            h = [x.get('value') for x in t['home'].get('linescores', [])]; a = [x.get('value') for x in t['away'].get('linescores', [])]
            if len(h) == 4 and len(a) == 4:
                w.writerow([d, e['id'], t['home']['team']['displayName'], t['away']['team']['displayName'], c.get('conferenceCompetition'), *h, *a])
        d += dt.timedelta(days=1)

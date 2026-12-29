"""python pull_batch3.py WORKDIR alt|sim shard nshards   (read-only)"""
import sys, json, subprocess, datetime as dt
W, what, i, n = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]); B = '/home/mostgood/syndicate-prod/data'
T = lambda s: dt.datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
def cat(p): return subprocess.Popen(['nice', 'ssh', 'syndicate-ro', p], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True).stdout
if what == 'alt':
    days = [dt.date(2026, 10, 21) + dt.timedelta(days=k) for k in range(51)]; assert max(days) == dt.date(2026, 12, 10); out = open(f'{W}/alt_{i}.jsonl', 'w')
    for d in days[i::n]:
        last = {}
        for l in cat(f"cat {B}/nba_source/tracking/alt_ladders/{d}.jsonl | grep -a -e draftkings -e fanatics"):
            try: r = json.loads(l)
            except ValueError: continue
            if r['side'] != 'over' or not r.get('player') or T(r['captured_at']) >= T(r['commence_time']): continue
            k = (r['event_id'], r['bookmaker'], r['base_market'], r['player'], r['line'])
            if k not in last or r['captured_at'] >= last[k][0]: last[k] = (r['captured_at'], r['price'], r['commence_time'], r['home_team'], r['away_team'])
        for k, v in last.items(): out.write(json.dumps([str(d), *k, *v]) + '\n')
else:
    days = [dt.date(2026, 11, 4) + dt.timedelta(days=k) for k in range(48)]; assert max(days) == dt.date(2026, 12, 21); out = open(f'{W}/sim_{i}.jsonl', 'w')
    for sp in ('ncaab', 'wncaab'):
        for d in days[i::n]:
            try: j = json.loads(cat(f'cat {B}/{sp}_source/data/pregame_sim/pregame_sim_{d}.json').read())
            except ValueError: continue
            for g, v in j['games'].items():
                o = {'sp': sp, 'day': str(d), 'espn': g, 'home': v['home']['name'], 'away': v['away']['name'], 'at': T(v['computed_at'])}
                for sg in ('full', 'h1'):
                    for m in ('margin', 'total'):
                        q = ((v.get('dist') or {}).get('segments') or {}).get(sg, {}).get(m) or {}; c = sum(q.values())
                        o[f'{sg}_{m}'] = sum(float(a) * b for a, b in q.items()) / c if c else None
                out.write(json.dumps(o) + '\n')

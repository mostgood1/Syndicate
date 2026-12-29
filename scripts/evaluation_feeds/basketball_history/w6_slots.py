"""Slot list for the clock-scaled rule from saved ESPN timelines (free). A slot is a 5-minute mark (UTC :00/:05/...) at which some game has 3:00-7:00 left in the 2nd half and a margin >= 20.
Cost = 10 credits per slot (one market, one region). Superset: the line condition is unknown without the price, so every candidate mark is listed.  python w6_slots.py TIMELINES.json OUT.json"""
import sys, json, bisect, datetime as dt
d = json.load(open(sys.argv[1])); slots = {}; games = set()
for g in d:
    tl = [x for x in g['tl']]
    if not tl: continue
    ts = [x[0] for x in tl]; t = int(-(-ts[0] // 300) * 300)
    while t <= ts[-1]:
        i = bisect.bisect_right(ts, t) - 1
        if i >= 0 and 180 <= tl[i][1] <= 420 and abs(tl[i][2] - tl[i][3]) >= 20: slots.setdefault(t, []).append(g['id']); games.add(g['id'])
        t += 300
S = sorted(slots)
json.dump({str(k): v for k, v in slots.items()}, open(sys.argv[2], 'w'))
print('games', len(games), 'slots', len(S), 'credits', 10 * len(S), 'game-marks', sum(map(len, slots.values())), 'days', len({dt.datetime.utcfromtimestamp(s).date() for s in S}))

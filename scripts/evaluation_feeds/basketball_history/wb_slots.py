"""Slot list for the women's blowout-under history test (prereg_2026-12-31_womens_blowout_history_test.md). Free: reads saved ESPN 4th-quarter timelines only.
A slot is a 5-minute mark S (UTC :00/:05/...) at which some game, by its last play at or before S, is in the 4th quarter with 105-375 s left (the 120-360 s window plus 15 s each side for the clock running since the last play) and a lead of 20 or more.
It is a SUPERSET of the games that can qualify (the line condition is unknown without a price). Cost = 10 credits per slot (one market, one region).
Every completed regular-season game is in the timelines (W6_MINMARGIN=0), so a lead that was later given back is still priced.
  python wb_slots.py TIMELINES.json OUT.json"""
import sys, json, bisect, datetime as dt
d = json.load(open(sys.argv[1])); slots = {}; games = set()
for g in d:
    tl = g['tl']
    if not tl: continue
    ts = [x[0] for x in tl]; t = int(-(-ts[0] // 300) * 300)
    while t <= ts[-1]:
        i = bisect.bisect_right(ts, t) - 1
        if i >= 0 and 105 <= tl[i][1] <= 375 and abs(tl[i][2] - tl[i][3]) >= 20: slots.setdefault(t, []).append(g['id']); games.add(g['id'])
        t += 300
S = sorted(slots)
json.dump({str(k): v for k, v in slots.items()}, open(sys.argv[2], 'w'))
print('games in timelines', len(d), 'games with a slot', len(games), 'slots', len(S), 'credits', 10 * len(S), 'game-marks', sum(map(len, slots.values())), 'days', len({dt.datetime.utcfromtimestamp(s).date() for s in S}))

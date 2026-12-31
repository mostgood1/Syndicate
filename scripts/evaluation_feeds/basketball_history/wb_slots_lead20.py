"""Slot list for the women's lead-20 history test (prereg_2026-12-31_womens_lead20_history_test.md). Free: reads saved ESPN 4th-quarter timelines only.
A slot is a 5-minute mark S (UTC :00/:05/...) that is either
  (a) a "30+ late" slot: some game, by its last play at or before S, is in the 4th quarter with 105-375 s left and a lead of 30 or more (the frozen blowout test's main claim), or
  (b) a "first lead-20 mark": the FIRST mark of a game at which the last play shows the 4th quarter with 1-375 s left and a lead of 20 or more (any given-back lead still counts: no look-ahead).
Timelines hold the 4th quarter only, so this tests the 4th-quarter part of the rule, not Q1-Q3.
  python wb_slots_lead20.py TIMELINES.json OUT.json
Cost = 10 credits per slot (one market, one region)."""
import sys, json, bisect, datetime as dt
d = json.load(open(sys.argv[1])); slots = {}; kinds = {}
for g in d:
    tl = g['tl']
    if not tl: continue
    ts = [x[0] for x in tl]; t = int(-(-ts[0] // 300) * 300); got = False
    while t <= ts[-1]:
        i = bisect.bisect_right(ts, t) - 1
        if i >= 0 and tl[i][1] > 0:
            L = abs(tl[i][2] - tl[i][3]); left = tl[i][1]
            if 105 <= left <= 375 and L >= 30: slots.setdefault(t, []).append(g['id']); kinds.setdefault(t, set()).add('30late')
            if L >= 20 and left <= 375 and not got:
                got = True
                if g['id'] not in slots.get(t, []): slots.setdefault(t, []).append(g['id'])
                kinds.setdefault(t, set()).add('first20')
        t += 300
S = sorted(slots)
json.dump({str(k): v for k, v in slots.items()}, open(sys.argv[2], 'w'))
print('games', len(d), 'slots', len(S), 'credits', 10 * len(S), 'game-marks', sum(map(len, slots.values())), 'days', len({dt.datetime.fromtimestamp(s, dt.timezone.utc).date() for s in S}),
      '30late', sum('30late' in v for v in kinds.values()), 'first20', sum('first20' in v for v in kinds.values()))

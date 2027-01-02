"""Slot list for the women's blowout-under history test (prereg_2026-12-31_womens_blowout_history_test.md). Free: reads saved ESPN 4th-quarter timelines only.
A slot is a 5-minute mark S (UTC :00/:05/...) at which some game, by its last play at or before S, is in the 4th quarter with 105-375 s left (the 120-360 s window plus 15 s each side for the clock running since the last play) and a lead of 20 or more.
It is a SUPERSET of the games that can qualify (the line condition is unknown without a price). Cost = 10 credits per slot (one market, one region).
Every completed regular-season game is in the timelines (W6_MINMARGIN=0), so a lead that was later given back is still priced.
  python wb_slots.py TIMELINES.json OUT.json [MAX_SLOTS]
MAX_SLOTS (fixed trim rule, written before any price): keep EVERY slot that holds a game with a 30+ lead (the main claim); add the slots that hold only 20-29 leads in time order until MAX_SLOTS; the latest 20-29-only slots are the ones left out."""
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
if len(sys.argv) > 3:
    cap = int(sys.argv[3]); big = set()
    for g in d:
        tl = g['tl']
        if not tl: continue
        ts = [x[0] for x in tl]; t = int(-(-ts[0] // 300) * 300)
        while t <= ts[-1]:
            i = bisect.bisect_right(ts, t) - 1
            if i >= 0 and 105 <= tl[i][1] <= 375 and abs(tl[i][2] - tl[i][3]) >= 30: big.add(t)
            t += 300
    keep = set(big); rest = sorted(t for t in slots if t not in big)
    for t in rest:
        if len(keep) >= cap: break
        keep.add(t)
    left_out = [t for t in rest if t not in keep]
    print('30+ slots', len(big), '20-29-only slots', len(rest), 'kept', len(keep), 'left out (latest 20-29-only)', len(left_out), 'first left-out slot', dt.datetime.fromtimestamp(left_out[0], dt.timezone.utc).isoformat() if left_out else None)
    slots = {t: v for t, v in slots.items() if t in keep}
S = sorted(slots)
json.dump({str(k): v for k, v in slots.items()}, open(sys.argv[2], 'w'))
print('games in timelines', len(d), 'games with a slot', len(games), 'slots', len(S), 'credits', 10 * len(S), 'game-marks', sum(map(len, slots.values())), 'days', len({dt.datetime.fromtimestamp(s, dt.timezone.utc).date() for s in S}))

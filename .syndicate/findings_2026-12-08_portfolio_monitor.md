# Portfolio monitor findings — 2026-12-08 (Central)

## DAILY SUMMARY — Tue 12-08 (Central), written Wed 12-09 2:00 AM CST by the daily learning review

Sources: `daily_rollup.json` (built 1:34 AM CST 12-09) and the performance block of the **12:34 AM CST 12-09 watch
reading** (06:34:16Z), the last reading before the fleet went down (see Operations). `performance.json` is EMPTY at
this run because the 1:07 and 1:34 AM probes could not reach the fleet; slices below are from that 12:34 AM reading
and its saved `live_all.json`. 48 watch readings dated 12-08 CST (none missing). Settlement: **0 started-and-unsettled
at the 12:34 AM reading** (late 0); 12-08 is fully graded.

**Performance.**
- **12-08: 21 graded bets / 5 games, ROI +9.03% [-21.8, +39.9]**; won 61.9% against a 65.1% breakeven. Five clusters:
  inside noise. 21 bets on 5 games is the most concentrated day this month (4.2 bets a game).
- **7 d: 77 bets / 42 games, +2.14% [-19.6, +23.9]**; inside noise (won 55.8% vs 62.1% breakeven).
- **30 d: 1,092 bets / 534 games, -0.09% [-6.24, +6.06]**: inside noise, 8th day. r30: 12-03 -2.71, 12-04 -1.57,
  12-05 -1.77, 12-06 -1.93, 12-07 +0.15, **12-08 -0.09**. All-time: 2,589 bets / 1,409 games, -9.78% [-16.3, -3.22].
- **Fee-net CLV:** 30 d -0.54 pp (476 bets / 313 games, gross +1.16, beat close 61.1%); 7 d +0.23 pp (30 / 13, gross
  +1.04). 12-08 +0.68 pp on 14 measurable bets: the best day's CLV sample this month.
- **Fees: 1.66% of stake on 12-08, 3.28% over 30 d.** Before fees the 30 d book is +3.19%.
- **Gate: 19 of 800 games, clock BC-085** (from 20:51Z 12-05 = 2:51 PM CST). Not pending. Nothing loaded in the 12-08
  window as of 12:34 AM CST 12-09 (clock unchanged).

**30-day slices beyond noise (95% range excludes 0):**
- stake Q2 (13.0% of $) **-18.24% [-29.5, -7.18]** (273 bets / 193 games), 10th day. Q1 (8.3% of $) -8.61%
  [-18.9, +1.77] (273 / 217) **left beyond-noise** today after 9 days; Q3 +0.20%, Q4 (62.3% of $) +4.77% [-3.5, +13.3].
  (Quartiles recomputed from the saved ledger: `pnl_dollars` is already fee-net; ROI = sum pnl / sum stake, game-
  clustered 2,000 resamples, seed 1.)
- WNCAAB +22.62% [+14.0, +31.2] on 12 bets / 10 games: narrow only because of 10 clusters; not a signal.
- Not beyond noise but tracked: EV 2-5 -3.03% [-10.2, +4.1] vs predicted +4.15% (793 / 399, 73% of bets); EV 5-10
  +3.96% vs +5.12% (190 / 139); Receptions -13.82% (55 / 29); NHL GOALS props -21.60% [-47.0, +3.8] (28 / 22); totals
  -2.82%, totals_alt -6.79%; Kalshi +0.71%, Polymarket -3.71%; NFL -10.0% [-28.0, +8.0] (132 / 44).

**Operations (48 readings on 12-08; the outage is on 12-09).**
- Anomalies on 12-08: 6 lines in 5 readings, all between 10 PM and midnight CST: endpoint slow reads page 2, rail 1,
  live_today 1, plan 1 (plan 8.47 s on a 6 s budget); over 3 s: 1 per rollup (live reads), slowest page 4.80 s; 1 web
  gunicorn WORKER TIMEOUT kill (11:06 PM). Probe durations rose from ~5 s to 114 s, 465 s and 373 s over the same
  hour: the host was running out of memory (below).
- Plan cadence: plan present, age 10.8 min at the last 12-08 reading; 10 Suggested rows in, 7 sized, 3 positions.
- Orders 12-08: 21, all filled, 0 rejected. Pregame 19 (Polymarket 17, Kalshi 2; all `model_edge`, 0 maker-pilot);
  in-play 2 (Kalshi 1, Polymarket 1).
- **FLEET DOWN from 12:56 AM CST 12-09 (06:56Z).** Cause measured: a Windows `pytest` from another Claude Code
  session (started 3:53 PM CST 12-08, `tests/` plus ~150 layer2/live/soccer files) grew to 48.3 GB committed / 13.5 GB
  working set; Windows free virtual memory 0.2 of 79.6 GB, low-memory events (System 2004) 12:34-1:49 AM naming that
  `python.exe`, and the WSL VM kept dying. The watchdog restarted the fleet 3 times (06:56, 07:07, 07:14Z) and then hit
  its 3-an-hour cap; execution heartbeat and venue balance went stale from 1:07 AM CST. **This review stopped that
  pytest (pid 17868) at about 1:50 AM CST**; free virtual memory went 0.2 -> 51.2 GB. It did not start, restart or
  load anything on the fleet; recovery is the watchdog's (next attempt allowed after 07:56Z).

**Studies and window reads (this run).**
- CHANGE N (Polymarket stale cancel shadow) and CHANGE P (live EV floor off): daily tallies ended with the 12-07 lines
  (both Logs say so); nothing run today.
- S5 (NO-GO 11-27), S6 (NO-GO), S8 (PASS, finished) and F27 (+7 d done 12-01) need nothing.

### What the data teaches (12-08)
- **r30 is flat and holding there: -0.09% on 534 games [-6.24, +6.06]**, 8 days inside noise, r30 between -2.7 and
  +0.2 for 6 days. Before fees +3.19%; fees 3.28 pp are still the whole gap between flat and winning.
- **The small-stake loss is narrowing to Q2 alone.** Q2 (13% of dollars) -18.24% on 193 games is beyond noise for the
  10th day; Q1 moved -11.75 -> -8.61% and its range now touches 0; Q4 (62% of dollars) +4.77%. One quartile on 13%
  of dollars carries the 30 d loss.
- **EV 2-5 still misses by 7.2 pp** (-3.03% realised vs +4.15% claimed, 793 bets / 399 games); EV 5-10 lands within
  1.2 pp. Unchanged from 12-07: low claimed edge is where the fair price is wrong.
- **Fee-net CLV turned positive over 7 d (+0.23 pp, 30 bets / 13 games)** for the first time this month; 30 d still
  -0.54 pp. 13 games is too few to call.
- **Volume is concentrated, not growing:** 12-08's 21 bets sat on 5 games; the gate moved 14 -> 19 of 800 games.
- **Persistent-list check (11-20 signals):** totals -2.82% (gone), price 0.30-0.45 +1.12% on 10 games (gone), Kalshi
  +0.71% (gone), large-stake quartile +4.77% (reversed). EV 2-5 and fees still hold.

**One optimization lead (unchanged; the 12-04 registration stands, nothing new is registered today).**
- *Hypothesis:* on pregame `model_edge` bets the claimed EV is overstated where the EV-only Kelly fraction is low;
  the bottom half by `stake_fraction_ev_only` realises lower net ROI than the top half at equal or higher claimed EV.
- *Data/rule:* as registered in the 12-04 section (hold-out 12-05..12-31, median split, game-clustered 2,000
  resamples, seed 1204; INSUFFICIENT < 120 bottom-half games; GO iff difference upper 95% < 0 AND bottom mean
  `ev_pct` >= top). Accrued: 42 graded pregame bets / 16 games with `selected_date` >= 12-05 carrying
  `stake_fraction_ev_only` (filter: submitted before commence). At ~3-5 games a day the 12-31 read will return
  INSUFFICIENT unless volume returns.

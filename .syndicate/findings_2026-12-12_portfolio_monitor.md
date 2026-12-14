# Portfolio monitor findings — 2026-12-12 (Central)

## DAILY SUMMARY — Sat 12-12 (Central), written Mon 12-14 2:00 AM CST by the daily learning review (catch-up)
The 12-13 run of this review left no summary, so this short catch-up is written alongside the 12-13 one. Sources:
`daily_rollup.json` row 12-12 and the 47 watch readings dated 12-12 CST (1 missing).
- **12-12: 2 graded bets / 2 games, ROI -100.44%** (both lost; breakeven 53.2%). Fees 0.44% of stake. All orders were
  maker-pilot (Kalshi NBA alt lines: 3 orders, 2 filled, 1 rejected; 1 maker post expired unfilled). No plan taker or
  in-play order, as expected under BC-126 (maker-only pause).
- 7 d -10.14% [-34.8, +14.6] (71 bets / 32 games); 30 d -4.19% [-11.3, +2.9] (874 / 456), inside noise.
- Operations: 17 anomaly lines in 9 readings: ENDPOINT slow 8 (live_today 4, page 2, live_all 1, rail 1; all 8 over 3 s,
  worst 18.92 s live_today at 6:38 AM CST), PLAN stale 3, gunicorn WORKER TIMEOUT kills 3 (in 3 readings),
  WORKER STATE / BALANCES stale 1 each (965 s at 6:38 AM CST), BANNER not ok 1.

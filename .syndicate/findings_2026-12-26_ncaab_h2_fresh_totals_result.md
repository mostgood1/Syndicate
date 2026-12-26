# H2F result: men's second-half fresh-state live totals does NOT pay at real prices; closed (2026-12-26, ncaab-games owner; read-only, betting change no)

Rule, windows and pass bar: `prereg_2026-12-26_ncaab_h2_fresh_totals.md` (committed before any flag or return was computed). Scripts: `scripts/ncaab_h2_fresh_totals_walkforward.py`,
`scripts/ncaab_h2_fresh_totals_report.py`. c refitted each slate day on the prior 25 days (c about 0.36-0.41), the served gate (|edge| >= 2 * std_err) on that c, one bet per game,
price = first DraftKings/Fanatics poll >= 30 s after the flag re-recorded within 20 s (PR 467's method). Intervals: 2,000 bootstraps by game.

```
ALL dev 12-08..12-21 (development only): flags 492 games 492  hit 0.494 vs fair 0.496  hit-fair -0.2 pp [-4.6,+4.2]  model chance 0.533
   REAL price (DK/Fanatics, >=30 s after flag, re-recorded <=20 s): 417 bets / 417 games (75 flags had no such price)  return -3.3% [-12.3,+5.7]  hit-chance at price +1.5 pp [-3.2,+6.3]  mean dec 1.872
HOLDOUT 12-22..: flags 80 games 80  hit 0.450 vs fair 0.494  hit-fair -4.4 pp [-15.5,+6.6]  model chance 0.527
   REAL price (DK/Fanatics, >=30 s after flag, re-recorded <=20 s): 70 bets / 70 games (10 flags had no such price)  return -8.4% [-30.1,+13.4]  hit-chance at price -1.5 pp [-13.0,+10.2]  mean dec 1.874
dev first half 12-08..12-14: flags 223 games 223  hit 0.493 vs fair 0.496  hit-fair -0.3 pp [-6.4,+6.3]  model chance 0.533
   REAL price (DK/Fanatics, >=30 s after flag, re-recorded <=20 s): 198 bets / 198 games (25 flags had no such price)  return -5.0% [-16.7,+7.7]  hit-chance at price +0.4 pp [-6.0,+7.2]  mean dec 1.872
dev second half 12-15..12-21: flags 269 games 269  hit 0.494 vs fair 0.496  hit-fair -0.2 pp [-6.0,+5.7]  model chance 0.533
   REAL price (DK/Fanatics, >=30 s after flag, re-recorded <=20 s): 219 bets / 219 games (50 flags had no such price)  return -1.9% [-14.3,+11.1]  hit-chance at price +2.4 pp [-4.3,+9.2]  mean dec 1.872
c used by day: [('2026-12-08', 0.401), ('2026-12-09', 0.406), ('2026-12-10', 0.4)] ... [('2026-12-22', 0.36), ('2026-12-23', 0.365)]
```

Reading:
- **Even on the consensus fair, the walk-forward finds nothing:** 492 development games, hit 0.494 against a fair 0.496 (-0.2 pp [-4.6, +4.2]) while the model claimed 0.533. The in-sample c of 0.39 (second half, fresh state) did not survive being refitted day by day and applied to the first flag of each game: the information the stratum fit saw is not what the gate selects (first row passing the gate in a game).
- **At real prices:** development -3.3% per unit [-12.3, +5.7] on 417 games (mean decimal price 1.872, so the vig alone is about -3%); holdout 12-22..23 -8.4% [-30.1, +13.4] on 70 games. Neither interval is clear of zero on the upside, and neither shows a positive point: it does not pay.
- Pre-registered verdict words: not PASS (point below zero, no consensus edge); not a formal FAIL either (upper bounds above zero at 417 and 70 games). Closed on the coordinator's rule ("if it does not pay at real prices, close it").
- **Consequence for the 12-26 finding:** the per-half fresh-state calibration is NOT a candidate for the 01-05 list. Why men's totals price nothing remains a pooled c that the gate rightly treats as no usable information. R1 (last 4 minutes, read 2027-01-12) is unaffected and still stands on its own registration.
- Caveats: 12-24 and 12-25 have no book_quotes file yet; the holdout is two days. The forward slate (12-26 on) is not read here.

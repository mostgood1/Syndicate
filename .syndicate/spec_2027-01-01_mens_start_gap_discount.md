# Spec: the men's start-gap discount for the 5-point alert (v1, 2027-01-01)
Owner of the test: Evaluation. Built by: the question engine. Amyn chose it for men's phone alerts ("Only game-driven gaps"). Forward test registered in `prereg_2027-01-01_mens_start_gap_discount_forward_test.md`. Evidence: `data_2027-01-01_start_gap_test.txt`, `data_2027-01-01_start_discount_triggers.txt`. The backtest used exactly what is written here; anything different is untested.

## Scope
Men's college basketball, FULL-GAME alerts only. Half and quarter alerts, women's and NBA are unchanged (untested or shown not to help).

## Inputs kept once per game (never overwritten)
- **First live reading:** the earliest reading that passes today's alert filters (live re-sim reading, score source not a lagging header, `as_of` lag <= 90 s, line from >= 3 US books with quotes <= 300 s) AND has **37.0 or more regulation minutes left** (at most 3.0 minutes after tip). At tip the clock reads 20:00 in the first half.
- From it store `o0` = our live total and `m0` = the line at that same reading, and `g0 = o0 - m0`. Also store the reading time.
- **Which line:** `m0` = the **median main line of the US books at that reading, the same line the alert's gap uses** (each book's main line = the one whose Over and Under prices are nearest -110; >= 3 books; excludes Kalshi, Polymarket, Pinnacle). It is the **first live line**, not the closing line: the closing line was tested and is worse (check set: alert return -5.3% on 237 games vs +2.4% on 155 for the first live line; RMSE to final 16.32 vs 16.05 at over 30 minutes left). The two lines differ at the start reading by SD 2.8 points.
- **Which book:** none in particular; the middle of the US books, as tested. Entry quotes and prices are unchanged (Fanatics and the others as today).

## Formula (every reading t in the game, full game)
- `minutes_left` = regulation minutes left: first half `20 + clockSeconds/60`, second half `clockSeconds/60`. Halftime counts as 20.0 (the period-1 clock at 0:00 equals the period-2 clock at 20:00). **Overtime: 0**. Clamp to [0, 40].
- `gap` = our total minus the line, as today. **`gap_b = gap - g0 x (minutes_left / 40)`.**
- **Alert if `abs(gap_b) >= 5` and `sign(gap_b) == sign(gap)`**; the side is the sign of `gap_b`. Everything else as today: first trigger per game, segment and direction, entry at the quote 45 s later. (If the signs differ, no alert: that case was not in the test.)
- Log both `gap` and `gap_b`, plus `g0`, `o0`, `m0`, `minutes_left` and the start reading time, on every alert row so the forward test can grade both rules.

## Late or missing first reading
- The first live reading must be within **3.0 minutes after tip** (>= 37.0 minutes left). In the season data 80% of games have one (399 of 1,988 do not).
- **No start reading:** send no full-game alert while more than 20 minutes are left. Below 20 minutes left use today's `gap` and tag the alert `no_start` (untested beyond a thin check: games with no start reading lost -8.7% on 166 games with 20+ minutes left and made +28.9% on 33 games with under 20 left).
- **Missing line at the start reading** (fewer than 3 US books): treat as no start reading.
- **Game with a start reading but a later missing line:** no alert that reading, as today.

## Five real games (men's, full game, middle book; all numbers from the readings file)
1. **HELD: 401916295 (2026-12-22).** First reading at 38.05 minutes left: ours 142.90, line 146.0, `g0 = -3.10`. At 29.6 minutes left: ours 147.47, line 152.5, `gap = -5.03` (today's rule alerts, an under at 152.5, -115). `gap_b = -5.03 - (-3.10 x 29.6/40) = -5.03 + 2.29 = -2.74` -> no alert. Final 153.0: the under at 152.5 would have lost.
2. **PASSING: 401921066 (2026-12-02).** First reading at 37.78 left: ours 149.53, line 149.5, `g0 = +0.03`. At 33.72 left: ours 151.60, line 146.5, `gap = +5.10`; `gap_b = 5.10 - 0.03 x 33.72/40 = 5.07` -> alert, over at 148.5 (-120). Final 133.0, so it lost. Passing the filter does not mean winning.
3. **HELD, but the suppressed bet would have won: 401911526 (2026-12-03).** First reading at 38.53 left: ours 149.35, line 144.5, `g0 = +4.85`. At 25.52 left: ours 160.89, line 155.5, `gap = +5.39`; `gap_b = 5.39 - 4.85 x 25.52/40 = 2.30` -> no alert (today's rule would have bet the over at 159.5, -118; final 193.0, a win). Later at 15.05 left: ours 170.18, line 174.5, `gap = -4.32`, `gap_b = -4.32 - 4.85 x 15.05/40 = -6.14`: signs agree, so an under alert fires (172.5, -120; it lost, final 193).
4. **NEW alert created by the discount: 401921180 (2026-11-09).** First reading at 39.97 left: ours 157.85, line 155.5, `g0 = +2.35`. At 38.35 left: ours 152.72, line 155.5, `gap = -2.78`; `gap_b = -2.78 - 2.35 x 38.35/40 = -5.03` -> under alert (today's rule: none). Final 143.0 (an under wins). The quote log has no standing under price at that moment, so it could not be priced in the backtest.
5. **LATE start: 401922060 (2026-11-09).** First reading at **36.90** left (3.1 minutes after tip, too late): ours 138.85, line 144.0, `gap = -5.15`. No start is stored, so no full-game alert while more than 20 minutes are left (today's rule would have alerted, an under at 143.5, -120; final 121.0, a win). Later readings: at 18.77 left `gap = +4.04` and at 1.05 left `gap = -4.19`, both under 5, no alert either way.

## What stays unmeasured
Halves and quarters; leads over 20 (shown apart today); whether Fanatics' price follows the same pattern (full game only, so it does, but the men's Fanatics line is -10.6% on today's rule and the discount has not been read at Fanatics separately in the forward test yet).

## AMENDMENT 1 (2027-01-01 ~01:40Z): the phone rule needs BOTH gaps (this supersedes "Alert if |gap_b| >= 5" above; matches what Amyn agreed to: "Only game-driven gaps")
- **Phone alert (men's, full game) = today's `gap` is 5+ AND `gap_b` is 5+, both the same sign**; first trigger per game and direction, entry 45 s later, exactly as it would run live.
  Recheck on the seen data (`data_2027-01-01_start_discount_both_rule.txt`, middle book, quote <=120 s old): **check set 12-06..12-30 +15.3% on 118 games [-1.7, +31.5]; fit set +16.6% on 235 games [+4.8, +28.0]; all dates +16.2% on 353 games [+6.5, +25.2]**; quote seen after the reading (<45 s): check +14.6% on 84 games, all +12.4% on 253 games [+1.8, +23.2]. Today's rule on the same dates: check -10.2% (355 g), all -2.5% (1,041 g).
- **Alerts the discount would create** (today's gap under 5, `gap_b` 5+, same sign) are **logged as paper only, never sent to a phone**: check -26.0% on 56 games [-49.5, -1.2], all dates -7.5% on 170 games.
- **No start reading = no phone alert at any clock.** The gap may show on the page only (tagged `no_start`). This replaces the "after 20 minutes left use today's gap" line above; the +28.9% on 33 games is too thin to act on.
- Everything else in the spec (first live reading within 3.0 minutes of tip, first live line, formula, clock counting, logging both gaps and `g0`) is unchanged. Half, quarter, women's and NBA alerts are unchanged.

## AMENDMENT 2 (2027-01-01 ~01:50Z): the live hold (no men's full-game alert before 8:00 played)
The live alert already holds men's full-game alerts until 8 minutes have been played. The phone rule is therefore: **first trigger (both gaps 5+, same sign) at a reading with 32.0 or fewer regulation minutes left.** The start gap `g0` is still taken from the first live reading as above (the hold does not move it).
Measured (`data_2027-01-01_start_discount_both_rule_hold8.txt`, all dates): with the hold 419 games, middle book +14.3% [+4.3, +24.7], DraftKings +9.6% fresh / +5.9% seen after, FanDuel +7.1% / +7.6%, Fanatics +6.6% fresh / -1.4% seen after; without it 464 games, middle +15.0%, DraftKings +9.1%, FanDuel +7.6%, Fanatics +3.5%. Triggers in the first 8 minutes alone (100 games): middle +10.1% [-11.1, +29.6], Fanatics -4.7%: too few and too wide to say more. **The hold costs nothing measurable; keep it.**
Effect on the worked examples: #2 (401921066) does not alert at 33.7 minutes left; the first reading with 32.0 or fewer minutes left where both gaps are 5+ is at 20.0 left (`gap` +6.43, `gap_b` 6.41; over at 137.5, -118; it lost, final 133.0). #4 (401921180) produces no alert (the only 5+ discounted reading was at 38.35 left, inside the hold). #1, #3 and #5 are unchanged (no alert).

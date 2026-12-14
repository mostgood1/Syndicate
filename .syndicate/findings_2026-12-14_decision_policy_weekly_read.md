# Decision policy v1 PAPER — weekly Monday read, 2026-12-14 `[lane decision-policy-paper, todo #738, umbrella #736]`

**Scheduled, read-only run** (task `decision-policy-paper-weekly-read`, the `#717` weekly line). It started about 9:43 AM CST,
on time. Prereg `8d16ab07` (`.syndicate/findings_2026-10-26_decision_policy_v1_preregistration.md`). Previous read:
`.syndicate/findings_2026-12-07_decision_policy_weekly_read.md`. Every comparison below is against it.

Nothing was changed: no rule, parameter, z, env, code, fleet job or file in the paper store. `run_decision_policy_paper.py`
was not run. The evaluator ran WITHOUT `--run`. Every fleet command ran at `nice -n 19`. All times are US Central (CST).

## 0. No look was taken this week. P1 is 2 sharp-graded bets short of L1

`looks.json` is unchanged since 12-07 (sha256 `fc1184b6…`, the same hash as the 12-07 read). Its entries are still P2's
L1 (11-16, z −7.12, FAIL) and L2 (12-04, z −8.83, FAIL). `ev_lb` has `looks: []`. `closed` and `passed` are `null` for both.

- **P1 `ev_lb` is at n 398 / 269 games. L1 is 400 / 100.** The 12-14 nightly added 37. The next nightly that grades at
  least 2 more sharp bets takes L1. The smallest nightly increment in the last 7 days was 2, so **12-15 (or at the latest
  12-16) is the projected L1 nightly**. This is a projection.
- **Arithmetic, not a forecast:** at n 400 the SE is about 0.2708 × √(398 / 400) = 0.270, so z ≥ 3.935 needs a mean
  near +1.06%, a sum of about +425 pts. P1 holds −0.0287 × 398 = −11 pts. Two more bets cannot close that gap, so **P1's
  L1 will fail unless something unusual happens**. A larger increment does not change this much: even 40 new bets would
  each need about +11% CLV (n 438: SE 0.258, sum needed ≈ +445 pts). L1 is the registered decision, and it is the nightly's to take.
- **Gate verdict: `NOT_YET`, `passed_by=[]`.** NOT_YET is the expected status between looks. It is not a result.
- Live capital stays at canary. Nothing here changes it; any change is the user's decision.

## 1. The jobs ran

- **The nightly.** The 12-14 nightly wrote `reads/2026-12-14.json` (read_at 7:45:50 AM CST). It logged one `PAPER_GRADED`
  and three `GATE_READ` lines.
  - It ran on all 7 mornings since the last read (12-08 to 12-14), 7:45–7:46 AM each day, with one `PAPER_GRADED` and three
    `GATE_READ` lines each morning.
  - There were 0 error or traceback lines in the nightly log.
- **The book job.** From 12-07 9:30 AM to 12-14 9:39 AM CST:
  - **649 run headers**, and **772 `PAPER_BOOKED` lines**, **0 `MODE_OFF`**, **0 error / traceback / `CHIPS_UNREADABLE` /
    `NO_BOOK` lines**.
  - **One outage: Wed 12-09 12:43 AM → 7:29 AM CST**, three consecutive gaps over 20 min (12:43 → 1:07, 1:07 → 2:01,
    2:16 → 7:29 AM). About 6.8 hours, roughly 25 missed 15-minute runs, overnight when few lines are in their decision
    window. The ledger records a host reboot and a Redis boot race on 12-09 (memory `project_redis_boot_race_1209`); I did not
    re-verify the cause here. The job resumed on its own and has run every 15 minutes since then.
  - `builds.jsonl` has 772 builds since the last read. Lifetime: 5,152 builds and 9,296 bets.
- **Fleet checkout.** `fb2f8719a`. It contains both read scripts.

## 2. Gate read (prereg §7), read 12-14 7:45 AM CST

Command: `evaluate_decision_policy_paper.py --date 2026-12-14` (read-only, no `--run`). Its output matches the nightly's
`GATE_READ` lines and `reads/2026-12-14.json`.

- CLV is fee-net CLV against the Pinnacle close, in %. z is the game-clustered Z. CI is the game-clustered bootstrap 95% CI.
- ROI is flat, per unit, on full-game lines only.

| strategy | bets | sharp-graded n / games | CLV mean | z | CLV 95% CI | ROI flat n / games | ROI mean | ROI 95% CI | no sharp close | look |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 `ev_lb` | 985 | 398 / 269 | −0.03% | −0.11 | [−0.59, +0.49] | 308 / 302 | +0.103 | [+0.023, +0.183] | 587 | waiting (L1 400 / 100; 2 short) |
| P2 `net_floor_719` | 2,840 | 1,127 / 681 | −1.67% | −9.00 | [−2.05, −1.32] | 1,008 / 933 | −0.032 | [−0.087, +0.025] | 1,691 | L1 failed 11-16, L2 failed 12-04; waiting L3 (1,200 / 300) |
| C0 `suggested_2pct` (comparator) | 5,447 | 2,845 / 1,043 | −6.77% | −32.40 | [−7.20, −6.37] | 1,208 / 1,028 | −0.101 | [−0.159, −0.040] | 2,571 | comparator, no look |

**Change since 12-07:**

- **P1.** n 317 / 228 → 398 / 269. CLV −0.17% → −0.03%, z −0.55 → −0.11. Daily `GATE_READ` mean −0.14, −0.10, −0.02, −0.08,
  −0.08, −0.08, −0.03% (12-08..12-14).
- **P2.** n 900 / 584 → 1,127 / 681. CLV −1.85% → −1.67%, z −8.95 → −9.00. Daily mean −1.78..−1.67%.
- **C0.** CLV −6.96% → −6.77%.
- **P1's flat ROI CI excludes zero again** (+0.103 [+0.023, +0.183] on 308 / 302; 12-07: +0.076 [−0.007, +0.156]). It has
  flipped across zero three weeks running. ROI is reported, never decisive (prereg §7).

Reported, never decisive (prereg §7):

- **By venue.**
  - P1: Kalshi 343 / 217 games, −0.13% (z −0.42); Polymarket 55 / 54, +0.59% (z 1.27).
  - P2: Kalshi 857 / 482, **−1.95%** (z −8.78); Polymarket 270 / 219, −0.79% (z −2.50).
  - C0: Kalshi 2,475 / 782, −6.90%; Polymarket 370 / 302, −5.87%.
- **By sport (sharp-graded bets).**
  - P1: NFL 172 / 71, +0.12%; NBA 91 / 77, −0.71% (z −1.34); NHL 64 / 50, +0.42%; soccer 55 / 55, −0.19%; NCAAF 16 / 16,
    +1.02%.
  - P2: NBA 334 / 183, **−2.66%** (z −7.14); NFL 279 / 88, −1.26% (z −2.86); NHL 245 / 160, **−1.86%** (z −5.56);
    soccer 209 / 192, −1.02% (z −3.02); NCAAF 58 / 56, +0.33%; MLB 1 / 1; WNBA 1 / 1.
  - C0: NHL 1,057 / 276, −8.54%; NBA 970 / 288, −5.73%; NFL 376 / 96, −5.58%; soccer 269 / 233, −6.98%; NCAAF 163 / 146,
    −3.25%; WNBA 6 / 2; MLB 4 / 2.
- **By market family.**
  - P1: props 327 / 198, −0.05%; h2h 35 / 35, −0.28%; game_other 24 / 24, −0.30%; totals 11 / 11, +1.49%; spreads 1 / 1.
  - P2: props 858 / 431, **−1.98%** (z −8.71); h2h 126 / 126, −0.82%; game_other 77 / 76, −0.84%; totals 50 / 50, −0.80%;
    spreads 16 / 16, +1.37%. P2's deficit is still Kalshi props; its game lines stay within about 0.85 pts of zero.
- **By σ source.** P1: S1 135 / 121, +0.25%; S2 263 / 148, −0.17%. P2: S1 498 / 396, −1.24%; S2 579 / 269, −2.03%;
  S3 50 / 38, −1.73%.
- **Price band 0.40–0.75.** P1 353 / 236, +0.01%. P2 1,008 / 607, −1.57%. C0 2,313 / 880, −5.72%.
- **Stake-weighted (§4 sizing), CLV / ROI.** P1 +0.86% / +0.077. P2 +1.01% / +0.066. C0 −0.48% / −0.138.
- **Against C0, on the axes both booked.**
  - P1 − C0: n 159 / 126 games, +4.23 pts, CI [+2.52, +6.07] (12-07: +3.77 on 124 / 103).
  - P2 − C0: n 403 / 308, +3.58 pts, CI [+2.62, +4.67] (12-07: +3.48 on 333 / 264).
- **Consensus close, every graded bet.**
  - P1: 966 / 661 games, +0.24% [+0.01, +0.47].
  - P2: 2,561 / 1,480, −0.92% [−1.13, −0.73].
  - C0: 5,227 / 1,765, −7.00% [−7.32, −6.70].

**Season phases.** Phases are not pooled except where the registered statistic pools by design.

- **NBA, NHL and NFL** are in the regular season.
- **NCAAF** is in bowl season. P1 and P2 booked **0** NCAAF bets this week and C0 booked 2. Every NCAAF bet in the gate
  population is from the regular season.
- **NCAAB and WNCAAB** are in the regular season (non-conference).
- **Soccer**: 12 P1 / 41 P2 / 61 C0 bets since 12-07. `bets.jsonl` has no competition field, so soccer cannot be split
  by competition.
- **MLB and WNBA** are over. The pooled P2 gate still carries their two old postseason bets.

## 3. Booking rate (from `bets.jsonl`, 12-07 9:30 AM to 12-14 9:39 AM CST)

1,502 bets were booked: P1 168, P2 609, C0 725 (12-07 week: 139 / 441 / 817).

- 772 builds were processed. 462 booked at least one bet: P1 on 121, P2 on 346, C0 on 300.
- **Failed gates, summed over builds:** outside the decision window 209,162; one-sided fair 107,656 (12-07 week: 69,221);
  not pregame 42,343; implausible venue price 10,663; stale quote 6,053.

| Central day | P1 all (gate-eligible* / NCAAB / WNCAAB) | P2 all (gate-eligible* / NCAAB / WNCAAB) | C0 all (gate-eligible* / NCAAB / WNCAAB) |
|---|---|---|---|
| 12-07 (from 9:30 AM) | 14 (12 / 2 / 0) | 45 (40 / 5 / 0) | 45 (40 / 4 / 1) |
| 12-08 | 17 (9 / 7 / 1) | 98 (75 / 22 / 1) | 79 (62 / 16 / 1) |
| 12-09 | 16 (11 / 5 / 0) | 52 (32 / 19 / 1) | 38 (22 / 13 / 3) |
| 12-10 | 27 (25 / 2 / 0) | 96 (85 / 11 / 0) | 186 (180 / 6 / 0) |
| 12-11 | 8 (4 / 3 / 1) | 59 (44 / 14 / 1) | 41 (32 / 8 / 1) |
| 12-12 (Sat) | 40 (28 / 11 / 1) | 154 (122 / 30 / 2) | 180 (161 / 18 / 1) |
| 12-13 (Sun) | 44 (41 / 2 / 1) | 83 (72 / 10 / 1) | 115 (109 / 3 / 3) |
| 12-14 (to 9:39 AM) | 2 (2 / 0 / 0) | 22 (21 / 1 / 0) | 41 (38 / 3 / 0) |

\* "Gate-eligible" excludes NCAAB, WNCAAB, MLB and WNBA (none can be sharp-graded or is in season).

**Split, since 12-07:**

- **P1.** Kalshi 114, Polymarket 54. NFL 60, NBA 39, NCAAB 32, NHL 21, soccer 12, WNCAAB 4. Props 119, game lines 49.
  σ: S2 132, S1 33, S3 3. 96 events.
- **P2.** Kalshi 328, Polymarket 281. NBA 226, NFL 123, NCAAB 112, NHL 101, soccer 41, WNCAAB 6. Props 442, game lines 167.
  σ: S2 335, S3 158, S1 116. 240 events.
- **C0.** Kalshi 468, Polymarket 257. NBA 309, NHL 181, NFL 91, NCAAB 71, soccer 61, WNCAAB 10, NCAAF 2. 237 events.
- **College basketball** is 21% of P1's bookings this week (36 of 168; 12-07 week: 30%) and 19% of P2's (118 of 609; 31%).

**Gate-eligible daily rate**, over the six full days 12-08..12-13:

- P1: 9 + 11 + 25 + 4 + 28 + 41 = 118, **19.7 a day** (12-07: 15.5).
- P2: 75 + 32 + 85 + 44 + 122 + 72 = 430, **71.7 a day** (12-07: 46.0).
- C0: 62 + 22 + 180 + 32 + 161 + 109 = 566, **94.3 a day** (12-07: 99.7).

### Projection to the next look (PROJECTIONS, not results)

**Sharp-graded share,** on FINAL grades of gate-eligible bets booked since 12-07:

- P1 81 of 109 (**0.743**; 12-07: 0.723). By sport, college basketball included for scale: NFL 40/45, soccer 10/11,
  NHL 15/20, NBA 16/33, NCAAB 0/18, WNCAAB 0/2.
- P2 221 of 374 (**0.591**; 12-07: 0.609). NFL 61/71, soccer 28/34, NHL 52/83, NBA 80/186, NCAAB 0/62, WNCAAB 0/3.
  NBA props still carry a sharp close only about 43% of the time.
- C0 346 of 507 (0.682).

| | now n / games | sharp-graded a day (rate × share) | n to next look | days | projected first nightly with the next look | cross-check: read-to-read pace 12-07 → 12-14 | 12-07 projection |
|---|---|---|---|---|---|---|---|
| P1 → L1 (400 / 100) | 398 / 269 | 19.7 × 0.743 = 14.6 | 2 | 2 / 14.6 = 0.1 | **Tue 12-15** (12-16 at the latest) | (398 − 317) / 7 = 11.6 a day → 0.2 d | ~12-14..12-17 |
| P2 → L3 (1,200 / 300) | 1,127 / 681 | 71.7 × 0.591 = 42.4 | 73 | 73 / 42.4 = 1.7 | **~Wed 12-16** | (1,127 − 900) / 7 = 32.4 a day → 2.3 d → ~12-16..12-17 | ~12-18..12-22 |
| C0 | 2,845 / 1,043 | — | — | — | comparator, no look | — | — |

- **Games are not binding.** P1 has 269 games, past L1's 100. P2 has 681, past L3's 300.
- **Daily nightly increments this week.** P1: 6, 4, 9, 12, 2, 11, 37 (12-08..12-14). P2: 21, 28, 14, 46, 17, 38, 63. The
  Monday-morning nightly grades the weekend, so the weekday nights are slow. On the weekday increments alone, P2's 73
  would take about three nights, so **P2's L3 window is ~12-16..12-18** (it moved about four days earlier, because P2's
  gate-eligible rate rose from 46 to 72 a day).
- **After L1, P1's next look is L2 (800 / 200, boundary 2.783).** At 11.6–14.6 sharp-graded a day, 400 more takes about
  27–34 days, so **P1's L2 projects to ~1-11..1-18**, before the 2027-01-31 final read. P1's L3 (1,200) does not project
  before 01-31; the final read decides then.
- **P2's L3 is its last look.** At n 1,200 the SE scales to about 0.1856 × √(1,127 / 1,200) = 0.180, so z ≥ 2.272 needs a
  mean near +0.41%, a sum of about +491 pts. P2 holds −1.6698 × 1,127 = −1,882 pts, so the next 73 bets would have to
  average about (491 + 1,882) / 73 = **+32.5% CLV each**. That is arithmetic, not a forecast.
- **What would move these dates:** college basketball (never counts), NCAAF bowls (0 bets this week), weekends, soccer's
  holiday fixtures, and Pinnacle coverage of NBA props.

### NCAAB (consensus close only, NOT in the gate population)

NCAAB went onto Kalshi on 2026-11-04 at 00:46Z (11-03 6:46 PM CST). NCAAB quotes carry no Pinnacle price, so every NCAAB bet
grades on the consensus close only (`no_pinnacle_close_at_this_line`). **None counts toward a look.**

CIs are my own game-clustered bootstrap from `grades.json` (2,000 resamples), FINAL grades only, every NCAAB bet since 11-04.

| strategy | NCAAB bets / games | venue | graded | sharp close | consensus CLV, final (n / games) | 95% CI | 12-07 |
|---|---|---|---|---|---|---|---|
| P1 | 198 / 192 | Kalshi 75, Polymarket 123 | 198 | 0 | **+0.70%** (176 / 172) | [+0.43, +0.97] | +0.62% (146 / 142) |
| P2 | 598 / 543 | Kalshi 189, Polymarket 409 | 595 | 0 | −0.50% (499 / 458) | [−0.94, −0.08] | −0.62% (393 / 363) |
| C0 | 507 / 470 | Kalshi 219, Polymarket 288 | 504 | 0 | −7.15% (438 / 408) | [−8.19, −6.17] | −7.29% (360 / 337) |

The consensus close is not the registered gate statistic and is not a sharp reference; this is reported, not a result.

WNCAAB has the same property: lifetime P1 40 / 40 games (+1.08% [+0.59, +1.53] consensus, 38 final), P2 57 / 57 (+1.49%
[+0.80, +2.15], 53 final), C0 72 / 70 (−7.23% [−9.91, −4.71], 68 final); none sharp-graded, none counted.

## 4. ev_lb funnel on the current files (post hoc, read-only; `scripts/ev_lb_funnel_read.py` on fleet `fb2f8719a`)

**Input.** Only that morning's current record files:

- `2026-12-14.json.gz`: build `|1797262567`, written 9:36 AM CST. 972 candidates, 472 eligible.
- `2026-12-15.json.gz`: build `|1797262759`, written 9:39 AM CST. 328 candidates, **8 eligible** (the rest are outside
  the decision window this early).

480 eligible candidate-sides (12-07: 570). 600 of 1,300 candidates were outside the decision window and 220 had a one-sided
fair price.

**Qualifiers.** The snapshots qualify P1 1, P2 5, C0 19.

**Buckets, 480 eligible candidate-sides.** g = consensus − ask, f = fee, h = haircut, all in probability points.

| | n | A ask ≥ consensus | B fee eats | C haircut eats | D qualifies |
|---|---|---|---|---|---|
| **all, 12-14** | 480 | 69.2% (332) | 25.8% (124) | 4.8% (23) | **0.2% (1)** |
| all, 12-07 | 570 | 77.5 | 20.9 | 1.6 | 0 |
| all, 11-30 | 89 | 71.9 | 27.0 | 1.1 | 0 |
| all, 11-23 | 635 | 78.9 | 19.1 | 1.9 | 0.2 |
| all, 11-16 | 290 | 74.8 | 19.3 | 5.9 | 0 |
| all, 11-09 | 360 | 71.1 | 27.5 | 1.4 | 0 |
| all, 11-02 | 367 | 79.0 | 18.5 | 2.2 | 0.3 |
| Kalshi | 307 | 70.0 | 24.4 | 5.2 (16) | 0.3 (1) |
| Polymarket | 173 | 67.6 | 28.3 | 4.0 (7) | 0 |
| NHL | 176 | 78.4 | 19.9 | 1.7 (3) | 0 |
| NBA | 155 | 60.0 | 31.6 | 7.7 (12) | 0.6 (1) |
| soccer | 63 | 73.0 | 27.0 | 0 | 0 |
| NFL | 41 | 63.4 | 29.3 | 7.3 (3) | 0 |
| NCAAB | 26 | 61.5 | 19.2 | 19.2 (5) | 0 |
| NCAAF | 16 | 62.5 | 37.5 | 0 | 0 |
| WNCAAB | 3 | 3 lines | 0 | 0 | 0 |
| file 12-14 (today) | 472 | 69.3 | 25.6 | 4.9 | 0.2 |
| file 12-15 (tomorrow) | 8 | 5 lines | 3 lines | 0 | 0 |

- **g and the fee.** g has median −0.66 pts, p90 +1.13 and max +2.82 (12-07: −0.95 / +0.74 / +2.55). The fee median is
  1.71 pts. 24 of 480 lines are net-positive before the haircut (12-07: 9 of 570); 3 would qualify at half the haircut.
- **The one D line is an NBA Kalshi prop, S2.** It matches the snapshot's 1 P1 qualifier.
- **Haircut median by σ source:**

  | σ source | lines (of 480) | 12-14 median | 12-07 | 11-30 | 11-23 | 11-16 | 11-09 | 11-02 |
  |---|---|---|---|---|---|---|---|---|
  | all | 480 | **1.16 pts** | 1.41 | 1.05 | 1.29 | 1.10 | 1.08 | 1.33 |
  | S1 `fair_v1` | 226 | 1.36 | 1.44 | 1.46 | 1.43 | 1.28 | 1.29 | 1.40 |
  | S2 dispersion | 242 | 1.07 | 1.05 | 1.04 | 0.91 | 0.98 | 1.02 | 1.08 |
  | S3 inflated | 12 | 3.89 | 4.15 | 3.83 | 4.05 | 4.02 | 4.22 | 3.76 |

- The all-lines median fell back because this snapshot carries only 12 S3 lines (12-07: 152). Per source, the medians are
  where they have been for seven weeks.
- **A + B = 95.0%** (12-07: 98.4%; 11-30: 98.9%; 11-23: 98.0%; 11-16: 94.1%; 11-09: 98.6%; 11-02: 97.5%). C is the highest
  since 11-16, driven by NBA (12 of 155) and NCAAB (5 of 26). One snapshot; it is not a trend. The 10-27 funnel reading
  (A + B dominate; the taker side is efficient after fees) stands.
- **Why D is 1 here while P1 books about 20 a day.** Each line is decided once, at the first qualifying build, out of 96
  builds a day, while the funnel sees one snapshot per file (prereg §9).
- Scratch output: `C:\tmp\phase2_read_1214\funnel\report.json` and `candidates.csv`.

## 5. Grading health

**Nightly grading has run.** Seven `PAPER_GRADED` lines since 12-07:

| read | bets graded | with a sharp close | with an outcome |
|---|---|---|---|
| 12-08 | 407 | 65 | 161 |
| 12-09 | 386 | 62 | 100 |
| 12-10 | 290 | 30 | 111 |
| 12-11 | 521 | 161 | 135 |
| 12-12 | 325 | 31 | 94 |
| 12-13 | 528 | 126 | 150 |
| 12-14 | 592 | 208 | 137 |

**`grades.json` holds 9,219 graded bets** of the 9,296 in the store (8,916 final). The 77 ungraded were booked after the
12-14 nightly or are not yet due.

- 4,370 have a sharp close.
- **4,849 (52.6%) have none.** Every one gives the reason `no_pinnacle_close_at_this_line`. On 12-07 it was 4,053 of 7,746
  (52.3%).
- 8,754 have a consensus close.

**Where the sharp close is missing,** as final bets without one / all final bets, by sport and kind:

| sport and kind | without / final | share missing |
|---|---|---|
| NCAAB games | 1,209 / 1,209 | 100%, by design |
| WNCAAB games | 160 / 160 | 100% |
| NHL games | 100 / 100 | 100% (no Pinnacle NHL game lines, prereg §9) |
| MLB props / games | 114 / 114, 5 / 10 | season over |
| WNBA props / games | 37 / 43, 4 / 5 | season over |
| NCAAF games | 301 / 538 | 56% |
| NBA props | 1,559 / 2,954 | 53% (12-07: 51%) |
| NHL props | 722 / 2,088 | 35% |
| soccer games | 214 / 747 | 29% |
| NFL props | 121 / 948 | 13% |

**Selection check on moved lines (prereg §9)**, from the read: bets without a sharp close, against the consensus close,
NCAAB included.

- P1's 587 show **+0.52%** (568 / 458 games, CI [+0.27, +0.75]). 12-07: +0.47% [+0.21, +0.72]. The CI excludes zero for
  the third week.
- P2's 1,691 show −0.63% (1,439 / 1,063, CI [−0.88, −0.40]). 12-07: −0.62%.

**Outcome grades.** 2,524 bets have an outcome grade. 6,625 have no outcome grader (props and `game_other`), **65 are
`no_chip` (12-07: 60)** and 5 are not final. As registered, ROI covers full-game lines only.

- `no_chip` rose by 5 this week (7 → 25 → 59 → 60 → 65). Still untraced and small (0.7% of graded bets).

**No `CHIPS_UNREADABLE`, `NO_BOOK` or error line appeared in either log.**

## 6. What this does and does not say

- **No look was taken this week.** P1 is 2 sharp-graded bets short of L1 (398 / 269). The arithmetic in §0 says its L1, projected
  for the 12-15 nightly, cannot pass. P2 has failed L1 and L2; its last look, L3, projects for ~12-16..12-18 and needs about
  +32.5% CLV per bet over the next 73 to pass. Live is unchanged: canary stays.
- **Gate `NOT_YET`.** That is the expected status between looks, not a result.
- **Evidence that could motivate a NEW registration** (named, not recommended; the user's decision):
  - **P1 sits at zero against Pinnacle** (−0.03% [−0.59, +0.49] on 398 / 269). That is not the +1.06% its L1 boundary needs.
  - **P1 beats the comparator.** It is +4.23 pts [+2.52, +6.07] over C0 on shared axes. Its stake-weighted CLV is +0.86%,
    and its flat ROI is +0.103 [+0.023, +0.183] on 308 / 302. None of these is the gate.
  - **Where Pinnacle has no close, the consensus close favours P1.** Its no-sharp-close population is +0.52% [+0.27, +0.75]
    (third week with the CI above zero), and its NCAAB bets are +0.70% [+0.43, +0.97] on 176 / 172 games. A gate on the
    consensus close would be a new registration.
  - **P2's deficit is still Kalshi props, NBA and NHL** (props −1.98% on 858 / 431; Kalshi −1.95% vs Polymarket −0.79%;
    NBA −2.66%, NHL −1.86%). Its game lines are within about 0.85 pts of zero.
  - **Funnel A + B = 95.0%** on 480 lines. The taker side is still efficient after fees.
- **Next registered read: Mon 2026-12-21.** P1's L1 and P2's L3 are both projected to be taken before then.

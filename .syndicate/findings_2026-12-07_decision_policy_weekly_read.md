# Decision policy v1 PAPER — weekly Monday read, 2026-12-07 `[lane decision-policy-paper, todo #738, umbrella #736]`

**Scheduled, read-only run** (task `decision-policy-paper-weekly-read`, the `#717` weekly line). It started about 9:43 AM CST,
on time. Prereg `8d16ab07` (`.syndicate/findings_2026-10-26_decision_policy_v1_preregistration.md`). Previous read:
`.syndicate/findings_2026-11-30_decision_policy_weekly_read.md`. Every comparison below is against it.

Nothing was changed: no rule, parameter, z, env, code, fleet job or file in the paper store. `run_decision_policy_paper.py`
was not run. The evaluator ran WITHOUT `--run`. Every fleet command ran at `nice -n 19`. All times are US Central (CST).

## 0. LOOK TAKEN: P2 `net_floor_719` took L2 at the Fri 12-04 nightly and FAILED it

Verbatim from `looks.json` (sha256 `fc1184b6…`; it was `42ea01b4…` on 11-16 / 11-23 / 11-30):

```
{"boundary": 2.783, "date": "2026-12-04", "games": 533, "look": "L2", "mean": -1.9258, "n": 802, "pass": false, "se": 0.2181, "z": -8.8293}
```

The 12-04 nightly logged it: `GATE_READ date=2026-12-04 strategy=net_floor_719 bets=1990 n=802 games=533 mean=-1.9258 z=-8.8293 look=look_taken`
(7:45:42 AM CST).

- **P2 has now failed L1 (11-16: z −7.12 vs 3.935) and L2 (12-04: z −8.83 vs 2.783).** `closed` and `passed` are still
  `null`. The prereg has no futility rule, so P2 stays in the test. Its last look is L3 (1,200 / 300, boundary 2.272) or
  the 2027-01-31 read, whichever comes first.
- **P1 `ev_lb`** has `looks: []`. It waits for L1 (400 / 100) and is at 317 / 228 games.
- **Gate verdict: `NOT_YET`, `passed_by=[]`.** NOT_YET is the expected status between looks. It is not a result.
- Live capital stays at canary. Nothing here changes it; any change is the user's decision.
- The 11-30 read projected L2 for 12-01..12-03. It came on 12-04, because 12-01..12-03 added only 10, 7 and 16 sharp-graded
  bets a night.

## 1. The jobs ran

- **The nightly.** The 12-07 nightly wrote `reads/2026-12-07.json` (read_at 7:45:34 AM CST). It logged one `PAPER_GRADED`
  line and three `GATE_READ` lines.
  - It ran on all 7 mornings since the last read (12-01 to 12-07), each at 7:45 AM, with one `PAPER_GRADED` and three
    `GATE_READ` lines each morning.
  - There were 0 error or traceback lines in the nightly log.
- **The book job.** From 11-30 9:30 AM to 12-07 9:41 AM CST:
  - **673 run headers**, **no gap over 20 min**: the job ran every 15 minutes.
  - **819 `PAPER_BOOKED` lines**, **0 `MODE_OFF`**, **0 error / traceback / `CHIPS_UNREADABLE` / `NO_BOOK` lines**.
  - `builds.jsonl` has 819 builds since the last read (one run can process more than one build). Lifetime: 4,381 builds and
    7,796 bets.
- **Fleet checkout.** `ca54610be`. It contains both read scripts.

## 2. Gate read (prereg §7), read 12-07 7:45 AM CST

Command: `evaluate_decision_policy_paper.py --date 2026-12-07` (read-only, no `--run`). Its output matches the nightly's
`GATE_READ` lines and `reads/2026-12-07.json`.

- CLV is fee-net CLV against the Pinnacle close, in %. z is the game-clustered Z. CI is the game-clustered bootstrap 95% CI.
- ROI is flat, per unit, on full-game lines only.

| strategy | bets | sharp-graded n / games | CLV mean | z | CLV 95% CI | ROI flat n / games | ROI mean | ROI 95% CI | no sharp close | look |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 `ev_lb` | 819 | 317 / 228 | −0.17% | −0.55 | [−0.80, +0.42] | 266 / 262 | +0.076 | [−0.007, +0.156] | 501 | waiting (L1 400 / 100) |
| P2 `net_floor_719` | 2,236 | 900 / 584 | −1.85% | −8.95 | [−2.26, −1.44] | 856 / 794 | −0.036 | [−0.098, +0.027] | 1,322 | L1 failed 11-16, **L2 failed 12-04**; waiting L3 (1,200 / 300) |
| C0 `suggested_2pct` (comparator) | 4,732 | 2,476 / 907 | −6.96% | −30.26 | [−7.42, −6.52] | 1,081 / 906 | −0.110 | [−0.174, −0.048] | 2,230 | comparator, no look |

**Change since 11-30:**

- **P1.** n 257 / 192 → 317 / 228. CLV −0.35% → −0.17%, z −1.04 → −0.55. Its daily `GATE_READ` mean was −0.37..−0.33% on
  12-01..12-06, then −0.17% on 12-07, when the Monday nightly graded the weekend (+40 bets).
- **P2.** n 756 / 501 → 900 / 584. CLV −1.90% → −1.85%, z −8.40 → −8.95. Daily mean −1.98..−1.85%.
- **C0.** CLV −7.16% → −6.96%.
- **P1's flat ROI CI includes zero again** (+0.076 [−0.007, +0.156] on 266 / 262; 11-30: +0.088 [+0.002, +0.176]).
  ROI is reported, never decisive (prereg §7).

Reported, never decisive (prereg §7):

- **By venue.**
  - P1: Kalshi 274 / 185 games, −0.31% (z −0.86); Polymarket 43 / 43, +0.68% (z 1.26).
  - P2: Kalshi 705 / 413, **−2.20%** (z −9.02); Polymarket 195 / 176, −0.56% (z −1.63).
  - C0: Kalshi 2,187 / 678, −7.06%; Polymarket 289 / 250, −6.23%.
- **By sport (sharp-graded bets).**
  - P1: NFL 132 / 60, +0.12%; NBA 75 / 66, −0.79% (z −1.31); NHL 49 / 41, −0.36%; soccer 45 / 45, −0.22%; NCAAF 16 / 16,
    +1.02%.
  - P2: NBA 248 / 155, **−2.80%** (z −6.76); NFL 218 / 74, −1.41% (z −2.74); NHL 193 / 132, **−2.62%** (z −7.17);
    soccer 181 / 165, −1.02% (z −2.80); NCAAF 58 / 56, +0.33%; MLB 1 / 1; WNBA 1 / 1.
  - C0: NHL 929 / 233, −8.87%; NBA 852 / 255, −5.96%; NFL 303 / 81, −5.48%; soccer 219 / 188, −7.09%; NCAAF 163 / 146,
    −3.25%; WNBA 6 / 2; MLB 4 / 2.
- **By market family.**
  - P1: props 256 / 167, −0.24%; h2h 31 / 31, −0.53%; game_other 18 / 18, −0.01%; totals 11 / 11, +1.49%; spreads 1 / 1.
  - P2: props 659 / 361, **−2.29%** (z −8.83); h2h 113 / 113, −0.70%; game_other 67 / 66, −0.89%; totals 45 / 45, −0.88%;
    spreads 16 / 16, +1.37%. P2's deficit is still Kalshi props. Its game lines are within about 0.9 pts of zero
    (they slipped from about 0.6 pts on 11-30).
- **By σ source.** P1: S1 110 / 102, −0.10%; S2 207 / 126, −0.21%. P2: S1 420 / 343, −1.54%; S2 450 / 226, −2.16%;
  S3 30 / 30, −1.44%.
- **Price band 0.40–0.75.** P1 277 / 197, −0.11%. P2 798 / 517, −1.75%. C0 2,012 / 774, −5.83%.
- **Stake-weighted (§4 sizing), CLV / ROI.** P1 +0.89% / +0.068. P2 +1.23% / +0.056. C0 −0.01% / −0.145.
- **Against C0, on the axes both booked.**
  - P1 − C0: n 124 / 103 games, +3.77 pts, CI [+1.98, +5.89] (11-30: +3.23 on 97 / 83).
  - P2 − C0: n 333 / 264, +3.48 pts, CI [+2.43, +4.57] (11-30: +3.34 on 280 / 224).
- **Consensus close, every graded bet.**
  - P1: 802 / 566 games, +0.22% [−0.06, +0.48].
  - P2: 2,065 / 1,258, −0.92% [−1.14, −0.70].
  - C0: 4,551 / 1,547, −7.06% [−7.41, −6.73].

**Season phases.** Phases are not pooled except where the registered statistic pools by design.

- **NBA, NHL and NFL** are in the regular season.
- **NCAAF** played its conference championship weekend 12-05/06 (per the 12-07 NCAAF orientation re-check, `6247d36c7`).
  Bowl season follows, so NCAAF volume will drop and change phase. P1 booked 0 and P2 6 NCAAF bets this week.
- **NCAAB and WNCAAB** are in the early regular season.
- **Soccer**: 6 P1 / 38 P2 / 61 C0 bets since 11-30. `bets.jsonl` has no competition field, so soccer cannot be split
  by competition.
- **MLB and WNBA** are over. The pooled P2 gate still carries their two old postseason bets.

## 3. Booking rate (from `bets.jsonl`, 11-30 9:30 AM to 12-07 9:41 AM CST)

1,397 bets were booked: P1 139, P2 441, C0 817 (11-30 week: 146 / 399 / 863).

- 819 builds were processed. 450 booked at least one bet: P1 on 110, P2 on 282, C0 on 314.
- **Failed gates, summed over builds:** outside the decision window 191,180; one-sided fair 69,221; not pregame 39,892;
  implausible venue price 10,467; stale quote 3,372.

| Central day | P1 all (gate-eligible* / NCAAB / WNCAAB) | P2 all (gate-eligible* / NCAAB / WNCAAB) | C0 all (gate-eligible* / NCAAB / WNCAAB) |
|---|---|---|---|
| 11-30 (from 9:30 AM) | 7 (5 / 2 / 0) | 30 (19 / 10 / 1) | 86 (79 / 6 / 1) |
| 12-01 | 15 (10 / 5 / 0) | 45 (25 / 20 / 0) | 115 (98 / 17 / 0) |
| 12-02 | 12 (7 / 3 / 2) | 55 (34 / 17 / 4) | 92 (75 / 16 / 1) |
| 12-03 | 17 (13 / 1 / 3) | 55 (34 / 13 / 8) | 127 (114 / 7 / 6) |
| 12-04 | 9 (4 / 5 / 0) | 56 (44 / 11 / 1) | 77 (68 / 8 / 1) |
| 12-05 (Sat) | 33 (21 / 9 / 3) | 111 (74 / 34 / 3) | 144 (107 / 34 / 3) |
| 12-06 (Sun) | 45 (38 / 3 / 4) | 77 (65 / 9 / 3) | 146 (136 / 5 / 5) |
| 12-07 (to 9:41 AM) | 1 (0 / 1 / 0) | 12 (10 / 2 / 0) | 30 (29 / 1 / 0) |

\* "Gate-eligible" excludes NCAAB, WNCAAB, MLB and WNBA (none can be sharp-graded or is in season).

**Split, since 11-30:**

- **P1.** Kalshi 106, Polymarket 33. NBA 41, NFL 41, NCAAB 29, WNCAAB 12, NHL 10, soccer 6. Props 91, game lines 48.
  σ: S2 120, S1 14, S3 5. 95 events.
- **P2.** Kalshi 265, Polymarket 176. NBA 145, NCAAB 116, NHL 58, NFL 58, soccer 38, WNCAAB 20, NCAAF 6. Props 253,
  game lines 188. σ: S2 268, S3 99, S1 74. 255 events.
- **C0.** Kalshi 671, Polymarket 146. NHL 286, NBA 281, NCAAB 94, NFL 61, soccer 61, WNCAAB 17, NCAAF 17. 275 events.
- **College basketball** is 30% of P1's bookings this week (41 of 139; 11-30 week: 23%) and 31% of P2's (136 of 441; 25%).

**Gate-eligible daily rate**, over the six full days 12-01..12-06:

- P1: 10 + 7 + 13 + 4 + 21 + 38 = 93, **15.5 a day** (11-30: 16.3).
- P2: 25 + 34 + 34 + 44 + 74 + 65 = 276, **46.0 a day** (11-30: 45.3).
- C0: 98 + 75 + 114 + 68 + 107 + 136 = 598, **99.7 a day** (11-30: 110.5).

### Projection to the next look (PROJECTIONS, not results)

**Sharp-graded share,** on FINAL grades of gate-eligible bets booked since 11-30:

- P1 60 of 83 (**0.723**; 11-30: 0.694). By sport, college basketball included for scale: NFL 36/39, soccer 5/5,
  NBA 16/31, NHL 3/8, NCAAB 0/15, WNCAAB 0/5.
- P2 143 of 235 (**0.609**; 11-30: 0.749). NFL 49/51, soccer 29/31, NCAAF 4/6, NBA 42/99, NHL 19/48, NCAAB 0/65,
  WNCAAB 0/14. **P2's share fell because its mix moved to NBA (145 bets) and its NBA and NHL sharp shares are 42% and 40%.**
- C0 404 of 586 (0.689).

| | now n / games | sharp-graded a day (rate × share) | n to next look | days | projected first nightly with the next look | cross-check: read-to-read pace 11-30 → 12-07 | 11-30 projection |
|---|---|---|---|---|---|---|---|
| P1 → L1 (400 / 100) | 317 / 228 | 15.5 × 0.723 = 11.2 | 83 | 83 / 11.2 = 7.4 | **~Mon 12-14** | (317 − 257) / 7 = 8.6 a day → 9.7 d → ~12-16..12-17 | ~12-13..12-15 |
| P2 → L3 (1,200 / 300) | 900 / 584 | 46.0 × 0.609 = 28.0 | 300 | 300 / 28.0 = 10.7 | **~Fri 12-18** | (900 − 756) / 7 = 20.6 a day → 14.6 d → ~12-22 | ~12-13..12-16 |
| C0 | 2,476 / 907 | — | — | — | comparator, no look | — | — |

- **Games are not binding.** P1 has 228 games, past L1's 100. P2 has 584, past L3's 300.
- **Daily nightly increments this week.** P1: 4, 2, 2, 5, 3, 4, 40 (12-01..12-07). P2: 10, 7, 16, 13, 12, 24, 62. The
  Monday-morning nightly grades the weekend, so the weekday nights are slow.
- **Windows:** P1's L1 ~12-14..12-17 (it slipped about two days from 11-30); P2's L3 ~12-18..12-22 (it slipped about
  five days, because P2's sharp share fell).
- **Every remaining look still projects before 2027-01-31.** P1's L1 has about 6 weeks to spare.
- **What would move these dates:** college basketball (never counts), NCAAF's move to bowls, weekends, soccer's holiday
  fixtures, and Pinnacle coverage of NBA and NHL props (about half carry no sharp close).

### NCAAB (consensus close only, NOT in the gate population)

NCAAB went onto Kalshi on 2026-11-04 at 00:46Z (11-03 6:46 PM CST). NCAAB quotes carry no Pinnacle price, so every NCAAB bet
grades on the consensus close only (`no_pinnacle_close_at_this_line`). **None counts toward a look.**

CIs are my own game-clustered bootstrap from `grades.json` (2,000 resamples), FINAL grades only, every NCAAB bet since 11-04.

| strategy | NCAAB bets / games | venue | graded | sharp close | consensus CLV, final (n / games) | 95% CI | 11-30 |
|---|---|---|---|---|---|---|---|
| P1 | 166 / 162 | Kalshi 71, Polymarket 95 | 165 | 0 | **+0.62%** (146 / 142) | [+0.32, +0.94] | +0.54% (126 / 123) |
| P2 | 486 / 443 | Kalshi 174, Polymarket 312 | 482 | 0 | −0.62% (393 / 363) | [−1.14, −0.12] | −0.57% (301 / 279) |
| C0 | 436 / 404 | Kalshi 200, Polymarket 236 | 435 | 0 | −7.29% (360 / 337) | [−8.50, −6.11] | −7.63% (277 / 255) |

The consensus close is not the registered gate statistic and is not a sharp reference; this is reported, not a result.

WNCAAB has the same property: lifetime P1 36 / 36 games (+1.13% [+0.60, +1.62] consensus, 29 final), P2 51 / 51 (+1.56%
[+0.78, +2.31], 44 final), C0 62 / 60 (−6.97% [−10.11, −4.25], 54 final); none sharp-graded, none counted.

## 4. ev_lb funnel on the current files (post hoc, read-only; `scripts/ev_lb_funnel_read.py` on fleet `ca54610be`)

**Input.** Only that morning's current record files:

- `2026-12-07.json.gz`: build `|1796658245`, written 9:44 AM CST. 864 candidates, 415 eligible.
- `2026-12-08.json.gz`: build `|1796656883`, written 9:21 AM CST. 382 candidates, 155 eligible.

570 eligible candidate-sides (11-30: a thin 89). 494 of 1,246 candidates were outside the decision window.

**Qualifiers.** The snapshots qualify P1 0, P2 2, C0 20.

**Buckets, 570 eligible candidate-sides.** g = consensus − ask, f = fee, h = haircut, all in probability points.

| | n | A ask ≥ consensus | B fee eats | C haircut eats | D qualifies |
|---|---|---|---|---|---|
| **all, 12-07** | 570 | 77.5% (442) | 20.9% (119) | 1.6% (9) | **0** |
| all, 11-30 | 89 | 71.9 | 27.0 | 1.1 | 0 |
| all, 11-23 | 635 | 78.9 | 19.1 | 1.9 | 0.2 |
| all, 11-16 | 290 | 74.8 | 19.3 | 5.9 | 0 |
| all, 11-09 | 360 | 71.1 | 27.5 | 1.4 | 0 |
| all, 11-02 | 367 | 79.0 | 18.5 | 2.2 | 0.3 |
| Kalshi | 286 | 69.2 | 28.7 | 2.1 (6) | 0 |
| Polymarket | 284 | 85.9 | 13.0 | 1.1 (3) | 0 |
| NBA | 228 | 81.1 | 17.1 | 1.8 (4) | 0 |
| soccer | 137 | 82.5 | 16.8 | 0.7 (1) | 0 |
| NHL | 133 | 71.4 | 26.3 | 2.3 (3) | 0 |
| NCAAB | 41 | 70.7 | 29.3 | 0 | 0 |
| NFL | 29 | 65.5 | 31.0 | 3.4 (1) | 0 |
| WNCAAB | 2 | 1 line | 1 line | 0 | 0 |
| file 12-07 (today) | 415 | 71.3 | 26.7 | 1.9 | 0 |
| file 12-08 (tomorrow, mostly T−24h) | 155 | 94.2 | 5.2 | 0.6 | 0 |

- **g and the fee.** g has median −0.95 pts, p90 +0.74 and max +2.55 (11-30: −0.81 / +1.14 / +1.69). The fee median is
  1.69 pts. 9 of 570 lines are net-positive before the haircut; 1 would qualify at half the haircut.
- **Haircut median by σ source:**

  | σ source | lines (of 570) | 12-07 median | 11-30 | 11-23 | 11-16 | 11-09 | 11-02 |
  |---|---|---|---|---|---|---|---|
  | all | 570 | **1.41 pts** | 1.05 | 1.29 | 1.10 | 1.08 | 1.33 |
  | S1 `fair_v1` | 235 | 1.44 | 1.46 | 1.43 | 1.28 | 1.29 | 1.40 |
  | S2 dispersion | 183 | 1.05 | 1.04 | 0.91 | 0.98 | 1.02 | 1.08 |
  | S3 inflated | 152 | 4.15 | 3.83 | 4.05 | 4.02 | 4.22 | 3.76 |

- The all-lines median rose because this snapshot carries 152 S3 lines (11-30: 7), mostly in tomorrow's file at T−24h.
  Per source, the medians are where they have been for six weeks.
- **A + B = 98.4%** (11-30: 98.9%; 11-23: 98.0%; 11-16: 94.1%; 11-09: 98.6%; 11-02: 97.5%). The 10-27 funnel reading (A + B
  dominate; the taker side is efficient after fees) stands, now on a full-size sample again.
- **Why D is 0 here while P1 books about 15 a day.** Each line is decided once, at the first qualifying build, out of 96
  builds a day, while the funnel sees one snapshot per file (prereg §9).
- Scratch output: `C:\tmp\phase2_read_1207\funnel\report.json` and `candidates.csv`.

## 5. Grading health

**Nightly grading has run.** Seven `PAPER_GRADED` lines since 11-30:

| read | bets graded | with a sharp close | with an outcome |
|---|---|---|---|
| 12-01 | 408 | 65 | 146 |
| 12-02 | 342 | 61 | 97 |
| 12-03 | 344 | 56 | 115 |
| 12-04 | 421 | 75 | 138 |
| 12-05 | 359 | 51 | 131 |
| 12-06 | 454 | 91 | 207 |
| 12-07 | 579 | 210 | 179 |

**`grades.json` holds 7,746 graded bets** of the 7,796 in the store (7,461 final). The 50 ungraded were booked after the
12-07 nightly or are not yet due.

- 3,693 have a sharp close.
- **4,053 (52.3%) have none.** Every one gives the reason `no_pinnacle_close_at_this_line`. On 11-30 it was 3,311 of 6,395
  (51.8%).
- 7,418 have a consensus close.

**Where the sharp close is missing,** as final bets without one / all final bets, by sport and kind:

| sport and kind | without / final | share missing |
|---|---|---|
| NCAAB games | 979 / 979 | 100%, by design |
| WNCAAB games | 128 / 128 | 100% |
| NHL games | 82 / 82 | 100% (no Pinnacle NHL game lines, prereg §9) |
| MLB props / games | 114 / 114, 5 / 10 | season over |
| WNBA props / games | 37 / 43, 4 / 5 | season over |
| NCAAF games | 296 / 533 | 56% (11-30: 51%) |
| NBA props | 1,239 / 2,414 | 51% |
| NHL props | 610 / 1,781 | 34% |
| soccer games | 180 / 625 | 29% |
| NFL props | 94 / 747 | 13% |

**Selection check on moved lines (prereg §9)**, from the read: bets without a sharp close, against the consensus close,
NCAAB included.

- P1's 501 show **+0.47%** (485 / 390 games, CI [+0.21, +0.72]). 11-30: +0.40% [+0.10, +0.70]. The CI excludes zero for
  the second week.
- P2's 1,322 show −0.62% (1,166 / 891, CI [−0.88, −0.36]). 11-30: −0.63%.

**Outcome grades.** 2,203 bets have an outcome grade. 5,478 have no outcome grader (props and `game_other`), **60 are
`no_chip` (11-30: 59)** and 5 are not final. As registered, ROI covers full-game lines only.

- The `no_chip` count has stopped growing (7 → 25 → 59 → 60). The 11-30 flag is withdrawn as a trend; the 60 are still
  untraced.

**No `CHIPS_UNREADABLE`, `NO_BOOK` or error line appeared in either log.**

## 6. What this does and does not say

- **A look was taken this week: P2 failed L2 on 12-04** (z −8.83 at n 802 / 533 against 2.783). P2 has now failed two of
  its three registered looks. P1 has not reached L1 (`NOT_YET`). Live is unchanged: canary stays.
- **Projections:** P1 L1 ~12-14..12-17; P2 L3 ~12-18..12-22. Both before 2027-01-31.
- **Evidence that could motivate a NEW registration** (named, not recommended; the user's decision):
  - **P2 cannot plausibly pass L3.** At n 1,200 the SE scales to about 0.2063 × √(900 / 1,200) = 0.179, so z ≥ 2.272 needs
    a pooled mean near +0.41%, a sum of about +490 pts. P2 holds −1.8475 × 900 = −1,663 pts, so the next 300 bets would
    have to average about (490 + 1,663) / 300 = **+7.2% CLV each**. Its best cell this week is spreads, +1.37% on 16.
    No futility rule was registered; closing P2 early is a new decision.
  - **P2's deficit is still Kalshi props, NBA and NHL** (props −2.29% on 659 / 361; Kalshi −2.20% vs Polymarket −0.56%;
    NBA −2.80%, NHL −2.62%). Its game lines are within about 0.9 pts of zero.
  - **P1's L1 needs a strong run.** At n 400 the SE scales to about 0.3149 × √(317 / 400) = 0.280, so z ≥ 3.935 needs a
    mean near +1.10%, a sum of about +441 pts. P1 holds −0.1723 × 317 = −55 pts, so the next 83 bets would have to average
    about **+6.0%** each. Its 11-30 → 12-07 increment (60 bets) moved the sum from −90 to −55, about +0.6% a bet. This is
    arithmetic, not a forecast; L1 is the registered decision.
  - **P1 sits near zero against Pinnacle** (−0.17% [−0.80, +0.42] on 317 / 228). It beats C0 by +3.77 pts [+1.98, +5.89] on
    shared axes, and its stake-weighted CLV is +0.89%. None of these is the gate.
  - **College basketball has no sharp close at all.** P1's NCAAB consensus CLV is +0.62% [+0.32, +0.94] on 146 / 142
    games, and P1's whole no-sharp-close population is +0.47% [+0.21, +0.72]. A gate on the consensus close would be a
    new registration.
  - **Bucket A + B = 98.4%** on 570 lines. The taker side is still efficient after fees.
- **Next registered read: Mon 2026-12-14.** P1's L1 may or may not have been taken by then (projection ~12-14..12-17).

# Decision policy v1 PAPER — weekly Monday read, 2026-11-30 `[lane decision-policy-paper, todo #738, umbrella #736]`

**Scheduled, read-only run** (task `decision-policy-paper-weekly-read`, the `#717` weekly line). It started about 9:43 AM CST,
on time. Prereg `8d16ab07` (`.syndicate/findings_2026-10-26_decision_policy_v1_preregistration.md`). Previous read:
`.syndicate/findings_2026-11-23_decision_policy_weekly_read.md`. Every comparison below is against it.

Nothing was changed: no rule, parameter, z, env, code, fleet job or file in the paper store. `run_decision_policy_paper.py`
was not run. The evaluator ran WITHOUT `--run`. Every fleet command ran at `nice -n 19`. All times are US Central (CST).

## 0. Looks: NONE taken since 11-23 — P2's L2 is 44 sharp-graded bets away

`looks.json` is byte-identical to the 11-16 and 11-23 reads (sha256 `42ea01b4…`). It still holds exactly one look, P2's L1
from 11-16 (n 413 / 270 games, z −7.1163 against 3.935, `pass: false`). `closed` and `passed` are `null` for both
candidates. P1 `ev_lb` has `looks: []`.

- **Gate verdict: `NOT_YET`, `passed_by=[]`.** NOT_YET is the expected status until a registered count is reached. It is
  not a result.
- P1 waits for L1 (400 / 100): it is at 257 / 192 games.
- P2 waits for L2 (800 / 200, boundary 2.783): it is at **756 / 501**, 44 short. The L2 look is projected for one of the
  nightlies 12-01..12-03 (§3). It will be taken by the fleet's nightly, not by this read.
- Live capital stays at canary. Nothing here changes it.

## 1. The jobs ran

- **The nightly.** The 11-30 nightly wrote `reads/2026-11-30.json` (read_at 7:52:21 AM CST). It logged one
  `PAPER_GRADED` line and three `GATE_READ` lines.
  - It ran on all 7 mornings since the last read (11-24 to 11-30), with one `PAPER_GRADED` and three `GATE_READ` lines each
    morning. 11-26 and 11-30 logged at 7:51–7:52 AM; the others at 7:45–7:46.
  - There were 0 error or traceback lines in the nightly log.
- **The book job.** From 11-23 9:35 AM to 11-30 9:30 AM CST:
  - **672 run headers** (96 a day × 7), **no gap over 20 min**: the job ran every 15 minutes.
  - **726 `PAPER_BOOKED` lines**, **0 `MODE_OFF`**, **0 error / traceback / `CHIPS_UNREADABLE` / `NO_BOOK` lines**.
  - `builds.jsonl` has 726 builds since the last read. Lifetime: 3,562 builds and 6,399 bets.
- **Fleet checkout.** `75ff08ce2`. It contains both read scripts.

## 2. Gate read (prereg §7), read 11-30 7:52 AM CST

Command: `evaluate_decision_policy_paper.py --date 2026-11-30` (read-only, no `--run`). Its output matches the nightly's
`GATE_READ` lines and `reads/2026-11-30.json`.

- CLV is fee-net CLV against the Pinnacle close, in %. z is the game-clustered Z. CI is the game-clustered bootstrap 95% CI.
- ROI is flat, per unit, on full-game lines only.

| strategy | bets | sharp-graded n / games | CLV mean | z | CLV 95% CI | ROI flat n / games | ROI mean | ROI 95% CI | no sharp close | look |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 `ev_lb` | 680 | 257 / 192 | −0.35% | −1.04 | [−1.01, +0.31] | 222 / 219 | +0.088 | [+0.002, +0.176] | 423 | waiting (L1 400 / 100) |
| P2 `net_floor_719` | 1,797 | 756 / 501 | −1.90% | −8.40 | [−2.35, −1.47] | 685 / 634 | −0.020 | [−0.091, +0.051] | 1,039 | waiting (L2 800 / 200); L1 failed 11-16 |
| C0 `suggested_2pct` (comparator) | 3,922 | 2,071 / 764 | −7.16% | −29.19 | [−7.66, −6.70] | 918 / 757 | −0.108 | [−0.174, −0.040] | 1,849 | comparator, no look |

**Change since 11-23:**

- **P1.** n 188 / 142 → 257 / 192. CLV −0.18% → −0.35%, z −0.48 → −1.04. Its daily `GATE_READ` mean moved within
  −0.51..−0.30% all week.
- **P2.** n 563 / 375 → 756 / 501. CLV −2.04% → −1.90%, z −7.71 → −8.40 (z grows with n at a near-flat mean). Daily mean
  within −2.13..−1.90%.
- **C0.** CLV −6.88% → −7.16%.
- **P1's flat ROI CI now excludes zero** (+0.088 [+0.002, +0.176] on 222 bets / 219 games; 11-23: +0.076 [−0.020, +0.175]).
  ROI is reported, never decisive (prereg §7), and the lower bound sits on zero.

Reported, never decisive (prereg §7):

- **By venue.**
  - P1: Kalshi 219 / 154 games, −0.56% (z −1.47); Polymarket 38 / 38, +0.87% (z 1.64).
  - P2: Kalshi 599 / 359, **−2.30%** (z −8.70); Polymarket 157 / 144, −0.38% (z −1.00).
  - C0: Kalshi 1,835 / 566, −7.26%; Polymarket 236 / 211, −6.32%.
- **By sport (sharp-graded bets).**
  - P1: NBA 59 / 51, −1.31% (z −1.79); NFL 96 / 47, −0.10%; NHL 46 / 38, −0.44%; soccer 40 / 40, +0.05%; NCAAF 16 / 16,
    +1.02%.
  - P2: NBA 206 / 132, **−3.06%** (z −6.71); NHL 174 / 117, **−2.71%** (z −7.23); NFL 168 / 60, −1.56% (z −2.55);
    soccer 152 / 138, −0.66%; NCAAF 54 / 52, +0.35%; MLB 1 / 1; WNBA 1 / 1.
  - C0: NBA 732 / 216, −6.11%; NHL 756 / 184, −9.28%; NFL 242 / 67, −5.57%; soccer 176 / 155, −7.49%; NCAAF 155 / 138,
    −3.17%; WNBA 6 / 2; MLB 4 / 2.
- **By market family.**
  - P1: props 201 / 136, −0.53%; h2h 28 / 28, −0.47%; game_other 16 / 16, +0.53%; totals 11 / 11, +1.49%; spreads 1 / 1.
  - P2: props 548 / 309, **−2.49%** (z −8.78); h2h 99 / 99, −0.54%; game_other 54 / 53, −0.43%; totals 39 / 39, −0.48%;
    spreads 16 / 16, +1.37%. P2's deficit is still Kalshi props; its game lines are within about 0.6 pts of zero.
- **By σ source.** P1: S1 102 / 94, −0.02%; S2 155 / 98, −0.56%. P2: S1 369 / 298, −1.44%; S2 367 / 191, −2.39%;
  S3 20 / 20, −1.53%.
- **Price band 0.40–0.75.** P1 224 / 164, −0.40%. P2 672 / 442, −1.87%. C0 1,689 / 651, −6.03%.
- **Stake-weighted (§4 sizing), CLV / ROI.** P1 +0.63% / +0.058. P2 +1.01% / +0.038. C0 −0.22% / −0.249.
- **Against C0, on the axes both booked.**
  - P1 − C0: n 97 / 83 games, +3.23 pts, CI [+1.31, +5.23] (11-23: +4.17 on 75 / 64).
  - P2 − C0: n 280 / 224, +3.34 pts, CI [+2.19, +4.51] (11-23: +3.17 on 206 / 166).
- **Consensus close, every graded bet.**
  - P1: 665 / 473 games, +0.10% [−0.21, +0.39].
  - P2: 1,692 / 1,026, −0.95% [−1.21, −0.71].
  - C0: 3,794 / 1,295, −7.07% [−7.43, −6.73].

**Season phases.** Phases are not pooled except where the registered statistic pools by design.

- **NBA, NHL, NFL and NCAAF** are in the regular season (NCAAF's rivalry weekend was 11-28/29; I did not verify its
  conference-championship calendar).
- **NCAAB and WNCAAB** are in the early regular season.
- **Soccer**: 15 P1 / 62 P2 / 64 C0 bets since 11-23. `bets.jsonl` has no competition field, so soccer cannot be split
  by competition.
- **MLB and WNBA** are over. The pooled P2 gate still carries their two old postseason bets.

## 3. Booking rate (from `bets.jsonl`, 11-23 9:35 AM to 11-30 9:30 AM CST)

1,408 bets were booked: P1 146, P2 399, C0 863 (11-23 week: 139 / 362 / 888).

- 726 builds were processed. 416 booked at least one bet: P1 on 119, P2 on 255, C0 on 326.
- **Failed gates, summed over builds:** outside the decision window 245,535; one-sided fair 49,308; not pregame 43,928;
  implausible venue price 14,648; stale quote 3,068.

| Central day | P1 all (gate-eligible* / NCAAB / WNCAAB) | P2 all (gate-eligible* / NCAAB / WNCAAB) | C0 all (gate-eligible* / NCAAB / WNCAAB) |
|---|---|---|---|
| 11-23 (from 9:35 AM) | 18 (15 / 2 / 1) | 37 (27 / 10 / 0) | 86 (82 / 3 / 1) |
| 11-24 | 16 (6 / 9 / 1) | 49 (20 / 27 / 2) | 75 (42 / 32 / 1) |
| 11-25 | 23 (18 / 5 / 0) | 71 (56 / 15 / 0) | 210 (179 / 31 / 0) |
| 11-26 (Thanksgiving) | 10 (8 / 1 / 1) | 21 (16 / 3 / 2) | 24 (20 / 2 / 2) |
| 11-27 | 22 (18 / 1 / 3) | 70 (56 / 11 / 3) | 166 (154 / 11 / 1) |
| 11-28 (Sat) | 26 (23 / 3 / 0) | 93 (83 / 10 / 0) | 190 (175 / 14 / 1) |
| 11-29 (Sun) | 31 (25 / 1 / 5) | 57 (41 / 11 / 5) | 112 (93 / 15 / 4) |
| 11-30 (to 9:30 AM) | 0 | 1 (0 / 1 / 0) | 0 |

\* "Gate-eligible" excludes NCAAB, WNCAAB, MLB and WNBA (none can be sharp-graded or is in season).

**Split, since 11-23:**

- **P1.** Kalshi 112, Polymarket 34. NFL 34, NHL 33, NBA 25, NCAAB 22, soccer 15, WNCAAB 11, NCAAF 6. Props 92, game
  lines 54. σ: S2 88, S1 53, S3 5. 106 events.
- **P2.** Kalshi 270, Polymarket 129. NHL 90, NCAAB 88, NFL 63, soccer 62, NBA 57, NCAAF 27, WNCAAB 12. Props 207, game
  lines 192. σ: S2 193, S1 165, S3 41. 258 events.
- **C0.** Kalshi 676, Polymarket 187. NHL 264, NBA 251, NCAAB 108, NCAAF 93, NFL 73, soccer 64, WNCAAB 10. 335 events.
- **College basketball** is 23% of P1's bookings this week (33 of 146; 11-23 week: 21%) and 25% of P2's (100 of 399; 31%).

**Gate-eligible daily rate**, over the six full days 11-24..11-29 (Thanksgiving included):

- P1: 6 + 18 + 8 + 18 + 23 + 25 = 98, **16.3 a day** (11-23: 16.5).
- P2: 20 + 56 + 16 + 56 + 83 + 41 = 272, **45.3 a day** (11-23: 37.5).
- C0: 42 + 179 + 20 + 154 + 175 + 93 = 663, **110.5 a day** (11-23: 112.5).

### Projection to the next look (PROJECTIONS, not results)

**Sharp-graded share,** on FINAL grades of gate-eligible bets booked since 11-23:

- P1 68 of 98 (**0.694**; 11-23: 0.632). By sport, college basketball included for scale: NFL 29/32, NCAAF 4/5,
  soccer 11/13, NBA 14/22, NHL 10/26, NCAAB 0/17, WNCAAB 0/6.
- P2 188 of 251 (**0.749**; 11-23: 0.735). NFL 51/57, NCAAF 16/18, soccer 41/51, NBA 34/50, NHL 46/75, NCAAB 0/56,
  WNCAAB 0/7.
- C0 431 of 602 (0.716).

| | now n / games | sharp-graded a day (rate × share) | n to next look | days | projected first nightly with the next look | cross-check: read-to-read pace 11-23 → 11-30 | 11-23 projection |
|---|---|---|---|---|---|---|---|
| P2 → L2 (800 / 200) | 756 / 501 | 45.3 × 0.749 = 33.9 | 44 | 44 / 33.9 = 1.3 | **~Tue 12-01..Wed 12-02** | (756 − 563) / 7 = 27.6 a day → 1.6 d → ~12-02 | ~12-02 (pace ~12-04) |
| P1 → L1 (400 / 100) | 257 / 192 | 16.3 × 0.694 = 11.3 | 143 | 143 / 11.3 = 12.7 | **~Sun 12-13** | (257 − 188) / 7 = 9.9 a day → 14.5 d → ~12-15 | ~12-13 (pace ~12-20) |
| P2 → L3 (1,200 / 300) | — | 33.9 | 444 | 444 / 33.9 = 13.1 | **~12-13** | 444 / 27.6 = 16.1 d → ~12-16 | ~12-16 (pace ~12-23) |
| C0 | 2,071 / 764 | — | — | — | comparator, no look | — | — |

- **Games are not binding.** P1 has 192 games, past L1's 100. P2 has 501, past L3's 300.
- **Daily nightly increments of P2's n this week** were 24, 11, 29, 12, 25, 47, 45 (11-24..11-30): the Monday-morning
  nightlies grade the weekend. A slow Tuesday could put L2 at 12-03; I give the window 12-01..12-03.
- **Every remaining look still projects before 2027-01-31.** P1's L1 has about 7 weeks to spare; its projection held at
  ~12-13..12-15 (11-02's first projection was ~12-21).
- **What would move these dates:** college basketball (never counts), weekends, soccer's holiday fixtures, and Pinnacle
  coverage of NBA and NHL props (about half carry no sharp close).

### NCAAB (consensus close only, NOT in the gate population)

NCAAB went onto Kalshi on 2026-11-04 at 00:46Z (11-03 6:46 PM CST). NCAAB quotes carry no Pinnacle price, so every NCAAB bet
grades on the consensus close only (`no_pinnacle_close_at_this_line`). **None counts toward a look.**

CIs are my own game-clustered bootstrap from `grades.json` (2,000 resamples), FINAL grades only, every NCAAB bet since 11-04.

| strategy | NCAAB bets / games | venue | graded | sharp close | consensus CLV, final (n / games) | 95% CI | 11-23 |
|---|---|---|---|---|---|---|---|
| P1 | 137 / 134 | Kalshi 60, Polymarket 77 | 137 | 0 | **+0.54%** (126 / 123) | [+0.19, +0.90] | +0.45% (108 / 106) |
| P2 | 370 / 337 | Kalshi 139, Polymarket 231 | 369 | 0 | −0.57% (301 / 279) | [−1.16, −0.02] | −0.60% (213 / 198) |
| C0 | 342 / 314 | Kalshi 150, Polymarket 192 | 342 | 0 | −7.63% (277 / 255) | [−8.87, −6.43] | −7.93% (176 / 162) |

The consensus close is not the registered gate statistic and is not a sharp reference; this is reported, not a result.

WNCAAB has the same property: lifetime P1 24 / 24 games (+1.27% [+0.71, +1.89] consensus, 19 final), P2 31 / 31 (+2.13%
[+0.97, +3.28], 25 final), C0 45 / 43 (−6.92%); none sharp-graded, none counted.

## 4. ev_lb funnel on the current files (post hoc, read-only; `scripts/ev_lb_funnel_read.py` on fleet `75ff08ce2`)

**Input.** Only that morning's current record files:

- `2026-11-30.json.gz`: build `|1796047955`, written 8:12 AM CST. 170 candidates, 88 eligible.
- `2026-12-01.json.gz`: build `|1796050710`, written 8:58 AM CST. 86 candidates, 1 eligible.

**This is a thin sample: 89 eligible candidate-sides against 635 on 11-23 and 290–367 on earlier reads.** A Monday-morning
snapshot carries mostly that night's NBA props; 167 of 256 candidates were outside the decision window. Read the shares
below with that denominator.

**Qualifiers.** The snapshots qualify P1 0, P2 0, C0 0.

**Buckets, 89 eligible candidate-sides.** g = consensus − ask, f = fee, h = haircut, all in probability points.

| | n | A ask ≥ consensus | B fee eats | C haircut eats | D qualifies |
|---|---|---|---|---|---|
| **all, 11-30** | 89 | 71.9% (64) | 27.0% (24) | 1.1% (1) | **0** |
| all, 11-23 | 635 | 78.9 | 19.1 | 1.9 | 0.2 |
| all, 11-16 | 290 | 74.8 | 19.3 | 5.9 | 0 |
| all, 11-09 | 360 | 71.1 | 27.5 | 1.4 | 0 |
| all, 11-02 | 367 | 79.0 | 18.5 | 2.2 | 0.3 |
| Kalshi | 74 | 71.6 | 27.0 | 1.4 (1) | 0 |
| Polymarket | 15 | 73.3 | 26.7 | 0 | 0 |
| NBA (all Kalshi props) | 58 | 79.3 | 19.0 | 1.7 (1) | 0 |
| NCAAB (game lines) | 24 | 62.5 | 37.5 | 0 | 0 |
| soccer | 4 | 75.0 | 25.0 | 0 | 0 |
| NHL | 2 | 0 | 100 | 0 | 0 |
| NFL | 1 | 0 | 100 | 0 | 0 |

- **g and the fee.** g has median −0.81 pts, p90 +1.14 and max +1.69 (11-23: −1.11 / +0.68 / +2.83). The fee median is
  1.71 pts. 1 of 89 lines is net-positive before the haircut; 0 would qualify at half the haircut.
- **Haircut median by σ source:**

  | σ source | lines (of 89) | 11-30 median | 11-23 | 11-16 | 11-09 | 11-02 |
  |---|---|---|---|---|---|---|
  | all | 89 | **1.05 pts** | 1.29 | 1.10 | 1.08 | 1.33 |
  | S1 `fair_v1` | 3 | 1.46 | 1.43 | 1.28 | 1.29 | 1.40 |
  | S2 dispersion | 79 | 1.04 | 0.91 | 0.98 | 1.02 | 1.08 |
  | S3 inflated | 7 | 3.83 | 4.05 | 4.02 | 4.22 | 3.76 |

- **A + B = 98.9%** (11-23: 98.0%; 11-16: 94.1%; 11-09: 98.6%; 11-02: 97.5%). The 10-27 funnel reading (A + B dominate;
  the taker side is efficient after fees) stands, on a small sample this week. The S1 cell has 3 lines and says nothing.
- **Why D is 0 here while P1 books about 16 a day.** Each line is decided once, at the first qualifying build, out of 96
  builds a day, while the funnel sees one snapshot per file (prereg §9).
- Scratch output: `C:\tmp\phase2_read_1130\funnel\report.json` and `candidates.csv`.

## 5. Grading health

**Nightly grading has run.** Seven `PAPER_GRADED` lines since 11-23:

| read | bets graded | with a sharp close | with an outcome |
|---|---|---|---|
| 11-24 | 444 | 125 | 147 |
| 11-25 | 311 | 41 | 125 |
| 11-26 | 482 | 131 | 139 |
| 11-27 | 355 | 38 | 147 |
| 11-28 | 438 | 113 | 127 |
| 11-29 | 492 | 152 | 236 |
| 11-30 | 546 | 149 | 199 |

**`grades.json` holds 6,395 graded bets** of the 6,399 in the store (6,099 final).

- 3,084 have a sharp close.
- **3,311 (51.8%) have none.** Every one gives the reason `no_pinnacle_close_at_this_line`. On 11-23 it was 2,571 of 4,921
  (52.2%).
- 6,151 have a consensus close.

**Where the sharp close is missing,** as final bets without one / all final bets, by sport and kind:

| sport and kind | without / final | share missing |
|---|---|---|
| NCAAB games | 770 / 770 | 100%, by design |
| WNCAAB games | 85 / 85 | 100% |
| NHL games | 70 / 70 | 100% (no Pinnacle NHL game lines, prereg §9) |
| MLB props / games | 114 / 114, 5 / 10 | season over |
| WNBA props / games | 37 / 43, 4 / 5 | season over |
| NCAAF games | 231 / 456 | 51% |
| NBA props | 999 / 1,996 | 50% |
| NHL props | 475 / 1,451 | 33% |
| soccer games | 147 / 515 | 29% |
| NFL props | 78 / 584 | 13% |

**Selection check on moved lines (prereg §9)**, from the read: bets without a sharp close, against the consensus close,
NCAAB included.

- P1's 423 show **+0.40%** (408 / 325 games, CI [+0.10, +0.70]). 11-23: +0.32% [−0.06, +0.69]. The CI excludes zero
  again this week.
- P2's 1,039 show −0.63% (937 / 709, CI [−0.95, −0.33]). 11-23: −0.67%.

**Outcome grades.** 1,825 bets have an outcome grade. 4,508 have no outcome grader (props and `game_other`), **59 are
`no_chip` (11-23: 25; 11-16: 7)** and 3 are not final. As registered, ROI covers full-game lines only.

- The `no_chip` count has more than doubled for a second week (7 → 25 → 59), faster than the store (+30%). It is still
  3.2% of the 1,887 full-game-line bets that could carry an outcome, but it removes bets from the ROI denominator. I did
  not trace it; it is named here as the one grading count that is growing out of proportion.

**No `CHIPS_UNREADABLE`, `NO_BOOK` or error line appeared in either log.**

## 6. What this does and does not say

- **No look was taken this week.** P1 has not reached L1 (`NOT_YET`). P2 failed L1 on 11-16 and is 44 sharp-graded bets
  from L2, projected 12-01..12-03. Live is unchanged: canary stays.
- **Projections:** P2 L2 ~12-01..12-03; P1 L1 ~12-13..12-15; P2 L3 ~12-13..12-16. All before 2027-01-31.
- **Evidence that could motivate a NEW registration** (named, not recommended; the user's decision):
  - **P2 is still about −1.9% against Pinnacle** (z −8.40 at 756 / 501). Its L2 boundary is +2.783. Reaching it at n 800
    would need the pooled mean near +0.6%, i.e. the next 44 bets averaging roughly +40% CLV each (−1.90 × 756 = −1,438
    pts to make up, plus about +490). No futility rule was registered; stopping early is a new decision.
  - **P2's deficit is Kalshi props, NBA and NHL** (props −2.49% on 548 / 309; Kalshi −2.30% vs Polymarket −0.38%;
    NBA −3.06%, NHL −2.71%). Its game lines are near zero.
  - **P1 is near zero against Pinnacle** (−0.35% [−1.01, +0.31] on 257 / 192). It beats C0 by +3.23 pts [+1.31, +5.23] on
    shared axes, its stake-weighted CLV is +0.63%, and its flat ROI CI now just excludes zero (+0.088 [+0.002, +0.176]).
    None of these is the gate.
  - **College basketball has no sharp close at all.** P1's NCAAB consensus CLV is +0.54% [+0.19, +0.90] on 126 / 123
    games; P1's no-sharp-close population overall is +0.40% [+0.10, +0.70].
  - **Bucket A + B = 98.9%** on a thin 89-line snapshot. The taker side is still efficient after fees.
- **Next registered read: Mon 2026-12-07.** It should carry P2's L2 verdict from `looks.json`.

# Live game lines after the 120 s quote ceiling, graded against finals (todo #780's owed re-grade)

2026-11-29, read 1:42-1:58 PM CST (19:42-19:58Z). Session 7598163d, lane `live-gameline-post-ceiling-grade`.
READ-ONLY. Nothing changed, loaded or restarted on the fleet. **Betting change: no.**

## The answer

- **Claimed and realised edge agree in ONE market: NCAAF totals.**
  - There the model claims +0.103 and realises +0.101 +- 0.049 (realised - claimed -0.003 +- 0.049).
  - Everywhere else the model still claims more than it realises, by 5-14 pp.
  - That gap clears zero in NCAAB spreads, NCAAB h2h, WNCAAB spreads, NBA totals, NCAAF spreads and NCAAF h2h.
- **The model's Brier no longer loses to the market in most cells.**
  - On the 11-10 baseline it lost under 120 s in all six NCAAB / NBA / NCAAF totals and spreads cells.
  - Now it ties in NCAAB spreads, NBA spreads and NCAAF spreads, and it BEATS the market in NCAAF totals (-0.016 +- 0.011).
  - It still LOSES in NBA totals (+0.016 +- 0.012). That loss sits in one week, 11-17 to 11-24, when the live total ran
    about 11 points high early in games. It ties before that week and after the 11-24 live-total anchor (section 4).
  - It also LOSES, narrowly, in NCAAB h2h (+0.010 +- 0.007) and WNCAAB spreads (+0.021 +- 0.016).
- **Realised edge is now positive, with its interval clear of 0, in three cells:**
  - NCAAB spreads +0.047 +- 0.022 (681 games);
  - NCAAF totals +0.101 +- 0.049 (183 games);
  - NCAAF spreads +0.066 +- 0.047 (183 games).
- **Where that edge comes from (section 5, H-LINE; the hypothesis was pushed before the test):**
  - **NCAAF totals' beat-the-market is mostly LINE CHOICE.** At the consensus line (the one most books quote) the model
    ties the market (Brier -0.008 +- 0.011; realised +0.078 +- 0.054). On lines one book has off consensus toward the
    model's side it reads -0.028 / +0.146. 127 of the 183 one-bets were such lines, and 101 of the 183 one-bet lines
    were quoted by a single book.
  - **NCAAB spreads' edge is NOT line choice.** At the consensus line it realises +0.061 +- 0.024, with the one-bet
    0.609 +- 0.056 on 289 games.
- **NCAAB totals are mostly NOT graded here.** From ledger date 11-13 they are the pre-registered `PREREG_780` window
  (lane `ncaab-live-edge20-prereg`). They are held out, so only 11-11 evening and 11-12 are read (57 games).

## 1. Instrument and population

- **Script:** `scripts/live_gameline_age_grade.py` at `b39c84c76` (on main).
  - Run: `--priced-after 2026-11-11T18:11:24Z --priced-before 2026-11-29T12:00:00Z`, `MARKETS=totals,spreads,h2h`,
    `SPORTS=ncaab,wncaab,nba,ncaaf`.
  - Where: on the fleet host from `/mnt/c/tmp/syndicate-sessions/live-gameline-post-ceiling-grade`, at `nice -n 19
    ionice -c 3`. It reads `~/syndicate-prod/data/<sport>_source/data/live_gameline_ledger/`. ESPN finals come from
    `/mnt/c/tmp/livegrade/espn`.
  - Read 19:42:49-19:46:17Z, rc 0, RSS 58 MB. Output `C:\tmp\t780post\grade_A.out`.
- **Supplementary reads:** they use the same script's `load()` / `grade()`, so the population is identical.
  - `C:\tmp\t780post\robust.py` -> `robust.out`: date-clustered intervals, model side, per-date one-bet hits, and NBA
    totals by regime.
  - `C:\tmp\t780post\line_check.py` -> `line_check.out`: H-LINE.
- **New in the script (this lane):** `--priced-after` / `--priced-before` filter rows by `recorded_at`, the board
  build that priced the row. Off (the default) reads every row, the old population. The script also gains:
  - a coverage block;
  - an ALL GRADED line: claimed, realised = hit - fair, realised - claimed, and Brier model - market;
  - the claimed edge in each quote-age bin;
  - one bet per game: the game's first state with |edge| >= 10 pp;
  - for totals, `live_totals_grade.engine_read`.
  - Tests: `tests/test_live_gameline_priced_after.py`, 17. They include off != on through `main()`, and two mutations
    were caught.
- **`scripts/live_totals_grade.py` was NOT edited.** Lane `ncaab-live-edge20-prereg` holds the whole file, and
  lane-guard blocked the edit. The age grade calls that file's own `one_bet` and `engine_read`, unchanged. It also now
  holds out the PREREG_780 window exactly as that file's default mode does.
- **Unit:** one state per (event_id, live_state_as_of, line), the first priced row of each.
  - The probability is the SERVED one: after the 11-13 k scales and, for NCAAB totals, #816's calibration.
  - Market fair is the row's no-vig `market_fair_prob`.
  - The model's side is the one where model > fair.
  - Every interval is a 95% interval (1.96 game-clustered SE) unless marked date-clustered.

**Coverage** (ledger dates with priced rows; graded states / games / nights; finals unmatched):

| sport | totals | spreads | h2h |
|---|---|---|---|
| NCAAB | 11-11..11-12 only (held out from 11-13: 53,279 rows); 2,717 / 57 / 2; 12 unmatched | 11-11..11-28; 51,830 / 681 / 18; 98 unmatched | 11-11..11-28; 6,455 / 596 / 18; 93 |
| WNCAAB | 11-11..11-28; 5,253 / 114 / 11; 9 | 11-11..11-28; 5,590 / 167 / 18; 17 | 11-11..11-28; 755 / 121 / 17; 11 |
| NBA | 11-11..11-28 (no 11-26); 10,464 / 118 / 17; 8 | 7,501 / 118 / 17; 8 | 1,342 / 118 / 17; 8 |
| NCAAF | 11-14..11-28; 23,965 / 183 / 11; 8 | 21,194 / 183 / 11; 8 | 4,903 / 182 / 11; 8 |

- **NCAAF rests on three Saturdays.** 11-14, 11-21 and 11-28 hold 157 of its 183 games. It has no priced rows before
  11-14: the weeknights 11-11..11-13 had evening kickoffs, and those carried no projection until #801 loaded at
  19:29Z 11-14.
- **WNCAAB totals almost stop being priced after 11-19.** 11-27 has 4 states and 11-28 has 7, against 264-1,438 a
  night before. This is a lead, not traced (section 7).
- **Every priced row is under 120 s quote age.** 0.0-0.1% sit at 120-180 s. That is the ceiling doing its job.
- **Loads inside the window**, so this is not one regime:
  - totals k: NBA 2.16, NCAAF 2.48, at 17:55:58Z 11-13;
  - spreads k: NBA 2.02, NCAAF 1.80, NCAAB 1.34, at 20:18:41Z 11-13;
  - NBA margin anchor plus anchored spreads k 1.57, at 15:38Z 11-14;
  - #801 NCAAF evening games, at 19:29Z 11-14;
  - the live player-exit gates, 11-16;
  - #816 NCAAB total calibration (BC-017), 00:04Z 11-17;
  - #821 F1 + NBA outs penalties off (BC-028), 17:35Z 11-17;
  - #824 college totals below the score refused (BC-030), 18:04Z 11-17;
  - the 11-24 window batch at 08:30Z, which includes the NBA live total anchor (BC-060), the college orientation join
    (BC-064) and book-grid newest-by-time (BC-062).

## 2. Per sport and market

The columns:
- claimed = mean (model - fair) on the model's side;
- realised = hit - fair;
- one bet = the game's first state with |edge| >= 10 pp; its hit is set against the -110 break-even 0.524 (for h2h,
  read it against the fair column instead, because h2h prices are not near even).

| cell | claimed | realised | realised - claimed | Brier model - market | one bet: games, hit | fair / claimed |
|---|---|---|---|---|---|---|
| NCAAB totals (2 nights) | +0.158 | +0.077 +- 0.082 | -0.081 +- 0.078 | -0.007 +- 0.027 | 57, 0.474 +- 0.130 | 0.510 / 0.662 |
| NCAAB spreads | +0.114 | **+0.047 +- 0.022** | **-0.067 +- 0.022** | +0.001 +- 0.005 | 668, **0.575 +- 0.037** | 0.500 / 0.625 |
| NCAAB h2h | +0.088 | +0.002 +- 0.029 | **-0.085 +- 0.030** | **+0.010 +- 0.007** | 404, 0.438 +- 0.048 | 0.414 / 0.544 |
| WNCAAB totals | +0.128 | +0.055 +- 0.068 | -0.073 +- 0.077 | +0.015 +- 0.022 | 100, 0.530 +- 0.098 | 0.508 / 0.668 |
| WNCAAB spreads | +0.140 | +0.007 +- 0.046 | **-0.133 +- 0.047** | **+0.021 +- 0.016** | 164, 0.524 +- 0.076 | 0.501 / 0.637 |
| WNCAAB h2h | +0.094 | +0.034 +- 0.055 | -0.059 +- 0.057 | +0.006 +- 0.015 | 61, 0.541 +- 0.125 | 0.471 / 0.624 |
| NBA totals | +0.087 | -0.049 +- 0.070 | **-0.136 +- 0.070** | **+0.016 +- 0.012** | 115, 0.539 +- 0.091 | 0.496 / 0.614 |
| NBA spreads | +0.109 | +0.015 +- 0.064 | **-0.095 +- 0.064** | +0.008 +- 0.015 | 117, 0.547 +- 0.090 | 0.496 / 0.617 |
| NBA h2h | +0.114 | +0.052 +- 0.073 | -0.062 +- 0.072 | +0.002 +- 0.019 | 103, 0.456 +- 0.096 | 0.409 / 0.539 |
| NCAAF totals | +0.103 | **+0.101 +- 0.049** | -0.003 +- 0.049 | **-0.016 +- 0.011** | 183, **0.683 +- 0.067** | 0.499 / 0.643 |
| NCAAF spreads | +0.118 | **+0.066 +- 0.047** | **-0.052 +- 0.047** | -0.009 +- 0.011 | 183, **0.623 +- 0.070** | 0.497 / 0.644 |
| NCAAF h2h | +0.119 | +0.001 +- 0.059 | **-0.118 +- 0.059** | +0.016 +- 0.019 | 170, 0.512 +- 0.075 | 0.515 / 0.659 |

- **Bold** marks an interval clear of 0, or a one-bet lower bound above 0.524. Twelve cells times four statistics are
  read here, so at 95% about two of the ~48 can clear zero by chance.
- **Date-clustered intervals** are wider where the games pile onto few nights. For example, NBA totals realised
  -0.049 +- 0.099 and its Brier +0.016 +- 0.017. The bold cells keep their sign except NBA totals' Brier, which is
  marginal date-clustered. Where they matter:
  - NCAAB spreads realised +0.047 +- 0.020 (18 dates);
  - NCAAF totals realised +0.101 +- 0.012 and Brier -0.016 +- 0.004 (11 dates);
  - NCAAF totals one-bet 0.683 +- 0.053;
  - NCAAF spreads realised +0.066 +- 0.039.
- **The NCAAF totals one-bet holds every Saturday:** 11-14 36/53, 11-21 39/52, 11-28 34/52. It holds on both sides:
  over 0.690 (100 games), under 0.675 (83 games). Its first qualifying state sits at a median score/line of 0.00, which
  is kickoff.
- **The NCAAB spreads one-bet is carried by the away side:** away 0.640 (261 games) against home 0.533 (407 games).
  The model sits on the home side in 58% of states. This is the NCAAB home lean that the 11-13 moneyline diagnosis
  measured.

## 3. Against the 11-10 baseline (pre-ceiling; `findings_2026-11-10_live_totals_grade.md`)

- **Claimed edge has shrunk.**
  - Totals then claimed +0.18 to +0.23 on all states (NCAAB +0.179, NBA +0.192, NCAAF +0.225, WNCAAB +0.186).
  - Now: NCAAF +0.103 and NBA +0.087 (both tempered since 11-13), WNCAAB +0.128, and NCAAB +0.158 on its 2 nights.
- **Realised under 120 s was ~0 then.** Moving states, 0-30 s to 90-120 s: NCAAB totals +0.005 / -0.014, NBA
  -0.094 / +0.078, NCAAF -0.009 / +0.035. Now:
  - NCAAF totals realise about +0.10 in every bin from 0 to 120 s. The moving 0-30 s bin reads +0.097 +- 0.073.
  - NBA totals realise about -0.05.
  - NCAAB spreads realise +0.04 to +0.07 in every bin.
- **The age gradient is gone.** On 11-10 the "edge" lived on quotes 180-600 s old. With every row under 120 s,
  realised edge is flat across the bins inside each cell.
- **Brier then, under 120 s:** the model was worse in NCAAB, NBA and NCAAF totals (+0.020..+0.086) and spreads
  (+0.004..+0.049). Now:

  | cell | now | change |
  |---|---|---|
  | NCAAF totals | -0.016 +- 0.011 | worse -> beats |
  | NCAAF spreads | -0.009 +- 0.011 | worse -> tie |
  | NCAAB spreads | +0.001 +- 0.005 | worse -> tie |
  | NBA spreads | +0.008 +- 0.015 | worse -> tie |
  | NBA totals | +0.016 +- 0.012 | still worse |
  | NCAAB totals | -0.007 +- 0.027 on 2 nights | the scheduled 11-22 look read +0.007 +- 0.011 on 346 games, 11-13..11-21 |

- **One bet per game.** On 11-10 it was 0.514 / 0.514 / 0.508 (NCAAB / NBA / NCAAF totals) against claims of
  0.66-0.70. Now:
  - NCAAF totals 0.683 against a claim of 0.643;
  - NBA totals 0.539 against 0.614;
  - NCAAB totals 0.474 on 57 games.

## 4. NBA totals by regime: the "worse than market" is one week

From `robust.out`: rows split by `recorded_at`.

| window | games | over share | claimed | realised | Brier model - market | final - model mean (<0.25 / 0.25-0.5 / 0.5-0.75 / >=0.75 of the line) |
|---|---|---|---|---|---|---|
| ceiling -> 17:35Z 11-17 (before BC-028) | 42 | 56% | +0.095 | +0.069 +- 0.094 | -0.001 +- 0.017 | +1.0 / +4.3 / +6.2 / +4.0 |
| 17:35Z 11-17 -> 08:30Z 11-24 | 50 | **83%** | +0.088 | **-0.104 +- 0.095** | **+0.026 +- 0.017** | **-11.3 / -11.4 / -7.6 / -2.5** |
| 08:30Z 11-24 -> end (NBA live total anchor, BC-060) | 26 | 51% | +0.079 | +0.041 +- 0.111 | -0.003 +- 0.018 | -3.5 / -3.7 / -3.5 / -1.1 |

- **Mean.** In the middle week the live total ran about 11 points HIGH early and mid-game. Its RMSE was 21.3 against
  the line's 18.1 early, and the model sat on the over in 83% of states.
  - Before that week it ran 1-6 points LOW, the known pre-F1 underprojection.
  - After the anchor it runs about 3.5 points high, on 26 games and 4 nights.
- **The 11-29 scheduled look's "NBA totals WORSE THAN MARKET" (+0.016 +- 0.013, 104 games) is this week.**
- **Attribution is by timing only.** The week starts at BC-028, the #821 F1 load at 17:35:08Z 11-17. It also contains
  BC-052 (NBA history fetch, 21:02Z 11-18) and BC-042 (board build process, 08:31Z 11-18). No arm isolates F1.
- **The anchor did what it was loaded for:** Brier went from +0.026 back to a tie.
- **Implied sd** in these tables is (mean - line) / z(served P). The served P is tempered (k 2.16 on NBA, 2.48 on
  NCAAF), so the implied sd reads about k times the engine's own. For example, NCAAF early 31.3 / 2.48 = 12.6, which
  is the 11-10 value of 12.59. It is not a width defect.

## 5. H-LINE: is the positive realised edge the model, or the line it was priced at?

- **The hypothesis** was written into the lane and pushed before the test (`fd00f0c99`, 1:52 PM CST).
- **Why test it:** h2h has one line per state and realises ~0 in every sport, while totals and spreads realise
  +0.05 to +0.10.
- **Method** (`line_check.py`, launched after that push, output written 19:57:58Z = 1:57 PM CST):
  - A state's CONSENSUS line is the full-game line quoted by the most books (`books_key`). It is taken over every
    ledger row of that state, priced or not.
  - Each graded state is then AT consensus, FAVOURABLE (off consensus toward the model's side, i.e. over or home at a
    line below consensus, under or away above it) or UNFAVOURABLE.
  - Falsified if the one-bet hit AT consensus is as high as off consensus (NCAAF totals >= 0.65).

| cell | AT consensus: realised / Brier m-m / one bet | FAVOURABLE: realised / Brier / one bet | UNFAVOURABLE: realised / one bet | verdict |
|---|---|---|---|---|
| NCAAF totals | +0.078 +- 0.054 / -0.008 +- 0.011 / 0.592 +- 0.138 (49 g) | **+0.146 +- 0.047 / -0.028 +- 0.011 / 0.724 +- 0.078 (127 g)** | +0.027 +- 0.070 / 0.571 (7 g) | **SUPPORTED** |
| NCAAF spreads | +0.033 +- 0.053 / +0.002 +- 0.012 / 0.623 +- 0.131 (53 g) | +0.112 +- 0.045 / -0.022 +- 0.012 / 0.636 +- 0.086 (121 g) | +0.010 +- 0.070 / 0.444 (9 g) | mixed: all states support it, the one bet does not |
| NCAAB spreads | **+0.061 +- 0.024 / -0.003 +- 0.006 / 0.609 +- 0.056 (289 g)** | +0.066 +- 0.022 / -0.002 +- 0.006 / 0.561 +- 0.059 (271 g) | +0.021 +- 0.031 / 0.519 (108 g) | **FALSIFIED** |
| NBA totals | -0.045 +- 0.072 / +0.017 +- 0.012 / 0.533 (30 g) | -0.023 +- 0.074 / +0.012 +- 0.013 / 0.592 (71 g) | -0.107 +- 0.084 / 0.286 (14 g) | no edge to explain |
| NBA spreads | +0.020 +- 0.072 / +0.007 +- 0.017 / 0.565 (46 g) | +0.046 +- 0.057 / +0.003 +- 0.014 / 0.561 (57 g) | -0.031 +- 0.085 / 0.429 (14 g) | no edge to explain |
| WNCAAB spreads | -0.004 +- 0.054 / +0.024 +- 0.019 / 0.553 (76 g) | +0.037 +- 0.045 / +0.015 +- 0.016 / 0.531 (81 g) | -0.060 +- 0.074 / 0.143 (7 g) | no edge to explain |
| WNCAAB totals | +0.061 +- 0.067 / +0.013 +- 0.022 / 0.469 (49 g) | +0.051 +- 0.068 / +0.017 +- 0.028 / 0.614 (44 g) | +0.055 +- 0.097 / 0.429 (7 g) | no edge to explain |

- **NCAAF totals: most of "beats the market" is line choice.**
  - 127 of its 183 one-bets sat on a line off consensus toward the model's side, and 101 of the 183 one-bet lines
    were quoted by ONE book. The first qualifying state is at kickoff (median score/line 0.00), and 108 of the 183
    are frozen states.
  - At the consensus line the model TIES the market on Brier. A positive realised edge remains there: +0.078 +- 0.054
    on all states, with the one-bet 0.592 +- 0.138 on 49 games, too few to call.
  - On an off-consensus line the model's side is nearly forced: with its mean near the consensus, P(over a lower
    line) > 0.5. The same bet is found by comparing that book with the other books, with no model at all. That is
    what the book-consensus `ingame:` rule prices.
  - Whether those single-book lines can actually be taken at kickoff is unmeasured: limits, suspension, or a pregame
    line not yet moved.
- **NCAAB spreads: the edge is NOT line choice.**
  - At the consensus line it realises +0.061 +- 0.024, and the one-bet is 0.609 +- 0.056 on 289 games. That is at
    least as high as off consensus.
  - It is the model, or a systematic lean in the market, that the model's side picks up. Section 2: the away side
    carries it.
- **Every cell** realises least on UNFAVOURABLE lines, where the model bets against a line that is off consensus in
  its own disfavour. Those are small samples (7-14 one-bets, except NCAAB's 108).

## 6. Cross-check against the scheduled post-load looks

The scheduled task `live-780-postload-grade-1117`/`-1122`/`-1129` (`C:\tmp\livegrade\grade780\post_load_grade.py`; deploys.md 2026-11-17 14:52Z, 11-22 15:03Z, 11-29 15:05Z) grades tempering (A) and the priced board's Brier (B) on rows after the last load per market. On identical populations this instrument reproduces it:
- NCAAF totals / spreads / h2h B: -0.016 +- 0.011 / -0.009 +- 0.011 / +0.016 +- 0.019 on 183 / 183 / 182 games in both.
- NBA totals: +0.016 +- 0.012 here (118 g from the ceiling) vs +0.016 +- 0.013 (104 g from the k load).
- WNCAAB spreads: +0.021 +- 0.016 (167 g) vs +0.022 +- 0.016 (150 g).
- Those looks' 11-29 run skipped NCAAB (memory floor 6,000 MB, 3,446 available). This run's NCAAB spreads and h2h cover 11-11..11-28 (RSS 58 MB): spreads +0.001 +- 0.005 (681 g) and h2h +0.010 +- 0.007 (596 g), against the 11-22 look's -0.000 +- 0.007 (349 g) and +0.007 +- 0.008 (341 g).
- Their B prints realised edge by quote-age bin for NCAAB totals in the PREREG_780 window (11-22: +0.034 +- 0.040 overall, 346 g). That aggregate is already in the ledger; the registered cell's own one-bet hit has not been printed anywhere.

## 7. What this does NOT say

- Not a P&L. Realised is hit minus the row's no-vig fair; the one-bet "ROI at -110" in the output is a benchmark, not a price. Live prices carry more vig than -110, and h2h prices are not near even. Whether join rows reach live orders since BC-071 (11-24, "the live venue plans buy Suggested rows only") was not checked; on 11-10 model edges reached paper only.
- Not one regime (section 1's load list). NBA totals are split in section 4; other cells are not split.
- Not the first look: three scheduled looks graded overlapping populations (B: Brier). Intervals are not adjusted for repeated looks or for the ~48 statistics in section 2.
- NCAAB totals from 11-13: not read (PREREG_780). `PREREG_780_INCLUDE=1` reads them, after the registered grade.

## 8. Leads (not chased)

1. **The PREREG_780 cell's selection changed at #816 (count-only check, no outcome read; `C:\tmp\t780post\prereg_count_lead.py`).** Since 11-17 00:04Z (BC-017) the ledger's `model_home_win_prob` on NCAAB totals is the CALIBRATED probability, and `model_home_win_prob_unscaled` is null (k 1). `live_totals_grade.model_prob` therefore selects the cell on the calibrated number. Amendment 1 of the registration says a later transform "must not change which games it selects", but it only looks at `_unscaled`; #816 writes `model_home_win_prob_uncalibrated`. First qualifying games per ledger date (no final match): identical through 11-15 (43 / 25 / 33), then served 7, 2, 6, 5, 12, 7, 3, 8, 25, 11, 6, 5, 13 against engine 17, 39, 57, 23, 45, 42, 19, 26, 70, 47, 18, 42, 54 (11-16..11-28: 110 vs 499; 11-13..11-28: 211 vs 600). The weekly task `ncaab-edge20-prereg-grade` (Wed 9:15 AM CST; next 12-02) grades ONCE at 200; served counts are near that, so the one registered grade may run on a sample whose selection changed on 11-16. The user's decision (lane `ncaab-live-edge20-prereg`).
2. **WNCAAB live totals priced almost nothing after 11-19** (11-27 4 states, 11-28 7, against 264-1,438 a night before). Candidates, not tested: #816's gate fallback (BC-048, 14:42Z 11-18: a failed phase serves the market, so no edge) or #824 (BC-030).
3. **NCAAB spreads home lean:** away-side states realise +0.084 +- 0.037, home +0.021 +- 0.035.
4. **NCAAF single-book kickoff lines:** 101 of 183 NCAAF totals one-bets sat on a line one book quoted alone, mostly off consensus toward the model's side, at kickoff. Whether they are takeable (limits, suspension, an unmoved pregame line inside the 120 s ceiling) is unmeasured.
5. **h2h over-claims in every sport** (realised - claimed -0.06 to -0.12; untempered). The 11-13 fit found no Brier gain from a k on moneylines. NCAAF's built market anchor (`cf12ae61f`, `SYNDICATE_NCAAF_LIVE_MARGIN_ANCHOR`, off) is the existing candidate there.

## 9. Proposals (none made; each is the user's decision, and a fitted change is a betting change for a window)

- **WNCAAB spreads and totals k re-fit.** They over-claim most (spreads claimed +0.140, realised +0.007, Brier +0.021 +- 0.016; totals implied sd 13.4 vs actual 17.5 early and 5.6 vs 7.9 late, 25-30% narrow) and are untempered (k 1). The 11-13 fit found no gain on a smaller sample. Re-fit with #780's walk-forward rule (`live_totals_width_fit.py`, `P_SOURCE=engine`) on the post-ceiling ledgers (167 / 114 games); ship only a walk-forward gain. Estimator, not mechanism.
- **NBA live totals: no new change.** The anchor took the Brier from +0.026 to a tie. Re-grade at ~60 post-anchor games (the residual +3.5 point lean on 26 games is not yet distinguishable from the slate).
- **NCAAF totals: no change to the model.** Claimed and realised agree on 183 games. But do not read its 0.683 one-bet as model skill: at the consensus line it ties the market (section 5). If anything is built on it, it is a line-shopping question (is a single book's off-consensus kickoff line takeable, at what size), measured on real fills, not a model change.
- **Not proposed:** any rule that drops a market or a sport (FORBIDDEN, learnings 2026-10-05); every change above is per line (its probability), not per market.

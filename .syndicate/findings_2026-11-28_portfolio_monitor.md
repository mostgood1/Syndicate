# Portfolio monitor findings, 2026-11-28 (lane `portfolio-monitor`)

Public repo: counts and percentages only. No dollars, balances, order ids or row-level live trades.

## Lane `clv-fair-close` -- first coverage reading after the load (read 9:50 AM CST)

One GET of `/api/portfolio/live` at 15:50:04Z (9:50 AM CST), via `C:\tmp\pfmon\clvload\marks_reading.py` (local
scratch, never committed). It counts closing marks whose `checked_at` is at or after the load, 2026-11-27T23:02:03Z
(5:02 PM CST 11-27). The newest mark was checked at 08:42:19Z (2:42 AM CST).

- **Every mark stamped since the load carries the fair-close key: 21 of 21** (Kalshi 17 of 17, Polymarket 4 of 4).
  So the board child stamps it on every path, not just the same-book one.
- **Resolved since the load: 9** (Kalshi 6, Polymarket 3).
  - Kalshi: 2 same-book. **Both carry a fair CLV value (2 of 2).**
  - Polymarket: 0 same-book. All 3 resolved closes are `different_book_close`, so there is no fair close to take.
  - No same-book mark is missing its fair value, so there are no `close_fair_reason` counts to report.
- **The Polymarket bar (>= 60%) cannot be read yet: its denominator is 0.** The Kalshi 2 of 2 is a denominator of 2.
  This is a check that the path runs, not a coverage share.

**Rate, so the owed readings can be dated.** Resolved same-book marks per Central day, 11-24..11-27: Kalshi 2, 4, 5,
5; Polymarket 2, 1, 0, 2. That is about 4 a day for Kalshi and about 1.25 a day for Polymarket. Marks stamped per day
(all reasons, both venues): 7, 16, 13, 24. The 21 since the load are in line with that, so the change did not slow
stamping.

- A Polymarket share on at least 10 same-book marks: about 8 days out, around 12-06.
- The falsification test on at least 100 covered forward marks: about 19 days at about 5.25 a day, around 12-17.
  The 11-27 replay already measured the gap at +0.82 pp [+0.67, +0.98] on the 30 d book, outside [-0.3, +0.3]. So
  the forward test is a confirmation, not the first read.

**Owed:** the Polymarket share at n >= 10 (around 12-06); the forward falsification test at n >= 100 (around 12-17);
the readout half (fair CLV in `scripts/live_book_edge_readout.py`, under lane `portfolio-monitor`).

## What moved the 30-day ROI from -5.09% (11-23) to -9.59% (11-27) -- asked by the fleet-watcher (written 9:59 AM CST)

The NCAAF backtesting session asked on the user's behalf (user 11-28 ~9:05 AM CT, "yes, ask the portfolio session
about the ROI"). Its candidates: (1) good late-October days rolling out, (2) bets placed since CHANGE P (BC-071, 0%
live EV floor OFF, 11-24 08:30:37Z) grading badly, (3) something else (the 11-26 Wi-Fi outage day, a sport or market
cluster).

**Hypothesis (written before computing):** (1) carries nearly all of it. CHANGE P cut volume about 5x, so each day
that leaves the window carries several times the stake of each day that enters, and the window drifts toward the
book's 10-29..11-23 core whatever the new days do. Falsified if the days-in contribution is below -1 pp, or if the
post-P bets' ROI range excludes 0 on the low side.

**Data:** one GET of `/api/portfolio/live` at 15:58Z (9:58 AM CST), saved locally to
`C:\tmp\pfmon\roi_slide\live_all.json`, read through `live_book_edge_readout.bets_from_orders` and `summarize`
(dollar ROI, event-clustered 95% range). These are the page tile's windows: 10-25..11-23 for 11-23 and 10-29..11-27
for 11-27. Scripts: `C:\tmp\pfmon\roi_slide\split.py` and `next_out.py` (local scratch).

### RESULT: (1) CONFIRMED. The four days that left the window carry the whole slide; the days that entered and the post-P bets are positive

| window | bets | events | ROI [95%] | pre-fee |
|---|---|---|---|---|
| 10-25..11-23 (the 11-23 tile, read today) | 1,718 | 768 | -5.20% [-10.62, +0.21] | -1.22% |
| 10-29..11-23 (the core both share) | 1,510 | 683 | -10.22% [-16.03, -4.42] | -6.31% |
| 10-29..11-27 (the 11-27 tile) | 1,559 | 707 | -9.59% [-15.31, -3.87] | -5.74% |

- **Total move -4.39 pp.** Read on 11-24, the 11-23 tile was -5.09% on 1,703 bets. Fifteen bets in that window graded
  since then, moving it -0.11 pp. That is the only part of the move outside the window's ends.
- **Days out (10-25..10-28): -5.02 pp** if they are removed first, -4.75 pp if they are removed last. They were 208
  bets on 97 events at +12.55% [-0.71, +25.80], won 58.7% against a 52.2% breakeven, and carried **22.1% of the old
  window's stake**. Per day: +14.3%, +16.8%, +15.8%, +7.1%. By sport: NFL +29.4% (41 bets), NCAAF +34.6% (27), NHL
  +24.4% (13), MLB +12.1% (15), NBA -1.8% (103).
- **Days in (11-24..11-27): +0.63 pp** if added after the removal, +0.36 pp if added first. They were 49 bets on 29
  events at +8.35% [-23.84, +40.54], and carry **only 3.4% of the new window's stake**. Per day: 11-24 -23.5% (14 bets),
  11-25 +54.8% (12), 11-26 +8.0% (6, the Wi-Fi outage day), 11-27 +3.0% (17).
- **Post-P bets (submitted at or after 08:30:37Z 11-24): 43 bets on 26 events, ROI +16.26% [-14.17, +46.69]**, won
  60.5% against a 61.1% breakeven, fees 2.3% of stake. They are all of the days-in bets except 6 submitted before P.
  By venue: Kalshi 33 bets +18.2%, Polymarket 10 bets -26.0%. By sport: NBA 21 bets -10.3%, NCAAF 9 +21.2%, NFL 7
  +41.2%, NHL 5 +33.7%. They grade well, not badly, but 26 events cannot separate +16% from 0. Candidate (2) is
  rejected as the driver, though not shown to be an edge.
- **Candidate (3): no.** The outage day added 6 bets at +8.0%. No day or cluster that entered the window is negative
  enough to move it.
- **7 d (11-21..11-27): 203 bets on 117 events, -1.09% [-15.44, +13.27]**, pre-fee +1.69%, fees 2.77%. The prior 7 d
  (11-14..11-20): 411 bets on 207 events, -3.16% [-12.69, +6.37].

**What comes next mechanically.** 10-29..11-04 leaves over the next seven days. It is 332 bets at -19.32% and carries
**44.7% of the current window's stake** (per day: -45.8%, -21.2%, -19.5%, -12.8%, -15.0%, -18.7%, -17.9%). The rest of
the window, 11-05..11-27, is 1,227 bets on 566 events at -1.75% [-7.85, +4.35]. So the same mechanism that pulled the
30-day ROI down will lift it over 11-28..12-04 if new days come in near flat. It would drift toward about -2%, and its
range would widen as the stake behind it shrinks. **Neither direction is news about the bets placed now.** The 30-day
ROI is mostly a reading of late October and early November at the old volume. For what P is doing, the 7-day ROI and
the post-P line are the readings, and both are too small to read yet.

**Reading, for the user.** The slide is the window's composition, not the current book. The 10-29..11-04 week, the
book's worst, is now 45% of the window's stake. Since 11-05 the book is -1.75% with a range spanning 0. This does not
make the 30-day loss less real: 10-29..11-23 lost -10.22% beyond noise, and -6.31% of it before fees.

## The 11-26 shrunk-EV sizing study, run 2026-11-28 -- RULE RESTATED BEFORE COMPUTING (written 10:03 AM CST)

User 11-28 ~10:00 AM CST: "Yes, run it". The design is frozen as written in `findings_2026-11-26_portfolio_monitor.md`
("One optimization lead"):
- fit one k in [0, 1] on bets selected 10-28..11-17;
- recompute each bet's stake from k x claimed EV, and drop bets whose shrunk stake falls below the venue minimum;
- compare stake-weighted ROI against the actual stakes on bets selected 11-18..11-26, as a paired difference
  clustered by game;
- GO iff the held-out lower bound > 0 AND a forward copy (bets from 11-27, at 150 games) is > 0. Otherwise KILL.

**What the ledger can and cannot reproduce.** The ledger has no Kelly fraction or band stamp per order. It carries
`ev_pct`, the requested and filled stake, the fill price and fees. So each bet's shrunk stake is modelled from its
ACTUAL stake, following the sizer that was live when it was placed:
- **Band era** (submitted before 2026-11-02 18:23:01Z, when the live stake band went OFF): stake = floor + width x
  Kelly / kelly_at_max, capped at the top. Shrinking Kelly by k gives `floor + k x (stake - floor)` for a stake inside
  the band. A capped bet's Kelly is unknown, so it gets `floor + k x width`, the most it could shrink. A stake under
  the floor (trimmed to cash) keeps `k x stake`.
- **After the band** (proportional compounding Kelly): shrunk stake = `k x stake`.
- **Venue minimum.** Kalshi: one contract at the fill price (a smaller stake is the named refusal
  `stake_below_one_contract`). Polymarket: 1 dollar notional (assumed). A bet whose shrunk stake is below it drops out.
- Fees are taken as proportional to stake. That understates the drag on small Kalshi orders, whose fee rounds up per
  order.
- k is picked on a grid of 0.05 to 1.00 in steps of 0.05, as the fit window's best stake-weighted ROI. A tie goes to
  the larger k. The 95% range on the held-out paired difference comes from 2,000 bootstrap resamples of games, with a
  fixed seed.

**Prediction from the sizer's shape, written before computing.** Under proportional Kelly, multiplying every stake by
k leaves ROI on stake EXACTLY unchanged. So after 11-02 the shrink can move ROI only through bets that drop below the
venue minimum, which means the smallest stakes, the Q1 tail. It cannot touch the Q4 tail, which loses as much. In the
band era it pulls stakes toward the floor, which is a move toward flat staking. So the held-out difference should be
near 0, with a range spanning 0 (**KILL**), unless the dropped small stakes are a strongly losing group.

### RESULT (10:05 AM CST): KILL. The fitted k is 1.00, so the best shrink is none; the held-out difference is exactly 0

**Deviation from the restated rule, made before any result was used.** The first run took Polymarket's minimum as 1
dollar notional, marked "(assumed)" above. That broke the design's own invariant, that k = 1 reproduces the actual
stakes: at k = 1 it dropped 440 of the 505 Polymarket bets in the two windows, all of them placed below one dollar. So
the assumption was false. Its output (a held-out +3.47 pp) came from that false drop and is void. The rerun uses one
contract at the fill price on BOTH venues, which keeps k = 1 the identity (0 bets dropped). 4 Kalshi bets sit below one
contract on the ledger. Their minimum is capped at what was placed, so they too are kept at k = 1.

**Data:** the 9:58 AM CST ledger (`C:\tmp\pfmon\roi_slide\live_all.json`). Fit 10-28..11-17: 1,243 bets on 534 games,
247 of them in the band era. Held out 11-18..11-26: 355 bets on 195 games, 0 band era. Scripts:
`C:\tmp\pfmon\roi_slide\shrunk_ev2.py` (the rule) and `onecontract.py` (the descriptive split below), local scratch.

| k (fit window) | 0.05 | 0.10 | 0.20 | 0.30 | 0.50 | 0.70 | 0.90 | **1.00** |
|---|---|---|---|---|---|---|---|---|
| stake-weighted ROI | -20.60% | -20.26% | -17.88% | -15.83% | -13.72% | -12.44% | -11.37% | **-9.67%** |
| bets dropped (of 1,243) | 1,125 | 1,115 | 840 | 802 | 732 | 718 | 700 | 0 |

- **Every shrink lowers the fit window's ROI**, and ROI falls steadily as k falls. So k* = 1.00. The held-out paired
  difference is +0.00 pp [+0.00, +0.00], and the lower bound is not > 0. **KILL.** The forward copy cannot rescue it,
  because the rule needs both, and none is owed.
- **The prediction held for the reason given.** With proportional Kelly, a shrink moves ROI only through bets pushed
  under one contract. In the fit window, 700 of 1,243 bets (56%, carrying 17.9% of the stake) sit within 10% of one
  contract, so even k = 0.9 removes them all.

**Descriptive, post hoc, not a test.** Here are the bets a 10% shrink would drop (stake under 1/0.9 contracts) against
the rest:

| window | dropped at k = 0.9 | kept |
|---|---|---|
| fit 10-28..11-17 | 700 bets / 353 games, -3.50% [-10.60, +3.60], 17.9% of stake | 543 / 300, -11.02% [-18.48, -3.56] |
| held 11-18..11-26 | 266 / 152, -16.22% [-28.80, -3.64], 38.0% of stake | 89 / 70, +10.63% [-2.89, +24.16] |

The near-one-contract bets did BETTER than the rest in the fit window and WORSE in the held-out window. A stake floor
fitted on either window would have failed on the other. This matches the 11-26 stake-quartile U-shape flipping day to
day: **stake size carries no stable signal on this book.**

**Reading.** The 11-26 hypothesis is wrong in its mechanism. The sizer does feed claimed EV into Kelly. But a
multiplicative shrink of EV is a multiplicative shrink of every stake, and that leaves ROI on stake unchanged. The EV
2-5 overstatement (realised -11.1% against a claimed +4.1%) is a PROBABILITY problem, so a fix belongs where the
probability is made: the cell calibration and the shrink w* that the daily optimizer reports. It does not belong in the
stake scale. An additive haircut (EV - c, dropping bets under c) would change relative stakes, but it is an EV floor by
another name. The live EV floor, which CHANGE P set to 0%, has its own 7-day reading on 12-01, so it is not proposed
here. Nothing live changed.

## Where the 30-day totals loss sits, by sport and pregame vs in-play -- HYPOTHESIS WRITTEN BEFORE COMPUTING (1:34 PM CST)

Asked by the user 11-28 ("Yes, break it down"). Read-only. The 11-26 daily summary had totals at -13.63% [-25.4, -1.83]
(354 bets / 278 games; won 43.8% vs 49.3% breakeven), beyond noise every day since 11-17. Nobody had split it.

- **Data:** one fresh GET of /api/portfolio/live, bets built by `live_book_edge_readout.bets_from_orders` (the page's own
  predicate). Window 10-29..11-27 by selected_date (the page's 30 d tile on 11-28). Market `totals`; `totals_alt` is
  reported as its own line, not pooled. Dollar ROI with the event-clustered SE (`summarize`).
- **In-play** = submitted_at >= commence_time. The cross-tab against `sizing_basis` (`inplay_order_dollars` vs
  `model_edge`) is printed so the definition can be checked.
- **H1 (sport):** the loss is a college problem. NCAAB + NCAAF together carry >= 60% of the totals P&L loss, and NCAAB
  pregame (lane `ncaab-total-overprojection`, #816) and NCAAF in-play (lane `ncaaf-live-total-dispersion`, #835) are the
  two largest losing cells.
- **H2 (phase):** in-play totals lose more per dollar than pregame totals.
- **Falsification:** H1 is false if NCAAB + NCAAF carry < 60% of the loss, or if any other sport's totals have a 95%
  range that excludes 0 on their own. H2 is false if the in-play ROI is >= the pregame ROI.
- **What each cell gets:** bets / games, ROI [95%], won vs breakeven, share of the totals loss, and fee-net same-book CLV
  where a close exists. Negative CLV says we paid bad prices; flat or positive CLV with a loss points at the outcome
  model instead. A cell carrying >= 15% of the loss is handed to its owning lane, or named as unowned. Counts and
  percentages only.

### RESULT (1:37 PM CST): H1 FALSE, H2 FALSE. The loss leans on NCAAF in both phases, and pregame loses more than in-play. It is thin: without its worst 5 games the family is back inside noise.

Ledger read 19:35:06Z (1:35 PM CST), window 10-29..11-27. Scripts (local, not committed):
`C:\tmp\pfmon\totals\totals_split.py` and `totals_drill.py`.

**Family.** totals: **342 bets / 268 games, -16.00% [-28.1, -3.9]**; won 43.6% vs 49.4% breakeven (excess -20.0).
Same-book net CLV -2.05 pp (se 0.28, 149 bets / 118 games). The whole book is -9.60% [-15.3, -3.9] on 1,560 / 708.
totals_alt (NBA pregame only) is -15.88% [-35.4, +3.6] on 190 / 103, which is noise.

| cell (totals) | bets / games | ROI [95%] | won vs be | share of the loss | stake share | same-book net CLV |
|---|---|---|---|---|---|---|
| NCAAF pregame | 45 / 34 | **-43.3% [-83.3, -3.3]** | 42.2 vs 49.7 | 24.7% | 9.1% | +0.45 pp (25 bets) |
| NCAAF in-play | 22 / 22 | -26.3% [-61.1, +8.6] | 27.3 vs 47.0 | 18.9% | 11.5% | none (in-play) |
| NBA in-play | 69 / 69 | -4.9% [-25.5, +15.7] | 49.3 vs 45.5 | 11.1% | 36.1% | none |
| NFL in-play | 26 / 25 | -12.7% [-51.5, +26.1] | 30.8 vs 46.1 | 10.4% | 13.1% | none |
| NCAAB pregame | 103 / 72 | -10.1% [-34.4, +14.2] | 42.7 vs 49.8 | 8.7% | 13.8% | -2.65 pp (88) |
| NBA pregame | 6 / 6 | -87.0% | 16.7 vs 50.1 | 8.6% | 1.6% | none |
| soccer pregame | 39 / 31 | -11.0% [-51.1, +29.1] | 56.4 vs 58.1 | 6.7% | 9.8% | -2.38 pp (35) |
| WNBA pregame | 1 / 1 | (one bet) | | 6.6% | 1.1% | |
| NFL pregame | 31 / 22 | -17.4% [-71.7, +37.0] | 48.4 vs 49.6 | 4.4% | 4.0% | none |

- **H1 is false by its own rule.** NCAAB + NCAAF carry 52.3% of the loss, not the 60% the rule asked for. The two
  largest cells are NCAAF pregame and NCAAF in-play. NCAAB pregame is fifth, at 8.7%. NCAAF alone is
  **-33.8% [-57.1, -10.4]** on 67 / 52: 43.6% of the loss on 20.7% of the stake. No other sport's totals exclude 0.
  (WNBA is a single bet, so its interval is degenerate.) There were no NCAAB in-play totals in the window.
- **H2 is false.** Pregame is **-24.3% [-42.8, -5.7]** on 225 / 166, against in-play's -10.7% [-26.9, +5.6] on 117 /
  116. Pregame loses more per dollar. In-play is 60.7% of the stake.
- **The loss rests on a handful of games.**
  - With the worst 3 games out (25% of the loss), totals are -12.5% [-24.5, -0.5].
  - With the worst 5 out (39%), they are -10.4% [-22.4, +1.5]; with the worst 10 out (67%), -6.0% [-18.1, +6.0].
  - NCAAF pregame is the extreme case. Three games carry 85% of its net loss (the largest is 12.1% of the cell's
    stake). Without those three it is -10.3% [-56.4, +35.8].
  - NCAAF in-play is spread more evenly: its worst 3 games carry 56%.
- **Price: we bought at the close, and the fee is the whole negative CLV.** These are pregame same-book closes, split by
  venue and execution style:
  - Kalshi taker: 67 of 94 bets have a close. Gross +0.28 pp (se 0.38), fee 1.72 pp, net -1.44.
  - Kalshi maker pilot: 7 of 7 have a close. Gross -2.43 pp (se 2.54), net -2.74.
  - Polymarket: 75 of 124 have a close. Gross -0.09 pp (se 0.29), fee 2.44 pp, net -2.53.
  - So the totals did not buy bad prices. They bought prices the close confirmed, and the fees put them 1.4-2.5 pp
    behind. Any edge would have had to come from the model beating the close, and on totals it did not.
  - **None of the 117 in-play totals has a closing mark**, so in-play CLV cannot be read at all.
- **Venue.** Polymarket totals are **-38.8% [-63.2, -14.3]** on 124 / 113: 49.6% of the loss on 20.5% of the stake.
  Without their worst 3 games they are -26.3% [-52.6, +0.1]. Kalshi totals are -10.2% [-23.6, +3.3] on 218 / 207.
- **Post hoc, a lead and not a verdict:** overs are -20.3% [-36.7, -3.8] (190 / 154, 70% of the loss); unders are
  -10.7% [-30.2, +8.9] (152 / 126). The over lean appears in four places, while NCAAF pregame and NFL in-play lean the
  other way:

  | where | overs | unders |
  |---|---|---|
  | NBA in-play | -14.7% | +5.1% |
  | NCAAB pregame | -16.6% | -0.2% |
  | soccer pregame | -24.8% | +30.3% |
  | NBA totals_alt | -24.4% | -5.1% |

  Not pre-registered. It needs its own test before anything acts on it.

**Hand-offs (the rule: a cell with >= 15% of the loss).**
- **NCAAF in-play (18.9%, noise)** goes to lane `ncaaf-live-total-dispersion`. Its #835 fix (the over-confident live
  final-total distribution) is queued for 12-08 with #852/#859. This cell is that load's pre-load baseline: 22 / 22,
  -26.3% [-61.1, +8.6], won 27.3% against a 47.0% breakeven, and no close to read CLV against.
- **NCAAF pregame (24.7%, beyond noise on 3 games)** has no owning lane at the totals level. The nearest is
  `football-scenario-calibration` (the smartsim2 pregame engine, NFL+NCAAF). Its 3-game concentration and +0.45 pp CLV
  say this is not yet a systematic signal, so it is named, not handed off.
- **Polymarket (49.6%)** is a venue cut. Its gross CLV is about 0, so it is not a fill-price problem, and the
  stale-cancel lane does not own it.

**Reading.** The totals loss is broad and thin. No sport-and-phase cell stays beyond noise once its 3 worst games are
dropped. What does hold is the price picture: pregame totals buy at the close on both venues and pay 1.7-2.4 pp of fees
on top. With no price edge, the result depends on the model beating the close, and on totals it has not. That is the
same probability problem the 11-26 EV 2-5 finding reached. Its lever is the cell calibration and the optimizer's w*
(lanes `cell-calibration-847*`, loading 12-08), not a totals-specific pause. Per-line rules stand. Nothing live changed.

## Are Polymarket fees overstated since 11-21 (the 70% API taker rebate)? -- HYPOTHESIS WRITTEN BEFORE COMPUTING (6:35 PM CST)

User "Yes, check it" (the lead from the stale-cancel tripwire work, 1:47 PM). Read-only.

**What is known before computing.** For a live Polymarket order, the ledger's `fees_dollars` is the venue's own
`commissionNotionalTotalCollected`, read by `polymarket_us_orders._commission_dollars`. Nothing in the repo models it.
docs.polymarket.us/fees (read 6:33 PM): from 11-21 12:01 AM ET, API taker trades pay Θ 0.0695 and get a 70% rebate on
those fees, through 12-31. The page does not say whether the rebate is netted at the fill or paid later. It does say
"Taker fees are deducted from your balance at the time of the trade," and its tiered-rebate section says taker rebates
"are paid weekly." The data-model page's commission field does not say whether it is gross or net of the rebate.

- **H1 (recording):** on our Polymarket taker fills since 11-21, `fees_dollars` is the GROSS filed fee. The effective
  coefficient Θ_eff = fees / (C × p × (1−p)) has a median in [0.06, 0.08], the same as the pre-11-21 control.
  Falsified if the post-11-21 median is ≤ 0.035: a 70% rebate netted at the fill gives 0.021.
- **H2 (size):** if H1 holds and the rebate is a later credit, the ledger overstates Polymarket fees since 11-21 by
  70% of the qualifying taker fees. Polymarket ROI since 11-21 is understated by 0.7 × (those fees as a share of
  stake). Predicted: 1.0-1.7 pp of Polymarket stake since 11-21, and about a third of that on the 30-day figure.
  Falsified if the qualifying fees are under 0.5 pp of stake (then the correction does not matter).
- **H3 (arrival):** whether a credit has arrived cannot be read from the order ledger. It would show only as account
  cash the ledger cannot explain. I will say what the readable fields can and cannot settle.

### RESULT (6:37 PM CST): H1 HOLDS -- the ledger records the GROSS fee; H2 holds on the window and is small on the book; H3 cannot be settled from the readable fields

One fresh GET of /api/portfolio/live (703 Polymarket orders, 702 filled). Scratch: `C:\tmp\pfmon\pmfee\` (not committed).

**H1, recording: HOLDS.** The fees on 570 of the 702 fills were readable. The 132 with no fee are all from 08-25..09-27,
before the commission reader existed, so none falls in the 30-day window.

| fills | n | aggregate Θ_eff | median Θ_eff (fills whose predicted fee ≥ $0.10) | fees as % of stake |
|---|---|---|---|---|
| before 11-21 12:01 AM ET | 499 | 0.0777 | 0.0697 (n=77, p10-p90 0.067-0.071) | 3.33% |
| since 11-21 | 71 | 0.0852 | none that large | 3.69% |
| since the 11-25 9:45 PM ET schedule | 9 | 0.0567 | none | 2.80% |

The aggregate sits above 0.0695 because small fees round to the cent. The fills since 11-21 are all small, so the
deciding test is per fill. Each observed fee was compared with the gross fee and with a 70%-netted fee, both rounded to
the cent with banker's rounding. Since 11-21 the gross fee alone matches **49 of 71 fills** and the netted fee alone
matches **1 of 71**; 8 match both and 13 match neither, the partial fills rounded per fill. A netted 70% rebate would
have put most of these fees at $0.00; 9 of 71 are $0.00, 8 of them because even the gross fee rounds to zero. So the
venue's `commissionNotionalTotalCollected` is the gross fee and the rebate is not taken off at the fill. This agrees
with the fee page's "deducted from your balance at the time of the trade" and its "paid weekly." Check:
`pnl_gross - pnl` equals `fees_dollars` on 56 of 56 rows that carry both, so ROI nets exactly this gross fee.

**H2, size: HOLDS on the window (above the prediction), small on the book.** Taking 70% of the gross fee on
qualifying fills, i.e. Polymarket bets submitted since 11-21 (all 64 decided ones paid a taker-shaped fee):

| scope | bets / events | ROI as recorded [95%] | ROI with the rebate | shift |
|---|---|---|---|---|
| Polymarket, submitted since 11-21 | 64 / 49 | -33.66% [-61.46, -5.86] | -31.05% | +2.61 pp |
| Polymarket, 30 d (10-30..11-28) | 492 / 326 | -14.19% [-27.05, -1.33] | -14.05% | +0.14 pp |
| whole book, 30 d | 1,560 / 713 | -8.11% [-13.89, -2.33] | -8.08% | +0.03 pp |

On the window the shift is +2.61 pp, above the predicted 1.0-1.7 pp: these fills sit near p 0.5, where the fee is about
3.5% of stake, and small fills round up. The prediction for the 30-day figure ("about a third") was **wrong**: it assumed
even stake across days. Polymarket placed far less after 11-21 (decided bets by date fell from 13-33 a day, 11-14..11-21,
to 2-14 a day since 11-22). It is 19.3% of the 30-day stake but 8.9% of the stake since 11-21, and the window's
bets are small. No reported ROI moves materially.

**Where it does matter: Polymarket's fee-net CLV since 11-21 changes sign.**

| Polymarket, with a resolved close | n / events | gross CLV [95%] | fee | net CLV [95%] | net with the rebate [95%] |
|---|---|---|---|---|---|
| submitted since 11-21 | 53 / 41 | +1.15 [+0.10, +2.20] | 1.83 pp | -0.68 [-1.79, +0.44] | +0.60 [-0.46, +1.66] |
| 10-30..11-20 (control) | 375 / 254 | +1.52 [+1.01, +2.03] | -- | -0.41 [-0.95, +0.13] | (no rebate then) |

Both net figures are inside noise, so the sign flip is not a finding about edge. But the readout's Polymarket fee-net
CLV since 11-21 is pessimistic by about 1.3 pp *if the rebate is paid*, and any reading of Polymarket net CLV across the
rebate period has to say which fee it used.

**H3, arrival: CANNOT BE SETTLED HERE.** Nothing in the repo reads a Polymarket rebate or account-activity endpoint
(grep of `polymarket_us*.py`: none). `venue_balance_history.json` keeps 128 readings, about half a day, so a weekly
credit cannot be seen in it. The first payout window (11-21..11-27) has only just closed. Two ways to see a credit:
the venue account's own activity screen (the user's), or a cash reconciliation over a week of balance readings from
the role logs (a job of its own, with dollars kept private).

**Leads (not acted on).**
- **The pre-trade cost model charges the gross fee too.** `venue_fees.POLYMARKET_TAKER_THETA` 0.0695 has no rebate
  term, so while the program runs, the board understates a Polymarket taker edge by 0.7 × Θ × (1−p), about 2.4 pp at
  p 0.5. Counting the rebate before one payment has been
  seen is the direction that manufactures edges, and it would be a betting change (12-08 window at the earliest). Gate
  it on an observed credit. No owning lane is open; `polymarket-fee-quadratic` wrote the constant.
- **Readout convention.** Until a credit is observed, the readout should keep the gross fee (the money actually
  debited) and state the rebate as a bound: Polymarket net CLV since 11-21 is -0.68 recorded, or +0.60 if the rebate pays.

Betting change: no. Nothing live changed.

## Fleet-watcher flag 11-29 1:0x AM CST: "5 deploys.md loads unclassified" and five slow endpoints (read 1:06 AM CST)

Relayed by the fleet-watcher (session `local_379fd729`), not by the user. Read-only.

**The 5 unclassified loads are all classified `no` in their own entries; the checker cannot read the bold.** The
five are 11-18 17:58:30Z, 11-19 04:46:22Z, 11-28 16:27:04Z, 11-29 00:36:00Z and 11-29 00:45:53Z. Each body carries
`- betting change: **no**` (or `**no.**`). `scripts/betting_change.py`'s `_BODY_TAG`,
`betting change:\s*(yes|no)\b`, does not allow the `**` between the colon and the word. A dry run with
`betting change:\s*[*_]*\s*(yes|no)\b`, against the real register and deploys.md, gives **5 -> 0 unclassified**.
Since coverage (11-16 18:15Z), 34 entries use a bold tag (25 no, 9 yes), and all 9 bold `yes` already have register
rows, so the fix would hide no load time. **The gate's clock is right** (it starts 11-24 08:30:37Z at BC-071; only
register `yes` rows move it). The digest's "the clock may be wrong" is a false alarm caused by the checker missing the
bold. The fix is one regex plus a test, and it changes tooling only. It needs the user's yes, so it is put to the user.

**The slow endpoints are web memory recycles, not the slate itself and not my ledger pulls.** Saturday had 7
over-budget endpoint timings in 48 readings, against 0-2 a day 11-22..11-27. They fall in two readings:
- **1:36 PM CST** (19:36:53Z): all four endpoints at once (live_today 10.75 s, live_all 7.52 s, plan 13.80 s,
  limits 3.44 s). At 19:36:52.5Z the web log shows `WEB_WORKER_MEMORY_RECYCLE` (hard, anon 807 MB against the 650 MB
  limit), then `WEB_WORKER_DRAINED` 6 s later with 3 requests in flight. The probe landed in the recycle.
- **6:34 PM CST** (00:34:03Z): live_today 4.73 s, live_all 13.95 s. A new worker's warmer started at 00:34:38Z.
- My two full-ledger GETs that day (the totals breakdown, done 19:35:07Z; the fee check, at about 00:34:38Z) do not
  overlap the probe's requests. The first ended 1 min 46 s before the 1:36 PM probe and took 23.4 s itself, so it was
  slowed too, not the cause.
- **Recycle rate**: web logged 48-68 memory recycles an hour from 2 PM to 5 PM CST on 11-28 (20Z-22Z), and 57-80 an
  hour from 7 PM to 11 PM (01Z-04Z 11-29). Anon peaked at 1.30 GB against the 650 MB limit; 2,137 recycles in the log
  since 11-26, 5 of them emergency. Friday showed the same pattern (37-64 an hour, 16Z-18Z).
- **Owner**: lane `web-recycle-anon-limit`. Its fix, #857 (`WEB__SYNDICATE_WEB_WORKER_ANON_LIMIT_MB=1500`), has its
  load retry scheduled for 2:00 AM CST 11-29 (task `anon-limit-load-retry-1129`, lane `web-anon-limit-load-1129`).
  Its prediction is 46-57 recycles an hour falling to 2 or fewer. These Saturday rates are its pre-load baseline.
  Nothing here is mine to change.

Betting change: no. Nothing live changed.

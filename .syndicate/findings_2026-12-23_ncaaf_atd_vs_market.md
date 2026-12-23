# NCAAF Anytime TD model vs the book: RESULT on 8 bowl games (pre-registration: `findings_2026-12-23_ncaaf_atd_vs_market_preregistration.md`, commits 7eb1f4b5f + 832460dd1, both before any outcome was read)

Lane ncaaf-props-owner. Read-only. Kit: `C:\SyndicateProd\research\ncaaf_atd_2026-12-23\` (`analyze.py`, `analyze_loss.py`, `fetch_espn.py`).

**Verdict: the model does NOT beat the market. On this sample it is significantly WORSE.** PR 352 stays off the 01-05 list. No market-wide drop is made from 8 games.

## What it rests on
- Readable stored quotes: 12-16/18/19/21 shards only (earlier shards and weekly CSVs are permission-denied to the read-only user). 270 (player, game) units quoted pregame (captured_at < kickoff, each book's last capture); 8 of the 9 shard games matched to ESPN summaries.
- Model: `anytime_td_probability(as_of_week=16)`, stats snapshot weeks 1-15.
- Margin removal (one-sided price): multiplicative k = fit TD rate / fit mean consensus implied, fitted on the first 4 games by kickoff, applied to the last 4 (the market at its most flattering; raw implied also shown).
- Outcome: ESPN box, rushing + receiving TDs. A quoted player absent from the box is ambiguous (DNP = void, played with no touch = loss).

## Results (TEST = last 4 games; paired Brier difference, game-clustered bootstrap 95%)
| rule for players with no box row | usable units (fit/test) | model - scaled market | model - raw implied | model - league base |
|---|---|---|---|---|
| void (pre-registered primary) | 65 / 73 | **+0.0320 [+0.0193, +0.0462]** | +0.0326 [+0.0188, +0.0454] | +0.0189 [-0.0014, +0.0391] |
| loss (pre-registered sensitivity) | 86 / 122 | **+0.0269 [+0.0173, +0.0328]** | +0.0118 [-0.0053, +0.0355] | +0.0197 [-0.0013, +0.0341] |

Positive = model worse. Decision rule: needs CI upper < 0 against the scaled market; it is the opposite sign under both rules.

- Calibration (void rule, TEST quartiles by model prob): model 0.13/0.21/0.30/0.49, market 0.16/0.18/0.23/0.39, actual 0.22/0.33/0.33/0.26. The model is too spread: its top quartile says 49% and 26% scored. It is overconfident at the top, which is where a ranking would pick bets.
- Flat bets at the best price where model > raw implied: void rule 42 bets ROI +54%, loss rule 70 bets ROI -8%. The two rules disagree in sign, so ROI says nothing here (the +54% is the survivorship of voiding quoted players who got no touch).
- Edge band: the largest-edge band (6pp+) is the worst under the loss rule (n 46, ROI -46%): bigger model edge, worse result.

## Caveats, stated
- 8 games, one bowl slate; players with no box row are 121 of 270 units, so which rule is right moves the sample a lot.
- Return and defensive TDs are not counted; passing TDs are excluded.
- Only the last 4 games are scored; the fit half sets k.
- PR 209 did not stop grading ATD; it made the cheat-sheet box pass grade the "no" side of lineless props. The relevant risk it names is the one seen here: a quoted player with no stat line (DNP) must be voided, not lost.

## What this does for the plan
1. PR 352 (default off) holds. Do not load it as a ranking input on this evidence.
2. A fix to try before any reload: stronger shrink (SHRINK_GAMES 4 is untuned and the top quartile is the problem), then re-test on the full-season shards. Needs: `ncaaf_source/tracking/book_quotes/2026-10-01..2026-12-12*.jsonl.gz` and the NCAAF reconcile parts exported by fleet ops.

# FULL-SEASON RESULT (prereg addendum B, commit 30d09ec5d, before outcomes; bowls excluded)

Source: this PC's frozen old fleet copy, 154 shards, 574 events, 15,066 quoted (player, game); 565 events matched to a stats-snapshot game; 7,544 had a snapshot row, 7,126 had >= 3 prior games. 7,254 had no row and are VOID (DNP rule). FIT weeks 1-8: 2,891 units / 213 games. TEST weeks 9-15 scored once: 4,235 units / 288 games (weeks 9-13 carry it; week 14 has 162, week 15 has 13 because the snapshot is thin there). Kit: `C:\SyndicateProd\research\ncaaf_atd_2026-12-23\`.

FIT choices (frozen before TEST): A = SHRINK_GAMES 8 (Brier 0.19235 vs 0.19323 at the shipped 4); B = 0.2 x model(A) + 0.8 x k x consensus implied, k = 0.798.

| TEST candidate | Brier | paired vs scaled market [95% CI, game-clustered] |
|---|---|---|
| shipped model (shrink 4) | 0.18658 | **+0.00633 [+0.00361, +0.00904]** worse |
| A (shrink 8) | 0.18538 | **+0.00513 [+0.00263, +0.00753]** worse |
| B (0.2 blend) | 0.17984 | -0.00041 [-0.00091, +0.00009] no verdict |
| raw implied | 0.18517 | +0.00492 [+0.00289, +0.00693] |
| league base | 0.19628 | +0.01603 |
| scaled market | 0.18025 | reference |

**Verdict by the fixed rule: nothing is eligible.** The shipped and retuned models are significantly worse than the margin-scaled market. The blend is a statistical tie, and a blend that is 80% market is the market with a small model nudge, not a model that beats it. FIT picked w = 0.2, i.e. the model adds at most a sliver. Per price band the blend ties the scaled market in all three (`< +300` 0.2188 vs 0.2190; `+300..+600` 0.1517 vs 0.1522; `> +600` 0.1140 vs 0.1146), so no cell is a lead.

ROI at the best price (+17% shipped, +18% A, +97% B on 220 bets) is NOT evidence: voiding every quoted player with no snapshot row removes the losing long-shot "played, no touch" bets from the sample, which inflates any rule. Brier, which uses the same voids for every candidate, is the comparison that stands.

Consequences: PR 352 stays a draft and off. ATD stays unmodelled on the board; the market price is the better number. Lead only (not a recommendation): the Anytime TD model has no information the consensus price lacks, so the work for August is different inputs (usage, depth chart, red-zone role), not different shrink.

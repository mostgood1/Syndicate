# Under legs vs the book (NFL 2026 weeks 4-15, real DraftKings lines)

Asked by the coordinator 2026-12-28 (after NYG @ DET opened no ticket): should unders, including ones where our number and the book differ by more than 10 points, ever open a ticket?

**Method.** `scripts/ask_under_backtest.py` (reads the fleet's `book_quotes` log through the read-only login, one day file at a time; nflverse pack for actuals), `scripts/ask_under_analyse.py`. Per DraftKings player prop with both an over and an under quote: the last pair before kickoff. Our number = the matched-player table REFIT THROUGH 2025 (so 2026 is out of sample), pre = his mean of his previous 6 games as of that week, P(under L) = 1 - P(stat >= ceil(L)). Book number = DraftKings no-vig. Void/DNP rows dropped; pushes dropped. 22,578 line pairs, 38 game days, weeks 4-15 (the pack has no later week yet). Rows are correlated (several alt lines per player), so the +- are optimistic; "main line only" is the line nearest 50% per player and market.

**Result (unders).**

| group | n | ours said | book said | hit | return at DK price |
|---|---|---|---|---|---|
| ours >= 58%, within 10 pts of book (the current opening rule, but unders) | 1,789 | 0.60 | 0.53 | 0.535 | -3.9% (+-4.3) |
| ours >= 58%, 10+ pts ABOVE the book | 8,350 | 0.69 | 0.50 | 0.525 | -1.2% (+-2.1) |
| same, 20+ pts above | 2,809 | 0.76 | 0.50 | 0.533 | +0.7% (+-3.6) |
| ours >= 58%, any gap | 10,139 | 0.67 | 0.51 | 0.527 | -1.7% (+-1.9) |

Our under number is over-confident by 7 to 23 points in every band at or above 58%: 0.58-0.70 said 0.63 hit 0.52; 0.70-0.85 said 0.75 hit 0.54. Where we are far above the book the book is closer (book 0.50, ours 0.69, actual 0.525). No stat group clears the price either (rec 0.601 hit, -2.4%; rec_yds -6.5%; pass_yds -9.5%; rush_yds +1.7% and car +8.0% on n 310 and 78: noise).

**Overs for contrast** (same method): ours >= 58% within 10 pts of the book: n 988, said 0.60, hit 0.562, +0.4% (+-5.7); 10+ pts above: n 2,450, said 0.67, hit 0.538, +1.2%; the overconfidence is smaller and the gap-above-book group also lacks a real edge. This supports the 10-point rule for both sides.

**Decision (coordinator 2026-12-28).** Unders are shown in the closest-props list with the football reason, our number and the book's, and a line saying what past weeks showed; they never open a ticket (`ticket_talk.near_misses`, `UNDER_PAST`). Not a betting change.

**Caveats.** One season, 12 weeks; DraftKings only; the quote log is change-only (last row stands until the next change); the "ours" number uses pre = last 6 games with no injury, role or game-script information (the book has these); alt lines are included. Re-run when weeks 16-18 are in the pack.

## Correction of our player numbers (coordinator follow-up, same day)

`scripts/ask_calibration_fit.py rows.csv 9`: P = sigmoid(a + b*logit(ours)) per side fitted on 2026 weeks 4-9 (10,837 DK lines), scored on weeks 10-15 (11,741), which it never saw. The under is the mirror image of the over, so both sides get the same fit (b = 0.222, a = -0.011 / +0.011); the shipped `CAL_B = 0.23` is the pooled fit with a = 0 (train 0.230; all 12 weeks 0.162; the test weeks alone 0.103).

| test weeks 10-15 | log loss | Brier |
|---|---|---|
| ours raw | 0.7323 | 0.2657 |
| ours corrected | 0.6936 | 0.2502 |
| book (DraftKings no-vig) | 0.6893 | 0.2481 |
| coin flip | 0.6931 | 0.2500 |
| book + ours (logistic on both, fitted on weeks 4-9) | 0.6903 | |

So the correction removes the over-confidence (raw is WORSE than a coin flip) and brings us to a coin flip, which is still behind the book; adding our number to the book's does not improve on the book alone (also true on main lines only: 0.6879 vs 0.6866). At book lines our matched-player number carries almost no information beyond the book's line.

Tickets: with the 58% bar and the 10-point rule on test weeks, raw numbers pass 537 over legs in 84 of 88 games; corrected numbers pass 39 legs in 17 of 88 games (those 39 hit 66.7%, small n). Under legs: raw 901 legs (hit 50.7%, -9.9%), corrected 237 (hit 57.8%, +3.7% +-11.6, noise).

Caveats: the backtest uses the table bins only; the live number also blends role matches and a catches shave that cannot be rebuilt for past weeks, so the live raw number is somewhat better than the backtest raw number; 12 weeks, one season, DraftKings only. The correction ships OFF (`SYNDICATE_ASK_CALIBRATE=1` or `scenario/ask_calibrate.json {"on": true}`); `matched_chance` then returns `p_raw` next to the corrected `p`.

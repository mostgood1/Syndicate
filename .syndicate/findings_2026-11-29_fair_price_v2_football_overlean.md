# FINDINGS: the NFL / NCAAF fair over-lean, re-derived — NFL's is mostly the side the sheet picks; NCAAF's is real, midweek-only, and cancels out of the picks

Lane `fair-price-v2` (decision-engine area; adopted 2026-11-29 by session e32fef1a, `4c6d040b1`). Owed item routed here
by lane `cheat-sheet-optimization` (`.syndicate/findings_2026-11-27_cheat_sheet_optimization.md` section 4 proposal 5,
sections 8 and 12). User: "Yes, re-derive it" (2026-11-29 ~5:00 PM CST). Read-only: every read ran `nice -n 19` on the
fleet's `~/syndicate-prod/data/cheatsheets` (production, not the git mirror), with no fetch and no write.

## What the numbers rest on

- **Code:** the review's own population and join, imported from a worktree at `fa1acfc0b`
  (`syndicate/features/shared/cheat_sheets.py` blob `bbd8f702756c`): `primary_lines`, `prop_result_key`, `result_for`,
  `sim_backs`. The decomposition below is new code.
- **Scripts and outputs** (`C:\tmp\fpv2_overlean\`, sha256/16): `overlean.py` `633d77812735ea1b` →
  `overlean_out.txt` `77303ab09945b82c`; `decomp.py` `d8266eb00c395f89` → `decomp_out.txt` `c9b2feecf6c5c7b5`;
  `dow.py` `01a760663e6b7566` → `dow_out.txt` `b4961f2496c81df7`.
- **Coverage** (dates with both a sheet and its `reconciled.json`):

  | sport | fit 10-15..11-12 | holdout 11-13..11-26 | forward 11-27.. |
  |---|---|---|---|
  | NFL | 13 dates, 58 games | 7 dates, 30 games | 1 date (11-27), 1 game |
  | NCAAF | 21 dates, 169 games | 10 dates, 85 games | 2 dates (11-27, 11-28), 46 games |

- Excess = y − `check.p_market` (the sheet's fair), in points. ROI = 1 u at the sheet's best price. 95% intervals:
  bootstrap over GAMES, 2,000 resamples, seed 20261129.
- The fair is two-sided by construction: on the 2,240 NFL and 1,124 NCAAF lines with both sides graded, p_over +
  p_under = 1.0000 (min and max). So an under's excess is exactly minus its over's, and the over side alone measures the
  fair's lean.

## 1. Reproduction: both numbers hold

| reading | cheat-sheet-optimization 11-27 | here |
|---|---|---|
| NFL primary rows, holdout, ROI | −11.8% [−19.7, −4.7] (797 / 30 g) | −12.1% [−19.3, −5.6] (799 / 30 g) |
| NFL primary rows, holdout, excess | −4.8 [−8.7, −1.4] | −4.9 [−8.5, −1.6] |
| NCAAF primary overs / unders, holdout, ROI | −18.1% [−30.9, −4.8] / +11.7% [+0.6, +23.7] | −18.1% [−30.3, −4.9] / +11.7% [+0.2, +23.5] |
| NCAAF primary overs, holdout, excess | −7.7 pts | −7.7 [−14.1, −0.9] (275 / 73 g) |

(Two more NFL rows here; the intervals differ only by the bootstrap seed.)

## 2. The decomposition: lean or selection?

For each primary two-sided row, X = the OVER side's excess on that row's own line (selection-free: the main line is
chosen by books quoting, not by side), and s = +1 for a chosen over, −1 for a chosen under. The chosen side's excess
E[sX] = E[s]·E[X] (side mix × the fair's lean on the same lines) + the selection term (< 0: the chosen side loses more
than its fair says, beyond the lean).

| | chosen side | over-lean, same lines | mix term | **selection** | n |
|---|---|---|---|---|---|
| NFL fit | −1.1 [−3.9, +1.9] | −2.7 [−5.8, +0.6] | −0.0 | −1.0 [−3.9, +1.9] | 1,363 / 58 g |
| **NFL holdout** | **−4.8 [−8.4, −1.6]** | −2.7 [−7.3, +2.3] | −0.2 | **−4.6 [−8.2, −1.4]** | 797 / 30 g |
| — side chosen by the sim (rules v2) | −5.1 [−10.3, −0.2] | −1.8 [−7.2, +3.6] | | −4.9 [−9.9, −0.1] | 509 / 30 g |
| — side chosen by EV | −4.3 [−11.1, +1.8] | −4.3 [−10.3, +2.0] | | −4.4 [−10.8, +1.6] | 288 / 30 g |
| NCAAF fit | +2.3 [−0.4, +5.2] | +1.4 [−1.6, +4.3] | −0.1 | +2.3 [−0.4, +5.2] | 1,301 / 169 g |
| **NCAAF holdout** | +0.6 [−3.5, +4.9] | **−8.4 [−13.2, −3.2]** | −0.1 | +0.7 [−3.4, +4.7] | 546 / 85 g |
| NCAAF forward | −1.5 [−6.5, +4.4] | −2.0 [−7.7, +4.1] | +0.0 | −1.5 [−6.4, +4.4] | 261 / 46 g |
| NCAAF holdout + forward | −0.1 [−3.3, +3.2] | −6.3 [−10.3, −2.3] | −0.0 | −0.0 [−3.2, +3.3] | 807 / 131 g |

- **NFL: mostly NOT a fair problem.** Of the −4.8 pts since 11-13, −4.6 [−8.2, −1.4] is the side choice. The fair's own
  over-lean on the same lines is −2.7 [−7.3, +2.3], within noise. The side choice was harmless before 11-13 (−1.0
  [−3.9, +1.9], EV rule only). Since rules v2 put the sim's side first, the sim-chosen rows lose −4.9 [−9.9, −0.1]
  beyond the lean, and the EV-chosen rows −4.4 [−10.8, +1.6]. This revises the 11-27 reading's "a FAIR problem, not a
  section problem" for NFL: the loss is in which side the sheet picks.
- **The NFL fair does lean slightly over across the season:** every graded two-sided over row, 10-15..11-27, −3.4
  [−6.7, −0.1] (3,722 rows / 89 games), borderline. Sundays −2.0 [−5.1, +1.2] (72 g); other days −6.1 [−13.0, +1.0]
  (17 g).
- **NCAAF: a real over-lean, which the picks do not pay for.** Since 11-13 overs trail their fair by −8.4 [−13.2,
  −3.2] on the primary lines (−10.1 [−15.9, −4.4] on all 415 graded over rows). The sheets choose overs and unders
  about equally (275 / 271), so it costs the over picks and pays the under picks, and the chosen side nets +0.6. The
  selection term is ~0 in every window.

## 3. Where the NCAAF lean lives: midweek games, in the holdout

Selection-free over excess, every graded two-sided over row:

| NCAAF | Saturday | other days |
|---|---|---|
| fit | +3.6 [−1.4, +8.5] (376 / 118 g) | +1.8 [−2.5, +6.2] (809 / 47 g) |
| holdout | −3.9 [−12.4, +4.3] (141 / 59 g) | **−13.3 [−20.6, −5.5] (274 / 19 g)** |
| forward | +7.3 [−6.6, +20.3] (80 / 26 g) | −8.4 [−20.6, +4.7] (102 / 12 g) |
| holdout + forward | +0.1 [−7.3, +7.6] (221 / 85 g) | **−12.0 [−18.1, −5.5] (376 / 31 g)** |

By weekday over all windows, Wednesday is the deepest: −16.0 [−22.8, −8.0] (167 rows / 11 games). The lean rests on
about 31 midweek games over 9 dates in late November, and is absent from Saturday slates and from the fit window's
midweek games. A cause (late-season weather on small midweek slates, or a thinner book market on those slates) is
NOT tested here.

## 4. What this means for `fair-price-v2`, and what is not decided

- **No fair-method change is indicated.** NFL's loss is the side choice, and NCAAF's lean is narrow (31 games), recent
  and not in the fit window. A power or Shin devig would not remove a one-directional over-lean in any case. The fair
  is two-sided and sums to 1, so the lean is the books' own.
- A midweek NCAAF over adjustment is a candidate only under a pre-registered forward test. The regular season ends
  with the early-December conference championships, then bowls, so the next fair test is next season's November
  midweek slates. Nothing is registered.
- **Routed, not acted on here:**
  - The NFL side choice, the section rule that puts the sim's side first (rules v2, cheat-sheets area), and its
    sim-chosen rows (NFL prop sim, football area), go to the cheat-sheets and football owners as leads.
  - This agrees with the 11-27 file's section 11, where the Sim vs the line forward verdict FAILED.
- **Not checked:** whether any live or paper order prices NFL / NCAAF props off this fair. The cheat sheets are
  display-only. Nothing was loaded, switched or changed.

## 5. Addendum 2026-11-29 5:35 PM CST: the orders that price football props off this fair (user "Yes, check it")

- **The same fair.** The sheet's `check.p_market` is the Layer 2 board row's `quote.fair_probability`
  (`cheat_sheets.py:264`). An order derives its fair from that row's `ev_pct`:
  `fair = (ev_pct/100 + 1)/(profit + 1)`, in `portfolio_commit.py` (~line 765).
- **Source.** The execution ledger, read-only:
  - the disk archive shards `orders_2026-10.jsonl` and `orders_2026-11.jsonl`
    (`~/syndicate-prod/data/reports/intelligence/execution_ledger_archive/`), streamed line by line;
  - the keyvalue document, 3,000 rows dated 08-06..11-30, through the repo's own `read_json_file`.

  The last copy per `_order_identity` is kept, and the document wins. The script is `C:\tmp\fpv2_overlean\orders_football_props.py`
  (`679361a36b834347`), with output `orders_fp_out.txt` (`4f5183f1d2c86f9b`).
- **How fair and excess are computed.** Each order's fair is `(1 + ev_pct/100)/decimal(requested_price)`, which
  ignores fees, so it is approximate. Excess = the underlying outcome (won = 1, lost = 0) minus that fair. The 95%
  intervals are a bootstrap over GAMES (`event_id`).

| population | side | orders (settled) / games | excess, pts | money |
|---|---|---|---|---|
| **LIVE, Kalshi, NFL Receptions + Passing TDs, 10-20..11-29** | over | 66 (66) / 38 | **−13.4 [−25.8, −0.4]** | $93.94 staked, P&L −$35.80, fees $2.45 |
| | under | 35 (31) / 24 | +1.1 [−14.5, +16.8] | $56.91 staked, P&L +$15.83, fees $1.45 |
| PAPER, NFL props, 10-02..11-30 | over | 3,223 (3,036) / 125 | **−4.8 [−8.4, −1.1]** | paper P&L −$243.89 on $7,928 |
| | under | 1,890 (1,779) / 122 | **+4.5 [+0.8, +8.3]** | paper P&L +$728.30 on $5,283 |
| — paper Kalshi ladder only | over / under | 1,418 / 668 | −7.0 [−11.2, −2.8] / +4.8 [−0.8, +10.4] | |
| — paper, by window | over | fit 1,721 / 99 g; holdout 1,315 / 37 g | −4.5 [−8.7, +0.0]; −5.3 [−11.1, +0.9] | |
| PAPER, NCAAF props (no live) | over / under | 71 / 50 g; 106 / 69 g | +2.7 [−11.5, +16.5] / −12.6 [−24.4, +0.6] | |

- **Live NFL props are real but tiny.** Since 10-20 there have been 101 live orders, all on Kalshi and all
  `side_picked_by: price_shopping` (market-fair rows, no model), 66 of them overs. In total: $150.85 staked, settled
  P&L −$19.97.
- Some live rows that `lost` carry a positive P&L. Those positions were exited before settlement: the outcome is the
  event's and the P&L is the trade's. The money is the trade P&L.
- **There are no live NCAAF prop orders**, and the paper NCAAF props show no over-lean.
- **In the executor's own NFL prop population, the fair leans over beyond noise.** Paper overs trail their fair by
  4.8 pts and unders beat theirs by 4.5. Opposite signs are a DIRECTIONAL lean, not a winner's curse, which would make
  both sides negative. The lean is about the same in both windows, and largest on Kalshi ladder overs.
  - This matches the cheat sheets' selection-free NFL over-lean, −3.4 [−6.7, −0.1] (section 2). These are not
    independent readings: they share the games and the fair.
- **What it means for money.** The executor buys an NFL over when Kalshi's Yes price looks cheap against a fair that
  over-states overs. The live overs lost 13.4 pts against that fair.
  - The stakes are canary-sized, so this is a reading about the fair, not about money.
  - Nothing was changed. Any fix (an over-side correction to the NFL prop fair, each line still its own decision) is
    a betting change: it needs a pre-registered test and the user's yes, and it loads only in a window (next 12-22,
    2-7 AM CST).

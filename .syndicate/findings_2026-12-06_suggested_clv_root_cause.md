# Why Suggested picks lose to the close (2026-12-06, lane syndicate-decision-engine)

Read-only. Inputs: the fleet's `decision_policy_paper/{bets.jsonl,grades.json}` (copied 2026-12-06 ~11:30 AM CST)
and the Portfolio Watch reading `20261206T170402Z/live_all.json` (2,835 orders, 2,544 settled positions), CLV via
`scripts/live_book_edge_readout.py` (fee-net, same-book, SE clustered by event). Scripts: `C:\tmp\de_clv\{slice,decomp,live_slice}.py`.

## 1. The -7% is the paper comparator C0, not the money book

C0 `suggested_2pct` books EVERY Suggested pick at the venue's ask, whatever the venue's own EV. 2,368 sharp-graded
bets / 873 games, CLV vs Pinnacle close -7.05% [-7.39, -6.70]. Decomposed in probability points (mean per bet):

| term | pp |
|---|---|
| model p minus sharp close (model optimism) | +0.66 |
| model p minus venue ask (the venue is dearer than our fair) | -1.70 |
| venue fee | +1.62 |
| close minus all-in cost | **-3.97** |

So about 43% of the loss is the venue price, 41% the fee, 17% the model. Suggested is chosen at the BEST book
(2%+ EV there) and then bought at Kalshi/Polymarket, where the same side is usually negative EV before the fee.
By venue-net-EV band, CLV is -21.2% below -10, -7.7% in [-10,-5), -4.8% in [-5,-2), -3.2% in [-2,0),
and still negative when the venue EV is positive: -2.7% in [0,2), -2.5% in [2,5) (n 73 / 51). C0 by sport:
NHL -9.0, soccer -7.1, NBA -6.0, NFL -5.5, NCAAF -3.3 (all props except soccer/NCAAF game lines).

## 2. What live money actually does

Execution already refuses most of those (venue EV after fee, fair-noise). Settled live positions since 11-06:
1,291 positions; 541 carry a same-book closing mark (371 events). Fee-net CLV **-0.73 pp [-1.20, -0.26]**, gross
**+1.04 pp**: the picks beat the close before the fee and lose after it. Dollar ROI -1.7%.
In play (500 positions, all time) has no closing mark at all, so it is graded on ROI only: -4.25% [-12.0, +3.5].

EV band (pregame, since 11-06): predicted +4.16% in [2,5) vs realised -4.11% (894 bets): the claimed EV in that band
is overstated, which is what paper P1 `ev_lb` exists to test.

## 3. Cells (pregame, since 11-06; fee-net same-book CLV, 95% CI over events; min 20 CLV bets)

Beat the close (lower bound > 0):
- `nhl|ASSISTS` +2.78 [+0.69, +4.88], 85 bets / 60 events, ROI +2.6%
- `nhl` props overall +1.41 [+0.13, +2.68]

Lose to the close (upper bound < 0), candidates to stop feeding money:
- `ncaab|totals` -2.65 [-3.37, -1.94], 84 / 64, ROI -10.5%
- `nfl|Receptions` -2.23 [-3.42, -1.04], 70 / 36, ROI -14.7%
- `soccer|totals` -2.18 [-3.55, -0.82], 28 / 23
- `ncaab|h2h` -1.85 [-3.17, -0.53], 30 / 24
- `nhl|GOALS` -0.85 [-1.33, -0.37], 32 / 27, ROI -18.9% (the tuner's pooled read also says raise)
- venue: `polymarket` pregame -2.00 [-2.45, -1.55], 131 / 118 (`kalshi` -0.32 [-0.90, +0.26])

Unclear (CI spans 0): `ncaaf|spreads` +0.36, `ncaaf|totals` +0.58, `ncaab|spreads` -0.68, `nhl|POINTS` -0.72.
In play: no cell is proven either way except `ncaaf` in play, ROI -19.9% [-38.8, -1.1], 78 bets / 48 events,
and `nhl|h2h` in play, ROI +27.8% [+2.2, +53.4], 31 bets (ROI only; small).

## 4. Proposed fix (default off)

The machinery exists: `min_ev_tuner` (cells = venue x sport x market x season phase, shadow mode on the fleet, 99
cells all `hold`). It only moves a cut when the MARGINAL EV band is significant, so it has never moved. Add a
second, whole-cell rule behind its own switch, `SYNDICATE_MIN_EV_TUNER_CELL_CLV=shadow|apply` (default off):

- a cell whose event-clustered fee-net same-book CLV has an upper 95% bound below 0, over at least 30 CLV events,
  gets the tuner's ceiling cut (6% EV after fee): a stricter bar, never a closed door, so it respects the
  "every line is its own entity, no global throw-outs" decision;
- a cell whose lower bound is above 0 keeps the base cut; everything else is unchanged;
- in-play cells have no closing mark, so they are untouched until an in-play reference exists (the #162 `ca`/`ba`
  consensus clock is the candidate).

Shadow first: it logs which rows it would have refused, and the next read compares their CLV with the kept rows.
It is a betting change in `apply`, so it loads only in a window with Amyn's LOAD YES.

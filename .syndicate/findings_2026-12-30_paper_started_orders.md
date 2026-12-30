# Paper orders placed after the game's start (2026-12-30)

Source: execution-ledger archive Oct to 12-30, graded paper orders, de-duplicated by idempotency key (122,721).
"Started" = submitted at or after the order's own `commence_time`. Flat ROI = P&L / stake.

| sport | graded | started share | ROI all | ROI without started | started, pregame view |
|---|---|---|---|---|---|
| nba | 49,990 | 26.9% | +1.01% | +1.24% | 6,795 at +1.5% |
| ncaaf | 24,300 | 15.1% | -4.13% | -3.2% | 2,604 at -8.73% |
| nfl | 14,861 | 22.2% | +0.05% | +0.28% | 233 at -9.2% |
| ncaab | 13,378 | 28.5% | +0.61% | -0.86% | 3,730 at +2.15% |
| nhl | 9,760 | 2.5% | -0.72% | -0.6% | 244 at -4.8% |
| soccer | 7,271 | 13.4% | +3.03% | +0.03% | 924 at +10.9% |
| mlb | 1,545 | 13.9% | -7.95% | -4.82% | 65 at -15.9% |
| wncaab | 802 | 25.2% | +3.19% | +2.01% | 202 at +6.2% |
| wnba | 814 | 5.2% | -22.24% | -25.71% | 6 |

NCAAF started + pregame view: -8.73% (game-clustered 95% interval -18.7 to +1.0, 443 games). Model-edge basis, model agrees: 459 orders at -19.3%; disagrees: 345 at +9.7%.

**Do not quote men's college basketball or soccer paper profit as evidence for anything** until the split below is the default read: the started orders carry the whole ncaab and soccer result (ncaab +0.61% becomes -0.86% without them; soccer +3.03% becomes +0.03%).

## What this PR does
- `order_timing.timing_of` classes every order `pregame` / `live` (started on a `live_*` model view) / `mixed` (started on a pregame view or no view).
- `paper_settlement.write_paper_all_time` adds `by_timing` (per sport and class) beside the pooled `summary`. Additive, reporting only, on by default.
- `live_cell_gate`: `SYNDICATE_LIVE_CELL_GATE_TWIN_LIVE_ONLY` (default OFF) drops `mixed` in-game paper-twin orders from the twin record. BETTING CHANGE: on the 01-05 list, needs Amyn's own yes in the window.

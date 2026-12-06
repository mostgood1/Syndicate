# Venue rung replays: college and football model-only rungs vs Polymarket (2026-12-06)

Lane portfolio-monitor. Read-only replays on the fleet (nice 19), using the stored Polymarket slate, the
fleet board, and the code on branch `pm-rung-admission` (switch `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES`,
default off). Scripts: `C:\tmp\pm_deposit\rungreplay.py`, `fbrungs.py`, `ncaaftot.py`.

## College (ncaab/wncaab), rows like `add_college_rung_rows`
Synthesised from the 154 main college spread/total shortlist rows, at every half point within 16 of the
main line, per side: 3,584 rows. With `SYNDICATE_POLYMARKET_SIGNED_SPREAD_LEAGUES=ncaab,wncaab`:
- off: 0 matched (3,584 `alt_line_league_not_measured`).
- `ncaab,wncaab`: 1,106 matched (ncaab totals 684, spreads 310; wncaab totals 92, spreads 20). The join's own
  ladder guard refused 411 rungs on non-monotone thin ladders.
- Ladder sanity on the survivors: 1 adjacent pair of 1,028 breaks monotonicity by more than 5 pp.
- **2026-12-06 PASS (college alt-row admission: join orientation and ladder sanity).**

## Football, `~/syndicate-prod/data/<sport>_source/model_rungs/` (PR 176 output)
NFL 12-06, 28,428 rows: 11,446 game rungs (full plus h1/h2/q1-q4) and 16,982 prop rungs.
`SYNDICATE_POLYMARKET_PROP_LEAGUES=nba,nhl,nfl` was set in both arms.

| arm | matched | game rungs | prop rungs |
|---|---|---|---|
| `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES` absent | 2,772 | 0 | 2,772 |
| `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES=nfl` | 4,218 | 874 spreads, 572 totals | 2,772 |

The 2,772 prop rungs, for comparison, against 307 from the board's own NFL props. Segment rungs
(h1/h2/q1-q4) refuse `board_row_is_a_segment_bet` by design.

Model vs venue, |model_prob - venue prob| on matched rows:

| kind | n | median | p90 | share > 0.15 |
|---|---|---|---|---|
| spreads | 874 | 0.073 | 0.232 | 21.9% |
| totals | 572 | 0.080 | 0.247 | 30.2% |
| props | 2,772 | 0.075 | 0.213 | 22.3% |

Spread gaps match the totals', so the signed-spread orientation holds. A flipped side would show gaps near 1 - 2p.

NCAAF 12-12, 1,022 rows, with `ncaaf` admitted: 98 matched.
- Spreads, 82: median 0.078, p90 0.122.
- Totals, 16, all Navy @ Army: median gap 0.64. The JOIN is consistent: the venue's under probability rises
  0.56 -> 0.99 as the line goes 38.5 -> 69.5. The MODEL puts P(under 38.5) at 0.02, which is a total about 25
  points above the market. It is a model-level miss, the uncompressed/unanchored sim the owner flagged, and
  not a pairing defect.

- **2026-12-06 PASS (football alt-row admission, nfl/ncaaf: join orientation).**
- **NOT a pass for using model_prob as an edge.** 22-30% of matched NFL rungs disagree with the venue by more
  than 15 pp. NCAAF totals are off by about 25 points on Army-Navy. These rows are for matching and display
  until football anchors them to the main line, as CBB does, and withholds the edge.

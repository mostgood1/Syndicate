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

## 2026-12-06 18:25Z: anchored football rows (PR 176, d3f6eacb5) against Polymarket

File: `~/syndicate-prod/data/nfl_source/model_rungs/2026-12-06.anchored.json`, 9,997 rows (19,994 side rows).
Spread rows read as home at -line with `model_prob_over`, away at +line with 1 - p. Slate fetched 18:25:04Z.
Script: `C:\tmp\pm_deposit\fbanch.py <date> <sport>` (fleet venv, nice 19).

- Matches, `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES` off -> `nfl`: 1,874 -> 2,714. That is 470 spreads_alt and
  370 totals_alt (full game), and 1,874 props in both arms. Segment rungs refuse (`board_row_is_a_segment_bet`, 3,686).
  The venue ladder guard refused 47 (`ladder_not_monotonic`).
- Agreement |anchored p - venue p| on the 5 of 12 games NOT YET STARTED at the slate read:
  - spreads n 216: median 0.034, p90 0.079, 0% over 15 pp.
  - totals n 190: median 0.018, p90 0.046, 0% over 15 pp.
  - props n 745: median 0.027, p90 0.083, 1.9% over 15 pp.
- The 7 games already started (1 PM ET kickoffs) compare a pregame ladder against in-play venue prices: medians
  0.065-0.081. That is not a model defect. The board adds no rungs for a started game (`_started`).
- Versus the raw rows (22-30% over 15 pp), anchoring removed the disagreement. The edge stays withheld by design.
- **2026-12-06 18:25Z AE REPLAY PASS (anchored football rungs, nfl: SYNDICATE_FOOTBALL_RUNG_ROWS=on plus
  SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES adding nfl).** Football's relay called this item AD. NCAAF was not replayed:
  there is no anchored NCAAF file for today. Add ncaaf only after its own replay.

## 2026-12-06 ~19:45Z: Kalshi NBA half/quarter lines, team totals, LA city initials (branch portfolio-monitor/kalshi-nba-segments)

Fleet Kalshi state at the replay: 4,124 NBA markets. Board: the 12-06 layer2 shortlist, 1,186 NBA rows. Script:
`C:\tmp\pm_deposit\knba2.py <date>`. The Polymarket join was not touched.

- **OFF** (all three envs absent): 246 matches, all full-game. 1,148 half and quarter totals and spreads refused
  `segment_has_no_matching_series`, because those series were never listed in `_SERIES_SEGMENT`. 137 refused
  `team_side_unresolved` ("Los Angeles L/C"). 420 team totals refused `recognised_but_no_board_market`.
  With the synthetic team rows added and the envs off, the result is identical (246), so off changes nothing.
- `SYNDICATE_KALSHI_NBA_SEGMENT_LINES=on`: 246 -> 389. These are 1H, 2H and quarter totals and spreads paired with
  the board's h1/h2/q* rows. The rest refuse `no_matching_board_row`: the board carries few segment lines.
  Ladders checked: 65, violating 0.
- `SYNDICATE_KALSHI_CITY_INITIAL_NAMES=on`: `team_side_unresolved` 137 -> 0 and KXNBASPREAD 83 -> 93.
- `SYNDICATE_KALSHI_TEAM_TOTALS=on`: matched against synthetic `team_totals` rows in basketball's shape, both
  clubs at every half point. That gave 838 matches (KXNBATEAMTOTAL 530, KXNBA1HTEAMTOTAL 308) and 0 matches
  priced on the other club's row. The first run read "1st Half: Over ..." as a team, which caused 617 refusals;
  that is fixed and pinned by a test. Real matches need basketball's board rows, so re-replay once they exist.
- Every one of these is a betting change (new Kalshi rows can be priced and ordered), so they need a window and
  LOAD YES. They are refresh-worker env only.

## 2026-12-06 ~20:15Z: NBA team-total rows priced by basketball's f639a2a84, against Kalshi

Script: `C:\tmp\pm_deposit\ttreplay.py <date>`. Inputs: the fleet NBA book grid (6,000 rows, 7 pregame games with
main lines) and `nba_team_total_rows.add_team_total_rows` with `SYNDICATE_NBA_TEAM_TOTAL_PRICE=on`.

- 658 rows were added, all priced, 0 unpriced. That is both clubs, every half point within ±2.5 sd, inside a 2-98%
  band.
- With `SYNDICATE_KALSHI_TEAM_TOTALS=on`, 420 Kalshi team-total markets gave 532 matches. That is all 266
  full-game markets, both sides. The 154 refusals are all KXNBA1HTEAMTOTAL: no h1 rows are built.
- Model against Kalshi's no-vig mid, over legs, n 266: median |gap| 0.009, p90 0.023, 0% over 15 pp. Inside the
  venue's 20-80% band (n 140): median 0.009, mean signed +0.002, and the worst club averages +0.022 (OKC).
  Kalshi's median overround is 0.02.
- So Kalshi prices team totals the way the books' total and spread imply. This is an agreement result, not an
  edge, and the rows publish no edge.
- **Not yet wired:** the display fan-in (`venue_quote_adapters` / `venue_quote_fanin`). That path keys Kalshi
  team totals as a player-shaped key on the city ("phoenix"), which no board row offers, so no Kalshi price is
  painted on these rows yet. It fails safe: no row gets the wrong club's price. That is the next step.
- **~20:40Z: display fan-in wired** (`venue_quote_adapters` + `venue_quote_fanin`, under `SYNDICATE_KALSHI_TEAM_TOTALS`).
  A Kalshi team total is keyed `team_totals|<over|under>@<home|away>|<line>|<game>`, with the club placed against
  the ticker's game. There is no club-blind key on either half.
  Fleet replay (`C:\tmp\pm_deposit\ttdisplay.py`):
  - Off: 0 quotes, 0 painted.
  - On: 840 quotes, 532 of 1,316 row sides painted with Kalshi's price. Painted contract's club vs row's club:
    0 mismatches.
  - Kalshi ask minus model: median +1.4 pp, p10 -0.4, p90 +3.0. That is the spread plus the fee, not an edge.
  - Venue-quote suites: 98 passed, and the same 3 NCAAF registry-data failures appear on clean main.

## 2026-12-06 22:40Z: NHL period lines, the Kalshi period guard, NCAAF rungs, prop census (lane portfolio-monitor)

Read-only replays on the fleet at nice 19, code = origin/main + this branch. Scripts in `C:\tmp\pm_deposit\`
(nhlperreplay.py, guardlive.py, fbanch.py, propcensus.py, runcensus*.sh, socmatch.py).

### NHL period lines (switches `SYNDICATE_KALSHI_NHL_PERIOD_LINES`, `SYNDICATE_POLYMARKET_NHL_PERIOD_LINES`; absent = off)
- Board period rows arrive with batch item Y, so the replay uses synthetic p1-p3 rows for tonight's 6 games: totals at
  0.5-4.5 and both orientations of spreads at 1.5/2.5. It also includes full-game totals at 2.5-4.5.
- Off: Kalshi 0 period matches; Polymarket 34 (all full-game totals, unchanged).
- On: Kalshi 177 (109 totals, 68 spreads across KXNHL1P/2P/3P TOTAL and SPREAD); Polymarket +192 period matches
  (p1 60, p2 60, p3 72).
- Cross-venue agreement on the 162 rows both venues price: median |Kalshi - Polymarket| 0.02, p90 0.04, 0 over 15 pp.
- Period winners (KXNHL1P, Polymarket `atc-...-p1-<club>`) stay refused. Both venues make a tied period lose for each
  club, while the board's period h2h refunds the tie, so they are different bets.
- **2026-12-06 NHL PERIOD REPLAY PASS (orientation + cross-venue agreement; synthetic rows, item Y not loaded).**

### Kalshi NHL period guard (unconditional)
- KXNHL1P/2P/3PTOTAL were classified as FULL game: `_SEGMENT_MARKER_RE` had no hockey-period marker.
- With the old regex, 42 period-total contracts paired with full-game totals rows at 2.5-4.5. Those lines are what
  item AH's NHL alt rung rows add. With `(?<=NHL)[1-3]P` the count is 0.
- Today's real NHL join input (566 rows, shortlist + grid game lines) is unaffected: 282 matches before and after,
  0 differences. AH must not load without this commit on main.

### NCAAF rungs vs Polymarket (football's 2026-12-12 anchored file, Army-Navy, 33 rows)
- Alt-line leagues absent: 0 matches. With `ncaaf`: 36 (22 spreads_alt, 14 totals_alt). This reproduces football's
  count.
- Raw gap: spreads median 0.069, p90 0.102, 1 row over 15 pp; totals median 0.078, p90 0.102, 0 over 15 pp.
- Polymarket's paired sides sum to a median of 1.14. After removing that overround: spreads median 0.038,
  p90 0.079; totals median 0.050, p90 0.076; 0% over 15 pp.
- **2026-12-06 AE NCAAF REPLAY PASS (ncaaf may join AE's alt-line leagues; one game, effective from 12-12).**

### Prop census, 12-06, venue listed vs matched (today's markets; vs full book grid / vs layer-2 shortlist)

| sport | Kalshi listed | matched grid / shortlist | Polymarket listed | matched grid / shortlist | main reason |
|---|---|---|---|---|---|
| NBA | 1,580 | 523 / 80 | 2,636 | 553 / 88 | rung_miss: the board has one book line per player, the venues list ladders |
| NHL | 862 | 597 / 311 | 731 | 353 / 234 | player_not_listed (211 goals); saves are per club, not per goalie |
| NFL | 358 | 90 / 56 | 1,875 | 277 / 103 | rung_miss + fixture_miss (football owner's rungs) |
| Soccer | 0 | n/a | 519 | 0 / 0 | no soccer prop family mapped (fixed below, default-off) |
| NCAAB | 0 | n/a | 84 | 0 | only race-to-N team contracts; no board props |
| NCAAF, WNBA | 0 | n/a | 0 | n/a | none listed today |

- The shortlist (the order path) carries far fewer players than the grid. On NBA it is 384 prop rows of 2,420, so
  orders reach ~15% of what the rail can show.
- The book grid is TRUNCATED at 6,000 rows: soccer drops 3,506 of 9,506 rows (37%) and NBA drops 399 of 6,399.
  Props are cut first, so the rail hides them. This is a board-owner item.
- Join-side fixes, default-off:
  - `SYNDICATE_POLYMARKET_NBA_DD_TD`: double-double / triple-double (`dd-<player>`, no `gte`). NBA Polymarket matches
    553 -> 628 (+59 dd).
  - `SYNDICATE_POLYMARKET_SOCCER_PROPS`: `g-<p>-gte1` = anytime goalscorer, `a-<p>-gte<N>` = assists, `fgs-<p>` = first
    goalscorer. The venue's competition-code token prefix (`seaakoada`, `lg1amigou`) is stripped.
  - Soccer replay: 0 -> 8 on 12-06 (late, most markets settled) and 0 -> 5 on 12-07 (only 15 listed so far).
    The players are right, and prices agree with the book, e.g. Akor Adams 0.36 vs +180 and Lauriente 0.25 vs +300.
  - Both switches are read on refresh-worker (the join) AND live-odds-worker (the order decoder).
  - Both are betting changes when on (new prop orders), so they wait for a window and LOAD YES.

## 2026-12-06 23:00Z: NBA prop ladder rung rows vs Kalshi and Polymarket (basketball's ask; lane portfolio-monitor)

Script: `C:\tmp\pm_deposit\nbarung.py`, read-only, nice 19. Code: origin/main with ef84d1985 (`nba_prop_rung_rows`) and
c0654e410 (hook). Inputs: the 12-06 NBA book grid artifact (6,000 of 6,018 rows), plus rungs added in-process with
`add_nba_prop_rung_rows`.

- **Rungs added:** 1,418 (pts 276, PRA 371, reb 256, threes 221, ast 153, stl 99, blk 42). 153 were refused as started.
  This is below basketball's ~3,800 because the run came at 22:59Z, after the early tip-offs.
- **Kalshi** (1,500 NBA prop markets): 444 -> 1,134 matched.
  - Per stat: threes 86 -> 269, reb 104 -> 269, pts 107 -> 251, ast 73 -> 195, stl 53 -> 107, blk 21 -> 43.
  - `no_matching_board_row` 1,056 -> 366.
- **Polymarket** (2,313): 456 -> 1,553 matched.
  - Per stat: pts 103 -> 328, reb 99 -> 325, PRA 60 -> 288, threes 80 -> 284, ast 69 -> 210, stl 32 -> 84, blk 13 -> 34.
- **Gap from the anchored P(over) to the venue mid, NEW rung matches only, all pregame:**
  - Kalshi mid = (yes ask + 1 - no ask) / 2: n 649, median 0.027, p90 0.072, 0.5% over 15 pp.
  - Polymarket no-vig mid: n 1,097, median 0.026, p90 0.070, 0.5% over 15 pp.
  - By stat, both venues: median 0.016-0.042 and p90 0.045-0.086 for threes, ast, stl, pts, reb and PRA.
  - **Blocks are the weak stat:** median 0.066 / 0.077 and p90 0.124 / 0.126 on 21 rows each.
- **Over/under flips** (model and venue on opposite sides of 0.5, gap > 5 pp): **0**.
- **2026-12-06 NBA PROP RUNG REPLAY PASS** (matching and display). **AK REPLAY PASS** (window item AK, SYNDICATE_NBA_PROP_RUNG_ROWS). The edge stays withheld and the rows stay refused for
  betting, per the module's contract. Blocks should be watched, or left out, if anything ever prices off these rows.

## 2026-12-06 23:08Z: NHL club saves, Polymarket `saves-<club>` vs `team_total_saves` (NHL owner's lead; lane portfolio-monitor)

Switch `SYNDICATE_POLYMARKET_NHL_CLUB_SAVES` (absent = off). The venue's club token must be one of the slug's own two
clubs, and the board row's `team` must be its own home or away club. Both sides resolve to `club:home` / `club:away`, so
no name matching is guessed.

Replay: `C:\tmp\pm_deposit\savesreplay.py`. It uses the 12-06 NHL grid plus `add_nhl_prop_rung_rows`, giving 247 club
saves rows for 8 clubs (110 rows refused as started). The venue lists 55 saves markets.

- **Off:** 0 matched.
- **On:** 62 sides on 33 of the 55 contracts. The rest: 20 are quoted one-sided (`outcomes_count_mismatch`) and 4 were
  refused `ladder_not_monotonic`.
- **Each club pairs only with its own contract,** tested both ways.
- **Gap |model P(over) - venue no-vig mid|,** all pregame: n 33, median 0.015, p90 0.137, 3% over 15 pp. The signed
  median is -0.005.
- **Flips:** 2, both with the model under the venue: BUF 22+ 0.49 vs 0.60, and CHI 23+ 0.45 vs 0.60. That is the side
  the module names (a pulled starter's relief saves are not in the mean).
- **Verdict.** 2026-12-06 NHL CLUB SAVES JOIN PASS for matching and display. The tail is wider than the other prop
  families (p90 0.137 vs about 0.07). The edge stays withheld, and these rows stay refused for betting until the
  relief-goalie term is priced.

## 2026-12-06 23:20Z: Polymarket player-token variants (football PR 184 lead; lane portfolio-monitor)

Switch `SYNDICATE_POLYMARKET_PROP_TOKEN_VARIANTS` (absent = off). The venue uses two token forms we did not derive:
dotted initials take the text before the first dot (`C.J. Stroud` = `cstr`), and some names take a 4+3 form
(`Luke Schoonmaker` = `lukesch`).

A prop row that found no plain-token contract may take a variant's contract, but only when all three hold: the plain
token is absent from the fixture's contracts for that family; no other board player in the game derives the variant;
and exactly one contract carries it at the row's line. Rows that match today are unchanged.

Replay (`C:\tmp\pm_deposit\nfltok.py`, NFL book grid prop rows vs the slate):
- 12-06: 366 -> 389 sides (221 -> 234 contracts), 23 via a variant. All five sampled identities are correct:
  C.J. Stroud `cstr`, T.J. Hockenson `thoc`, Darren Waller `darrwal`, Chris Bell `chribel`, Jonathon Brooks `jonabro`.
- 12-07: 80 -> 81 sides (Luke Schoonmaker `lukesch`).

The large NFL misses are elsewhere: `fixture_miss` (12-06: 360 / 292 / 292 / 214 by family) and `rung_miss`. Football
owns both.

### 2026-12-06 23:19Z: club saves re-run with the relief-goalie term (`SYNDICATE_NHL_CLUB_SAVES_RELIEF`, main d5a8c78aa): the replay of record

Same slate snapshot (fetched 23:17:32Z), same join (`SYNDICATE_POLYMARKET_NHL_CLUB_SAVES` on), relief off vs on.

| relief | rows | contracts matched | median gap | p90 | >15 pp | signed median (model - venue) | flips |
|---|---|---|---|---|---|---|---|
| off | 247 | 33 of 55 | 0.016 | 0.137 | 3% | -0.007 | BUF 22+ (0.49 vs 0.58), CHI 23+ (0.45 vs 0.60) |
| on | 227 | 33 of 55 | 0.043 | 0.110 | 3% | +0.035 | CHI 23+ (0.49 vs 0.60), EDM 21+ (0.54 vs 0.48) |

- **Flips:** BUF 22+ closes. CHI 23+ narrows from 0.45 to 0.49 but still flips. A new flip opens on the other side, EDM 21+.
- **Tail:** p90 improves from 0.137 to 0.110.
- **Center:** the median gap more than doubles (0.016 to 0.043), and the bias goes from -0.007 to +0.035. On this slate
  the term overcorrects.
- **Verdict:** NHL CLUB SAVES JOIN PASS for matching and display, with relief on or off. Pricing with relief on is
  **NOT a pass**. The term moves the center past the venue on 33 contracts from one slate (8 clubs). The rows stay
  refused for betting, and the term needs a smaller weight or graded club-saves outcomes before it is used.

## 2026-12-06 23:30Z: drop one out-of-order prop rung, not the ladder (football MNF lead; lane portfolio-monitor)

Switch: `SYNDICATE_POLYMARKET_PROP_RUNG_DROP` (absent = off). It applies to player-prop ladders only, keyed by
player token and family. Game-line ladders still condemn the whole ladder, per the 2026-08-29 soccer rule.

What it keeps: the largest subset of rungs that is monotonic within the same 0.02 tolerance. When that would drop
more than a third of a ladder, or leave fewer than two rungs, the whole ladder is still condemned.

Replay script: `C:\tmp\pm_deposit\rungdrop.py`.
- **12-07 NFL** (MNF grid plus football's anchored `model_rungs/2026-12-07.anchored.json` props):
  - `ladder_not_monotonic` falls from 66 to 12, the 12 dropped rungs.
  - Matched sides rise from 306 to 360.
  - Restored: E. Wilson rush 14, Charbonnet rush 8 / attempts 2, and Kupp, Flournoy, J. Williams, Shaheed and Pickens
    at 6 each.
- **12-07 NFL** (book grid only): 80 = 80. **12-06 NBA**: 850 = 850. **12-06 NHL**: 807 = 807. No ladder on those
  inputs was out of order, so the switch changes nothing there.

## NBA first-half team totals (KXNBA1HTEAMTOTAL), 2026-12-07 ~10:20 AM CST

Coordinator relay 15:52Z: basketball's `team_total_price.price_h1_row` (acc7bd1d0) needed board rows. Built in
`nba_team_total_rows.py`: `segment="h1"` `team_totals` rows per club per half-point line, priced from each game's own
h1 main total and spread (first row with a usable fair, as `main_lines_from_grid` reads the full game), else the
full-game share. Same switches, both absent = off.

Replay (`C:\tmp\pm_deposit\h1tt.py 2026-12-07`, fleet NBA book grid and Kalshi catalogue, read-only, read ~16:15Z):

| | matched | of |
|---|---|---|
| KXNBA1HTEAMTOTAL, full rows only | 0 | 88 (`no_matching_board_row`) |
| KXNBA1HTEAMTOTAL, with h1 rows | 88 | 88 |
| KXNBATEAMTOTAL (full), same run | 152 | 152 |

All 88 priced from h1 lines (4 games carry h1 mains). |h1 price - Kalshi mid|: median 0.036, p90 0.063, 0 above
0.15; signed median +0.025 (the price sits over Kalshi). 3 side flips, all near a coin: NOP 56 (0.475 vs 0.530),
TOR 56 (0.519 vs 0.455), CHA 53 (0.519 vs 0.440). Market-implied: no edge is published and nothing is green
before a graded replay. Note the fit's test window ran 1-10 pp UNDER, the same direction as the +0.025 lean here.

## 2026-12-07 ~3:45 PM CST -- college slate seed rows replay (lane portfolio-monitor; read-only; betting change no)

`scripts/venue_gap_census.py` now sets `SYNDICATE_COLLEGE_SLATE_SEED_ROWS=on` and lists each unmatched Kalshi ticker with
`CENSUS_LIST_UNMATCHED=1`. Lists: `C:\tmp\pm_deposit\{ncaab_1207,ncaab_1208,wncaab_1208}_unmatched.txt`.

- **Seed rows as built at 65e1ee30e match NOTHING.** They carry `segment="full_game"`
  (`college_game_projections.py:343`); Kalshi's join accepts only `full` (`segment_has_no_matching_series`) and Polymarket's
  refuses `board_row_is_a_segment_bet`. 12-08: NCAAB Kalshi 0 of 552, WNCAAB 0 of 89, Polymarket 0 of 1,177 / 19.
- **With `"segment": "full"` (measured on an uncommitted local edit, reverted):** NCAAB Kalshi 495 of 552, WNCAAB 77 of
  89, Polymarket NCAAB 546 of 1,340, WNCAAB 15 of 19. Fix is college basketball's (file claimed by their lanes).
- **12-07 NCAAB's 28 misses:** 19 are two non-D1 games (Christendom at VMI 13, York College NY at Army 6); 4 spread tails
  (LAM38, SELA26, IND26, MCNS46) and 5 total tails (four at 170.5, INDIOWA 112.5) past the ladder.
- **12-08 NCAAB's 57 (with the fix):** 40 are one game, HOUALA (Houston-Alabama: no board row, not seeded); 6 GAME
  (WAGSJU, NEOMTTU, MVSUCONN, MEDEP, JKSTTEX, COOKUVA: one club each); 11 total/spread tails. WNCAAB 12: 4 GAME, 7 total
  tails at 144.5-154.5, 1 spread tail.

### 2026-12-07 ~4:10 PM CST -- HOUALA is an order mismatch, not a stale index (re-run on b66990d12)

- The 12-08 index and seed rows DO carry HOUALA (espn:401906764, Alabama at Houston, 23:30Z; 57 games seeded). Its 40
  Kalshi markets still refused `event_not_on_our_board` on b66990d12: Kalshi writes the game `HOUALA`, i.e. Houston away
  (PURWIS = Purdue at Wisconsin matches ESPN), and `match_event_blob` builds only AWAY+HOME outside soccer.
- Built `SYNDICATE_KALSHI_COLLEGE_EITHER_ORDER` (absent = off; ncaab/wncaab only) in `kalshi_catalogue._candidate_blobs`.
  Sides stay name-based (`kalshi_board_join._side_for_team` places a club by name against our game), so the order picks
  the game, never the side; two games that fit still refuse `ambiguous`. 4 tests + 85 neighbours pass.
- Measured on, 12-08: `event_not_on_our_board` 40 -> 0; HOUALA-ALA -> board away 0.17, HOUALA-HOU -> board home 0.83.
  Kalshi had by then delisted HOUALA's spreads and totals (listing 552 -> 419), so only the two GAME markets were readable.

## 2026-12-07 ~7:30 PM CST -- lead EXONERATED: home spread lines in `venue_odds_loop.all_game_line_rows` (read-only replay)

Hypothesis (from the 12-07 census): extras rows give a home spread side the GRID line (the away club's handicap), so they
pair Kalshi with the wrong bet. Replay `C:\tmp\pm_deposit\homespread*.py` (pure `join_kalshi_to_board`, shortlist +
`kalshi_join_rows`, `SYNDICATE_KALSHI_JOIN_ALL_GAME_LINES=1` as refresh-worker runs it) on 12-07 and 12-08:

- Negating home lines: 12-07 matched tickers 1,031 -> 1,021 (lost 9-10, gained 0); spread pairings 272 -> 290 (second
  sides of tickers already matched); 12-08 identical (shortlist already covers it).
- Lost example: `KXNBASPREAD-26DEC07CHATOR-CHA3` paired old to (home, 2.5, NO, 0.67). The join and every reader take a
  row's line as THAT SIDE's own handicap, so (home, 2.5) means Toronto +2.5 -- the correct NO of "Charlotte by over 2.5"
  -- and that bet exists on the grid (line -2.5). The row's origin is mislabelled, its key is not.
- Verdict: no mispricing, and the fix costs coverage. NOT BUILT. Betting change no.

## 2026-12-07 ~10:45 PM CST -- Polymarket game TOTALS rung drop (built default-off; read-only replay)

- 12-08 NCAAB: `ladder_not_monotonic` refused 1,500 attempts (63 of 86 totals ladders), each off by 2-8 points at a
  rung or two of a thin book (over+under asks ~1.2). The check condemned whole ladders.
- Built `SYNDICATE_POLYMARKET_GAME_TOTAL_RUNG_DROP` (absent = off): full-game `totals` ladders reuse the prop rung drop
  (`_monotonic_rung_keep`, at most a third of the rungs, else whole ladder still refused). Spreads, segment and
  team-total ladders unchanged. 4 tests (incl. a flipped ladder and a 2-rung contradiction still refused whole) + 234
  neighbours pass.
- Replay (`venue_gap_census.py`, CENSUS_TOTALS_GAP): NCAAB Polymarket matched 1,395-1,460 -> 1,971-1,975; ladder refusals
  1,500 -> 118. **Against Kalshi on the same rung: n 81 -> 386, median |gap| 0.01-0.02, p90 0.03, 0 side flips.**
  Against the board's fair (the college sim; known to run high on totals) median 0.075 -> 0.105, 18 rungs >0.25 apart
  -- the model's disagreement, not a pairing error, since Kalshi agrees.
- Betting change: yes when loaded (window item, needs LOAD YES).

## 2026-12-08 -- NBA second-half rows for Kalshi KXNBA2H* (portfolio-monitor), built default-off

- GAP: 12-08 census, Kalshi NBA 991 of 1,118 matched; 76 of the 127 unmatched were KXNBA2HSPREAD (38) + KXNBA2HTOTAL
  (38), all `segment_has_no_matching_series`. The board had no `h2` row (full, h1, q1-q4 only; no book we read quotes a
  pregame second half). Kalshi's rules: second-half markets include overtime, i.e. full game minus first half.
- BUILT: `syndicate/features/shared/nba_h2_rows.py`, switch `SYNDICATE_NBA_H2_ROWS` (absent = off), hook in
  `board_enrichment.py` after the NBA team-total rows (a 9-line hook in a file claimed by football-model-rungs /
  nhl-period-lines; same pattern as the team-total and prop-rung hooks). Mean = full-game market mean minus first-half
  (`team_total_price.h1_team_means`: h1 main lines, else full-game share); width = `live_projection.SD_TABLE` at
  progress 0.5 (total 12.3, margin 9.5). Market-implied: `edge_vs_market_pct` None with the reason. 8 tests.
- REPLAY (fleet data, 07:54Z 12-08, read-only, `scripts/venue_gap_census.py nba 2026-12-08`, new `CENSUS_H2_GAP`):
  off: 991 / 1,118 (identical to the baseline). on: 1,067 / 1,118, 180 rows (102 totals_alt, 78 spreads_alt) on 2
  games, every KXNBA2H market matched, 0 left. Sides: "Atlanta wins the 2nd half by over 10.5" -> board home, own line
  -10.5 (checked by hand).
- PRICE vs Kalshi (76 tickers, yes/no devigged per ticker): median |gap| 3.9 pp, p90 6.6, max 7.8. Middle band
  (ours 0.3-0.7) agrees within 1.3 pp; tails are 4-5 pp fatter on Kalshi (ours < 0.3: Kalshi +4.1 totals, +4.8
  spreads; ours > 0.7: Kalshi -4.6 totals). Either our width is narrow (the half-time sd does not carry the pregame
  pace uncertainty; same direction) or Kalshi's thin ladders carry a longshot lean. NOT FITTED: the h1-fit scripts
  were never committed, so the width is the table's. OWED before any green: grade the width against real second
  halves (ESPN h1 + final, closing full and h1 lines) once enough games settle. No edge is published, so nothing
  orders on these rows as built.
- betting change at load: yes (new rows reach the Kalshi join). Window item, needs LOAD YES.
- 2026-12-08 ~08:40Z WIDTHS ADOPTED from the basketball owner's fit (333 games, OT included): margin N(implied, 10.7),
  total 0.952 x N(implied - 1.1, 12.3) + 0.048 x N(implied + 21.3, 16.5). Re-replay: off 989 / 1,118 (props drifted 2
  since 07:54Z), on 1,065, all 76 KXNBA2H still matched (199 rows). Devigged gap to Kalshi: median 3.9 -> 2.3 pp, p90
  6.6 -> 4.7, max 7.8 -> 5.5. Kalshi tails still fatter (ours < 0.3: +3.2 totals, +2.4 spreads; ours > 0.7: -3.9
  totals); the fit says those tails are rich on Kalshi, not a width we miss. Still default-off, still no edge published.

## 2026-12-08 -- Kalshi NBA segment winners, three-way (portfolio-monitor), built default-off

- GAP: KXNBA1H/2H/1Q-4Q ('Boston wins the 1st half', 'Tie in the 1st half', '1st quarter tie'), 36 on 12-08, refused
  `recognised_but_no_board_market`. Kalshi rules: a tie is YES on the TIE contract and NO for both clubs, so this is a
  three-way. The board now carries book-quoted `h2h_3_way` at h1 and q1-q4 (sides home/away/Draw; not h2).
- BUILT: switch `SYNDICATE_KALSHI_NBA_SEGMENT_WINNERS` (absent = off). Catalogue reads the titles ONLY for KXNBA1H,
  KXNBA1Q, KXNBA2Q, KXNBA3Q into `h2h_3_way` at the series segment; the join's moneyline rules (club YES on its own
  contract, TIE on the draw row, other club refused) now cover `h2h_3_way`; `kalshi_orders._side_to_kalshi` maps
  home/away/draw on `h2h_3_way` to BUY YES only while on. Excluded: KXNBA2H (no board h2 three-way) and KXNBA4Q
  (Kalshi's q4 excludes OT; the books' q4 OT rules differ, so the board's q4 three-way is not known to be the same bet).
  8 tests: off refuses, on pairs three legs, never pairs the two-way `h2h`, full-game three-way refused on segment,
  quarter, 2H/4Q refused, spread title not read as winner, order side off/on.
- REPLAY 12-08 (fleet data, on): Kalshi NBA matched 1,067 -> 1,089 (+24, all four series on both games). Prices are the
  same bet: BOS@ATL h1 Kalshi BOS 0.56 / ATL 0.39 / TIE 0.05 vs board consensus -152 / +141 / +1795 (60 / 41 / 5%).
- Suite: all Kalshi test files, 9 failures, every one also failing on the base commit (date-dependent placeholder,
  college fan-in naming, Serie A control arm): not this change.
- GRADING GAP FOUND (not mine to fix: `bet_status_nba._OVERTIME_RULES`, basketball owner): a venue order's `book` is
  the venue (`venue_ledger_rebuild`) or the board row's book (`execute_portfolio`). Kalshi's 2nd half INCLUDES OT and
  its 4th quarter EXCLUDES it (rules text 12-08). With book=kalshi an h2/q4 order on an OT game refuses
  `nba_overtime_rule_unread:kalshi`; with a sportsbook book it is graded by that book's rule (DraftKings q4 includes OT,
  so a Kalshi q4 order would be graded wrong). Needs a `kalshi` entry (h2 True, q4 False) keyed off the venue.
- betting change at load: yes. Window item, needs LOAD YES.

## 2026-12-08 -- Polymarket NBA segment winners, three-way (portfolio-monitor), built default-off

- GAP: `atc-nba-<away>-<home>-<date>-{fh,sh,q1..q4}-{<club>,draw}`, one Yes/No binary per leg, typed
  SPORTS_MARKET_TYPE_PROP, 36 on 12-08, refused `market_type_not_a_game_line`.
- BUILT: switch `SYNDICATE_POLYMARKET_NBA_SEGMENT_WINNERS` (absent = off). Join: an NBA `atc` PROP slug with ONE
  segment token in fh/q1/q2/q3 is read as the moneyline family and indexed as `h2h_3_way@<segment>`; a board
  `h2h_3_way` row at h1/q1/q2/q3 looks up that bucket; legs by slug subject (soccer's three-way rule). sh/q4 excluded
  (no board h2 three-way; venue q4 overtime rule unread). Executor (`execute_portfolio._polymarket_resolve_market`):
  `h2h_3_way` takes the Yes/No subject branch only while on and only when the slug's one segment is the order's own;
  else named refusals `three_way_segment_orders_off` / `three_way_slug_segment_not_admitted` /
  `three_way_slug_segment_is_not_ours`. 8 tests (join off/on/quarter/two-way and full never/sh+q4 refused;
  executor off/on/other segment and subject).
- REPLAY 12-08 (fleet, on): Polymarket NBA matched 1,114 -> 1,138 (+24), every fh/q1/q2/q3 leg on both games,
  sides by hand (fh-bos -> away 0.58, fh-atl -> home 0.40, fh-draw -> Draw 0.05; board consensus 60/41/5%).
  Suites: all Polymarket test files + test_execute_portfolio, 1,000 passed.
- betting change at load: yes. Window item, needs LOAD YES.

## 2026-12-08 -- Kalshi NBA double-double / triple-double (portfolio-monitor), built default-off

- GAP: KXNBA2D 'Jalen Johnson: Double Double' (29) and KXNBA3D 'Stephon Castle: Triple Double' (9) on 12-08, all
  `unreadable_title`. Board carries book-quoted line-less `player_double_double` / `player_triple_double` rows (41,
  sides Yes/No; Polymarket twin `SYNDICATE_POLYMARKET_NBA_DD_TD`).
- BUILT: `SYNDICATE_KALSHI_NBA_DOUBLES` (absent = off). Catalogue reads the title only on its own series (2D ->
  double, 3D -> triple); `_board_key` indexes the line-less row at None only for those markets while on; board Yes ->
  Kalshi YES, No -> NO, each from its own quote. Orders: `_side_to_kalshi` already maps yes/no; the NBA grader already
  restates the count (#744). 4 tests.
- REPLAY 12-08 (on): Kalshi NBA matched 1,089 -> 1,126 (+37 of 38; one player with no board row). Off identical to
  baseline. Kalshi suite: the same 9 pre-existing failures, nothing new.
- betting change at load: yes. Window item, needs LOAD YES.

## 2026-12-08 11:54Z — Polymarket college + NHL team totals, NHL three-ways (lane portfolio-monitor; betting change no, default-off)

Asked by the coordinator for the college owner (d27f6ac09) and the NHL owner (ca9cdc659).
- `SYNDICATE_POLYMARKET_TEAM_TOTAL_LEAGUES` (comma list ncaab, wncaab, nhl; absent = off; NBA keeps its own switch).
  Keyed (event, team, line) exactly as NBA: the slug's club token picks home/away, the board row's `team` must be its
  own home_team/away_team. NHL slugs are `tt-<club>-<N>pt5`, typed PROP, Yes/No: Yes = over (every club's Yes falls as
  the line rises on 12-08, e.g. veg 0.5 0.99 .. 5.5 0.09).
- `SYNDICATE_POLYMARKET_NHL_THREE_WAY` (absent = off): `atc-nhl-...-reg-<club|draw>` -> board `h2h_3_way` segment full
  (regulation), `-p1/-p2/-p3-<club|draw>` -> that period. The executor's three-way gate now reads the slug's league
  (NBA switch for NBA, NHL switch for NHL); the NBA switch does not open NHL.
- Team-total ORDERS: none can arise (both owners' rows withhold edge), and `OrderRequest` carries no club, so a
  team-total order still refuses `no_order_branch_for_market` by name. An order path needs a club field first.

12-08 fleet replay (`venue_gap_census.py`, new `CENSUS_TT_GAP`):
- NCAAB, same-slate diff of matched slugs: 1,471 -> 1,722; +252 team-total contracts of 258 listed; other families
  +23/-24 (slate churn between the two runs). Gap after devig vs our model_prob_over: n 237, median 1.3 pp, p90 3.3,
  max 5.7, mean signed -0.3. All Polymarket lines fall inside the ±6 span. The 6 unmatched are Houston @ Alabama, all
  six legs: not read yet (a neutral-site orientation swap would refuse exactly this way).
- WNCAAB: 75 Polymarket markets, no team totals listed.
- NHL: 1,083 -> 1,328; team totals 117 contracts (gap n 114, median 3.0 pp, p90 8.0, max 10.0, worst at the 0.5 line
  where Yes trades 0.99), regulation 30 legs, P1 30, P2 30, P3 30; sides checked by hand on veg-mon and nyr-car.
- 12:08Z follow-up, the college owner's ask: neutral-site team totals key on the CLUB. For ncaab/wncaab a tt row also
  reads the other role's bucket, and a contract from it is admitted only when the fixture resolves REVERSED (both
  codes alias to the opposite roles) and the slug's club aliases to the row's own team and not the other. A
  same-role contract of a reversed fixture is refused (it is the other club's). Re-run 12-08: every listed NCAAB
  team total matched, Houston @ Alabama included (6 of 6, clubs checked by line: hou 81.5-85.5, ala 70.5-74.5); gap
  n 240, median 1.3 pp, p90 3.3. Codes that do not alias (stjohn, morgst, gmsn, umkc on 12-08) keep the role path,
  so a neutral-site swap there stays unmatched rather than guessed.
- 12:35Z, the basketball owner's prop-rung extension (c6998684d), 12-08 NBA replay (`CENSUS_PROP_RUNG_GAP`, new:
  per-contract devig vs the rung row's model_prob_over, by basis). Off -> EXTEND+BLOCKS on: Kalshi 1,127 -> 1,198
  matched (unmatched-classified 79 -> 8), Polymarket 1,127 -> 1,175. Gap medians (p90): anchored non-blocks Kalshi
  0.027 (0.071) n 319, Polymarket 0.030 (0.077) n 414 (unchanged from off); anchored blocks Kalshi 0.095 (0.202)
  n 10, Polymarket 0.105 (0.180) n 11; unanchored non-blocks Kalshi 0.048 (0.127) n 42, Polymarket 0.055 (0.202)
  n 20, both venues above us (mean signed +0.033 / +0.056); unanchored blocks Polymarket n 2 at 0.29.
- 12:50Z, two more for the basketball owner (12-08 replays, betting change no):
  * Rung gap by OUR probability of the longshot side (venue devigged minus ours, on that side; EXTEND on, BLOCKS
    off). Anchored: <10% Kalshi +0.021 (n 73) / Polymarket +0.017 (n 115); 10-30% -0.002 (215) / -0.013 (253);
    30-50% -0.005 (30) / -0.029 (45). Unanchored: <10% +0.074 (11) / +0.115 (7); 10-30% +0.049 (16) / +0.047 (8);
    30-50% -0.003 (16) / +0.041 (7). So the venues price our longshots ~+0.02 above us on anchored rows too (the
    favourite-longshot part), but the unanchored excess is 2-5x that and also present at 10-30%, where anchored is
    ~0. One slate, cells of 7-16: read as "unanchored-specific", not yet sized.
  * `SYNDICATE_POLYMARKET_NBA_WINNING_MARGIN` (absent = off) joins `wm-<club>-<lo>-<hi>` / `-21p` legs to the owner's
    `winning_margin` rows (146086238) on (event, club role, bucket); resolver key carries club + bucket; executor
    refuses `winning_margin_order_cannot_check_club_or_bucket` (OrderRequest has no club or bucket). Replay: 16 of 20
    legs matched (the other 4, SA-MEM, carry one price only: `outcomes_count_mismatch`); per-contract devig gap
    median 0.029, max 0.069, mean signed +0.018 (venue above: the legs' overround across buckets is not removed).
- 13:05Z, level shift (7051a356e) replay, EXTEND on, BLOCKS off, shift off -> on (same matched counts: Kalshi 1,188,
  Polymarket 1,196). Unanchored mean signed gap Kalshi +0.034 -> +0.010 (median |gap| 0.048 -> 0.044, n 43),
  Polymarket +0.058 -> +0.042 (0.055 -> 0.069, n 21). By level_source, longshot side, venue minus ours:
  `game` rows now sit at the anchored level (Kalshi <10% +0.033 n 5, 10-30% +0.012 n 3, 30-50% +0.010 n 4;
  Polymarket +0.028 / +0.014 / +0.058, n 2-3); `player` rows do not (Kalshi <10% +0.100 n 6, 10-30% +0.060 n 12,
  30-50% -0.005 n 13; Polymarket +0.088 n 3, +0.098 n 6, -0.017 n 5). Anchored reference unchanged: <10% +0.02,
  10-30% ~0 (Kalshi -0.003, Polymarket -0.014). Cells of 2-13: direction only.
- 13:03Z, standing optimization: TEAM-TOTAL ladders now ride `SYNDICATE_POLYMARKET_GAME_TOTAL_RUNG_DROP` (absent = off; same
  cap: at most a third of a ladder dropped, else whole). Found on Boston @ Atlanta: Boston's whole 19-rung tt ladder
  (91.5-127.5) refused `ladder_not_monotonic` for two stale tail quotes. 12-08 replay, switch off -> on (team-total
  switches on for all leagues): NBA matched 1,163 -> 1,184, tt sides 164 -> 236; NCAAB 1,776 -> 1,798 (game totals
  and tt together), tt sides 498 -> 512; NHL 1,343 -> 1,343, tt sides 234 -> 239.

## 2026-12-08 13:52Z (7:52 AM CST) -- Kalshi NHL period winners + team totals (lane portfolio-monitor, for the NHL owner)

Switches, both absent = off: `SYNDICATE_KALSHI_NHL_PERIOD_WINNERS` (KXNHL1P/2P/3P -> h2h_3_way at p1/p2/p3, YES only)
and `SYNDICATE_KALSHI_NHL_TEAM_TOTALS` (KXNHLTEAMTOTAL 'Vegas over 5.5 goals scored' -> team total, full game).
Replay `venue_gap_census.py nhl 2026-12-08` with `SYNDICATE_NHL_TEAM_ROWS` on, Kalshi switches off vs on:

- off: listed 1,391, classified 1,201, matched 1,038, refused 190 (KXNHL1P/2P/3P unreadable_title 90; KXNHLTEAMTOTAL
  recognised_but_no_board_market 100).
- on: classified 1,391, matched 1,228 (+190), refused 0. KXNHL1P-26DEC08VGKMTL legs map VGK -> away (+194),
  MTL -> home (+186), TIE -> draw (+203), each YES on its own contract.
- Still unmatched (163, unchanged): period totals/spreads (180 contracts, waiting on book period rows ~18:00Z) and
  a handful of player props.
- UNREAD: Kalshi's rules text for these series is empty in our catalogue, so whether OT/shootout counts toward the
  team-total is not confirmed. Period winners are regulation-period only by construction. Keep TEAM_TOTALS off until
  the rules are read. Tests: tests/test_kalshi_nhl_period_winners_team_totals.py (4); Kalshi suite has the same 9
  pre-existing failures. Betting change: no (default-off; loading either switch is a window item, LOAD YES).

## 2026-12-08 14:16Z (8:16 AM CST) -- Kalshi NHL rules, read by the NHL owner (via coordinator)

KXNHLTEAMTOTAL counts overtime goals, and a shootout win credits the winner one goal; hockeysim's
`team_goal_pmfs` settle the same way. KXNHL1P/2P/3P count only that period's goals, matching
`period_pmfs`. That clears the OT/shootout blocker noted above on `SYNDICATE_KALSHI_NHL_TEAM_TOTALS`.
Both switches remain window items needing LOAD YES.
## 2026-12-08 ~14:10Z (8:10 AM CST) -- board build's inline Kalshi refresh (lead from board memory, via coordinator)

Cause: `intelligence_state._board_build_kalshi_inline` skips the inline refresh only when
`venue_odds_loop_running()`, a THIS-PROCESS thread check. Refresh-worker runs with
`SYNDICATE_BOARD_BUILD_PROCESS=1`, so the build runs in a child while the loop runs in the parent: the
child always answered "not running". Fleet log 12-08: 0 `KALSHI_INLINE_SKIPPED` lines, 389 `BUDGET_STOP`.
The loop meanwhile refreshes Kalshi every ~5 min (24 `REFRESH venue=kalshi` lines 12:04Z..13:56Z, count
6,000, ~43 s each) and runs the board join + quote capture for today and the next two days itself.
Fix, default OFF: `SYNDICATE_BOARD_BUILD_KALSHI_SKIP_WHEN_FRESH` -- `venue_odds_loop_running()` also
answers True when the Kalshi markets artifact's `fetched_at` is within
`SYNDICATE_BOARD_BUILD_KALSHI_FRESH_SECONDS` (600) and it has markets; a stale or unreadable artifact falls
back to inline. Edited in `pipeline/venue_odds_loop.py` (the only caller is intelligence_state, whose file
is claimed by lane web-request-stall-fix). Classified BETTING CHANGE: portfolio_commit then prices against
the loop's snapshot (up to ~5 min old) instead of one the build partly refreshed. Expected saving ~30-35 s
a build. Tests: tests/test_board_build_kalshi_skip_when_fresh.py (5, off != on). Window item, LOAD YES.
Decision-record write: `DECISION_RECORD_WRITTEN` elapsed_s 4.1 / 5.8 for 4,984 / 4,944 records today, not
~27 s; the file is `syndicate/features/shared/decision_record.py`, area decision-engine (owner lane
syndicate-decision-engine), not portfolio-monitor.

## 2026-12-08 ~14:30Z (8:30 AM CST) -- paper ledger rewrites per build (lead from the decision-engine owner)

Fleet refresh-worker.log: 380 `KEYVALUE_WRITE_LARGE ... execution_ledger.json` (~5.89 MB each) from the
paper path (`execution_ledger._persist <- PaperLedgerBatch.flush <- execute_portfolio`) against 19 from
paper_settlement. `PaperLedgerBatch` is per `run_execution`, and a build makes one run per book
(unrestricted, each `paper:<venue>`, each ladder), so every book that places anything rewrites the ledger.
Built, default OFF: `SYNDICATE_PAPER_BUILD_BATCH` + `execute_portfolio.paper_build_batch()` -- inside the
block every paper run shares one batch and the ledger is written once at the exit (unchanged `_persist`,
same CAS + merge); live never joins. Not a betting change (when paper rows are written, not which bets).
INERT UNTIL THE CALLER WRAPS: the three `run_execution` calls are in `pipeline/intelligence_state.py`
(~8040-8130), claimed by lane web-request-stall-fix (and PR 201 edits the settlement block right after),
so the 2-line `with paper_build_batch():` wrap is surfaced, not made. Edited execute_portfolio.py, which
lane polymarket-stale-cancel also lists (execution area; portfolio-monitor is the area owner).
Tests: tests/test_paper_build_batch.py (5, off != on: 2 writes -> 1); paper batch + execute suites 123 pass.

## 2026-12-08 16:45Z (10:45 AM CST) -- venue join: each spreads side carries its own line (lead from fleet-ops-owner 12-07)

`venue_odds_loop.all_game_line_rows` gave both spreads sides the grid's anchor line, which is the away
handicap (`book_grid._anchor_line` negates the home leg), so every HOME spread row carried the away line.
Built default-off: `SYNDICATE_ALL_GAME_LINES_SIDE_SPREAD_LINE` -- a spreads side reads its own line off the
book cells (`layer2_board._side_line_from_cells`, the shortlist's rule), else home takes the negated anchor.
Read-only replay (pure `join_kalshi_to_board`, no capture; `C:\tmp\syndicate-sessions\sideline_replay.py`)
on 12-08's grid rows for nba/ncaab/wncaab/nfl/ncaaf/nhl against 4,090 Kalshi markets dated 12-08: matched
317 -> 345 (+28), all spreads (93 -> 121); orientation refusals 287 -> 282 (the rest are rungs whose club
the board carries no row for). Betting change: yes (more Kalshi quotes captured into book_quotes, which reprice
the live grid), so a window item with LOAD YES. Tests: tests/test_venue_all_game_lines_side_spread_line.py (5).

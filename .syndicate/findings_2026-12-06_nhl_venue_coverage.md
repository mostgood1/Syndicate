# NHL venue coverage: Polymarket and Kalshi NHL lines vs what the board matches (2026-12-06)

Lane `nhl-period-lines` (NHL owner). Coordinator relay 12-06 21:04Z: "Amyn wants every Polymarket and Kalshi NHL
line covered (game, period and props)". Read-only replays on the fleet at nice 19, code at origin/main plus this
branch. Scripts: `C:\tmp\nhl_venue\cov.py <date>` (listed vs matched, both venues, against the layer-2 shortlist the
commit prices) and `C:\tmp\nhl_venue\rungs.py <date>` (the new rung rows against both venues).

## What the venues list vs what we match, 12-06 (6 NHL games tonight)

Board side: the shortlist held 505 NHL rows (488 props, 5 totals, 5 spreads, 2 h2h); the full book grid held 6 games
with 12 spreads, 12 totals and 6 h2h rows, main lines only.

| venue | family | listed | matched | why not |
|---|---|---|---|---|
| Polymarket | full-game puck lines `asc-...-pos/neg-Npt5` | 36 | 5 | board has only +/-1.5 |
| Polymarket | full-game totals `tsc-...-Npt5` | 48 | 3 | board has only the main total |
| Polymarket | team totals `tsc-...-tt-<club>-Npt5` | 72 | 0 | no team-total rows (hockeysim writes no per-club PMF) |
| Polymarket | regulation 3-way `atc-...-reg-*` | 18 | 0 | no regulation-result row |
| Polymarket | period result / spread / total `atc/asc/tsc-...-p1..p3` | 51 + 36 + 72 | 0 | no period rows (batch item Y), and the join refuses `segment_market_not_full_game` |
| Polymarket | props: goals / points / assists | 80 / 83 / 62 | 28 / 14 / 24 | shortlist carries few players; `fixture_miss` 270 |
| Polymarket | saves | 15 | 0 | no saves row on the shortlist |
| Kalshi | KXNHLSPREAD | 82 (all dates) | 5 | board has only +/-1.5 |
| Kalshi | KXNHLTEAMTOTAL | 100 | 0 | `recognised_but_no_board_market` |
| Kalshi | KXNHL1P/2P/3P, ..TOTAL, ..SPREAD | 236 | 0 | no period rows; series not in the join's segment table |
| Kalshi | KXNHLGOAL / PTS / AST | 368 / 285 / 209 | 113 / 77 / 70 | rungs (2+, 3+) and players off the shortlist |
| Kalshi | KXNHLGAME | 104 (all dates) | 2 | shortlist carries 2 h2h rows; the grid has all 6 |

## Built (default off): full-game alt puck lines and alt totals

`syndicate/features/nhl/model_rungs.py`, switch `SYNDICATE_NHL_RUNG_ROWS` (absent = off), hooked after both NHL joins in
`board_enrichment`. For each pregame game with a main line it adds `spreads_alt` / `totals_alt` rows at every
half point within 6 goals, inside a 2-98% band, priced from hockeysim's settled margin / total PMF ANCHORED to the main
line (football's `anchored_game_ladder` solve: the market's no-vig fair at the main line sets the level, the sim the
shape). Edge withheld by name: these rows are for matching, display and price shopping. Polymarket admits `nhl` alt rows
only when `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES` names it (added to the opt-in set; absent = NBA only, as before).

Replay on the 12-06 fleet grid (built 21:09Z; 4 games pregame, 2 started and refused):
- Rows: 40 spreads_alt, 44 totals_alt (168 side rows).
- Polymarket, `SYNDICATE_POLYMARKET_ALT_LINE_LEAGUES` absent: 0 matched (168 `alt_line_league_not_measured`).
  With `nhl`: **106 matched** (66 totals, 40 puck lines). Signed-spread env changes nothing (106 both ways).
- Agreement |row - Polymarket prob|: spreads n 40 median 0.027, p90 0.059; totals n 66 median 0.020, p90 0.056;
  0% over 15 pp; mean signed -0.005. Worst 0.095 (one game's 5.5/7.5 totals).
- Kalshi, no change to its join: 20 matches (every 2.5 rung of the 4 pregame games, both sides), |row - Kalshi side
  prob| median 0.050, p90 0.064, the row below Kalshi's ask-side price each time (that is spread plus fee). The 1.5
  rungs pair with the book's main rows, which already exist.
- **2026-12-06 PASS (NHL alt rung rows: join orientation and agreement, Polymarket and Kalshi).**

Turning either switch on is a betting change (new rows can be priced and ordered), so it waits for a window and LOAD YES.

## Not built yet, in order

1. Period lines: rows arrive with batch item Y (12-08). The joins then need NHL period admission: Kalshi
   KXNHL1P/2P/3P (+TOTAL, +SPREAD) in a segment table under an env, and Polymarket p1..p3 segment slugs. That is
   execution's code (lead filed). Note Kalshi's "wins the 1st period" is a two-way contract where a tied period is NO
   for both clubs, not a three-way.
2. Team totals (172 markets) and regulation 3-way (18): hockeysim must write a per-club goals PMF and a regulation
   result split first; then rows like NBA's `team_totals` shape.
3. Props: rung rows (2+ goals, 3+ points) and players the shortlist drops.

## 2026-12-06 ~23:10Z: props the venues list and we don't (execution's census follow-up)

Scripts `gridjoin.py`, `goalcov.py` and `proprungs.py` in the scratch folder named above. Kalshi KXNHLGOAL/PTS/AST for 12-06 games: 753 markets.

**Most "players not on the board" ARE on the board. The SHORTLIST drops them.** Kalshi goals 12-06: of 307 markets,
232 have the player on the shortlist at that rung, 60 have him on the book grid but not the shortlist, 13 have him
on the grid at another rung, and 2 have him nowhere (Freddy Gaudreau, no sim row). Joining every market against the
full grid instead of the shortlist: Kalshi 237 -> 524 matched; Polymarket goals 149 -> 273, points 63 -> 273,
assists 100 -> 261 matched sides. So the join universe (the layer-2 shortlist read by `_board_rows_for_join`) is
the larger gap, and it belongs to execution / layer 2, not to NHL rows. Lead filed.

**Built, default off: `nhl/prop_rungs.py`, `SYNDICATE_NHL_PROP_RUNG_ROWS`.** Skater rungs for GOALS/POINTS/ASSISTS at every
half point no book quotes, for players hockeysim projects with a line slot. Poisson mean re-solved to the book's main
line where one exists, else the sim mean. Club saves rows `team_total_saves` (club = `team`) from the sim starter's
NB saves, anchored the same way to the starter's book saves line. Edge withheld on all of them.

Replay, 12-06 grid with games treated as pregame:
- Rows: POINTS 351, ASSISTS 268, GOALS 13, club saves 354/386 (12 clubs).
- Kalshi: grid 524 -> grid+rungs **724 of 753** matched. 29 left `no_matching_board_row`, and 39 have `no_kalshi_price`.
- Agreement with Kalshi's side price, on the 4 games not yet started at the read (n 298): median 0.018, p90 0.095,
  3% over 15 pp, mean signed -0.008.
- Polymarket: points 273 -> 477, assists 261 -> 400 matched sides (goals unchanged at 273).
- **2026-12-06 PASS (NHL skater prop rungs: join + agreement on Kalshi; join on Polymarket).**

**Club saves: NOT a pass.** The Polymarket join does not read `saves-<club>` yet. A hand pairing on 4 unstarted games
(35 rungs, venue 3-97%) put the rows BELOW Polymarket: median |gap| 0.186 with the sim mean, and 0.098 once the starter's
book line anchors it, with mean signed -0.104. Two reasons are known. The venue counts relief saves. Its saves books
look thin: some markets carry one price (`["0.9900"]`) or a pair that is not a yes/no pair. The rows are display and
match only. Execution should pair and replay them with real quotes before any order (lead filed). One club (Chicago,
Commesso) had no book saves line, so its rows stay on the raw sim mean, and it is the worst pairing.

## 2026-12-06 ~23:20Z: relief-goalie term for club saves (execution PR 182 asked for it; default off)

`SYNDICATE_NHL_CLUB_SAVES_RELIEF` (absent = off) in `nhl/prop_rungs.py`. Club saves = the starter's anchored mean + 0.57,
priced NB with k 23.6 instead of 16.367. Measured on 532 regular-season club-games, 2026-09-29..12-03 (fleet box
scores): a relief goalie appeared in 31 (5.8%) and saved 9.77 on average when he did. Relief also NARROWS the spread
(unconditional variance: starter 45.8, club 37.2), because a pulled starter's low count gets topped up. k is DERIVED
by carrying that variance drop into the sim-mean frame; it is not fitted on graded club saves, of which there are none yet.

Hand pairing against Polymarket, 4 games not started, 35 rungs: off median |gap| 0.098, mean signed -0.102. On:
**0.051, mean signed -0.065**, p90 0.160 (vs 0.173). It moves the right way, but the model still sits below the venue. Execution's own
join (PR 182) is the replay of record. Re-run it with the switch on.

**23:20Z, execution's replay with relief ON (PR 182, the replay of record):** 33 of 55 matched (unchanged), p90 0.137 -> 0.110,
median 0.016 -> 0.043, signed bias +0.035; BUF 22+ closes, CHI 23+ still flips, EDM 21+ flips the other way. NOT a pass.
Decision (NHL owner): do NOT tune the relief weight to tonight's 33 Polymarket quotes -- that fits the term to the venue
it is supposed to be judged against, on one night of thin books. The term is judged on OUTCOMES: club saves settle from
the box scores the fleet already caches, so grade off vs on (starter-only NB 16.367 vs +0.57 / k 23.6) on log loss over
the club-games from 2026-12-07 on, using each night's pregame anchored starter mean, read once there are >= 150 club-games
(~2 weeks). The rows stay display-only and refused for betting until then; the switch stays off.

## 2026-12-07: team totals and regulation 3-way (built default off, not replayed yet)

Step 2 of "Not built yet". Two switches, both absent = off:
- `SYNDICATE_NHL_TEAM_GOAL_PMFS` (hockeysim, landed f143dd5f8): the predictions file gains `team_goal_pmfs`, each
  club's settled goals PMF plus the regulation split `{home, tie, away}`, from the same served draws as the settled
  total and margin PMFs. A regulation tie credits the OT goal to home with the calibrated OT win probability q. It writes a
  column only, and nothing reads it unless the next switch is on.
- `SYNDICATE_NHL_TEAM_ROWS` (`nhl/model_rungs.add_nhl_team_rows`, hooked in board_enrichment after the rung rows):
  `team_totals` rows for each club at 0.5..6.5 inside the 2-98% band, plus one `h2h_3_way` regulation row per pregame
  game (sides away/home/draw). These are priced straight off the calibrated sim, since no book quotes either market
  on the NHL grid. Edge withheld by name. `game_projections` parses the column and swaps the clubs when hockeysim's
  frame is flipped (tested).

Not a PASS yet: no fleet predictions file carries the column, so there is no venue agreement replay. Owed: run one
date's hockeysim with the column on (nice 19), then pair it against Polymarket `tt-<club>` / `reg-*` and Kalshi
KXNHLTEAMTOTAL. The joins do not admit NHL team totals or regulation yet (lead filed to execution).

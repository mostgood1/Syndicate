# Findings 2026-11-28 — can an in-play line stand in for the missing WNCAAB close? (lane `wncaab-inplay-anchor-test`)

User, 11-28 ~7:20 PM CST: "Test the in-play anchor", answering "Test anchoring these games on their first in-play
line?". Read-only at nice 19; nothing built; betting change no. Hypotheses were pushed before any read (`f308f5fa5`).

- Reader: `scripts/rail_monitor/wncaab_pregame/inplay_anchor_backtest.py 2026-11-21 2026-11-27`, run from the fleet
  checkout (`~/Syndicate` at `ad43edc61`) with its venv.
- Outputs: `C:\tmp\railmon\wncaab_pregame\inplay_backtest.txt` and `inplay_trails.txt`.
- The close is the PRODUCTION rule (`live_resim.home_spread_quotes` + `closing_home_margin`, cutoff = the first
  play's wall clock), and the team join is production's `_join_key`.
- The score and clock at each quote come from the fleet's play-by-play cache
  (`wncaab_source/data/processed/pbp_events/2027/<espn id>.jsonl.gz`).

## The rule tested

For a game, each in-play full-game home spread is a row the book updated at or after the first play. A pregame line
captured after the tip is excluded, because it would agree with the close trivially. Kalshi and Polymarket strike
ladders are excluded too. For each such row, the home lead L and the share of regulation left f come from the last
play at or before the book's update time:

    pregame-equivalent home margin = (-line - L) / f

Live spreads settle on the full-game score. The convention check agrees: corr(lead, error) = -0.23 over leads -7..+5.
A rest-of-game line would track -L/f.

Estimators:
- **E_first:** the median of the quotes at the game's first in-play capture.
- **E_all:** the median over books of each book's first quote.
- **E_br:** BetRivers' first quote.
- **E_first3:** the median of the game's first three in-play quotes, from any book.

## Population (tip days 11-21..11-27, Central)

- 106 priced WNCAAB games.
- 105 have cached plays; Kansas @ Washington St does not.
- 85 have a pregame close. Of those, 79 have an in-play quote with f >= 0.5.
- 20 have no close: the rule's real use.
- 11-28 is not in the play cache yet (it is written nightly), so the 9 unanchored 11-28 games are not here.

**When the first in-play line arrives, on the 20 unanchored games:**

| first line at | games |
|---|---|
| f >= 0.90 (within ~6 min of the tip) | 11 |
| f 0.75 (19 min) | 1 |
| f 0.50-0.62 (34-46 min, around halftime) | 6 |
| not before halftime | 2 |

On anchored games the first in-play line comes at a median of 1.0 min, f 0.989.

## Verdicts

| hypothesis | result | evidence |
|---|---|---|
| **H1** agreement (f >= 0.75: median abs error <= 1.5, no bias) | **CONFIRMED**, n 79 | E_first: median abs error 0.78, mean -0.03 (95% CI -0.37..+0.31); 87% within 2 pts, 94% within 3 |
| **H2** worth it (error <= half the raw sim's) | **CONFIRMED**, n 79 | median abs error 0.78 vs 2.46 for the raw pregame sim on the same games, ratio 0.32 |
| **H3** error grows with time played | **CONFIRMED** | per-game median abs error by f bucket: 0.67 (f >= 0.95), 0.89 (0.90-0.95), 1.12 (0.75-0.90), 1.63 (0.50-0.75; bias -0.67, CI -1.23..-0.11) |
| **H4** BetRivers alone within 0.5 pt | **CONFIRMED on the median, with a tail**, n 66 | median 0.87 vs 0.85 for all books; one first quote was 32.7 pts off (below) |

The robust variant, **E_first3**, scores a median abs error of 0.81, mean +0.06 (CI -0.28..+0.40), with 90% within
2 pts, 96% within 3, and a max of 8.0 (n 79). It is ready a median 2.6 min after the first play. On the unanchored
games, 17 of 20 have one, and 11 have their third quote with f >= 0.75.

Yardsticks:
- Books agree at the close: the median per-game deviation from the consensus is 0.00, the mean 0.30 (58 games).
- The anchor's real offset (close - sim) has a median absolute size of 2.38.

## Limits (read these before building)

1. **Agreement with the close, not with outcomes.**
   - Against the FINAL margin, the three are indistinguishable at n 79: mean abs error close 10.18, E_first 10.02,
     raw sim 10.00.
   - The test checks the premise of the user's 11-03 "Anchor them" (the market close is the better centre). It does
     not re-prove that premise.
2. **The anchored games are the ones books priced pregame.**
   - Their first in-play line is mostly the book's own pregame number carried in (f 0.99, about a minute in).
   - On an unpriced game there is no posted number to carry, and BetRivers sets most of those first lines.
   - So a pass shows the method works. It cannot show BetRivers is right on games nobody priced.
3. **Late first lines are unstable.**
   - 8 of 20 unanchored games first priced around halftime or later.
   - At f ~0.5 the back-out doubles any line or score error.
   - SF Austin @ Arkansas St (11-24, first line 34 min in): the cached score changes sign between two plays a minute
     apart (lead -13, then +15), and the back-outs run +56.1, +42.7, -0.9, -2.6, +0.9, -0.9.
4. **Single quotes can be wrong.**
   - Minnesota @ Missouri St (11-26): BetRivers' first in-play home line was -14.5 between DraftKings +17.5 and its
     own +15.5 34 s later. That is a sign flip, 32.7 pts off as an anchor.
   - E_first3 absorbs it (median of -18.0, +15.2, -15.6 = -15.6, close -17.5).

## Seen in passing: a production close that looks sign-flipped

Fairfield @ N Dakota St (11-26) was anchored on ONE book's close:
- BetRivers' last pregame row, 20:31:51Z: home margin +3.5 (N Dakota St -3.5).
- Two minutes later, BetRivers' first in-play line: N Dakota St +4.5. Bovada: +3.5. The score was 0-0 both times.
- Final: Fairfield by 25.

An 8-point swing in two minutes at 0-0 is most likely the same BetRivers sign flip, on a pregame row. If so, that
game's live lane was anchored about 7 points the wrong way. This was not measured beyond these two rows; it is
recorded as a lead.

## What a build would be (not built; the user's call; a betting change)

`live_resim.margin_anchor_for`: when no book has a pre-tip close, use **E_first3**.
- The median of the game's first three in-play full-game home spreads (exchanges excluded). Each is backed out with
  the score and clock at the book's update time, from the summary's own plays.
- Use it only when the third quote came with f >= 0.75. Otherwise keep `no_margin_anchor`, as now.
- Behind a default-off switch, with an off != on test. It loads only in a betting-change window.

**Reach:** 11 of the 20 unanchored games over 11-21..11-27 (55%). The other 9 would stay refused, 8 of them because
they first priced around halftime or later.

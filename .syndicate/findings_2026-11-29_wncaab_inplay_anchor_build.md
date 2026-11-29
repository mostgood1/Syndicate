# Findings 2026-11-29 — the WNCAAB in-play margin anchor, BUILT default-off (lane `wncaab-inplay-anchor-build`)

User, 11-29 (before 12:25 PM CST): "Build it", answering "Build the in-play anchor, off by default, for a betting-change
window?". The test that preceded it: `.syndicate/findings_2026-11-28_wncaab_inplay_anchor.md` (lane
`wncaab-inplay-anchor-test`, user "Test the in-play anchor").

- **Nothing loaded.** The code is on main default-off. Turning it on is a **betting change** (it anchors games that
  then price live board rows), so it loads only in a betting-change window. Betting change of the code push: **no**.
- **Loan:** `syndicate/features/ncaab/live_resim.py` is held by the open lane `live-player-exit-gate`. Its
  margin-anchor section was lent to this lane. The user picked "Lend it (Recommended)" ~12:30 PM CST 11-29, answering
  "Should live-player-exit-gate lend my build lane that file's margin-anchor section until the off-by-default code is
  on main?". The exit sections were not touched.

## What it does

A WNCAAB game no book priced before the tip has no close, so its live re-sim refuses `no_margin_anchor` and the game
gets no live lane. That was 20 of 105 priced games over 11-21..11-27. At 12:23 PM CST 11-29 it was 12 of 16 live
games (live-odds-worker's `WNCAAB_LIVE_RESIM_TICK`: `refused=12`, all `no_margin_anchor`).

With the switch on, such a game is anchored on its first in-play lines:
- Each in-play full-game home spread is backed out with the score and clock of the last play at or before the
  book's update time: `(-line - home lead) / share of regulation left`.
- The anchor is the median of the game's first three such quotes, from any book, in capture order.
- It is used only when all three came with at least 75% of regulation left; otherwise the game keeps
  `no_margin_anchor`, as now.
- A close always wins: the in-play path runs only when no book has a pre-tip line.

Quotes that never vote:
- a pregame line captured after the tip;
- a row with no book update time, inside the first minute after the tip;
- exchange strike ladders (Kalshi, Polymarket);
- a quote with under half of regulation left.

Until the summary's play log reaches a quote's time, the game waits, so an anchor is never backed out of a stale
score. A found anchor is cached per game for the process, as the close is, so it does not drift.

## The code (`syndicate/features/ncaab/live_resim.py`)

- **Switch:** `SYNDICATE_COLLEGE_LIVE_INPLAY_ANCHOR_LEAGUES`, a comma or "+" list.
  - Absent, empty, `1` or `on` = OFF. Only a listed league is on; only `wncaab` was tested.
  - It is read by the process that runs the WNCAAB re-sim: live-odds-worker (456 `WNCAAB_LIVE_RESIM_TICK` lines in
    its log, 0 in refresh-worker's or web's, read 18:25Z 11-29).
  - The margin anchor itself must also be on (`SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR`, absent = on, as today).
- `ResumeFacts.score_timeline`: every play with a wall clock and a score, filled by `resume_from_summary`
  (`play_score_timeline`). Not published; kept out of repr and equality.
- `inplay_home_spread_quotes`: the date shard's full-game home spreads with `book_updated_at`, in capture order.
  - It is read by `_inplay_sources` at most every 10 minutes, only while the switch is on.
  - The women's shard was 10,189 rows / 4.8 MB on 11-28.
- `inplay_anchor_margin`: the back-out and the rule. It returns an `InplayAnchorRead` or the reason (a string).
- `margin_anchor_for(..., inplay=None)`: with no close and `inplay` given, it returns a `MarginAnchor` with
  `source="inplay_first3"`.
  - Published as `marginAnchor.source = "inplay_first3+pregame_sim"` plus `inplayMinRemainingFraction`.
  - The close's `as_dict` is unchanged.
  - A refusal's detail gains `; in-play: <why>` only when the switch is on.
- The snapshot gains `"inplayMarginAnchor": "on"` only when the switch is on. Off, the snapshot and every refusal
  are unchanged, and the in-play quotes are never read.

## Tests

- `tests/test_college_live_inplay_anchor.py`, 24 tests:
  - the switch;
  - the quote parse;
  - the back-out and its median;
  - the neutral-site flip;
  - a sign-flipped quote absorbed;
  - the late pregame line and untimed-row rules;
  - too few, late or under-half quotes;
  - waiting for plays;
  - the close still winning, byte-identical `as_dict`;
  - **off != on** through `build_live_lens_snapshot`: off, the game refuses before it is simmed and the quotes are
    never read; on, it is simmed and priced off `inplay_first3`. Listing `wncaab` leaves NCAAB off.
- The 13 existing re-sim, anchor, segment, orientation, interval and player-exit test files: 279 passed.

## Parity replay: the BUILT code on the tested data

Script: `C:\tmp\railmon\wncaab_pregame\inplay_anchor_parity.py`. Output: `inplay_parity.txt`.
- Run read-only at nice 19 with the fleet venv: the worktree's code on the fleet's quote logs, play cache, scoreboards
  and pregame sims for 11-21..11-27. Pure functions only (no writer, no store, no role env).
- It calls `margin_anchor_for` itself, with the close forced out, and compares it with production's close.

| | built (this code) | tested (11-28 E_first3) |
|---|---|---|
| games with a close, anchored | 79 of 85 | 79 |
| median abs error vs the close | 0.81 | 0.81 |
| mean error (95% CI) | +0.13 (-0.21..+0.47) | +0.06 (-0.28..+0.40) |
| within 2 / 3 points | 90% / 96% | 90% / 96% |
| max abs error | 8.0 | 8.0 |
| raw sim, same games | median 2.46 | 2.46 |
| games with no close, anchored | **11 of 20** | 11 |

- The 6 close games not anchored had 0 in-play quotes.
- Of the 9 no-close games refused:
  - 4 had a quote later than 75% of regulation left (0.50, 0.59, 0.59, 0.74);
  - 2 had 2 of 3 quotes, 1 had 1 of 3;
  - 2 had none.
- The mean differs slightly from the test's because the test's E_first3 counted games with 2 quotes; the build
  needs 3.

## Limits (carried from the test)

- It agrees with the CLOSE, not with outcomes. Against final margins the close, the back-out and the raw sim were
  indistinguishable at n 79.
- Games no book priced pregame may be ones the books price worse; BetRivers sets most of their first lines.
- Capacity: each newly anchored game is one more re-sim job a tick on live-odds-worker's two college sim workers
  (about 1.6 games a day over 11-21..11-27; 11-29 had 12 refused at 12:23 PM, so up to 12 more jobs in a busy tick).
  Not measured.

## After a window load (owed)

- `WNCAAB_LIVE_RESIM_TICK`'s `refusals={'no_margin_anchor': N}` falls.
- `live/wncaab_live_resim.json` reads `inplayMarginAnchor: on`, with lanes carrying `marginAnchor.source =
  inplay_first3+pregame_sim`.
- Those games' rows join the live board.

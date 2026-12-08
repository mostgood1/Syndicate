# College live re-sim: Kalshi-ladder margin anchor (lane college-venue-margin-anchor, 2026-12-08)

Research and default-off code. Nothing is loaded and nothing imports the module yet. Betting change: no. Switching it on
is a betting change: it anchors women's games that then price live board rows.

**Asked by:** Amyn via the coordinator at 7:52 AM CST 12-08: "Make sure ALL owners are working on something to
optimize or improve their area."

## Why not a WNCAAB spread shrink

On the non-strict read, WNCAAB live spreads lose to the market: dB +0.0076 overall and +0.0175 at >=10pp, 177
games, 11-19..12-07 (`C:\tmp\cbbowner_bonus\wncaab_fixed.txt`). Gap-k already shrinks exactly that cell. It passed
its forward grade at 12-08 07:21Z (wncaab +0.00764 [+0.00356, +0.01216]; wncaab spread 12pp+ +0.022;
`findings_2026-12-02_live_rail_gap_k.md` section 3) and is queued for the 12-22 window. A second shrink would
duplicate it.

## The gap this fills

A live re-sim needs a margin anchor:
1. The books' pre-tip close.
2. Otherwise, with the in-play switch on (item Q), the first three in-play quotes backed out.

Books price only a minority of D-I women's games, so most women's games refuse `no_margin_anchor`.

**Data:** fleet `~/syndicate-prod/data`, slate dates 12-01..12-07.
- The pregame sims (`read_pregame_sims`, tip = `start_time_utc`).
- The book quote log (`home_spread_quotes` / `closing_home_margin`, cut at that tip).
- Kalshi's daily venue file (`reports/intelligence/venue_odds/kalshi__<league>__<date>.json`, KX...SPREAD "<team> wins by over X").

Replay: `C:\tmp\cbbowner_bonus\venue_module_replay.py`, run through the built module with the live re-sim's own join key.

| league | simmed games | book close | no close | ladder anchors (no close) | ladder vs close: n, median abs err, mean, within 3, max |
|---|---|---|---|---|---|
| wncaab | 313 | 72 | 241 | **150** | 61, 0.77, -0.35, 93.4%, 4.4 |
| ncaab | 318 | 318 | 0 | 0 | 109, 0.33, +0.18, 95.4%, 4.9 |

- **WNCAAB:** anchored games rise from 72 to 222 of 313 (23% -> 71%) with no in-play wait.
- For comparison, the in-play anchor's parity replay was median 0.81, max 8.0 (`findings_2026-11-29_wncaab_inplay_anchor_build.md`).
- **NCAAB:** every simmed game already has a book close, so the switch should list `wncaab` only.
- **Limit:** like the in-play anchor, this agrees with the CLOSE, not with outcomes.

## The rule (code: `syndicate/features/college_basketball/venue_margin_anchor.py`)

- Each strike's last quote strictly before the tip votes as a two-sided YES mid, at most 0.15 wide.
- A team's margin is the strike where the ladder crosses 0.5 (linear interpolation between adjacent voting strikes).
- An away ladder is negated, and both teams' reads are averaged.
- No tip means no anchor. A quote at or after the tip never votes.
- Order in `margin_anchor_for`: book close, then this ladder, then the in-play back-out.
- Switch: `SYNDICATE_COLLEGE_LIVE_VENUE_ANCHOR_LEAGUES`; absent means OFF. 14 tests pass (`tests/test_ncaab_live_venue_anchor.py`).

## Owed

1. **Wiring: DONE 2026-12-08** under the loan from live-player-exit-gate (0255949d4): `venue=` on `margin_anchor_for` (close, ladder, in-play), `_venue_anchor_enabled` + `_venue_sources` (10-min TTL) above `pregame_sim_margins`, and the read at the anchor call site. Off != on through `build_live_lens_snapshot` in `tests/test_ncaab_live_venue_anchor.py` (21 tests); 209 college live tests pass.
2. **Queue** for the 12-22 betting-change window. It needs the user's LOAD YES.
3. **After load:** read the WNCAAB `no_margin_anchor` share, from a baseline of about 67% of live game-ticks.

# NHL live-spot hunt on saved data (2026-12-30, lane nhl-owner)

Saved data only; no credits spent, nothing loaded. Quote tables are the in-play full-game
book quotes in `nhl_source/tracking/book_quotes` (09-30..12-29), game state from the live
gameline ledger (300 games, 11-09..12-29), results from play-by-play (regulation+OT goals,
shootout excluded). Unit = one observation per game per state (first qualifying snapshot).
Price = the line standing 45 s after the snapshot (quote no older than 180 s), per book;
"best" = best price across books, DK and Fanatics separately. Pushes void. Chronological
split 60/40 (train = earlier games). Bootstrap CIs resample games (1000 draws).

## Saves capture (item 1)
Model snapshot and Polymarket book files exist for 12-27, 12-28, 12-29 and 12-30 (so far).
Every model rung was captured before puck drop each night; 100% had a Polymarket book ask
before drop on 12-27..29. Only caveat: clubs with no goalie-saves line stay unpriced.

## What died
- Trailing team chased late (down 1, 4-10 min left), UNDER: train +32% DK, held-out test
  -3% DK / -18% Fanatics (n=99 / 86). Inverts at every lag (15/45/90/180 s). Dead.
- Second-period start totals (n=157): over -2.5%, under +0.8%, nothing.
- Power play on (n=213): over -14%, under -3%. Nothing past the vig.
- Back-to-back (n<=7 per cell): too few games to read.
- Score effects (P1 shot-attempt share of the trailing team, 55/45 cut): cells of 13-45
  games, signs flip between train and test. Nothing.
- Trailing-team ML at 1-goal deficits: wide CIs, flips on hold-out. Nothing.

## What held up enough to register (not a bet yet)
**Leading by exactly 2 in P3, 3-7 min left, OVER the standing total** (hockey reason: the
trailing side pulls the goalie, empty-net goals land, the line barely moves):
- 180-420 s left: DK +28.7% (n=50), Fanatics +26.4% (n=46), best +35%; train/test DK +9.7% /
  +57.1%, Fanatics +25.4% / +27.8%. CI95 on ROI still includes zero (DK [-4%, +63%]).
- Neighbouring windows: 240-600 s DK +14.5% (test +20%); 420-720 s ~0; 600-900 s ~0. The
  effect fades as the window moves away from the end, which is the shape the mechanism
  predicts. Lead of 3: noisy, same sign at 180-420.
- Caveat: about 25 cells were looked at; this one was chosen after seeing all of them.
  PR 560's pulled-goalie over lost 20% on its own definition; this state is wider
  (leading by 2, goalie not necessarily pulled yet). Not the same bet, but related.

## Forward rule (registered 2026-12-30, before any new game is graded)
State: ledger snapshot, period 3, margin exactly 2, 180 <= clock remaining <= 420, first such
snapshot per game. Bet: over the main total standing 45 s later, at DK and at Fanatics,
graded by final regulation+OT goals. Read at >= 60 new qualifying games (about 12 games a
day, roughly 15% qualify: expect ~5 weeks) or 2027-02-15. Pass = Fanatics and DK ROI both
> 0 with CI95 lower bound > 0 on the new games alone. Nothing loads before that.

## Next ideas
Nightly clean read of the new games above (scripted from the ledger); widen to NBA/NCAAB
"leading by a few late" over states with the same logic (end-of-game fouling).

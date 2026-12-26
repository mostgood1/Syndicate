# NFL live re-sim in close games: can it get to the in-play market? (study "nfl-closegame", lane `nfl-closegame-study`)

Read-only. Nothing changed on the fleet (no writes to its data root, Redis, logs or env; no process signalled) and no
code changed. Betting change: no. Pre-registered 2026-11-30 03:53Z (9:53 PM CST 11-29) before any new candidate's
outcome was computed. Everything (prereg, scripts, outputs): `C:\tmp\nfl_closegame\`; inputs are D4's frozen files in
`C:\tmp\livrail\d4\` (`findings_2026-11-29_layer2_live_rail.md` s7). Both folders are scratch: a `C:\tmp` cleanup
would lose Phase B's replay machinery, so keep them until #879 closes.

## Why

D4 (11-29) found that when the NFL live re-sim's home win probability is 0.35-0.65 it loses to the in-play market
(Brier 0.228 vs 0.196 on the weeks 5-12 quarter-break replay R; 0.233 vs 0.206 on production's own ticks), and that
anchoring the margin to the closing spread (G1) only closes about 40% of the gap. The user asked for a study to improve
the model in close games.

## Design (two phases, because weeks 5-12's outcomes were already read by D4)

- **Phase A, development, weeks 5-12** (R: 269 quarter-break states / 98 games / 23 dates; in band 75 / 51 / 18).
  Six candidates, fitted parameters leave-one-week-out. Can only label a candidate PROMISING and freeze it.
- **Phase B, blind confirmation, weeks 13+** (not in the fleet's pbp when this was written). Frozen candidates, no
  refit, D4's exact replay. Read when in-band reaches >= 20 games, final after week 18. Only Phase B can PASS (D4's
  rule: in-band dB + 2 SE < 0, out of band not worse than G0 by > 2 SE, slope + 2 SE >= 1). Todo `#879`.

Candidates (none uses the live market): C0 = G0 as published; C1 = G1 (D4's anchor); C2 = Stern normal from the close
only, sigma 13.86, no engine; C3 = C1 with the 120-sim histogram replaced by a normal of the same mean/sd; C4 = C3
with the sd scaled by a fitted k; C5 = C4 plus an in-game efficiency update, M + w x (home - away yards per play so
far) x (elapsed share).

## Phase A results (dB = Brier(candidate) - Brier(market), game-clustered SE; positive = worse than the market)

| candidate | in band (75 / 51) dB vs market | dB vs C1 | out of band (194 / 91) dB vs market | all (269 / 98) dB vs C1 |
|---|---|---|---|---|
| C0 engine as published | +0.0326 +- 0.0141 | +0.0126 +- 0.0114 | +0.0084 +- 0.0061 | +0.0053 +- 0.0048 |
| C1 close anchor (D4 G1) | +0.0200 +- 0.0069 | 0 | +0.0060 +- 0.0051 | 0 |
| C2 Stern, no engine | +0.0234 +- 0.0117 | +0.0034 +- 0.0114 | +0.0079 +- 0.0039 | +0.0023 +- 0.0044 |
| C3 smoothed anchor | +0.0177 +- 0.0062 | -0.0023 +- 0.0030 | +0.0031 +- 0.0043 | **-0.0027 +- 0.0014** |
| C4 dispersion-scaled (k LOWO 0.85-1.25) | +0.0210 +- 0.0063 | +0.0010 +- 0.0029 | +0.0086 +- 0.0051 | +0.0021 +- 0.0018 |
| C5 + in-game yards/play (k 0.95-1.45, w 3.5-6.0) | **+0.0010 +- 0.0106** | **-0.0190 +- 0.0085** | +0.0108 +- 0.0062 | -0.0019 +- 0.0040 |

- **C5 is the only candidate that reaches the market in band** (Brier 0.1966 vs 0.1956; log loss -0.0037 +- 0.0228),
  2.2 SE better than C1, and the only one with a positive weight beside the market (+0.57 +- 0.81, not significant).
  By break, in band: after Q1 +0.0023, halftime -0.0083, after Q3 +0.0137 (n 41 / 22 / 12). **Three cautions:** w sat
  at the registered grid's 6.0 ceiling in 6 of 8 folds; out of band C5 is worse than C1 (+0.0048 +- 0.0035, inside
  the rule); and over ALL states it barely beats C1 (-0.0019 +- 0.0040). An unregistered wider grid (w to 14,
  exploratory only) gave the same in-band number (+0.0017) and a worse out-of-band one (+0.0141). So the signal helps
  exactly where the engine and market disagree and adds noise elsewhere. Label: **PROMISING, frozen for Phase B at
  k 1.25, w 6.0.**
- **C3 is a small, strict improvement that is shippable now**: removing the 120-sim histogram's Monte Carlo noise
  beats C1 by -0.0027 +- 0.0014 over all states (1.9 SE), in and out of band. It does not reach the market. Frozen.
- Selection per the rule: C5 (lowest in-band dB, out of band within 2 SE of C1, below C1), plus C3 as the best
  candidate needing no new input.

## Engine reads (what this teaches the sim)

- **Dispersion is right.** The engine's remaining-margin sd matches the realised one: after Q1 11.7 vs 11.2, halftime
  9.4 vs 9.6, after Q3 6.8 vs 7.0. Fitted k is 1.05 on all weeks. Spread is not the problem.
- **Strength is the problem.** Kickoff E0 - close M: mean -1.09, sd 3.22 points over 98 games (the engine's ratings
  disagree with the market by a field goal a game). The anchor fixes the pregame part; what is left is in-game
  information the market prices and the engine cannot see. In-game yards per play carries a real share of it.
- **Home bias after anchoring:** final - anchored mean is -1.3 / -1.6 / -1.1 points after Q1 / Q2 / Q3 (98 / 96 / 75
  states, sd ~7-11, so about 1.3 SE). Not acted on; worth watching in Phase B.
- **The input C5 needs is already fetched.** The live tick pulls one ESPN summary per in-progress game (the
  `livePlayerStats` / player-exit hook in `nfl/live_resim.py`); its `boxscore.teams[].statistics` carries
  `yardsPerPlay` and `totalOffensivePlays` (verified on a live summary, 2026-11-30 ~03:55Z: LV 5.0, CLE 5.7). Nothing
  parses it today. Per `model_engine_standard.md`, wiring it would need the input checklist and a reachability test.

## Side question S1: the double Agresti-Coull smoothing (D4 lead)

On production's 571 out-of-band published ticks (31 games), single-smoothed Brier 0.1537 vs the double-smoothed
0.1530 that `price_moneyline` serves: single - double +0.0007 +- 0.0016. Removing the second smoothing would NOT help
(the engine is overconfident out of band, slope 0.74, so the extra shrink toward 0.5 slightly helps). **No change
proposed**; the double smoothing is a code smell, not a cost.

## What is owed

- `#879` Phase B: replay weeks 13+ with D4's machinery and grade C5 and C3 frozen. First read at >= 20 in-band games
  (about week 15, mid-December), final after week 18 (early January).
- Only a Phase B PASS can lift `UNINFORMATIVE_BAND`. Building C5 for production (an ESPN `yardsPerPlay` parser, the
  anchor and the normal form in the NFL live lane) is a betting change: default off, loaded only in a betting-change
  window, with the user's explicit yes.
- Owners told: football (`football-owner`) and live-rail (`layer2-rail-monitor`, which now holds lane
  `live-player-exit-gate`'s claim on `nfl/live_resim.py`). This study edited neither file.

## Phase A2: the full game (user 2026-11-30 "shouldnt we test the full game?")

Pre-registered as amendment A2 at 15:56Z (9:56 AM CST) before any in-quarter state was built. Population F, weeks 5-12:
the first scrimmage play at or under 10:00 and 5:00 left in every quarter, plus Q4 2:00 (936 states; 891 replayed, 45
from the 5 games refused `degenerate_ratings`; 745 with an in-play market, Q4 2:00 only 46 of 104 because books pull).
C5 FROZEN (k 1.25, w 6.0, no refit), so this tests it on states it was never fitted on (the games are the same weeks).

| segment | in band n / games | C5 vs market | C5 vs today's engine | out of band: C5 vs market | C5 vs engine |
|---|---|---|---|---|---|
| Q1-Q3 in-quarter | 190 / 73 | +0.0097 +- 0.0090 | **-0.0285 +- 0.0107** | +0.0021 +- 0.0053 | -0.0061 +- 0.0045 |
| Q4 (10:00 / 5:00 / 2:00) | 33 / 24 | +0.0035 +- 0.0160 | **-0.0277 +- 0.0132** | -0.0016 +- 0.0048 | **-0.0109 +- 0.0052** |
| all | 223 / 76 | +0.0088 +- 0.0087 | **-0.0284 +- 0.0101** | +0.0011 +- 0.0045 | -0.0075 +- 0.0037 |

- The gain over today's engine holds in every quarter and is about 2-3 SE. Against the in-play market, C5 is within
  noise everywhere (in band +0.009 +- 0.009). Today's engine is +0.037 +- 0.011 worse than the market there.
- Q4 is NOT worse; it is the segment where C5 is closest to the market. So the pre-registered "keep refusing Q4" rule
  did not trigger. Q4 2:00 is thin: 7 in-band states, and C3 / C5 trail C0 there (+0.02, n.s.). Watch it in Phase B.
- The build changed accordingly (PR #133, `bcb0a0866`): shadow computes every quarter, and `on` serves Q4 only with
  `SYNDICATE_NFL_LIVE_CLOSE_ANCHOR_Q4=on`, because Phase B decides Q1-Q3 and Q4 as separate segments.
- Phase B (blind, weeks 13+) now grades breaks plus in-quarter states, per segment. Scripts: `C:\tmp\nfl_closegame\`
  `build_states_F.py`, `market_F.py`, `replay_F.py` (18 min at nice 19), `score_F.py`; output `score_F.out`.

## Phase B look 1 (blind, weeks 13-14), read 2026-12-16 ~9:30 AM CST -- NOT YET (no pass, no fail)

- Population: 29 games and 261 in-quarter states (D4 replay, frozen k 1.25 / w 6.0, no refit). 18 states were
  refused because their game was refused in R (2 games had degenerate kickoff ratings). 39 had no market.
  204 states were scorable over 27 games, and 70 of them were in-band, over 22 games (the 20-game threshold is
  met). The game count was taken before reading any outcome.
- **C5, in band (all quarters):** dB vs market **-0.0155 +- 0.0173** (n 70 / 22 games), vs the raw engine
  C0 -0.0293 +- 0.0205, slope 2.34 +- 0.92.
  - Q1-Q3 in band: -0.0147 +- 0.0190 (62 / 22).
  - Q4 in band: -0.0221 +- 0.0366 (8 / 5), too thin.
- **D4's rule:**
  - in-band dB + 2 SE < 0: +0.019, NOT met;
  - out of band not worse than C0 by > 2 SE: C5 -0.0096 +- 0.0048 vs C0, met (better);
  - slope + 2 SE >= 1: met.
  The verdict is NOT YET. The point estimate beats the market (Phase A was parity, +0.0010), but it is under
  1 SE.
- C3 in band: -0.0039 +- 0.0107. The raw engine C0 in band trails the market by +0.0138, as in Phase A.
- **Final read after week 18**, on or after 2027-01-12. That is the same rule, with roughly 2.5x the games, so the
  SE should be about 0.011. Outputs: `C:/SyndicateProd/research/phase_b/f/score_F_look1_2026-12-16.out` and
  `score_F.json`. Nothing changed on the fleet. Betting change: no.

## Phase B scripts not recoverable from the laptop `[2026-12-26, nfl-games owner]`
Searched: git history of every ref (only this findings file mentions `build_states_F`, `market_F`, `replay_F`, `score_F`), the laptop's home, /tmp and the
fleet's data root (read-only login; `research/` holds only forward_inputs, inplay_recorder, maker_pilot; `_archive/` holds vendor tarballs). No copy of
`C:\tmp\nfl_closegame\`, `C:\SyndicateProd\research\phase_b\` or the 12-22 `pc_only_1222` backup is on this machine. Needed from the PC side: those four scripts,
`C:\tmp\livrail\d4\` (D4's frozen inputs and its quarter-break replay) and the look-1 outputs `score_F_look1_2026-12-16.out` / `score_F.json`.
A faithful rebuild from this file is partial: the design, candidates C0-C5 and the frozen k 1.25 / w 6.0 are written down, and `nfl/live_close_anchor.py` holds C5's live form,
but D4's exact replay (state building from ESPN pbp, market join, 18-minute replay) is not specified here, so a rebuild would not be the same machinery the look-1 number used.
Look 1 cannot be re-derived exactly; a rebuilt final read would need a note that it is a re-implementation.

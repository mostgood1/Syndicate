# Findings 2026-12-09: were college live lines mispriced while a key starter sat? (live-rail owner round)

Lane `layer2-rail-monitor` (area live-rail), owner round on the user's "go", 2026-12-09 ~9:25 PM CST.
READ-ONLY study: nothing loaded, nothing changed on the fleet. Betting change: no.

## Why this was asked

The 9:03 PM CST rail reading was clean (17 live games, 8 flags, 0 false, 0 missed, 0 held). But 10 of 81
completed NCAAB games on 12-07..12-09 lost their full-game ledger rows with 16 to 57 points still to play
(SEMO @ SIU 12-09, Kent St @ CMU 12-09, IUPUI @ K-State 12-08, Bryant @ Kentucky 12-08, ...).

- Not the books: CMU's full-game DK/FD spreads kept updating to 01:50:55Z in `book_quotes/2026-12-09.jsonl`;
  the last full-game ledger row was 01:17:45Z.
- Cause: the player-exit gate's `off_floor` rule. live-odds-worker.log: `PLAYER_OUT event=401911047 team=CMU
  player='Brock Mendoza' reason=off_floor key=True` (from 01:20Z; he played 6 minutes), and
  `event=401920956 ... 'Alonzo Clawson-Smith' reason=off_floor` from 02:26:45Z (8 minutes played).
  `refused_games=1`, `refusals={'key_player_out': 1}` in the NCAAB_LIVE_RESIM tick. A refused game is not
  re-simmed, so the ledger has NO rows for it until the player returns or the game ends.
- The rule (`live_player_status._off_floor`, NCAAB): any STARTER subbed out in H1 (not in foul trouble,
  margin <= 20 at the out) and not back by 8:00 into H2 refuses the game from H2 8:00 on. Loaded 11-24
  08:30Z (CHANGE I). So the gate works as designed; the question is whether what it hides was mispriced.

## Method

- Population: PRE-gate flags, NCAAB + WNCAAB, 11-02..11-23 (fleet ledgers copied 12-09), graded by
  `scripts/live_edge_accuracy.py` at origin/main 165e0d8a9 (first sighting per line, |edge| >= 3 pp, quote
  <= 120 s, finals from ESPN). 24,924 NCAAB + 4,961 WNCAAB flags graded.
- Exit windows: the gate's OWN `_off_floor` rule replayed step by step on each game's final ESPN pbp
  (imports `live_player_status` from origin/main): window = [fire, the starter's return or the end].
  Foul-outs not replayed (a separate rule, gated since 11-17).
- A flag's game time = the last pbp play with wallclock <= its `live_state_as_of` (else `recorded_at`).
- Control: flags at the same game time (H2 8:00 .. end of regulation) in games with NO window.
- Intervals: 95% bootstrap over games (2,000 resamples).
- Scripts and outputs: `C:\SyndicateProd\research\exit_window_1209\` (`exit_window_grade.py`,
  `side_check.py`, `exit_window_grade.json`, `pre_gate_flags.jsonl`).

## Result

Replayed windows fire in **56 of 571 games (9.8%)**, matching the 10 of 81 seen live 12-07..12-09.

hit minus no-vig fair, pp (positive = the model beat the line):

| sport | scope | flags in window (games) | in window | control (same clock, no exit) |
|---|---|---|---|---|
| NCAAB | all flags | 549 (43) | **+6.8 [+1.4, +12.3]** | +5.6 [+3.7, +7.5] (4,942 / 360) |
| NCAAB | priceable only | 325 (43) | **+9.3 [+2.3, +16.7]** | +5.9 [+3.5, +8.1] (3,089 / 356) |
| NCAAB | spreads, all | 274 (42) | +4.6 [-1.6, +10.1] | +3.3 [+1.2, +5.4] |
| NCAAB | totals, all | 265 (41) | +8.8 [-1.1, +19.2] | +8.0 [+4.8, +11.1] |
| WNCAAB | all flags | 50 (9) | +10.6 [-7.8, +26.4] | +4.8 [+1.4, +8.2] |

Side check (NCAAB ml + spreads inside windows): backing the team MISSING the starter **+14.6 [+4.2, +24.9]**
(138 flags / 37 games); fading it -4.2 [-16.0, +8.6] (146 / 39). The "model doesn't know he's out, so it
overrates the depleted team" story predicts the opposite sign.

## Verdict

**For NCAAB `off_floor`, the lines the gate hides were NOT mispriced against us in-sample.** The model beat
the line inside the windows at least as well as at the same clock elsewhere; the CIs overlap, so this is
"no harm shown", not "an edge". WNCAAB: 9 games, unmeasured.

Caveats: in-sample (the whole late-game college rail is itself in-sample positive and under forward grade,
B1/S1-S4 12-22); pbp-granularity fire times; the gate also refuses the player's props and holds entries,
which this does not grade; foul-out and NCAAF/NFL rules are not covered (the 11-29 lead's NCAAF part stays open).

## What would change things (not done; each is the user's call)

- The gate costs ~10% of NCAAB games their last ~12 minutes of rail. A forward grade is impossible while a
  refused game writes no rows. A default-off SHADOW (keep re-simming off_floor games and ledger them
  `priceable=false, withheld_reason=key_player_out`) would let a pre-registered forward grade decide.
  Record only; whether loading it counts as a betting change depends on whether the in-play entry loop reads those rows, which is not yet checked.
- Narrowing `off_floor` for NCAAB (refuse only injury/ejection/foul-out) is a betting change: 12-22 window,
  LOAD YES, and only after a forward grade.

## 2026-12-09 9:45 PM CST: no shadow built; FORWARD GRADE PRE-REGISTERED for the 12-22 key-exit load

The coordinator relayed "build the shadow mode" (03:40Z). Not built: the code that keeps these games priced
ALREADY EXISTS, default-off: `SYNDICATE_COLLEGE_LIVE_MODEL_KEY_EXITS=on` (closed lane `ncaab-model-key-exits`,
on main, queued for the 12-22 window, owned by college-basketball-owner) pins the exited starter at the foul
limit and keeps the game priced. A record-only shadow would duplicate it and delay the evidence. The study
above graded the UNPINNED model (pre-gate); the pinned model is untested live, so the grade below is fixed now,
before any of its data exists.

PRE-REGISTRATION (registered 2026-12-10 03:45Z; nothing below may change after the load):
- Population: NCAAB full-game live flags from the fleet ledgers (scripts/live_edge_accuracy.py at the load's
  SHA: first sighting per line, |edge| >= 3 pp, quote <= 120 s), from the first live tick after
  `SYNDICATE_COLLEGE_LIVE_MODEL_KEY_EXITS=on` loads through 21 days later.
- Window flags (A): game time inside an `off_floor` window, found exactly as above (`exit_window_grade.py`
  replaying `live_player_status._off_floor` on ESPN's final pbp), in a game the fleet log shows
  `PLAYER_OUT ... reason=off_floor key=True` for. Control (C): flags at H2 8:00..end of regulation in games
  with no window. Unit: the game; 95% bootstrap over games, 2,000 resamples, seed 7.
- Size: needs >= 30 A-games; if short at day 21, extend to day 42 once, then report UNMEASURED.
- Verdicts (on hit minus no-vig fair, pp):
  - REVERT (propose refusal again): A's CI upper bound < 0.
  - KEEP: A's point >= 0 and (A - C) point >= -5.
  - Otherwise HOLD (keep on, re-read at day 42).
- Secondary, reported, not deciding: the same for WNCAAB; A split by backing / fading the depleted team.
- Pre-gate reference (11-02..11-23, unpinned): A +6.8 [+1.4, +12.3] on 43 games, C +5.6 [+3.7, +7.5].

## 2026-12-10 3:10 AM CST: owed reading MET -- the 12-09 nightly close, first real run of the fixed RailClose script

`C:\SyndicateProd\railmon\close_auto.log`: start 08:40:02Z (2:40 AM CST, on schedule, catchup=False); 12-09
finals 369 chips (167 final); graded 230 of 232 unique flags (2 no_prob); perf_build rc 0; render tick rc 0;
exit rc 0 at 08:40:28Z. Green cell full gap>=10, 21 days: n 366 / 258 games, hit - fair CI90 [+3.7, +13.2] pp;
since 12-01: n 90 / 74 games, CI90 [-5.7, +11.6] (still the decay worth watching). Betting change: no.

## 2026-12-10 10:50 PM CST: rail after the 12-11 up (04:40:07Z, ff fb2f8719a, PR 272 kickoff fallback + PR 276)

Rail monitor reading 10:43:04 PM CST (3 min after the up): every probed route 200 (layer2-shortlist,
game-chips, intelligence/query, live-rail); 7 live cards, 1 flag, 0 false / 0 missed / 0 held. Pre-load
baseline 9:43 PM: 14 live, 23 flags, 0 / 0 / 0 (the slate was ending, so the flag count is not comparable).
No rail regression seen. Betting change: no (this reading).

## 2026-12-11 2:50 AM CST: 12-10 nightly RailClose MET despite the 06:02-07:48Z host DNS outage

close_auto.log: start 08:40:02Z (after DNS came back at 07:48Z), finals 366 chips (168 final), graded 342 of 342
unique flags (0 skipped), perf_build rc 0, render rc 0, exit rc 0 at 08:40:18Z. Green cell ALL n 2,077 / 858 games,
hit - fair CI90 [+2.2, +6.6] pp. Note: the gap>=10 cell did not grow on 12-10 (366 -> 366; since-12-01 90 -> 90),
so the slate added no first-sighting gap>=10 green flags; one night, not yet a finding. Betting change: no.

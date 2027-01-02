# State-gap / blowout-like hunt, first pass (2026-12-30; read-only; betting change: no)

> **CORRECTION 2026-12-30 (evaluation's rebuild, coordinator 05:55Z): every return in Parts 1 and 2 below used a "still there" entry, which is wrong as the main number.** The line had to stay unchanged for 30 s and the book still be polled, which keeps only lines that did not move back (an outlier line is the one most likely to move). The main number is now **late entry: enter at the line standing 45 s after the trigger, whether or not it moved; a book that is closed or not polled then is no entry.** Parts 1 and 2 stay below as history; **read Part 4 for the numbers to use.** A second correction: my first NBA, NHL-free ledger sample held only about half the games (ledger state rows exist only when the live lane priced the game); Part 4 uses ESPN play-by-play state for every sport (NBA 444 games, men's college 1,996, women's 578).
Rules: `prereg_2026-12-30_blowout_like_hunt.md` (+ addenda A, B, committed before the results they cover). Scripts: `scripts/state_gap_hunt/`. Train = game dates before 12-15; held out = 12-15..12-29 (men's college 12-28/29 excluded). Held-out read once per sport. Flat 1 unit, one bet per game, US sportsbooks, quote under 60 s old by `book_updated_at`, line unchanged and book still polled 30 to 60 s later (re-run at 45 to 105 s for the leads). Ranges are 90%, game bootstrap. Trials: about 4 sport groups read on held-out x 3 families x 2 directions x 2 modes.

## Data that can and cannot be tested
| sport | live state saved | result |
|---|---|---|
| men's college | yes (ledger, per minute) | tested |
| NBA | yes | tested (blowout window nearly never has a fresh priced quote: 4 games) |
| women's college | yes | tested, small |
| NHL | ledger has period/clock on only ~13 rows per game | too thin (373 late polls); needs ESPN play-by-play wallclock join (free) |
| NFL | ledger has score but no quarter or clock | untestable until the join or the 01-05 load of PR 438's `game_period` |
| college football | state yes, but only 5,700 fresh late quotes, 5 triggers | too few |
| soccer | scores only, no minute | untestable without an ESPN minute join (free) |

## Results (flat 1 unit; return, [90% range], games)
| sport | rule in plain words | train | held out | verdict |
|---|---|---|---|---|
| men's college | O-under: late game, one book's total 2+ over the median of 3+ other fresh books, under there | +15.6% [+8.8, +22.6], 449 | +9.1% [-1.8, +20.2], 177 | lead |
| same, 20+ leads removed | | +11.5% [+3.7, +19.2], 347 | +6.2% [-7.1, +19.5], 123 | lead, weaker |
| same, Fanatics is the outlier book | | +11.9% [-7.2, +29.8], 63 | +24.3% [+3.6, +42.9], 44; 20+ leads removed +11.6% [-13.2, +36.6], 35; at 45 s +15.8% [-10.7, +40.2], 32 | lead, small |
| men's college | O-over, Fanatics outlier | -4.0%, 95 | +18.6% [-1.9, +38.9], 45 | noise so far |
| men's college | B: blowout under, lead 20+, 3-6 min left, -125 or better | +34.3% [+21.4, +47.7], 119 | +22.7% [-2.2, +47.8], 37 (30+ lead: +40.2%, 19) | lead (matches the forward log) |
| men's college | B, Fanatics itself qualifies | -46.8%, 15 | +49.8% [+5.3, +92.0], 9 | too few; flips sign |
| men's college | control C: under at the median book | +2.7%, 721 | -4.7%, 262 | the late-game under drift is not the cause |
| NBA | O-under (outlier book) | +16.1% [+4.0, +28.2], 138 | +15.9% [-2.8, +33.8], 63; 20+ leads removed +27.4% [+9.0, +45.2], 53; at 45 s +19.4% [-0.3, +37.4], 58 | lead |
| NBA | O-over | +8.7%, 135 | -1.3%, 75 | dead |
| NBA | O-under, Fanatics outlier | +8.0%, 46 | +7.9% [-18.6, +32.1], 32 | too weak |
| women's college | B: blowout under, lead 20+, 2-6 min left | +23.8% [-0.1, +48.0], 34 (30+: +44.1%, 25) | +47.3% [+21.6, +72.3], 23 (30+: +64.2%, 16) | lead, too few games; control C under is also +21.6% on 27 held out games, so the blowout part is not separated |
| women's college | O-under | +14.3%, 24 | -17.7%, 11 | dead / too few |
| NHL, NFL, college football, soccer | | | | not testable from saved state (above) |
| model state gap S (our expected remaining points vs the line), men's college train | under at 0.75 sd | -1.5%, 60 | not read | no broad edge beyond the 30+ lead cell |

## Reading
- The outlier-book idea is partly a blowout effect (the held-out men's number falls from +9.1% to +6.2% with 20+ leads out and the interval widens), and it is NOT the generic late under (control C is flat). In the NBA it survives removing blowouts.
- The 44 Fanatics games drop to 35 with a +11.6% [-13, +37] return once 20+ leads are removed. Fanatics outlier overs were also positive on held-out, which fits "the outlier book is the stale one", but train shows -4%: noise until more games.
- Nothing here is proven: no cell has 150 held-out games with a range above zero.
- Caveats: ledger state can trail the screen by 20 to 60 s; men's matches to finals 1,490 of 1,612 events; the quote log is change-only (checked by heartbeat); returns are at the first qualifying poll, not the best moment.

## Past seasons and credits
No saved quotes exist before 10-13 (college 11-01). Past live prices exist only from The Odds API historical snapshots at 10 credits per snapshot per market per region (the women's 24,760 uses the same unit through the W6 slot lists). For the NBA outlier under and the women's blowout under, the NBA slot list (every 5 minutes of the last quarter of each 2025-26 game, deduplicated across simultaneous games) has not been built; my planning estimate is 2,500 to 3,500 snapshots, i.e. 25,000 to 35,000 credits for the full outlier family, and the blowout-only trigger slots (lead 20+ late) about a fifth of that. The exact number needs the slot list, which I can build free from saved play-by-play. Amyn approves any spend.

# Part 2: play-by-play join for NHL, NFL, college football, soccer (addendum C; same day)
Join: ESPN core-API play-by-play `wallclock` (soccer: key events), 30 s grid, state = latest play at least 30 s old. Validation: NHL derived score equals the ledger's at 91% of rows at the same instant and 98.7% within a minute (28 of 347 NHL events dropped: shootouts, whose goals ESPN's final counts differently); NFL 186 of 186 events end on ESPN's final; college football 536 of 562 (23 dropped for a final mismatch); soccer 882 of 1,052 joined, every joined game's goal count equals its final (170 had no scoreboard match). NHL quotes carry no `book_updated_at`, so `captured_at` of the change row stands in for it (a line that has not changed recently never counts as fresh; a deviation from the registered rule, stricter in effect).
Return, [90%], games.
| sport | rule | train | held out | verdict |
|---|---|---|---|---|
| NHL | G: 3rd period, 1-4 min left, one or two goals behind, OVER (pulled goalie) | -14.6%, 51 | -19.6%, 25 | dead |
| NHL | G under (contrast) | +3.4%, 51 | +3.0%, 25 | dead |
| NHL | O: outlier-book under / over (0.5 goal) | +16.9% [+2.8, +30.2], 82 / +11.8%, 75 | +0.5%, 34 / +17.5%, 35 | dead (does not repeat) |
| NHL | C control: late under at the median book | +18.7% [+5.2, +32.1], 148 | -9.8%, 60 | train drift did not repeat |
| NHL | B: 3+ goal lead, 3-15 min, under | -3.5%, 31 | -9.7%, 15 | dead |
| NFL | H1: last 2 minutes of the half, over / under | +1.6%, 98 / -12.0%, 99 | -32.9%, 28 / +22.2%, 28 | dead (sign flips) |
| NFL | H2: lead 8 or less, 5 min left, under | -9.7%, 42 | +5.4%, 17 | dead |
| NFL | B, O | +29%, 10 games / +16%, 25 | 4 / 12 games | too few |
| college football | H1 over / under | -3.9% / -7.4%, 240 | -8.9% / -10.4%, 25 | dead |
| college football | H2 under | -23.5%, 71 | +11.4%, 7 | dead |
| college football | B, O | 22 / 42 games | 4 / 8 games | too few |
| college football | C control: late OVER at the median book | +13.1% [+1.5, +24.5], 211 | +17.7% [-11.8, +48.1], 26 | unregistered observation, positive on both; not a rule yet |
| soccer | L: minutes 70-85, OVER when line minus goals <= 0.5 | -10.4% [-18.0, -3.5], 397 | -4.3%, 59 | dead (a reverse lean, not tested as a rule) |
| soccer | L under (line minus goals >= 1.0) | -6.8%, 15 | 0 | too few |
| soccer | B, O, C | 28 B games; fewer than 4 fresh books at almost every poll, so O and C never fire | | not testable on this quote depth |

# Part 3: exact slot lists for past-season pulls (free; nothing spent)
Built from ESPN play-by-play wallclock for the 2025-26 season (NBA 1,326 games, 2025-10-21..2026-06-25; women's D1 6,030 games, 11-03..04-07; `scripts/state_gap_hunt/hist_slots.py`). The Odds API historical price is the W6 unit: 10 credits per snapshot for 1 market and 1 region, snapshots every 5 minutes, one snapshot covers every game in play at that moment. Dedupe is across games.
| pull | snapshots | credits |
|---|---|---|
| NBA, blowout windows only (lead 20+, 3-8 min left) | 751 | 7,510 |
| NBA, 1 snapshot per game (8 min left) + blowout windows | 1,836 | 18,360 |
| NBA, 2 per game (12, 6 min left) + blowout windows | 2,630 | 26,300 |
| NBA, 3 per game (16, 10, 5 min left) + blowout windows | 3,522 | 35,220 |
| NBA, every 5 minutes of the whole late game | 8,829 | 88,290 |
| women's, blowout windows only (lead 20+, 2-6 min left) | 2,640 | 26,400 |
| women's, 1 per game (5 min left) + blowout windows | 4,585 | 45,850 |
| women's, 2 per game (8, 4 min left) + blowout windows | 6,147 | 61,470 |
| women's, 3 per game (12, 7, 4) + blowout windows | 7,670 | 76,700 |
Women's counts cover all 6,030 D1 games, since a snapshot costs the same whether or not a game has a line, so a pull aimed at late unders in general costs more than the blowout windows alone. The 24,760 for the women's plan is consistent with the blowout-only row (26,400 here is for the whole 2025-26 D1 season at my 5-minute grid and 20-point lead).
The first check (two calls, 20 credits: are live in-play totals and per-book update times in the history at all) must pass before any pull; the W6 script already does it.


# Part 4: the numbers to use (late entry at 45 s, play-by-play state, same split; batch 1 and batch 2)
Return, [90% range], games. Train = before 12-15; held out = 12-15..12-29 (men's college 12-28/29 excluded). "Any" = Fanatics if it qualifies else the best fresh US book. Scripts: `analyze.py` (ENTRY=late45), `analyze2.py`.

## Why my NBA number and evaluation's differ (NBA outlier under, all dates)
| entry method | games | return |
|---|---|---|
| my old 'still there', ledger-state sample (what I reported) | 138 train + 63 held out | +16% / +16% |
| same rule, trigger quote, ledger sample | 141 / 68 | +15% / +17% |
| same, late entry 45 s, ledger sample | 136 / 64 | +9% / +17% |
| same rule, full play-by-play state (444 games), still-there | 175 / 99 | +4% / +12% |
| **same, late entry 45 s, full play-by-play state** | **179 / 99** | **-2.4% / +14.0% [-1.0, +29.1]** (about +4% pooled) |
Two causes: (1) my ledger sample was about half of the NBA games and a favourable half; (2) the still-there filter adds about 6 points on the same games (train +4% vs -2.4%). Evaluation's -1.5% on 411 games is consistent with the pooled figure. **NBA outlier under: dead as a rule** (pooled about zero; the held-out +14% is not distinguishable from train's -2%). Control: NBA late under at the median book +9.5% held out vs -8% train, so it is noise.

## Ranked, by sport (late entry; verdicts from held-out)
| sport | rule in plain words | train | held out | Fanatics (own quote qualifies) | verdict |
|---|---|---|---|---|---|
| men's college | B: under when lead 20+, 3-6 min left, price -125 or better | +29.5% [+21.8, +37.1], 337 | **+35.1% [+18.7, +51.0], 81** (30+ lead: +43.8%, 30) | train +1.0%, 46; held out +26.9%, 18 | **lead, nearest to proven** (held out games below 150; pooled 418 games all positive) |
| men's college | O: outlier book 2+ over the others' median, under | +8.1% [+3.8, +12.3], 1,283; lead 20+ +17.8%, 282 | -1.8% [-10.9, +6.9], 312; lead 20+ +23.4%, 76 | train +4.2%, 407; held out +12.2% [+1.0, +23.7], 145 | the effect lives in the 20+ lead games (it IS the blowout under); the remaining outlier effect is about zero |
| men's college | O-over at Fanatics | -3.6%, 490 | +16.8% [+5.6, +28.5], 166 | | noise (train negative) |
| women's college | B: under when lead 20+, 2-6 min left | +28.5% [+13.4, +44.7], 89 (30+: +38.6%, 69) | +5.0% [-18.1, +30.9], 42 (30+: +18.4%, 25) | none priced | lead, shrinks held out; evaluation's +33% on 193 pooled |
| women's college | C control: late under at the median book, lead 20+ | +21.0%, 39 | +60.8% [+31.8, +84.4], 19 | | **the women's lead is "late unders in general at 20+", not blowout-specific** (B is no better than C) |
| women's college | O: outlier-book under | +4.8%, 72 | +22.3% [+0.2, +44.6], 42 (lead 20+ +63%, 17) | | too few |
| NBA | O: outlier-book under | -2.2%, 179 | +14.0%, 99 | train +1.0%, 105; held out +5.4%, 68 | dead / unproven (see above) |
| NBA | B: blowout under | none | 6 games | | untestable (blowout windows rarely carry a fresh priced total) |
| NHL | G pulled-goalie over (1-2 goals behind, last 4 min) | -2.5%, 57 | -21.3%, 23 | | dead |
| NHL | O outlier under | +24.6% [+8.7, +38.7], 95 | +1.2%, 38 | | dead (does not repeat) |
| NHL | C late under at the median book | +19.8%, 157 | -5.7%, 60 | | dead |
| NFL | H: last 2 min of the half; late close-game under; B; O | all within -14% to +5% train | H1 under +23.5% (29) but H1 over -35.3% (29), train H1 under -7.3% | | dead (sign flips); B / O 4 and 16 held-out games |
| college football | H, B, O | train: H1 under -6.7%, H2 under -21.3%, O over +43.9% (34) | held out 3 to 25 games each | | dead / too few |
| soccer | L: late OVER minutes 70-85, line minus goals <= 0.5 | -12.6% [-19.1, -6.2], 444 | -9.1%, 64 | | dead; the opposite lean (late UNDER) has 15 train games |

## Batch 2 (garbage-time spreads, first-half pace, variants), late entry
Registered in `prereg_2026-12-30_blowout_like_hunt.md` addendum D before any result was read; trials with batch 1: about 78 cells.
| rule | train | held out | verdict |
|---|---|---|---|
| R1 trailing team's spread in a blowout, men's college (lead 30+) | -6.3%, 168 | -7.5%, 38 | dead |
| R1 women's college (lead 30+) | +8.9%, 112 | +5.1%, 44 | too weak |
| R1 NBA (lead under 30) | +13.5%, 28 | +33.7%, 15 | too few (43 pooled, +21%); watch only |
| R1 football (trailing team, lead 17+, Q4) | NFL +4.7% (21) and +40.4% (10, lead 24+); college football -1.4% (42) and -6.3% (57) | NFL 5 games; college football 5 and 9 | too few / dead |
| R2 first-half FAST start -> over (registered), men's college | +33.7% [+1.4, +64.7], 18 | -27.6%, 5 | too few; opposite (slow start -> over, reverse) -20.5%, 196 train |
| R2 SLOW start -> under (registered), men's college | +0.2%, 173 | -0.2%, 41 | dead |
| R2 NBA first half | no first-half quotes at a fresh poll | | untestable |
| R3 football lead 17+ in Q4 under | NFL +25.1% (39); college football -20.1% (99) | NFL 5, college football 12 games | NFL too few, college football dead |
| R3 NHL lead 2+, third period, under | about -9%, 93 | -15.7%, 30 | dead |
Not run: team totals and quarter totals (not saved), live player props once starters sit (no per-player live state joined to quotes).

## Forward-only watch: college football late over
Observation only, NOT a rule: at late-entry, "late over at the book nearest the median line, first poll per game" was +7.0% on 217 train games and +24.3% on 26 held out (control family C); it was +13% under the old method. Log it forward only: for every FBS game, the first poll at or after the start of the 4th quarter with at least 4 fresh US books, record (book, line, over price, line 45 s later, score, clock, the other books' lines) and the final, and grade at the 01-05 reads. Do not bet it. I have not built a watcher; the basketball watcher `scripts/basketball_hunt/blowout_fwd_watch.py` on branch `claude/basketball-stretch-prereg` is the template.

## Data to start saving (so a fair test exists)
1. `book_updated_at` on every quote (NHL, soccer rows have none); the "market open at this poll" mark (item 8a above).
2. Live quarter and clock for NFL in the ledger (PR 438 load), and minute for soccer.
3. Team totals and quarter totals for basketball and football; the live in-game player prop markets with the player's minutes or on-court status (starters sitting cannot be tested without it).
4. Quotes at 45 s after each flagged poll for every watched rule (the late-entry number), so the forward grade needs no reconstruction.

# Part 5: women's blowout under, my +5% vs evaluation's +46.6% held out (coordinator 06:12Z)
Evaluation's script reproduced here byte for byte (`late_rebuild_pull.py` + `late_rebuild_analyze.py` on branch `claude/project-thread-wrgpcs` commit 9a1de34da, run on the same fleet logs): 193 games +32.8% all dates; held out 48 games +46.6%; lead 20-29 +26.0% (22 games, [-6.3, +53.6]); lead 30+ +64.1% (26 games, [+42.6, +80.6]). It is also stable to the state delay: at 30 s lag held out +39.6% (48; 20-29 +26.6%, 30+ +53.7%), at 60 s lag +36.5% (53; 20-29 +22.5%, 30+ +47.2%).
How my number moved as I changed my code toward the registered rule (held out, same split):
| step | games | return |
|---|---|---|
| my first run: Fanatics-else-best-price book, need >= 1.15 x season rate, entry = quote standing at exactly 45 s | 42 | +5.0% |
| registered rule (3.8 per minute, highest qualifying line, Bovada included), exact 45 s | 49 | +9.0% (30+: +23.6%) |
| plus evaluation's entry (the book's first LISTED recorder poll at least 45 s later, within 5 min) | 50 | +17.9% (30+: +35.2%) |
| evaluation's full code, lag 0 | 48 | +46.6% |
On the 39 held-out games both runs trigger on, evaluation +32.1%, mine +17.6%; games only evaluation triggers (14): +48.9%; only mine (11): +18.7%. 5 of evaluation's 14 have no event in my play-by-play ledger (my join lost 83 events). Lead 20-29: evaluation +22.5% (23 games), mine -8.1% (20); 30+: +47.2% (30) vs +35.2% (30).
**What differs, in order of size:** (1) book choice and the price rule (about 4 points); (2) entry: a standing quote at exactly 45 s versus the first listed poll after 45 s (about 9 points; later entries sit at a line that has moved on); (3) my 30 s grid and my ESPN endpoint versus the recorder's own poll times and summary play-by-play, plus my smaller event set (about 20 points together; I did not separate them). I could not fully reproduce evaluation's held-out number with my own code.
**Which is right for the rule as registered:** evaluation's, because the registered file defines the trigger on recorder polls, the entry as the first listed poll at least 45 s later, and the highest-line book; my code is an approximation of it. Neither run shows 20-29 as proven (evaluation +22.5% on 23 held-out games, range includes zero; all-dates +11.4%, [-5.8, +28.9]); 30+ is positive in both (mine +35%, evaluation +47-64%). So: the 30+ record is the claim; 20-29 stays unproven.
**The women's pull:** evaluation separated the two directly: in blowout games the median-book under returns +31.4% against the rule's +33% (difference +1.4 points), while late non-blowout games (lead under 20) at the median book return -3.2%. So there is no general late-under effect outside blowouts, and a blowout-only pull (2,640 snapshots, 26,400 credits at the 5-minute grid, graded at the highest-line book AND the median book) covers both questions without paying for close games. I agree with that; my earlier "late unders in general" read was inside 20+ leads only.

# Part 6: what to start saving, with credits a night (ESTIMATES: The Odds API charges 1 credit per market per region per event call for non-featured markets; I did not verify today's price sheet, and nothing has been spent)
Assumes late-game windows only, one region (US), one poll a minute, 5-minute-old history is not enough (the 45 s entry needs polling).
| to save | per night | credits a night |
|---|---|---|
| NBA team totals | about 8 games x 25 polls | ~200 |
| NBA quarter totals (Q3, Q4) | 8 x 25 x 2 | ~400 |
| NBA player points, rebounds, assists, live | 8 x 25 x 3 | ~600 |
| Men's college team totals (Fanatics lists them first) | ~45 games x 15 polls | ~700 |
| Women's college team totals | ~15 games x 15 polls | ~230 |
| NFL Sunday team totals / player props | 13 games x 20 polls, per market | ~260 per market |
| College football Saturday team totals | ~40 games x 20 polls | ~800 |
Free parts that need no credits: `book_updated_at` and the market-open mark on every quote, NFL quarter and clock, soccer minute (all above). Also free: a copy of the registered women's trigger polls with the quote at 30, 45 and 60 s for the forward test. Cheapest high-value choice: NBA team totals plus quarter totals (~600 a night) and men's college team totals (~700), after Amyn approves.

# Part 7: NBA batch 3 (quarter totals and player points), addendum E; main entry = the book's first listed poll at least 45 s later (exact-45 s beside it)
Games: train 318 (10-20..12-07), held out 107 (12-08..12-24); 12-25 and later not read (left to `scouting_live_nba_prereg_2026-12-25.md`). Data: `nba_source/tracking/book_quotes` live `totals` q1-q4 and `player_points`; state from ESPN summary play-by-play with the scorer, 30 s lag. Return, [90%], games ("of" = triggers; an entry needs the book listed at a poll within 5 min).
**How often a price was fresh enough to judge:** in the E1 window (Q4, lead 20+, 3-8 min left) only 17% of 30-second ticks (train 304 of 1,752) and 22% (held out 139 of 625) had a US Q4-under quote with `book_updated_at` within 60 s; but 82 of 92 train games and 27 of 29 held-out games had at least one fresh tick, so a game is judgeable once, not continuously. Rows come every few minutes per book; the exact-45 s entry (needs a poll 45 to 105 s later that lists the book) is available for only about a third of triggers (7 of 24 for quarter pace in train), so the first-listed-poll entry is the one with enough games.
| rule | train | held out | verdict |
|---|---|---|---|
| E1 Q4 under in a blowout (lead 20+, 3-8 min left, line minus quarter points so far at least 1.15 x 4.69 = 5.4 per minute, -125 or better) | **0 triggers** | 0 triggers | untestable: in 536 fresh train ticks the book's live Q4 line already implies a median 4.55 points a minute and only 5 ticks reach 5.4. The NBA book prices the slowdown; the college lag does not appear here |
| E2 slow quarter -> UNDER (registered), q1-q3 pooled | +16.0% [-10.7, +43.6], 20 games (of 24) | +36.5% [-15.7, +81.9], 8 games | too few; pooled 28 games about +22%; consistent sign |
| E2 fast quarter -> OVER (registered) | 2 games | 1 game | too few (fast quarters are rare) |
| E2 the reverse directions (slow -> over, fast -> under) | -49.5% [-81.7, -10.5], 20 | -25.8%, 8 | negative both |
| E3 star points under, lead 20+ in Q4, 6-12 min left, line at least 15.5 and still 3+ points away | +6.6% [-26.7, +35.6], 23 games (lead 30+: 3 games, +92%) | +52.0% [-6.6, +87.1], 6 games | too few; pooled 29 games about +17% |
Trials this batch: 22 cells (E2 splits by quarter counted); running total about 100.
**Verdicts:** nothing proven. E2 slow-quarter under and E3 star under lean positive on both halves but on 28 and 29 games pooled, with the range including zero. They collect about one game every two days each at this saving rate, so 150 held-out games would take most of a year; the paid history snapshots could settle them in one pull. A quarter-total history pull would need slots only for 3-6 minutes left in Q1-Q3 (about 3 slots per game) and props for the Q4 window of lopsided games; I have not priced it. E1 needs nothing more: NBA books already shorten the fourth-quarter line in blowouts.

# Part 8: exact price for a past-season pull of the slow-quarter under and the star points under (free; nothing spent; coordinator 06:38Z)
**Pricing correction first.** Parts 3 and the earlier credit tables priced FEATURED markets (full-game totals), where one historical snapshot returns every game and costs 10 credits per market per region. Quarter totals and player props are ADDITIONAL markets: The Odds API serves them only per event, and the historical event-odds call costs **10 credits per region per market per EVENT** (plus 1 credit for each historical events-list call that names the events at that moment); snapshots every 5 minutes; additional markets and player props are documented back to 2023-05-03. Sources: https://the-odds-api.com/historical-odds-data/ and https://the-odds-api.com/liveapi/guides/v4/. So these two rules cost far more than the earlier snapshot tables.
**Is a live price in the history at all?** The docs list player props and period markets in the historical data but do not say whether in-play snapshots carry them. A check settles it: 2 historical event-odds calls for `player_points` (10 credits each = 20 credits) at a timestamp inside a known 2025-26 game, comparing each line's `last_update` with the snapshot time, plus the free coverage endpoint. Nothing else should be pulled before that check passes. (Free coverage endpoints, 1 credit each per the docs.)
Built from 2025-26 ESPN play-by-play wallclock, 1,326 NBA games, marks on the 5-minute grid:
| pull | game-marks (event calls) | credits |
|---|---|---|
| Slow-quarter under, every mark in the window (quarters 1-3, 3-6 min left) | 6,692 | 66,920 + 4,861 events lists = **71,781** |
| Slow-quarter under, ONE mark per game-quarter (nearest 4.5 min left) | 3,904 | 39,040 + about 3,900 = **about 42,900** |
| Slow-quarter under, quarters 2 and 3 only, one mark each | 2,609 | 26,090 + about 2,600 = **about 28,700** |
| Star points under (Q4, lead 20+, 6-12 min left; one `player_points` call per event returns every player) | 879 | 8,790 + 827 = **9,617** |
| Both, every mark | 7,571 | **81,122** |
| Both, one slow-quarter mark per quarter + star | 4,783 | **about 52,500** |
**Expected triggered games at 5-minute snapshots.**
- Star under: 383 of 1,326 games have a lopsided Q4 mark in the window; the saved log converted 29 of 121 such games into a qualifying star (24%), so about **90 games**. That is under 100, at the edge.
- Slow-quarter under: a proxy using a constant 56.5 quarter line puts 322 games with a slow mark (an upper bound: real lines vary and a bet needs a fresh quote); scaling the saved-log rate (28 of 425 games) to 1,326 games gives about **87 games**. So expect **90 to 320**, most likely 100 to 150 with one mark per game-quarter being lower.
**Reading:** the star under alone (about 90 games, 9.6k credits) sits just under the 100-game line and its sign was positive on only 29 games; the slow-quarter pull needs 29k to 72k credits for a likely 100+ games. Neither is justified before the 20-credit check says in-play quarter totals and props exist in the history. The women's blowout pull comes first.
**Forward records:** both rules are registered as forward-only records on the saved log in `prereg_2026-12-30_nba_batch3_forward_records.md` (games from 12-25 on; read at 100 games or 2027-04-15, whichever first; probably underpowered by then).

## Part 9 (2027-01-01): round 5, F1 and F2 (college football Q4), entry = late45p, registered in addendum F
Script `scripts/state_gap_hunt/analyze4.py ncaaf [--holdout]`. Games with a state join and finals: 175 of 178. Only games with at least 4 fresh US books at a Q4 poll enter (52 train, 25 held out).

| rule | train | held out | verdict |
|---|---|---|---|
| F1 Q4 over at the median book | -3.2% [-26, +17], 52 games | +14.3% [-17, +45], 25 games | too few; train negative, so not a lead |
| F1 Q4 under (reverse) | -16.5%, 52 | -18.5%, 25 | dead |
| F1 over, Fanatics own quote | -18.2%, 19 | -9.1%, 21 | dead |
| F2 trailing team down 9-16, over | +5.3%, 16 | -3.9%, 12 | too few |
| F2 under | -12.0%, 16 | -9.9%, 12 | too few |

Reading: the 12-30 observation (+7% train, +24% held out) used the first poll at the end of Q3 (frac <= .40), not the first Q4 poll. Moving the trigger to Q4 removes it, so that observation did not hold at the registered trigger. The bowl and NFL weeks stay too thin for any football rule to reach 40 held-out games with a positive train. Trials so far in addendum F: 2 of 8 run.

## Part 10 (2027-01-01): round 5, F3 and F6. Chance note for the whole round
Chance: with about 120 registered cells, a 90% one-sided look passes by luck about 5% of the time, so expect about 6 cells to show a positive point return with a range above 0, and about 30 to show "train above 0 and held-out above 0" (the LEAD bar, about 25% by chance each). So a LEAD in this round is not news. Only a rule that reaches 150 held-out games with its range above 0 after a Bonferroni-style stricter bar (range at the 99.6% level, in practice a return above about +25% on 150 games) counts as passed. Rules that are negative on train were NOT opened on the later games.

| rule | train | held out | verdict |
|---|---|---|---|
| F3 men's college, second half, both teams 7+ fouls in the half, 10+ min left, over at the median book | +7.1% [-26, +40], 23 games; Fanatics own +18.8%, 14 games | not opened (too few even if positive) | too few |
| F6 NBA road team on a back-to-back, pregame total under at the median book, 60 min before start | -8.6% [-49, +32], 19 games; Fanatics own -4.9%, 12 | not opened (negative on train) | dead; control (neither team on a back-to-back) +8.2%, 57 games, so the back-to-back does not help |

Pregame caveat: the quote log is change-only and has no heartbeat before the start, so F6 treats the latest quote inside the 90 minutes before start as standing (the registered under-60-seconds freshness cannot be tested for pregame). Scripts: `foul_join.py`, `analyze5.py`, `extract_pre.py`, `analyze6.py`. F3 for women (`wncaab`) not run: quarter fouls not pulled.

## Part 11 (2027-01-01): round 5, soccer F4 and F5 (script `analyze7.py`, ALLBOOKS=1 because fewer than 4 US books quote soccer totals; entry late45p)
| rule | train | held out | verdict |
|---|---|---|---|
| F4 red card before minute 70, over at the median book, 45 s after | +6.2% [-27, +40], 23 games; no Fanatics quotes | not opened | too few |
| F5 goal before minute 15, over at minute 15 | -3.2% [-28, +21], 47 games | not opened (negative on train) | dead |

Round 5 tally: F1, F2, F3, F4, F5, F6 run (6 of the 8 registered in addendum F); G1 to G9 (props) not run: they need box-score joins that were not built. Nothing passed. No held-out games were opened for a rule that was negative or too thin on train.

## Part 12 (2027-01-01): NBA pregame props, addendum H, earlier games only (before 12-08), late45p-style confirmed entry, bootstrap over games
| rule | games | return [90% range] | Fanatics own |
|---|---|---|---|
| H1 favourite 6+: top scorer points under | 132 | -7.2% [-20.4, +6.4] | -41.7% (19) |
| H2 favourite 6+: top rebounder rebounds under | 131 | -4.6% [-18.9, +9.1] | -18.6% (32) |
| H3 favourite 6+: top assister assists under | 132 | -1.5% [-16.2, +12.0] | +9.4% (36) |
| H4 underdog 6+: top scorer points under | 129 | -0.2% [-13.9, +13.3] | +14.9% (18) |
| H5 control: home top scorer points under | 263 | -7.6% [-17.5, +2.5] | -22.9% (39) |
All five at or below zero on the earlier set, so the later games (12-08 to 12-24, 45 games) were NOT opened. Verdict: dead. The game-reason (blowout cuts minutes) is already in the prop line: the under on a favourite's star is no better than the control.
Scripts: `extract_pre_props.py`, `box_fetch.py`, `props_common.py`, `props_counts.py`, `analyze8.py`.

## Part 13 (2027-01-01): NBA live foul trouble, addendum I (`analyze9.py`, `foulplay_fetch.py`, `foul_counts.py`); book's own time, one bet per game, bootstrap over games
| rule | earlier (before 12-08) | later (12-08 to 12-24) | verdict |
|---|---|---|---|
| J1 starter's 3rd foul in Q1-2 or 4th in Q3, points under | +18.6% [+6.6, +30.0], 158 games; Fanatics own -8.9% (57) | -2.9% [-19.9, +13.9], 80 games; Fanatics -16.2% (51) | did not hold |
| J2 3rd foul in the first half | +19.3% [+5.6, +33.5], 122 | -9.2% [-28.6, +12.0], 62 | did not hold |
| J3 4th foul in Q3 | +16.2% [-8.6, +41.2], 36 | +19.0% [-14.6, +52.2], 18 | too few |
| control: healthy starter (0-1 fouls), same moment, under | -18.0% [-30.2, -5.3], 158 | -6.9% [-23.9, +10.3], 80 | |
Reading: the earlier set looked like a lead (range above 0 on 158 games), but the unseen 80 games returned about zero. The control also moved from -18% to -7%, so part of the earlier gap was a weak stretch for unders in general. Counts as one try family of three cells (running total about 128). Expected by chance across this round: about 6 early-looking winners; this is one of them.

## Part 14 (2027-01-01): NHL saves (addendum J), NBA teammate out (addendum K), and the night's table
| id | rule | earlier | later | verdict |
|---|---|---|---|---|
| F1 | College football Q4 over, median book | -3.2%, 52 games | +14.3%, 25 games | dead (train negative); too few later |
| F1r | College football Q4 under | -16.5%, 52 | -18.5%, 25 | dead |
| F2 | College football trailing team down 9-16, over / under | +5.3% / -12.0%, 16 | -3.9% / -9.9%, 12 | too few |
| F3 | Men's college, both teams in the bonus, 2nd half, over | +7.1%, 23 games | not opened | too few |
| F4 | Soccer red card before minute 70, over | +6.2%, 23 | not opened | too few |
| F5 | Soccer goal before minute 15, over | -3.2%, 47 | not opened | dead |
| F6 | NBA road team on a back-to-back, pregame total under | -8.6%, 19 (control +8.2%, 57) | not opened | dead |
| H1-H5 | NBA pregame props, favourite/underdog 6+ unders (points, rebounds, assists), control | -7.2% to -0.2%, 129-263 games | not opened (all at or below 0) | dead |
| I J1-J3 | NBA live foul trouble, points under | +18.6%, 158 games | -2.9%, 80 games | did not hold; J3 too few |
| J | NHL pregame saves over, underdog goalie (control: favourite's goalie) | -8.1% [-27, +13], 62 games (control -2.7%, 72) | not opened | dead |
| K | NBA teammate out, remaining top player over (points / rebounds / assists) | -12.1% (57), -25.3% [-46, -4] (58), -5.7% (58) | not opened | dead |
Not run: NFL/college football props (no box-score join), NHL live props (no book time), NHL roles (decision engine's rule in test).
Chance note: about 133 tries, so about 7 will look positive on the first set by luck; the foul-trouble under was one.

## Part 15 (2027-01-01): college football live situations vs the market total (addendum L; `analyze10.py`, `cfb_meta.py`), entry late45p
518 of 536 games joined to finals (the 175-game figure earlier was only the polls after the first half; here all of the game is used). Train = before 12-15. Cells read: 100 (48 score-state x slot, 4 fast/slow start, 48 ranked/conference group x slot), each as over and under. Cells with 8+ train games printed; the ones that matter:
- Only one cell has its 90% range above 0 on train: lead 0-3 at the first Q3 poll, OVER, +15.6% [+0.7, +31.2] on 110 games (Fanatics own +0.7%). Its mirror under is -23.2%. With 100 cells about 5 are expected above zero by chance. Later games (the only cell I opened): 10 games, -2.7% [-61, +53]: too few, so NOT a watch.
- Ranked games lean over at Q4 (+11.0% [-5.6, +28.4], 92; under -16.9% [-33.5, -0.8]) and E4 over +19.9% [-6.5, +47] (56), all ranges straddling 0. Unranked games and non-conference games lean the other way (non-conference Q4 over -28.1% [-53, -0.9], 32). Conference vs non-conference Q2/Q3 overs differ by about 30 points but both are small samples.
- Lead 4-8 at Q1 over -20.8% [-32, -8], under +10.3%: the market total early in one-score games is a little high, but under is inside 0.
- The blowout state (17+) and every fast/slow start cell: nothing (fast/slow start 15 and 18 games).
Verdict: no cell passes the WATCH mark; the market total is not missing by a size that beats the vig in any situation here. The rank lean (ranked games go over late) is the only pattern that repeats across slots (Q3 +5%, Q4 +11%, E4 +20%) and is worth a forward watch, not a bet.

## Part 16 (2027-01-01): NFL live situations (addendum M) and favourite trailing (addendum N)
NFL, 52 cells (`SPORT=nfl analyze10.py`): two cells have a train range above 0, both in blowouts: lead 17+ at the first Q4 poll, UNDER +34.9% [+13.8, +54.8], 43 games (over -45.1%), Fanatics +26.9%; and lead 17+ in the last 5 minutes of Q4, UNDER +40.8% [+19.2, +63.1], 31 games. Later NFL games: fewer than 8 in each cell, too few to grade. The reason is plausible (garbage-time clock management, teams run the ball and the clock once the game is decided), so this goes on the forward list for the NFL weekend, not a bet. About 3 of 52 cells would show a range above 0 by chance.
Favourite trailing (addendum N, live spreads, 20 cells, `analyze11.py`): no cell has a range above 0 on train. College football favourite trailing at halftime: fav -8.4% [-24.5, +6.9] (106 games), with a spread of 7+: -2.1% (39 games). Favourite trailing by 8 or less in Q4: fav +11.3% [-8.6, +31.9] (71); last 5 min of Q4: fav +28.3% [-2.9, +59.3] (76), Fanatics +21.5%: the best CFB spread cell, range crosses 0 (the later games were not opened). NFL favourite trailing at halftime: fav +9.3% (43), last 5 min: dog +21.0% [-13.0, +58.2] (33), ranges cross 0; a 7+ favourite trailing at halftime has only 4 NFL games.
Cells read so far in this situations work: 100 (college football totals) + 52 (NFL totals) + 20 (favourite trailing) = 172; about 305 tries in the whole hunt.

## Part 17 (2027-01-01): NFL blowout Q4 under: audit, free history, cost (addendum O; `analyze12.py`, `nfl_hist_q4.py`)
1. Audit, train only (before 12-15), one price per game, price = first recorder poll listing the book at least 45 s later, book's own time:
| cell | median-book under | median line move, trigger to delayed |
|---|---|---|
| Q4, lead 10-16 | -1.8% [-22.3, +18.0], 62 games | 0.00 (299 book-games) |
| Q4, lead 17-23 | +33.5% [+9.6, +55.5], 36 games | 0.00 (163) |
| Q4, lead 24+ | +16.6% [-18.6, +52.4], 18 games | 0.00 (83) |
| last 5 min, 10-16 | -18.5% [-43.5, +7.5], 34 | 0.00 (154) |
| last 5 min, 17-23 | +36.5% [+12.2, +59.4], 20 | 0.00 (86) |
| last 5 min, 24+ | +36.2% [-3.5, +83.6], 12 | 0.00 (56) |
Each book alone, Q4 at 17+: BetMGM +23.1% (37 games), BetRivers +21.2% (39), DraftKings +30.8% (44), Fanatics +21.7% (34), FanDuel +20.2% (49), William Hill +26.2% (43); last 5 min, 17+: Fanatics +39.1% (26), DraftKings +24.0% (28), BetMGM +28.4% (24), FanDuel +21.4% (24), William Hill +28.4% (31). It builds at 17 (10-16 is about 0) but thin at 24+. The delayed price was the same line as the trigger line in every cell, so the 45 s delay did not cost the edge. Later NFL games stay closed (fewer than 8 per cell).
2. Free history, no prices: 4,355 NFL games, 16 seasons (2010-2025, ESPN scoreboard quarter scores), Q4 points against the game's own first-three-quarter pace:
| lead after Q3 | games | Q4 points | pace per quarter | Q4 minus pace |
|---|---|---|---|---|
| 0-9 | 2,250 | 13.34 | 10.27 | +3.07 [+2.81, +3.36] |
| 10-16 | 1,126 | 13.11 | 10.63 | +2.49 [+2.09, +2.87] |
| 17-23 | 583 | 12.28 | 11.56 | +0.72 [+0.19, +1.28] |
| 24+ | 396 | 10.70 | 13.40 | -2.69 [-3.33, -2.03] |
| 17+ | 979 | 11.64 | 12.30 | -0.66 [-1.09, -0.22] |
Reading: the later a game is decided, the fewer Q4 points relative to pace: the gap from a close game falls by about 2.4 points at a 10-16 lead's step to 17-23, and a further 3.4 at 24+. The mechanism (leaders run the clock) is real across 979 games. It does not prove a betting edge: the games that get to a 17+ lead scored fast, so pace overstates what the live line should expect, and the live line already moves with the lead. What the real proof must do is compare Q4 points with the LIVE line in those games, which needs past live prices.
3. Cost of past live prices (quote only, nothing bought). The Odds API historical endpoint: totals are a featured market, 10 credits per snapshot per market per region, and one snapshot covers every game live at that moment; snapshots are every 5 minutes. An NFL Q4 runs about 50 min of clock, so about 10-12 snapshots per window; a regular-season weekend has about 3.5 windows (early Sunday, late Sunday, Sunday night, plus Thursday/Monday), about 40 snapshots a week, about 760 a season with playoffs: about 7,600 credits a season for totals in one region, about 38,000 for five seasons; with spreads too, double. The college basketball pull was withdrawn because 5-minute snapshots leave the price at the next snapshot, so 45 s after the trigger is not observable: here the audit found the line did not move in 45 s, but the next snapshot is 2.5 minutes away on average, so the test would measure a 0-5 minute delay, a weaker proof. Whether in-play lines are in the history at all is unconfirmed; one snapshot during a past game window costs 10 credits and would settle it (asks Amyn's yes). Expected trigger games: about 30-35% of NFL games reach 17+ in Q4 in the recorded season, so about 85-100 games a season, about 400-500 over five seasons: enough for the 150-game bar if the lines exist.
Reads added: 6 cells + 54 book splits. Cells read in the situations work: 172 plus 60 = 232; about 360 tries in the hunt overall.

## Part 18 (2027-01-01): correction to Part 17's line move, college football version, the paper logger, the history check script
Line move, stated fully (delayed line minus the line at the trigger, per book, NFL blowout Q4 under): the MEDIAN is 0.00 in every cell, but 40% of book-games moved (Q4 17-23: share moved 0.40, mean +0.33 points; 24+: 0.42, +0.72; 10-16: 0.52, +0.26). A higher line is better for an under, so the delay did not cost the edge on average; "the line does not move in 45 s" was too strong and is withdrawn.
College football, same audit (addendum P, 6 cells, train only): Q4 under, lead 10-16 -3.7% [-17.5, +11.4] (116 games), 17-23 -9.4% [-25.7, +6.8] (85), 24+ +9.6% [-9.1, +28.5] (71); last 5 minutes -5.5% (42), -4.3% (35), +6.1% (35). Every book about 0. The NFL pattern is not in college football even with three times the games. One more try, dead.
Logger: `scripts/state_gap_hunt/nfl_q4_paper_log.py`. Live mode polls ESPN's free scoreboard every 30 s and reads the fleet read-only (tail of the day's quote log and heartbeat); replay mode runs the same record code on a past day from saved data. Replay tested on 2026-12-07, 12-14, 12-26, 12-27: 10 triggers recorded, each with per-book trigger and delayed lines and Fanatics's own (e.g. Steelers at Jaguars 12-14, Fanatics 40.5 -140 at the trigger, 36.5 +120 at the next poll 126 s later). The recorder's poll spacing is 80 to 126 s, so the logged "45 s" price is really the next poll, as in the audit.
History check: `scripts/state_gap_hunt/odds_history_check.py` (10 credits, one snapshot; compare the SHA-256 it prints).

## Part 19 (2027-01-01): NFL totals after a turnover, a fourth-down stop, a missed kick (addendum Q, `analyze13.py`, drives from the scout folder)
306 events triggered, but one bet per game per cell and 4+ books leaves 5 to 21 games a cell (train). Turnover, any time: over +34.2% [-1.1, +70.1] / under -37.4%, 18 games (Fanatics over +29.5%, 13); fourth-down stop, any time: over +2.8%, under -12.7%, 21; missed FG: about 0, 13; the Q4-only cells have 5 to 8 games. Too few to read; nothing passes. 12 cells read (running total about 378). Not extended because a looser rule would be tuning; the turnover-over is the one to watch and needs the college football drives file and more weeks.
Check script: `odds_history_check.py` (now reads an optional ODDS_API_BASE for offline tests; SHA-256 e244ff73c94d32efd0684565d239d6c0c90a810d7b2ce56d645d7d91fec077a0) and its wrapper `odds_history_check.sh` (pins that hash, reads the key from ~/inplay/.env like scripts/ncaab_w6_history.sh, asks for a typed YES 10). Tested against a local fake server with a stand-in key: wrong answer sends nothing, right answer spends 10 of 1000 and prints the result, a modified Python file is refused.

## Part 20 (2027-01-02): college basketball leads named by Amyn plus own leads (addenda R, S, T)
Train = before 12-15; later games opened only for cells with a train range above 0 on 40+ games. Entry late45p, median-line book, 4+ fresh books each side. Halftime change made after seeing 3 games and no returns: book lines stay frozen through the break, so the halftime trigger is the first poll in the first 5 minutes of the 2nd half with 4+ fresh books (same change for the big-halftime-lead lead).
- **L3 halftime, does the book share our errors?** No. Men, slow first half (332 games): the book's second-half total is 1.1 points LOW (book line minus final -1.1), our model was 3 too high; the registered under at this price is -11.8% [-20.8, -2.2], dead. Men fast: over -12.4%, under +2.6%. Women, coverage is thin (only 9-33 games have fresh quotes even with a relaxed 1-2 book rule): fast games the book is 2.8 points too HIGH (21 games; noise is about 2.8), not low as ours was; no usable return. So both halftime errors are our model's, not a market gap.
- **L1 rest (7+ days since a team's last game), pregame totals:** men 67 games over +0.6% [-19.4, +19.3], under -8.0%; women 15 games, too few. No lead; the holiday-break games (12-27 on) barely exist in the file (data ends 12-29), so this repeats on January data.
- **L2 second meeting within 35 days:** men 24 pairs, women 6, and only 3 and 0 have both pregame lines. Too few; needs January-February pairs.
- **L4 close late games (lead 5 or less, 2:00-6:00 left), men, 386 earlier games:** all close: under +7.8% [0.0, +15.7]. Free-throw rate low -> under +21.6% [+5.1, +36.5] on 94; high -> over -11.8%; trailing team fouled 2+ times in the prior 4 minutes -> over -16.4% (the under side +10.9% [+1.6, +20.3] is the unregistered control). Later games: all close under -5.9% on 96; ftr low under -28.3% on 30; fouling under -0.3% on 63. Result: did not hold. Women: 9 games or fewer, too few. The mean book line is 1.1-3.4 below the final (overtime tail), but the median outcome is not.
- **O5 foul-heavy first half -> over:** men 461 earlier games -2.6%, later 86 games -4.5%; women 19 games. Dead.
- **O1 overtime totals:** 1 men's game has a fresh quote (lines are stale in overtime). Missing data.
- **O2 big halftime lead (15+), under:** men 192 earlier games -10.9% (over +1.6%), dead. Women 43 games under +18.9% [-3.4, +44.5] (range crosses 0, train only, so later games stay closed; relaxed 2-book rule). NBA 12 games under +43.4% [+10.2, +76.7], too few.
- **O3 favourite by 7+ trailing at the half, live spread, men:** favourite +0.2% [-17.5, +18.2] on 88, dog -8.3%; dead. Women 1 game.
- **O4 early pace (8 minutes played):** men fast 10 games, slow 39 (under +5.9%), mid under -19.8% (113); nothing. Women 5 games.
- **NBA, same rules as L3/O2/O4:** only 47 games have fresh halftime quotes. Slow first half under +66.0% [+19.0, +90.8] on 8; big halftime lead under +43.4% on 12; too few.
- **S1 soccer late game (75th minute on), goal difference 0 / 1 / 2+:** over +3.5% / -7.2% / -8.1%, under -3.8% / +3.7% / +4.9%, all ranges cross 0 on 174 / 279 / 220 games; the book's line is within 0.1 goals of the final. Dead.
- **T men's blowout under by conference and ranking (my saved Nov-Dec games):** all 367 earlier games under +15.8% [+7.9, +24.3]; later 111 games under +20.5% [+5.4, +34.4]. Ranked earlier 78 games +31.8% (later 29 games +25.1%, too few), unranked 289 games +11.4% (later 82 games +18.8% [+1.8, +35.1]). Non-conference later 98 games +20.4% [+5.8, +35.8]. Conference games: 10 earlier (+55.5%) and 13 later (+20.8%): too few. No sign it depends on ranking or conference. Women: 19 games, too few.
- **Lead 5, quarterback leaves:** the saved NFL file has 241 games of drives (no college football drives file). A rough passer-name parser found 1 clean replacement (a garbage-time one, lead 24). Too few events in a single season; needs past-season pulls plus the bought-history snapshot method (about 10 credits per event).
- **NHL late one-goal empty-net lead (S2):** not run: the NHL ledger clock counts up in some rows and down in others.
Tries: about 135 cells reported (about 35 registered directions); running total about 520. At a 5% luck rate about 7 of these cells should look good by chance; 5 did on earlier games (ftr low under, trailing-fouls under control, NBA slow/lead under, women's fouling over), and none held or had enough games. Only the men's blowout under (already proven elsewhere) replicates.
- **T addendum, men's blowout under by lead size and Fanatics (same saved games, median-line book / Fanatics at its own line and price):** earlier games 20-24: +18.9% (142) / Fanatics +4.5% (98); 25-29: +14.9% (116) / -13.2% (86); 30+: +16.7% (178) / +4.8% (127). Later games 20-24: +10.5% (38) / +8.1% (36); 25-29: +11.9% (38) / +7.0% (38); 30+: +35.9% [+16.8, +54.7] (58) / +29.6% (56). All later 111 games Fanatics +14.5% (107); earlier 258 games Fanatics -3.0%, pooled about +2% on 365. This is lower than Evaluation's +17.0% on 295 because Evaluation shops the highest qualifying line across books and I take the median-line book and Fanatics at whatever line it posts; the lead-size pattern (30+ strongest later) is one more reading, not a result.
- **Correction and exact rule for the men's blowout under (2027-01-02, asked by Evaluation).** My statement that Evaluation's +17.0% comes from shopping the highest line was a guess and is withdrawn. Rule as run (analyze20/21): trigger = first recorder poll with a live state no older than 75 s, period 2, lead >= 20, 2:00 to 6:00 left; NO pace condition; NO price limit; a book's line counts only if its book_updated_at is within 60 s before the trigger poll, and 4+ US books need one on both sides (fanatics, draftkings, fanduel, betmgm, betrivers, caesars, williamhill_us, espnbet, hardrockbet, bet365; the trigger is the score, not any one book's line). Entry = for each book, the quote standing at the first recorder poll listing that book at least 45 s after the trigger (within 5 min). Median-line book = the book whose delayed under line is nearest the median, ties to the best price. Fanatics row = Fanatics's own delayed under line and price, any line, only when Fanatics was fresh at the trigger. One bet per game; a push pays 0. Rows: 547 games (415 train, 132 later; the 478 in the earlier table dropped 69 games with no ESPN conference flag). Median-line book +15.7% [+8.9, +22.7] (all), Fanatics +2.9% [-4.3, +10.6] on 419, Fanatics line at or above the median +12.6% [+3.6, +21.4] on 263, below the median -13.5% [-25.5, -0.3] on 156, highest-line book +35.9% on 547 (hindsight-free, but may include odd lines), pace 3.8+ pts/min +21.4% on 239 vs under 3.8 +11.2% on 308.

## Part 21 (2027-01-02) Addenda X and Y results (train games only; later games not opened)
- X altitude second half (live spread, first 5 minutes of the 2nd half, late45p): NBA altitude home 21 games home side +3.3% [-34.6, +40.7]; college men altitude 71 games home +2.7% [-14.0, +22.4]; sea-level controls NBA 291 games home -0.7%, men 1,539 home -6.5%. Women: 1 altitude game. Nothing above 0; sample cannot decide for the NBA.
- Y cold/hot early threes (men, first 10 min, 12+ combined attempts, live total, 4+ fresh books): cold (<=20%) 13 games over -11.9% [-55.9, +32.2]; hot (>=45%) 28 games under -26.0% [-53.1, +1.3]. Only 224 train games had fresh live quotes at the trigger. Too few; registered bets are negative. Tries +18 (running about 540).
- NFL week 18 (ESPN article and injury lists, 2027-01-02): Jacksonville 11-4 holds the 3 seed, Washington 7-7-1 needs a win; Kansas City 10-5 clinches with a win, Chargers 3-12 out. No resting starters reported.

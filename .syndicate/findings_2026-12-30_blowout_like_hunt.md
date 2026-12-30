# State-gap / blowout-like hunt, first pass (2026-12-30; read-only; betting change: no)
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

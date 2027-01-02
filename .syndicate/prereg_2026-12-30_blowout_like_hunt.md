# Prereg 2026-12-30: "state gap" hunt across sports (read-only; betting change: no)

Asked 2026-12-30 (Amyn: "we need to find more opps like this for every sport"). Written BEFORE any result is read. Companion to the men's college blowout-under forward test; this file does NOT touch that rule.

## Idea
The blowout under works (6-1 Fanatics, 13-2 others on 12-29, a log not a test) because the live total line lags how a lopsided, late game really plays. Generalise: in any sport, find game states where the book's implied remaining points differ from what that state historically produces, and bet the side of the gap by hand.

## Data (all saved, read through `ssh syndicate-ro`, nice 19, one day file at a time)
- Live state per minute: `<sport>_source/data/live_gameline_ledger/` (period, clock, scores; NBA from 10-20, NHL 11-09, NFL/NCAAF 10-01, NCAAB/WNCAAB 11-02, soccer 09-30).
- Prices: `<sport>_source/tracking/book_quotes/` + `book_quotes_heartbeat/`. Sportsbooks only (no kalshi/polymarket/betonline-type exchanges or offshore lists beyond the book list in the quote file).
- Finals: last ledger rows with `game_state` final; ESPN scoreboard where missing.

## Definitions
- cur = home+away at the state; left = regulation minutes left (NBA 4x12, NCAAB 2x20, WNCAAB 4x10, NHL 3x20, NFL/NCAAF 4x15, soccer 90); lead = |margin|.
- E_rem = expected remaining points for the state, fitted ONLY on TRAIN dates by OLS per sport: rem/left on lead-bucket x left-bucket dummies + pace (cur per elapsed minute). rem = final total - cur.
- gap = (line - cur) - E_rem. sd = sd of (rem - E_rem) on train. G = 0.75 x sd (primary). Ladder 0.5 / 1.0 / 1.5 x sd is descriptive and counted as trials.
- Rule: bet UNDER the full-game total if gap >= +G; OVER if gap <= -G. Late-game only: left <= 40% of the game and >= 1.5 minutes. Lead buckets for reporting: 0-4, 5-9, 10-14, 15-19, 20-29, 30+ (basketball points; for NHL goals 0,1,2,3+; football 0-6,7-13,14-20,21+).
- A poll qualifies when: state age <= 75 s, book `book_updated_at` within 60 s of `captured_at`, the line and price are unchanged at the next recorded row at least 30 s later or no later change row exists within 60 s AND the heartbeat 30-60 s later still lists the event and the book (the quote log records only changes; a closed market can look open).
- One bet per game per direction, at the FIRST qualifying poll, at Fanatics if Fanatics itself qualifies, else the best price among other fresh sportsbooks. Flat 1 unit at that price; push = 0.
- Fanatics reported separately (only games where Fanatics itself qualified).

## Split
TRAIN (fit E_rem, sd, look at anything): game dates before 2026-12-15. HELD OUT (read once, after the rule is frozen): 2026-12-15 to 2026-12-29 US game date. Men's college 12-28 and 12-29 are excluded from the held-out read (the forward watcher already used them).

## Verdict (per sport x direction x lead-bucket cell)
- PROVEN: held-out >= 150 games AND game-bootstrap 90% interval of return above 0 AND train return > 0.
- LEAD: held-out >= 40 games, point return > 0, train return > 0, not proven.
- DEAD: otherwise. Cells under 40 held-out games: "too few".
- Trials counted: 7 sport groups x 2 directions x 6 lead buckets x 4 G levels; the primary claim set is G = 0.75 sd only, so expect about 1 in 10 cells to look positive by luck at the 90% level. Report the count next to every lead.

## Secondary read, same day, labelled as such
Rail-style filters Amyn can apply by eye (lead + minutes left + "line minus score per minute left"), reported as a table for the primary cells only, no new tests.

## Out of scope
No production changes, no betting settings, no paid data. Where history is missing the reply says what is missing and what a paid pull would cost; Amyn approves any spend.

## Addendum A, 2026-12-30 (written before families B and O were run on any data; family S, the state gap above, had been run on men's college TRAIN dates only, where it found no broad edge outside 30+ leads)
Same data, same freshness rule, same split, same one-bet-per-game, same verdict ladder. Each family is read per sport.
- **Family B, the blowout under in every sport.** Under the full-game total at a US sportsbook when: lead and minutes-left window below, (line - cur) / left >= 1.15 x that sport's mean points per minute on TRAIN (final total / game minutes), and under price -125 or better. Windows: NCAAB lead >= 20, 3-6 min left (the live rule; 30+ reported as a subgroup); WNCAAB lead >= 20, 2-6 min; NBA lead >= 20, 3-8 min; NFL and college football lead >= 21, 2-10 min; NHL lead >= 3, 3-15 min. No fitted parts.
- **Family O, the outlier book.** At a late-game poll (left <= 40% of game, >= 1.5 min) with >= 3 OTHER fresh US books: under at book X if X's fresh line >= median(other fresh lines) + d; over if <= median - d. d = 2.0 basketball, 3.0 football, 0.5 NHL. Subgroups by lead bucket as above. No fitted parts.
- Trials added: 2 families x 6 sports x (all + subgroups). Verdicts only from HELD-OUT (>= 2026-12-15), which stays unread until train output is final.
- Soccer: the ledger's period/clock encoding is checked first; if it does not give minutes played, soccer is reported "not testable from the saved state" and not guessed.

## Addendum B, 2026-12-30 (after the men's college TRAIN read of B and O, before any HELD-OUT read and before any other sport)
Men's college TRAIN showed O-under +16% on 449 games and B-under +34% on 119 games. Both could be the generic late-game under drift rather than the outlier or the blowout, so a CONTROL is added for every sport, descriptive only: family C = under (and over) at the book whose line is nearest the median of the fresh US books, first qualifying late-game poll per game, same gate as O (>= 4 fresh books), same subgroups. An O or B result counts as a lead only if it beats C in the same subgroup by more than the combined interval (difference of returns, game bootstrap). Fanatics: the TRAIN Fanatics-only B read is 15 games, -47%; Fanatics' line is usually the low one, so the outlier-or-blowout cell rarely hits Fanatics itself. That is reported as is.

## Addendum C, 2026-12-30 (NHL, NFL, college football, soccer; written before any play-by-play join was run or any result for these sports read; coordinator yes 05:14Z)
Why: the saved ledger lacks usable state for these sports. State now comes from ESPN play-by-play with `wallclock` (core API `.../events/<id>/competitions/<id>/plays`; soccer: `keyEvents` plus kickoff and halftime wallclocks). Row grid every 30 s; the state at poll time t is the latest play with wallclock <= t - 30 s, so no rule sees a play before a book could have reacted. Left uses the clock at that play (the real clock may have run on a few seconds, so left is slightly overstated).
- **Validation gate before any read:** derived final equals ESPN's final in >= 95% of events, AND where the ledger has state the derived score at the same instant agrees with the ledger's in >= 90% of rows. A sport failing the gate is reported "not testable" and not read.
- **Same families and parameters as addendum A** (B, O, C; same freshness; same train/held-out split by game date). Soccer: periods 1 and 2 only, left = 90 - minute, lead in goals (0,1,2,3+), B window lead >= 2 with 5-20 min left, O d = 0.5.
- **Family G (NHL, new):** period 3, 1.0 <= left <= 4.0 min, margin 1 or 2: OVER at a fresh US book, first poll per game; UNDER reported as the contrast. Subgroups: margin 1 / 2; (line - cur) <= 1.0 / > 1.0.
- **Family H (football, new):** (i) period 2 with left <= 2.0 min: OVER and UNDER, first poll per game, split lead < 8 / >= 8; (ii) period 4, left <= 5 min, lead <= 8: UNDER (clock running out).
- **Family L (soccer, new):** minutes 70-85: UNDER when (line - goals) >= 1.0; OVER when (line - goals) <= 0.5; first poll per game.
- Verdict ladder unchanged. Added trials: 3 sports x 3 families + G, H(i, ii), L.

## Addendum D, 2026-12-30 (batch 2; written before any spread, half-total or variant result was read; coordinator asked 05:35Z)
Idea: the book's live line keeps projecting a normal pace after the game has changed. Same data, split (train < 12-15, held-out 12-15..12-29, 12-28/29 men's college excluded), freshness (60 s `book_updated_at` or change-row stand-in, unchanged 30 s, heartbeat), one bet per game, first qualifying poll, Fanatics if it qualifies else best price, state from the ledger (basketball) or the play-by-play join (football), flat 1 unit, game bootstrap 90%.
- **R1 garbage-time spread** (new quotes: spreads / full). Late lopsided game: bet the TRAILING team's spread when the book's spread X for the leader is >= the current lead (the book prices no shrink). Windows as family B: NCAAB lead >= 20, 3-6 min left; WNCAAB lead >= 20, 2-6; NBA lead >= 20, 3-8; NFL and college football lead >= 17, Q4, 2-12 min. Subgroup: lead 30+ (basketball) / 24+ (football).
- **R2 first-half pace** (new quotes: totals / h1). NCAAB period 1 and NBA periods 1-2, with 6-12 minutes left in the half. Realised pace = score / minutes played; line pace = h1 line / half length. FAST = realised >= 1.2 x line pace, SLOW = <= 0.8 x. Registered direction: FAST -> OVER the h1 total, SLOW -> UNDER (the line fails to follow the pace). The opposite direction is reported as a second trial.
- **R3 variants of B**: football full-game totals UNDER at lead >= 17, Q4, 2-12 min, fresh, price -125 or better; NHL third period, lead >= 2, 3-15 min, UNDER.
- **Not run, why:** team totals (not in the saved markets for any sport); live player props once starters sit (needs per-player live state joined to quotes, not built; reported with what to save); quarter totals (saved for NBA/football only thinly).
- **Trials:** batch 1 read about 50 held-out cells (families B, O, C, G, H1, H2, L across 7 sports, with subgroups and both modes). Batch 2 adds about 28 (R1: 5 sports x 2 groups; R2: 2 sports x 2 speeds x 2 directions; R3: 2 variants x 2 groups). About 78 cells together; at 90% intervals roughly 8 would look positive by luck, so any single lead needs its own forward read before anyone calls it proven.
- **Forward-only watch:** college football late OVER at the median book (batch 1 observation, +13% on 211 train games, +18% on 26 held-out). Not tested again on history; log it forward, no rule beyond "fresh late over at the book nearest the median, first poll per game".

## Addendum E, 2026-12-30 (batch 3, NBA only; coordinator 06:32Z; written before any quarter-total or prop row was read for these rules)
Data: `nba_source/tracking/book_quotes` live rows (captured_at after commence_time), segments q1-q4 `totals` and `player_points` props, US sportsbooks (Fanatics, DraftKings, FanDuel, BetMGM, BetRivers, Caesars, ESPN BET, Hard Rock); state from ESPN summary play-by-play (`wallclock`, scoring plays with the scorer), state lag 30 s. Rows come about every 3 minutes per book, so the quote must be fresh: `book_updated_at` within 60 s of the trigger quote's `captured_at`; I report the share of in-window game minutes that ever had such a quote. **Entry (main): the book's first listed recorder poll at least 45 s after the trigger, within 5 min, at the quote then standing (evaluation's definition, used for the women's registered test); an exact-45 s variant is reported beside it.** One bet per game per rule, first qualifying poll, book choice = the HIGHEST line for an under (lowest for an over), ties best price. Split: TRAIN = games before 2026-12-08; HELD OUT = 2026-12-08..2026-12-24. **Games from 2026-12-25 on are NOT read** (they are the clean forward window of `scouting_live_nba_prereg_2026-12-25.md`, whose note B is the blowout-pull MINUTES claim; this batch grades prices, never minutes, and does not touch its grades).
Closed earlier, not repeated: NBA live model-vs-price spreads and totals (findings 12-24, 12-25: LEANS_ALLOWED false), NBA pregame props vs the book (12-23, tied), time-of-game accuracy (12-24, no effect), NBA outlier-book under (batch 1, dead), full-game blowout under (4 games, untestable).
- **E1 fourth-quarter total in a blowout.** Period 4, lead >= 20, 3-8 min left, (Q4 line - points scored so far this quarter) / minutes left >= 1.15 x the season's mean points per minute (final total / 48, fitted on TRAIN), under price -125 or better. Subgroup lead 30+.
- **E2 quarter pace.** Quarters 1-3, 3-6 min left in the quarter, quarter points so far / minutes played versus the quarter line / 12. FAST >= 1.25 x line pace: OVER (registered); SLOW <= 0.75 x: UNDER (registered). The reverse directions are extra trials. Reported pooled and by quarter.
- **E3 star points unders in a lopsided game.** Period 4, lead >= 20, 6-12 min left, a player with a live points line >= 15.5 who needs at least 3.0 more points to reach it (line - points so far >= 3.0): UNDER his points. One bet per game, the player with the highest line at the first qualifying poll. Subgroup lead 30+. Players matched by display name to the ESPN box score; unmatched or DNP-void rows are dropped and counted.
- **Trials:** E1 2 groups x 2 modes = 4 cells; E2 (pooled + 3 quarters) x 2 speeds x 2 directions = 16; E3 2 groups = 2; 22 new cells; running total with batches 1 and 2 about 100. At 90% roughly 10 would look positive by luck.
- **Verdict ladder unchanged.** NBA has about 17 held-out days (about 120 games), so E1 and E3 will mostly end "too few"; that is reported, not rescued.

## Addendum F (2026-12-31): round 5, signals-funnel batch. Written BEFORE any result is read.

Purpose: more rules at the funnel's Opportunity stage. Each starts from what happens on the field. Saved data only, no credits, one heavy job at a time (nice 19). Same standards: one bet per game, quote under 60 s old, MAIN number = return at the first listed poll at least 45 s after the trigger (late45p), Fanatics reported separately, 90% game-bootstrap range, game-level hold-out. Verdict ladder unchanged (PROVEN >=150 held-out games with range above 0 and train above 0; LEAD >=40, point above 0, train above 0; under 40 = too few; else DEAD). Running trial count goes from about 100 to about 108 (8 new cells below).

Split: train = game dates before 2026-12-15; held-out = 12-15 to 12-29; 12-30 onward = untouched, used only for forward confirmation of a rule that is a LEAD.

| id | field reason | trigger | bet | cells |
|---|---|---|---|---|
| F1 | College football Q4: the clock runs and the game script decides how many possessions remain; books price the late total too high or low | first poll in Q4 with at least 4 fresh US books | over at the book nearest the median line (the 12-30 observation, now pre-registered); also repeat with 'under' as the reverse | 2 |
| F2 | College football Q4, trailing team down 9 to 16 (must pass, hurry up): more plays | same trigger, score margin 9-16 | over | 1 |
| F3 | Men's and women's college basketball, second half, team in the double bonus: foul shots add points the pace line misses | needs fouls from play-by-play; both teams in bonus with 10+ min left | over at median book | 2 (men, women) |
| F4 | Soccer: red card before minute 70 (a man down, more goals, fewer shots of the ten men) | first poll 45 s after the card's wallclock | over total at median book | 1 |
| F5 | Soccer: goal before minute 15 (game opens up) | first poll at minute 15 after the goal | over total at median book | 1 |
| F6 | Pregame NBA, second night of a back-to-back for the road team: legs, fewer points | opening quote 60 min before tip (stand-in for the trigger) | team side under (game total under if team totals are not saved) | 1 |

Not run: NHL (goes to its owner), any rule needing starters' on-court status (not saved). F3 and F4/F5 are conditional on the play-by-play and keyEvents joins already built; if a join cannot reach 40 triggered games in train plus held-out, it is recorded as too few and not tuned.

## Addendum G (2026-12-31): props and pregame scenarios, registered before any run

Adds to addendum F. Same split, entry, Fanatics-separate and verdict rules. Pregame entry: the price at the first listed poll at least 45 s after the signal that makes the scenario known (the spread/total that defines the favourite is itself a quote, so the trigger is the poll at 60 min before start; the bet is priced at the next poll 45 s later). Props are graded on the player's box-score line from free ESPN data; a player who does not play is a void (not a loss), counted in the denominators. Running total after F and G: about 120 cells (F 8, G 12).

| id | sport | scenario (field reason) | bet | cells |
|---|---|---|---|---|
| G1 | NBA pregame | Team favoured by 10+: starters sit early in blowouts | each starter's points under, one bet per game (the team's top scorer) | 1 |
| G2 | NBA pregame | Same, rebounds and assists | top rebounder rebounds under; top assister assists under | 2 |
| G3 | NBA live | Lead 20+ at the start of Q4: starters sit | the leading team's top scorer points under at the live prop line (needs a live prop quote 45 s later; else too few) | 1 |
| G4 | NFL pregame | Team favoured by 10+: run-heavy second half | QB passing yards under; top WR receiving yards under | 2 |
| G5 | NFL pregame | Total 50+: more possessions | QB passing yards over | 1 |
| G6 | College football pregame | Favourite by 17+: starters out early | QB passing yards under | 1 |
| G7 | NCAAB / WNCAAB pregame | Favourite by 15+ men, 20+ women: starters rest | top scorer's points under | 2 (men, women) |
| G8 | Soccer pregame | Heavy favourite at home: shots and goals concentrated | anytime-scorer-type props only if the quote log holds them; else recorded as not held | 1 |
| G9 | Every sport | Prop line moves 1+ at one book while the others sit still (outlier prop) | the side the outlier book disagrees with, fade it to the median | 1 (pooled) |

If a scenario has under 40 triggered games in train plus held-out, it is reported as too few and not re-cut. NHL props and goalie pulls go to the NHL owner. MLB is out of season.

## Addendum H (2027-01-01): NBA pregame player props, registered after the counts and before any return was read
Window check (5 games, 2026-12-10): books quoting a player's points under by 90 min / 6 h / all earlier: 7-10 / 11-12 / 12. The 6-hour window is the shortest that stops adding books. Pregame polls list 10 books about every 30 min, so a carried quote is used only if that book is listed in the first poll at or after trigger+45 s (within 45 min); a book not listed is dropped (it had pulled the line). Quote time is the book's; NBA prop rows from venues carry no book_updated_at, so the heartbeat listing is the freshness check.

Counts (no returns read; earlier = games before 2026-12-08, later = 12-08 to 12-24): games with a spread and a confirmed prop: 264 earlier / 107 later. With the favourite by 10+ only 54 / 16 (too few). Threshold 6+: 132 / 45, so the scenarios below use 6+ (chosen from the counts alone, not from any result). None can reach the 150-game PROVEN bar this season; the best possible verdict here is LEAD (>= 40 later games).

Scenarios (5 cells; running total about 125): trigger = 60 min before start, entry = first poll listing the book at least 45 s later; one bet per scenario per game = the team's top player by median line; the book whose line is nearest the median (ties: best price); Fanatics own quote separately; a player who does not play = void (excluded, counted); spread of results by game (bootstrap over games).
| id | reason | bet |
|---|---|---|
| H1 | favourite by 6+: starters' minutes shrink if the game is decided | favourite's top scorer points UNDER |
| H2 | same | favourite's top rebounder rebounds UNDER |
| H3 | same | favourite's top assister assists UNDER |
| H4 | underdog by 6+: a losing team's starters also sit in a blowout | underdog's top scorer points UNDER |
| H5 | control, no reason: any game | home team's top scorer points UNDER |
Rule: run earlier games first; open the later games only if the earlier return is above 0 with at least 40 earlier games. If earlier is negative, stop and say so.

## Addendum I (2027-01-01): NBA live foul trouble, registered after counts and before any return was read
Reason: a starter with 3 fouls in the first half, or 4 in the third quarter, is benched, so his minutes and points drop; the live points line may not take it all off.
Counts (no returns): 869 triggers (starter's 3rd foul in Q1-Q2 or 4th in Q3, first time) in 389 games; with a confirmed live points-under quote 45 s after (book's own time, min of book_updated_at and captured_at; the book must be listed in the first heartbeat poll 45-105 s after): 262 player-games earlier (before 12-08), 148 later (12-08 to 12-24); 3 or more books in 262 and 146. Enough for a lead verdict (>= 40 later games).
Rules: trigger = foul wallclock + 30 s; entry = book quote standing at trigger + 45 s on the book's own time; bet = the fouled starter's points UNDER at the book whose line is nearest the median (ties: best price); one bet per game = the earliest trigger in the game; void if he does not play (he did). Bootstrap over games. Fanatics own quote separately. Cells: J1 all triggers, J2 third foul in the first half only, J3 fourth foul in Q3 only (3 cells; running total about 128). Control: the same trigger time, the starter of that game with the fewest fouls (0 or 1) on a quoted line, points under (the comparison at the same kind of price). Earlier games first; later games opened only if the earlier return is above 0 on at least 40 games.
Not run: the replacement over (who replaces is known only afterwards); the teammate-out scenario (pregame injury time stamps not located yet; counts will follow when the pointer arrives).

## Addendum J (2027-01-01): NHL pregame saves over for the underdog's goalie, one rule, registered after counts and before any return
Reason: the underdog is outshot more, so its goalie faces more shots than the market assumes. Control: saves over for the favourite's goalie.
Counts (no returns): earlier (before 12-01) 62 underdog-goalie games and 72 favourite-goalie games; later (12-01 to 12-24) 81 and 82; 3+ confirmed books in each. Underdog = team with no-vig win probability under 45% from the median moneyline. Goalie = the one with a SAVES prop, team from the box score. Entry = 60 min before start, first heartbeat poll listing the book at least 45 s later (within 45 min); book nearest the median line; Fanatics separately; NHL pregame rows carry no book_updated_at, so pregame carried prices rest on the heartbeat listing only. Bootstrap over games. Earlier first; later opened only if the earlier return is above 0. Cells: 1 rule + 1 control (running total about 130).

## Addendum K (2027-01-01): NBA teammate out, registered after counts and before any return
Data: the injury-news file from the games thread (12,753 rows, captured 10-13 to 01-01). Gap check first: rows on every day, the longest gap between rows is 16 h, all starting 01:00-06:00 UTC (overnight), so no logging hole during pregame hours. Its athlete_id is not ESPN's, so players are matched to box scores by name. Only captured_at is used, never ESPN's printed time.
Trigger: a regular marked Out (status new or changed to Out) within 6 h before tip. Regular, from games before that day: at least 5 earlier games, average minutes 24+, started 60%+, and played 10+ minutes in the team's previous game (drops long-term absences already priced). Counts (no returns): 122 team-games in 112 games; with 3+ confirmed over-quotes for a remaining teammate: 55 earlier and 23 later games (12-08 to 12-24) in each market. Later is under 40, so the best verdict available is too few.
Rule: entry = captured_at + 45 s, first heartbeat poll listing the book (<= 45 min later), one bet per game per market = the remaining teammate with the highest median line, OVER, book nearest the median, Fanatics separate, bootstrap over games. Cells: points, rebounds, assists (3; running total about 133). Earlier first; later opened only if the earlier return is above 0.

## Addendum L (2027-01-01): college football live situations, market-only (Amyn's question, cmsg ...TLBP6W). Written before any result
Question: does the live MARKET total miss by situation? (Our own live re-sim number is not saved per poll in what I hold, so this tests the market against the final score, not our number; a gap test against a model is not run.)
Data: the 175 college football games with play-by-play state and live totals (ledger_pbp + quotes), train = games before 12-15, later = 12-15 onward (bowls; about 25 games). Entry = late45p (price at the first recorder poll at least 45 s later), median-line US book with 4+ fresh books, Fanatics own quote separately; one bet per game per cell; count by game.
Cells, each read as OVER and as UNDER (so each cell counts twice):
- Score state x time: lead bucket {0-3, 4-8 (one score), 9-16 (two scores), 17+ (blowout)} x slot {first poll of Q1 after 3 min played, of Q2, of Q3 (halftime), of Q4, last 5 min of Q2, last 5 min of Q4} = 24 cells x 2 = 48.
- Fast/slow start: at the first Q2 poll, points scored so far vs the opening live total quarter (fast = over 1.3x, slow = under 0.7x) = 2 x 2 = 4.
- Group splits (all states, each slot): either team ranked (AP/coaches rank 25 or better) vs neither; conference game vs non-conference = 4 groups x 6 slots x 2 = 48.
Total cells read: 100 (running total about 233).
Not run: favourite-trailing states (no pre-game line is held live-only), turnover / fourth-down stop / field position (the saved play-by-play holds scores only), NFL (next), NBA and men's college (later).
Pass mark: a cell is a WATCH if train has 40+ games, its 90% range is above 0, and the later point return is positive on 20+ games. A LEAD needs 40+ later games; PROVEN needs 150 (none can reach these in college football this season). With 100 cells expect about 5 train "range above 0" cells by chance and about 2 to 3 with a positive later return, so one or two WATCH cells are noise. Nothing here is bettable; the result feeds the page's record and the next season.

## Addendum M (2027-01-01): NFL live situations vs the market total, same list as addendum L, written before the NFL run
Cells: 24 score-state x slot + 2 fast/slow start, each over and under = 52 (no rank or conference groups). Same entry, pass mark and rules. Running total about 285 cells read. Later games opened only for cells with train 40+ games and a range above 0.

## Addendum N (2027-01-01): favourite-trailing live spreads, college football and NFL, registered before the run
Favourite = the team with the negative line in the median of US books at the first live spread quotes within 10 min of kickoff (stand-in for the closing line; the log holds only live rows). Trailing = behind on the scoreboard at the poll. Entry = late45p on the live spread quotes; one bet per game per cell; bet = the favourite at the live spread, and the underdog side as the mirror (each cell counted twice); median-line US book, 4+ books; Fanatics own separately.
Cells per sport: N1 favourite trailing at the first poll of Q3 (halftime); N2 same with a spread of 7+; N3 favourite trailing by 8 or less at the first Q4 poll; N4 favourite trailing by any amount at the first Q4 poll; N5 favourite trailing in the last 5 min of Q4. 5 cells x 2 sides x 2 sports = 20 (running total about 305). Moneylines not run (not extracted). Same pass marks as addendum L.
NFL result of addendum M, for the record: train range above 0 only for lead 17+ at Q4 (under +34.9% [+13.8, +54.8], 43 games, Fanatics +26.9%) and the last 5 min of Q4 (under +40.8% [+19.2, +63.1], 31 games); the later NFL games have fewer than 8 per cell, so too few. 52 cells read.

## Addendum O (2027-01-01): audit of the NFL blowout-Q4 under, written before the audit run, later games kept CLOSED
Cells: UNDER at the first Q4 poll and at the last 5 minutes of Q4, each in three lead bands {10-16, 17-23, 24+} = 6 cells (the 17+ cells already read in addendum M: this is the same rule split, so the new reads are the bands and per-book splits). Audit: one price per game; price = the quote standing at the first recorder poll listing the book at least 45 s after the trigger (stale or pulled lines drop out because the book must be listed); entry time is the book's own (book_updated_at when present); each book separately (up to 8 books, reported as splits, counted as reads); median line move between the trigger quote and the delayed quote (per book, then the median over games). Train only (before 12-15); the later NFL games are opened only after this audit and only if the train reading still stands. Builds steadily = returns rise from 10-16 to 17-23 to 24+. Reads: 6 cells + 6 x up to 8 book splits (counted as 54 reads; running total about 360).

## Addendum P (2027-01-01): the NFL rule in college football (one more try), written before the run
Same audit as addendum O with college football's in-play lines: UNDER at the first Q4 poll and in the last 5 minutes, lead bands 10-16 (control), 17-23, 24+; train only (before 12-15); later games closed. The 17+ cells were already read as part of addendum L's 100 cells (Q4 17+ under -3.9%, 128 games; last 5 min -1.7%, 63); this re-reads them in three bands and per book. Counts as one more try (6 cells; running total about 366).

## Addendum Q (2027-01-01): NFL live totals after a turnover, a fourth-down stop, or a missed kick (drives file from the scout folder), written before the run
Data: /home/syndicate-dev/scout/espn/drives_nfl_2026.json.gz (5,270 drives, 241 games; the college football drives file is not there yet). Event = a drive that just ended with INT or FUMBLE (T), DOWNS (D), or MISSED FG / BLOCKED FG (M); trigger = the first recorded poll at or after the drive's end on the game clock (30 s state lag already in the state). Bet = the market total OVER and UNDER, median-line US book with 4+ books, late45p entry, Fanatics separate, one bet per game per cell (the first such event). Cells: 3 events x 2 directions x {any time, Q4 only} = 12 (running total about 378). Train only (before 12-15); later games closed; pass marks as addendum L. Not tested: field position beyond the event, because possession at poll time is not joined.

## Addendum R (2027-01-02 ~04:30Z, before any result): college basketball leads named by Amyn plus five of my own
Data: saved men's (1,996 events) and women's (578 events) live ledgers and quote logs, 11-02 to 12-29, plus free ESPN box scores and play-by-play. Entry price: late45p (first recorder poll at least 45 s after the trigger, within 5 min), median-line US book, at least 4 fresh books on both sides, one bet per game per cell. Earlier games choose (train: before 2026-12-15), later games judge (12-15 on); the later games are opened for a cell ONLY if its train range is above 0 on 40+ games. Bootstrap over games, 90% range. Verdict ladder as before (PROVEN 150+ later games; LEAD 40+; else too few).
- L3 halftime: trigger = first poll of the second half (men period 2 clock 1140+; women period 3 clock 540+). Pace ratio r = first-half points / (half of the pregame total, the median line at the first period-1 poll). Slow = r <= 0.90, fast = r >= 1.10. Registered directions: men slow -> UNDER, women fast -> OVER (our own model's errors). The opposite cells (men fast, women slow) and the middle band are reported as controls and counted as tries. Also reported: the book's own error (line minus final total) per cell.
- L4 close late: trigger = first poll with lead <= 5 and 2:00 to 6:00 left. Cells: all close games; combined team free-throw rate (season-to-date FTA/FGA before the game, 5+ prior games each) top third -> OVER, bottom third -> UNDER; trailing team committed 2+ fouls in the game minutes 10:00-6:00... precisely: in the 4 game minutes before the trigger -> OVER (control: 0 fouls). Needs the box files (being fetched).
- L2 second meeting: same two teams within 35 days; first meeting's total minus its line against the second meeting's total minus its line, and margin likewise. Count the pairs first; fewer than 30 with lines = too few, reported as such.
- L1 rest: pregame total when either team has 7+ days since its last game (break return): over and under, men and women (4 tries); first-game-back means that team's first game after the gap.
- L5 quarterback leaves: needs a tag for the starting quarterback leaving (not in the saved files); reported as missing data with the plan.
- O1 overtime total: first poll in overtime, over and under, men and women (4 tries).
- O2 big halftime lead: first poll of the second half with lead >= 15, over and under, men and women (4 tries).
- O3 favourite trailing at the half on the live spread (pregame favourite by 7+ trailing at the half): bet the favourite, men and women (2 tries).
- O4 early pace: first poll with 8 game minutes played; fast = pace >= 1.25 of the pregame-line pace, slow <= 0.75; over and under for both, men and women (8 tries).
- O5 foul-heavy first half: both teams' combined first-half fouls in the top third -> OVER, men and women (2 tries; needs the box files).
Tries added: about 35 (running total about 420). At a 5% luck rate expect about 2 early-looking winners from these by chance alone.

## Addendum S (2027-01-02 ~04:25Z, before any result): more own leads from saved data
- S1 soccer late game, live total: first poll in the 2nd half with 15:00 or less left (75th minute on), by goal difference 0, 1, 2+; over and under (6 tries). Reason: a trailing side pushes late and a level game opens up; the book may price the time left but not the state. Train before 12-15, judged after.
- S2 the NHL version (1-goal game in the last 4 minutes, empty-net goals) is NOT run: the NHL ledger clock is inconsistent (counts up in some rows and down in others); it needs the ESPN play clock first. Reported as a lead with missing data, not a result.
- NBA versions of L3, O1, O2, O4 were run on the same rules (few games have fresh halftime quotes; reported as too few unless 40+).
Tries added: 6 run (S1) on top of addendum R's; running total about 425.

## Addendum T (2027-01-02 ~04:40Z, before the result): college basketball blowout under by conference and ranking
The men's blowout under (Evaluation's rule: lead 20+, 2:00 to 6:00 left in the second half, under) passed in bought data and the women's is paused. Question from Amyn: does it hold in conference games and with ranked teams? On my saved Nov-Dec games: trigger = first poll with lead >= 20 and 2:00 to 6:00 left (men period 2, women period 4); cells conference / non-conference and ranked (top 25 either team) / unranked, under and over, men and women (about 16 tries, explanation of an existing rule rather than new bets; the flag comes from ESPN's conferenceCompetition and curatedRank). Train then later games by the usual rule; count of conference games is small in Nov-Dec (219 of 2,931 men's), so most cells will say too few.

## Addendum U (2027-01-02 ~05:00Z, before any result): NFL weather, 2026 season only
Outdoor games only (venues that are not domes or retractable-roof buildings, by a fixed name list). Weather from the free Open-Meteo archive at the kickoff hour (UTC): wind speed 10 m in mph, temperature F, precipitation mm. Pregame total at the standing price 10 minutes before the first live poll, median-line US book, 4+ books. Cells (each over and under, 6 tries): wind 15+ mph -> UNDER registered; temperature 25 F or less -> UNDER registered; any precipitation in the hour -> UNDER registered; the opposite directions are controls. Train = before 12-15, later games judged only if the train range is above 0 on 40+ games (not expected: the file has 192 games and about 10% windy). This is one season, so the count of games will say too few.
Addendum U result (same day, cells unchanged): outdoor games with weather 127 of 192; wind 15+ mph: 1 game; temperature 25 F or less: 0; any precipitation: 33. All too few (the wind figure is the smoothed 10 m reanalysis value, lower than stadium gusts). Not judged. Exact cost to test it on a past season: one pregame snapshot one hour before each kickoff slot, 139 snapshots = 1,390 credits for 2025 (285 games); the weather archive is free.

## Addendum V (2027-01-02, forward watch, zero cost): NBA halftime
Forward cells, counted from games after 2027-01-02 only: NBA, first poll within the first 5 minutes of the 2nd half with 4+ fresh books (same trigger as addendum R): (a) halftime lead 15+ -> UNDER, (b) first half pace ratio <= 0.90 of half the pregame total -> UNDER. Read at 40 forward games per cell (about 4 to 6 weeks at the observed coverage of about 1 game in 9 with fresh halftime quotes); PASS needs a point of +5% and a range above 0, FAIL a point at or below 0. Rerun analyze14.py with SPORT=nba on a fresh extract of the new dates. Earlier games (train, 12 and 8 games) only chose the cells.
Addendum U check (2027-01-02, asked by the coordinator): units, hour, coordinates and wind type verified against three published games before calling the test finished. mph request equals km/h divided by 1.609 (same hour, 26.2 mph vs 42.1 km/h); the hour is UTC and the temperatures line up with kickoff; cities geocode to the right stadium area. Published-game comparison: Patriots at Bills 2021-12-06 reanalysis sustained 26 mph and gusts 53 (published about 30 sustained, 45 gusts); 49ers at Packers 2014-01-05 5.5 F (published about 5 F); Ice Bowl 1967 -8 F (published -13 F). So the archive reads sustained wind about 10-15% low and cold about 5 F warm; the wind field in the test is sustained, not gusts. The counts stand: the 2026 outdoor games were mild (median wind 6.9 mph, coldest kickoff hour 29.7 F). Extra count, not a test: gusts 25+ mph 19 of 127 games, 30+ 7. Rule unchanged, so no rerun is needed; the result is still too few.

## Addendum W (2027-01-02 ~09:05Z, before any result): tempo clash, college basketball pregame totals
Game reason: a game between two slow teams has fewer possessions than a line built on scoring averages suggests (and two fast teams more). Tempo per team = mean of (FGA - offensive rebounds + turnovers + 0.475 x FTA) over its earlier games in the season (ESPN box scores already held), at least 5 earlier games each; game tempo = the mean of the two teams. Pregame total at the standing quote 10 minutes before the first live poll, median-line US book, 4+ books. Train = before 12-15 (tertile cut points from train only). Registered: slowest third -> UNDER, fastest third -> OVER; middle third and the opposite directions are controls; a "mismatch" cell (one team in the fastest third, the other in the slowest) is reported, no direction. Men and women separately. About 20 cells counted as tries. Later games opened only for a cell with a train range above 0 on 40+ games.

## Addendum X (2027-01-02 ~09:10Z, before any result): altitude second halves
Altitude home list, fixed now: NBA Denver, Utah; college (men and women) Wyoming, Air Force, Colorado, Colorado State, New Mexico, Utah State, BYU, Utah, Denver, Weber State, Northern Colorado (home team name matched after normalising). Trigger = first poll in the first 5 minutes of the 2nd half (men period 2; women and NBA the third period) with 3+ books on both sides of the live spread. Registered bet: the HOME side on the live spread (visitors tire at altitude, so the home side should do better in the second half than the halftime line says); controls: the visitor, and the same bet at sea-level home courts; totals both directions reported as information. Train before 12-15; later games opened only if the train range is above 0 on 40+ games. About 12 tries. Expect too few games (NBA about 30 Denver and Utah home games in all, a fraction with fresh halftime quotes).

## Addendum Y (2027-01-02 ~09:10Z, before any result): cold and hot early three-point shooting, men's college
Game reason: a team that starts cold from three is not a cold-shooting team, it regresses; the live line follows the score. After the first 10 game minutes (first poll with 10:00 or more played), with both teams combined at 12+ three-point attempts: combined 3P% 20% or lower -> OVER the live total (registered); 45% or higher -> UNDER (registered); controls: the opposite directions and the 21-44% middle. Entry late45p, median-line US book, 4+ fresh books. Train before 12-15, later games opened only if the train range is above 0 on 40+ games. Needs the shot plays (free ESPN summaries, being pulled now). 6 tries. Men's only (women's live quote coverage is too thin).

# Signal inventory for "Opportunity For Betting" and "Place This Bet" (decision-engine owner, 2026-12-26, step 1 of 3)

Read-only survey of what we already record. Nothing here changes behaviour. "Priced in" means an earlier test found the price already carries it, so the signal can still count toward being RIGHT but is not an edge by itself. Every finding is cited to its file. Items I did not open in full are marked (header only).

## A. Price and market signals (all sports, pregame and live)

| Signal | Sports / phase | Source and cadence | History | What earlier tests found | Use in score |
|---|---|---|---|---|---|
| Price against the no-vig consensus (EV at best bettable book) | all, both | Layer 2 board build (worker), every build; recorded per sighting in `opportunity_population` (field `ev`, `fp`, `fm`) | population since Oct; 24,492 graded pregame Suggested picks 10-14..12-23 | Claimed +3.2, same price at the close +2.2, realized -0.7 [-2.9, +1.6]. Honest edge about 0 (PR 413). | Setup term, discounted (the "honest" line), never the pick on its own |
| Books quoting, hold, consensus method (`bq`, `fm`) | all, both | board build | same | thin books and `exchange_mid` anchors weaker (score v1 confidence table) | confidence, not points |
| Quote age and last-seen age (`ba`, `ca`) | all; live matters most | board build; in-play consensus lead guard exists | same | age is NOT the driver pregame (+2.07 at 0-60 s vs +2.32 at 1,800 s+, 413); in play a book ahead of a stale consensus reads false +EV (-4.4% / -6.4% NBA) | disqualifier (stale), not points |
| Time to start | pregame | decision records / population `t` vs `ct` | same | within 3 h of kickoff keeps 83% of the claim (+3.18 to +2.65, 5,644 picks), 12 h+ keeps 19-78% (413) | strongest freshness signal; fade clock |
| Which book has the best price | all | board | same | DraftKings and Fanatics lose most (-4.3% vs +0.1% others, not significant by itself); exchanges lose to fees (claimed 4.0, fee 2.5, graded -6.6 +/- 4.0 over 645 paper bets) | gate and context |
| Favourite-longshot position | all | price | same | longshots overstated; train-fitted correction cuts close edge from +2.0/+2.4 to +0.5/+0.7 (413) | correction inside P(right) |
| Exchange fee | Kalshi, Polymarket, Novig, ProphetX | `venue_fees` | live | priced by gate; PR 415 (off) | price gate |

## B. Movement signals

| Signal | Source / cadence | History | Finding | Use |
|---|---|---|---|---|
| Consensus move since our first publish (`movement_component`, weight 0.05, cap 1.0) | `clv_opening_ledger`, `clv_price_trail` (every build; trail kept 4 days) | openings since 09-30 | movement is the second-largest value term (09-20). The top of the board is enriched for "moved away" by arithmetic, not signal: consensus held on 44 of 64 away rows (10-02, 09-21). | keep as a weak signal; use CONSENSUS move only, never one book's |
| Line-jump and pulled-market alerts | being built by the swings thread (not yet recorded) | none | none yet | becomes a fresh live signal when it exists |
| Price after injury news | `scripts/news_price_follow.py` | 27 h in Oct | NFL game lines moved within 15 min on 15.6% of news events (placebo 7.4%, lift 2.1-2.3) but the stale quotes that remain are -4.4% EV: priced in. NHL 85% moved (placebo 58%) | "news seen, price moved" counts toward right, not edge |
| Exchange lag after news (E5) | `scripts/e5_venue_news_lag.py` | 13 days | KILL: Kalshi drift +0.04pp; Polymarket moves 0.2pp (a fifth of a tick) | not a signal |

## C. Availability and situation signals

| Signal | Sports | Source / cadence | History | Finding | Use |
|---|---|---|---|---|---|
| Confirmed OUT, scratches, suspensions | NBA, WNBA, NHL, NFL, MLB (in season) | ESPN injuries + NHL game info, collector every 10 min (`news_availability.py`, `news/_state`) | collector since 10-13 | gate is "confirmed out only"; flagged not removed | disqualifier (unclear injury) and "teammate out" signal |
| Questionable / doubtful status | same | same | same | not priced by us; no graded test found | candidate signal, needs grading |
| MLB posted lineup | MLB | `mlb_lineup_state` | in season | fingerprint exists; no signal test found | candidate (2027) |
| Back-to-back, rest, travel, foul-prone, early-pull coach, minutes shift, role change | NBA | scouting notes (`scripts/nba_scout_notes.py`, PRs 449-454, 459) | box scores 2019-20..2025-26 | Grade A (do the minutes notes come true) is the only pass; no combination beats its single notes (best +0.3% vs a 2% bar; second pass best 0.009%); both closing-line tests worse than the line | context shown, 0 points until graded at prices |
| Coaching tendency, teammate absent | NFL | PRs 453/455/460 (pre-registered) | 2016-2026 | N1 fails (pass rate +2.4% vs 3% bar), pace when ahead THIN (470 of 800), N2 thin (86 target player-games), all six combinations THIN | 0 points |
| Weather | NFL, NCAAF, MLB | `collect_nfl/cfb_weather_forecast.py`, `fetch_mlb_weather.py` | not checked | no graded test found (header only) | candidate |

## D. Model and matchup signals

| Signal | Source | Finding | Use |
|---|---|---|---|
| Sim model edge (`me`, `mp`) with skill status (`ss`, `sr`, `vc`, `el`) | sim engines, blend weight `w_model_source` | model loses to the market in most cells (`skill_loses_to_market`); NFL pass TDs and rushing attempts lose; ranking weight 0.125, cap 1.5 | small weight; only in cells where the model's own record beats the market |
| NBA matchup signals v1 (minutes trend, etc.) | `findings_2026-10-13_nba_signals_v1` | 5 pre-registered signals, none supported; a general UNDER lead | context |
| Football matchup signals v1 (13 NFL/NCAAF) | `..._football_signals_v1` | none supported | none |
| MLB BvP, arsenal, recency | `..._mlb_signals_v1` | not supported; a small hits-under tilt IS supported | small, one cell |
| NHL saves, skaters | `..._nhl_signals_v1` | saves none; skaters registered forward (no prices before 2026-27) | wait |
| WNBA | `..._wnba_signals_v1` | none; the under tilt faded | none |
| Likelihood shadow (`lk`, `lke`) | NBA only, recorded | shadow | review after grading |

## E. Live game-state signals

| Signal | Source / cadence | History | Finding | Use |
|---|---|---|---|---|
| Score, clock, period on saved quotes | `quote_game_clock.py` (PR 477, default off, NOT loaded) | none until loaded | n/a | needed for any live time test |
| Live accuracy by minutes left | `scripts/live_time_accuracy.py`; college (PR 390) | 12-08..12-21 | only confirmed cell: men's spreads at 36-40 min left (+15 pp; BH q 0.10); fresh score data matters more than the clock; forward cells unread until 01-05 | one candidate live signal |
| NFL next-drive forecast | PR 477 drive study | trained 2021-24, tested 2025-26 | beats yardage-only (log loss .9125 vs .9319); in-game form adds nothing beyond pregame; an empty drive does not make the next one empty | informs P(right) live; line over/under-reaction NOT tested (no recorded live first-half prices) |
| Live cell grades and per-cell gate | `cell_grades.py`, `live_cell_gate.py`, `live_cell_scorecard` | since 10-20 | live kalshi pregame -8.2%, in-game -5.5%, polymarket pregame -5.4% (flat ROI) | setup term: a cell with a losing record is a disqualifier |
| NBA live scouting recorder | PR 451/452 (pre-registered 12-25) | from 12-25 | unread | candidate |
| NHL live puckline, live moneyline gap, live gameline accuracy | `findings_2026-11-11..14`, `live_gameline_accuracy.py` (header only) | Oct-Nov | not re-read for this inventory | candidate; read before design is final |

## F. Record-based (results) signals

Cell grade (`cell_grades.status_for`: CLV, then ROI, then Brier), Bet slip rule records (SHADOW/lean/proven levels), cell tournament forward CLV, `measured_market_skill` registry, the Suggested honest edge (PR 413) and its forward test (read 2027-01-26). These are the evidence that sets points; they are not new signals.

## What is NOT in the inventory
No weather, lineup, or questionable-status test exists. No signal has a graded record at real DraftKings/Fanatics prices except the price-vs-consensus family (A). Almost every matchup signal tested to date is "not supported", so most points will come from A-C (price, time, movement, availability) and the cell record, not from matchup features.

## Version 2 addendum: every source, used today or not (12-26)

"Used" = it changes a board row's score, the Suggested flag, a gate or a stake today. I traced the board fields (`opportunity_population`, decision records) and the modules named; I did not trace every sim output field (the MLB engine audit found 26 fed-nothing inputs once; the standard is `docs/ai_context/model_engine_standard.md`).

| Source | Used today? | Where | Unused part |
|---|---|---|---|
| Sim engines, all 8 sports (MLB, NBA, WNBA, NHL, NFL, NCAAF, NCAAB, soccer): win and over probabilities | YES, weakly | `model_edge` in ranking (weight 0.125, cap 1.5), sizing blend `w_model_source`, `skill_loses_to_market` gate | full distributions: margin, pace, minutes by role, game script, alt-line probabilities; nothing reads these for a chance score |
| Sim skill registry (`measured_market_skill`, calibration cells, `w_star`) | YES | sizing weight and the model verdict (`ss`, `vc`) | not used to decide a stage |
| Live gameline model and ledger (NBA, NCAAB, NCAAF, NHL) | YES | live rail, cell grades, live gate | the time-left accuracy cell; the model's per-state probabilities beyond the headline edge |
| Cheat sheets (sections, scorecard `cheatsheets/scorecard/latest.json`) | PARTLY | their own record feeds `cell_grades` (shadow) | their per-bet reasons and tags are not row inputs |
| Scouting notes (NBA minutes, NFL coaching and absences; PRs 449-460) | NO (page and Ask only) | scenario page, Ask block | not on any board row, no points |
| Rail (live lens, cell gate, held rules) | YES | live placement and display | rail cell grade not a chance input |
| Cell grades (`cell_grades`) | SHADOW | read-only aggregator | not read by any decision |
| Bet slip rule records | YES | the slip's own levels | not a signal for other surfaces |
| Injuries/availability (ESPN, NHL scratches, 10-min collector) | PARTLY | confirmed-out gate only | questionable/doubtful, status changes and timing are not used |
| MLB posted lineups | PARTLY | resim fingerprint only | not a bet signal |
| Prices, consensus, movement, time to start, book age | YES (heavily) | EV, score, movement term 0.05, freshness | under the new rule these leave the chance score and go only to the second score |
| Line-jump and pulled-market alerts | NO (being built) | swings thread | planned live signal |
| Weather (NFL, CFB, MLB collectors) | COLLECTED, NOT USED as a signal | collectors exist | no test found |
| NFL next-drive model (PR 477) | NO (default off) | live reader | graded on 149 games at DK/Fanatics prices, no edge; helps the chance |
| Game clock on saved quotes (PR 477) | NO (off, not loaded) | recorder | needed for every live fit |
| NBA live recorder (PRs 451/452) | RECORDING from 12-25 | live scouting test | unread |

# Main page audit and layout-A build plan (2026-12-30)

Lane: project thread "Syndicate Oversight", coordinator-assigned audit of `/` (the Betting Board: `home.home` -> `intelligence_home` -> `templates/intelligence.html`).
Read-only audit. Nothing loaded, restarted or changed live. Mock-up (private to Amyn, no balances): https://claude.ai/artifact/Dhrx2K17oXEeLvVW6vfvvF
Evidence read: the fleet data root through `syndicate-ro` (game chips 12-30 19:08Z, bet-slip files 19:10Z, `reports/live_edge_accuracy/latest.md`, `reports/evaluation/fair_tier_live.json`), main at `5f27b4015`, and Amyn's screenshot. The live page needs a sign-in, so it was not rendered.

## Ranked list

### A. Wrong or misleading

| # | Finding | Evidence | Fix | Size | Owner | Type |
|---|---|---|---|---|---|---|
| A1 | "Top plays > Top by sport" has no positive-edge floor, so a sport's least-bad play shows as "top", still marked "✓ sim". | `intelligence.html` `topRailRows` (`tab === "sport"` takes the best `board_score` per sport, never tests edge > 0). Screenshot: -4.9%, -6.5%, -6.4%. | Require edge > 0 and a sport reason; say "no play" for the rest. | S | Ask and pages (surfaces); file is held open by Live | display-only |
| A2 | One live card prints two different "our totals" (154.2 in the table, 150.3 in the projection block). The 2H line (74.2 + 76 scored = 150.2) backs 150.3. | Screenshot, Chattanooga @ Western Carolina. | Trace which feeds the table; show one number. | S-M | Live | display-only if a label, betting change if the sim input is wrong |
| A3 | Creighton card: projection says Creighton by 1.1, our winner column says Seton Hall 69%. | Screenshot. | Same trace as A2. | S-M | Live | as A2 |
| A4 | CORRECTED 12-30: "All games 113" is exactly today's games across sports (43 men's college, 48 women's, 8 soccer, 6 NBA, 5 NHL, 3 college football; 12 live, 2 final, 99 not started). It does NOT include finals or fixtures from other days (the feed also holds 62 old soccer finals and 210 soccer fixtures out to 2027-01-28, but they are outside the 113). The real issue: "All games" beside the live-edge filters reads as "every game we hold". | `game_chips_2026_12_30.json`, counted by start time on the Central day. | Label it "Today's games", show live first. | S | Live (rail) | display-only |
| A5 | Prices show with no book named. | `topRailCard` prints `displayOdds` only. The slip text says "DraftKings and Fanatics", DraftKings first. | Name the book on every price, Fanatics first. | S | Ask and pages | display-only |
| A6 | Labels promise more than the record supports. Today the tested-rule slips had 0 picks in NCAAB, NCAAF, NBA, NHL (`bet_slip/slip_*_2026-12-30.json`; NCAAB 3,938 pregame rows "not proven"), but "Top plays" shows +2.8% to +4.8% plays. Graded record behind the claimed edges: 49 bets since 11-30, consensus +17.8% [-6.7, +40.3], sharp-anchor -33.2% [-76, +11] (`fair_tier_live.json`). | Files named. | Show a "what's tested" line on every play; keep "top" for plays a rule backs. | M | Ask and pages + Bet scoring | display-only |
| A7 | Live moneyline for men's college is coloured as a borderline edge, but the graded live moneyline shows no edge (324 games, hit - fair -0.2 pp) and over-confidence (-5.9 pp). | `live_edge_accuracy/latest.md`. | Show the number, no colour or suggestion. | S | Live | display-only |
| A8 | Stuck state: Louisville @ Auburn (NCAAF) kicked off 16:30Z, still "pregame" with no score at 19:08Z. "H1 0:00" and "Halftime" on one card. | Chips feed. | Rail thread already tracing. | S | Live | display-only |

Caveat on A6 and A7: the "+4.9 points over the book's number" in `live_edge_accuracy` is hit rate against the fair price, not ROI at a bettable price, and the quote log is change-only. Do not quote it as an edge. The price-based grade is in `findings_2026-12-25_strategy_hunt.md` (men's live totals HOLD to 01-07, leaning no; women's live totals W1 promising, unproven; slate 12-22 onward unread until 01-05).

### B. Confusing

| # | Finding | Fix | Size | Owner | Type |
|---|---|---|---|---|---|
| B1 | Raw field names on cards: `player_assists`, `player_shots_on_target`, `h2h`, "Receiving Yards" (`propLine()` prints `item.market`). | Map to words. | S | Ask and pages | display-only |
| B2 | "ours -6.4 vs book -3.5" next to "sim 53% vs book 51%" on one line: points and percent look inconsistent. | Show one basis, or label which is calibrated. | S | Live | display-only |
| B3 | 13 filter groups, "Sim edge 0" and "Price edge 0" shown as choices. | Hide zero-count filters; collapse to the 4 a bettor uses. | M | Ask and pages | display-only |
| B4 | Jargon: "sim", "ML", "h2h", "cells", "OUR READ". | Plain words (done in the mock-up). | S | Ask and pages | display-only |
| B5 | Page weight: `intelligence.html` is 477 KB of source before the embedded board JSON; the first screen is a filter bar and a rail of 113 cards. | Open on the live desk; load the board lazily. | L | Ask and pages + Platform | display-only |
| B6 | The first five seconds show filters and colour keys, not what needs a decision. | Layout A. | L | Ask and pages | display-only |

### C. Nice to have
- Live props strip (player, stat so far, minutes, fouls, pace to the line), once a sport has live player data (NBA and WNBA have `live_prop_*` and `live_player_box` code; college, NHL and soccer are pregame only. Unconfirmed on a live day).
- Day's total staked beside the desk (sums saved bets).
- Ask quick questions and a "my screen shows" form (line, price, score, clock) with the break-even chance.

## Build plan, rework 2026-12-30 (two pages; Amyn chose layout B)

`[user Amyn, 12-30: "this becomes the SYNDICATE page not the main page"; "the main page needs an audit and revamp too ... a central location for ALL games for ALL sports for ALL suggested opps"; "the rail needs to still exist - so does the board of plays i just need it revamped"; "pretty sure I want option B"]`
Mock-ups (private to Amyn, no balances): The Syndicate page https://claude.ai/artifact/Dhrx2K17oXEeLvVW6vfvvF (layout B = desk list plus a side read panel on a computer; on a phone the read opens in place). Main page https://claude.ai/artifact/ASM1ZbiyxfpMesqrZapwAS (rail and board kept, before and after, coverage check).

Rules for every piece: display-only or default-off; Fanatics first among books; our data before the books; a play needs a sport reason; say what is tested; no manual entry on open; every sport. Loads stay Amyn's yes.

### What The Syndicate page (`/ask`) already has (read from bundle `ask-fix-1231c`, PR 584; loaded code differs from main)
- A per-league live list with tabs Men's, Women's, NBA, NHL, College football, NFL, Soccer (`ask.js` `cpPaintList`, `bdPaintList`; data `/api/ask/slate?league=ncaamb|ncaaw`, `/api/ask/board?league=...`, `/api/ask/board_tabs`), polled every 8 s.
- The game card opens in place (`cpLoadCard`, `/api/ask/card`, `/api/ask/board_card`): our read, books read, Fanatics number to look for, a "my screen shows" box (1231c), similar games, team profiles, saved bets (`cpLoadMine`), deep link `/ask?league=..&game=<id>` (alert links).
- Blowout-under alerts (`blowout_alerts.py`, `alerts.js`, default off).
So the desk is NOT a rebuild. The gaps are: one list across all sports (today one league at a time), the desk on top with a side read panel on a computer, a "what is tested" line, the alerts and saved bets strip at the top, and links in from the main page.

### The Syndicate desk, in order (owner: Ask and pages / question engine; Live for rail data)
1. **Live desk, all sports (new files only).** `static/scenario/live_desk.js` and `live_desk.css`: reads the same endpoints, merges every league's live games into one list ordered by flag, then clock, shows score, clock, data age and the quote line, and on a computer places the existing game card in a side panel (layout B), on a phone opens it under the tapped row. Needs two small hooks in files the question engine holds: a script tag in `templates/scenario/ask.html`, and `window.SyndicateAsk.open(league, id)` in `ask.js` (set `CP.league`, `CP.sel`, call `cpLoadList`/`cpLoadCard`). Display-only, no server code (no worker import), one web-only bundle.
2. **Saved bets strip above the desk.** Reuse `cpLoadMine`/`cpPaintMine` and `ask_ledger.json`; add chance now, points still allowed against normal, fair cash-out, next check from the existing card fields. Owner: question engine.
3. **Alerts at the top.** Reuse `blowout_alerts.py` states (already default off) and the slip picks. Owner: question engine + Live.
4. **What is tested line.** Static text from the evaluation records (blowout under passed; women's live totals unproven; men's live totals and spreads no proven edge). Owner: question engine; numbers from Evaluation.
5. **Props.** Owner: Basketball for NBA/WNBA live data.

### The main page (`/`), built by Live from its PR 585 (rail) and Ask and pages (board)
1. **Rail revamp (PR 585):** equal-size cards (with left padding so the first card does not touch the edge), live first then start time, label "Today's games 113", sport and day filters, hide zero-count filters, each card links to `/ask?league=<l>&game=<id>`. Every one of today's 113 games stays reachable (12 live, 99 not started, 2 final), finals and later days one tap away. Files: `intelligence.html`, `live_rail_rows.py`, `board_cards.css` (Live).
2. **Board of plays as one ranked list** across sports, live and pregame, games and props, merged from Top plays, the rail, the Bet slip and cheat-sheet Value, one row per bet. Row = sport reason, then book and price (Fanatics first), then the record for that kind of bet; unproven labelled; never the model's claimed edge as the headline. Drop rows priced below fair (8 of 16 today), with no book (4), or marked "Not a bet" by their own verdict (2); list them under "Not shown" with the reason. Files: `intelligence.html` (Live holds it open; a merge key for "the same bet from two places" lives in a new `board_ranked.py`), cheat-sheet data from `cheat_sheets.py`. Owner: Ask and pages with Live; records from Evaluation.
3. **Coverage check as a test:** per sport, games and suggested bets in the data (counted from the chip feed by start time on the Central day, and the cheat-sheet files) against what the page renders; fail on a drop. Owner: Ask and pages.

### Step on its own: every suggested bet carries a stored sport reason (the board stores none today)
Measured 12-30: the board's candidate file (`layer2/order_candidates/order_candidates_<date>.json`, 8,539 prop rows) stores no sport reason; its `suggested_reasons` holds only why-not codes (`ev_below_min`, `single_book_fair`, `one_sided_fair`, `suspect_stale_quote`). Reasons that exist elsewhere, by sport (cheat-sheet rows, `cheatsheets/<sport>/<date>.json`, fill counts of today's rows):

| Sport | Stored today, per row | Filled today | Empty fields |
|---|---|---|---|
| NBA | past games against this opponent (`vs_opponent`), last-10 form (`form_labels`), our projection (`projected`) | 161, 173, 173 of 175 | `dvp`, `matchup_ratings`, `injury`, `pvp` (0 of 175: no injury or matchup-quality data is stored) |
| NHL | past games against this opponent, skater against the likely goalie (`pvp`), form, projection | 40, 40, 47, 47 of 47 | `dvp`, `matchup_ratings`, `injury` |
| College football | matchup text (`matchup`), form, projection | 170, 170, 163 of 175 | `vs_opponent`, `injury` |
| Soccer | matchup ratings, form, past games against this opponent | 140, 140, 75 of 146 | `projected`, `injury` |
| Men's and women's college basketball | `our_read` (pace, fouls, bonus, pregame sim, similar-games points and range), team profiles (399 teams), the first-half and women's similar-games tables (1231c), `pregame_sim_<date>.json` | on the Syndicate page's cards | not on board rows |
| Rest, travel, role and minutes | not found in the saved files | 0 | gap |

How the board would read it: join on `event_id` + player + `market` + `side` + `line` (the same keys are in the candidate file and the cheat-sheet rows), write one plain-words `sport_reason` and its `source` onto the ranked-list row, and show "no reason stored" where the join finds nothing. Fill order by what is already complete: NBA and NHL (opponent history, form, goalie matchup), then soccer and college football, then college basketball from `our_read`. Injuries, rest and minutes need a data source first (Sports data owner). Display-only for the join; the fields themselves are worker-written, so a new field needs a worker change and the 01-05 restart. Owner: to be assigned (the sport owners hold the data; Ask and pages hold the board row).

Open: Evaluation's split of the board's -1.8% (12-02 to 12-29, 87,778 bets, claimed +3.4%) and the month-old cheat-sheet records (through 11-29) before any record is shown as a label.

## Sport-reasons join spec and script `[2026-12-30, coordinator ask 20:14Z]`
`scripts/sport_reasons.py` (tests: `tests/test_sport_reasons.py`). Default off (`<data root>/sport_reasons/switch.json` {"on": true} or `--force`); reads files only (no network, no model); writes only `<data root>/reports/sport_reasons/sport_reasons_<date>.json`. Nothing reads that file yet, so no bet, rank or stake changes. Betting change: no.

Join: input is every cheat-sheet row with `suggested` true (`cheatsheets/<sport>/<date>.json`); key `event_id|player|market|side|line`, the same key the candidate file uses, so the board can look a reason up by it later. Each reason is built from the row's own stored facts, each with its date and file:

| Fact | NBA | NHL | NFL | College football | Soccer | Source |
|---|---|---|---|---|---|---|
| Our projection against the line | yes | yes | yes | yes | no (empty) | row `projected` |
| Last 5 and last 10 games | yes | yes | yes (week labels, no dates) | week labels | dates | row `check.form5/form10`, `form_labels` |
| Past games against this opponent | yes | yes | when stored | no | partly | row `vs_opponent` |
| Matchup | none stored | skater against likely goalie (`pvp`) | none | opponent allowed-rank (`matchup`) | opponent xGA (`matchup_ratings`) | row |
| Days of rest, back-to-back | free: player's last-game dates (`form_labels`) and the team schedule (`nba_source/data/raw/games_nba_api.csv`, results through yesterday) | free from player dates only; no team schedule file found | not free (week labels) | not free | player dates | worked out only from stored dates |
| Minutes trend | not available: `boxscores_history.csv` stops in June | no | no | no | no | gap |
| Travel | not stored | not stored | not stored | not stored | not stored | gap |
| Injury, two sources | ESPN state + NBA official list: both stored, so "confirmed" is possible | ESPN state + the NHL's scratch list | ESPN only: never "confirmed" | none stored | none stored | `news/_state/<sport>_injuries.json`, `nba_source/data/raw/injuries.csv`, `news/nhl/gameinfo/<date>.jsonl` |
| College basketball | no stored suggested bet today (bet slip lists no picks); the card's read exists on the Syndicate page only | | | | | gap |

Rules the script keeps: price is never a reason; the sheet's own caution ("Not a bet. Our numbers for this market have been worse than the sportsbooks' this season.") is carried word for word; no stored fact means the reason says "No sport reason stored for this bet."; an injury is "confirmed" only when both stored sources list the player, and one source gives "UNCONFIRMED".
Dry run on today's sheets (13:36Z): NBA 10 suggested, all with a reason; NHL 6 of 6; college football and soccer 0 suggested. 16 reasons in all, each with dates; none lists a player as out. Not tested on real files by the fleet: the sample root was copied from the read-only box.

### Read contract for the main-page board (live rail), `[2026-12-30 20:40Z]`
- **File:** `<data root>/reports/sport_reasons/sport_reasons_<date>.json`, written by `scripts/sport_reasons.py` (default off: `<data root>/sport_reasons/switch.json` {"on": true}). Run it after the cheat sheets and the board's candidate file for the day exist; it reads only files.
- **Key:** `event_id|normalised player|lower-case market|side|line`, the candidate file's own fields. The key is also in each row's `key`. Normalised player = accents and Jr/III stripped, lower-case, single spaces.
- **Fields per row:** `reason` (one or two sentences, role and matchup first), `has_reason`, `caution` (the sheet's or the model's own "not proven" text, word for word, or null), `facts[]` (each with `kind`, `text`, `as_of`, `source`), `not_stored` (which fact kinds had nothing), `origins` (cheat sheet, board candidate file, or both). Top level: `sports.<sport>` counts, `read_contract`.
- **Fallback:** no row for the key, or `has_reason` false: show "No sport reason stored"; never invent one. If the file's date is not today, show nothing.
- **Dry run on today's files (13:36Z sheets, 19:34Z candidate file; copied from the read-only box, not run by the fleet):** 63 bets get a reason: NBA 51 (7 from the sheet only, 44 from the board's candidate file), NHL 8, NFL 4. All 50 board-suggested props (NBA 44, NHL 2, NFL 4) get one. What they carry: NBA role and usual minutes for all 44 (starter flag for today plus usual minutes from `nba_rotation_facts.json`, through 12-23), our projection, team rest, the two-source injury read. Past-game and form counts only for the 4 whose sheet row has the same line; the other 46 do not have them. NHL and NFL have no role or minutes stored. The board marks no suggested game line today and the bet slips list no picks, so there are 0 game-line reasons.
- **Minutes and role:** today's starter flag is stored (`nba_source/data/processed/pregame_expected_minutes_<date>.csv`, the starter model's last-5 read); usual minutes and role are stored through 12-23 (`syndicate/features/scenario/data/nba_rotation_facts.json`). A player's last-five minutes are NOT stored: the ESPN summary cache has 108 files, none after October, and `boxscores_history.csv` stops in June. That is the free source still to add.
- **College game bets:** `scenario/ncaab_team_profiles.json` and the two similar-games tables are not on the fleet disk yet. Not built; added when they land with sitting28.

### Suggested bets that go against our own projection `[2026-12-30 20:50Z]`
Measured on today's files (sheets 13:36Z, board candidate file 19:34Z; dry run on copies from the read-only box). "Against" = our `projected` is on the other side of the line from the bet's side.
- **Board's 50 suggested props:** 34 against our projection, 15 agree, 1 has none (a double-double market). 30 of the 34 also carry the board's own `projection.lean` on the other side. 20 of the 34 are off by 10% of the line or more (median 12%). By sport: NBA 29 of 44 against (assists 9 of 11, points 9 of 11, threes 3 of 5, rebounds 3 of 6, points+assists 1 of 3, points+rebounds 1 of 2, points+rebounds+assists 2 of 3, rebounds+assists 1 of 2), NFL 4 of 4 (receptions 3, passing TDs 1; the NFL ones have no sheet), NHL 1 of 2 (shots on goal).
- **16 suggested on the sheets:** 9 against, 7 agree (NBA 6 of 10 against, NHL 3 of 6).
- **All 50 board rows are `ev_basis: market_fair` (price against the no-vig fair) and none has a positive `model_ev_pct`**, so the "suggested" flag today is price-only, not a sport reason.
- Script output now carries `projection_agrees` and `not_suggested_reason` per row, and `sports.projection_check` counts by sport and market, so the board can list these under "not suggested" with the reason. Display only; the board decides what to do with it.
- **Did agreeing bets do better 12-02 to 12-21?** Not answered. Candidate files exist from 12-07 only (none for 12-02 to 12-06). The graded results are aggregates (`suggested_set_<date>.json`), and per-bet grades come from the scorecard grader that Evaluation runs, which I can't run read-only. Join to ask Evaluation for: board-suggested props (NBA, NHL, NFL) 12-07 to 12-21, split by `projection.projected` against line and side from each day's candidate file, graded by the scorecard grader, ROI with its game-bootstrap interval and the game count, nothing from 12-22 on read.

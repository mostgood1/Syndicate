# Ask the Syndicate question bank

Every kind of question a bettor can put to the Ask page, as data, so the code-only conversation is built to answer them
and a test can say which ones it reaches. Written 2026-12-25 from Amyn's own messages plus public sportsbook and betting
guides (prop menus, SGP and cash-out guides, line-movement, injury-timing, CLV and Kelly write-ups).

## Where it lives
- `syndicate/features/ask_bank/bank/<group>.json` — 24 groups, 205 question types, 1,541 phrasings (1,240 dev + 301 blind) (stakes and account details are deliberately absent).
- `syndicate/features/ask_bank/loader.py` — load and validate. `tests/test_ask_bank.py` keeps it valid.
- `syndicate/features/ask_bank/coverage.py` + `scripts/ask_bank_coverage.py` — run every phrasing through the current engines offline.

## One question type
`id` (GROUP-nnn, stable), `group`, `sports`, `phases` (pregame/live/after), `title`, `phrasings` (many, with slots
`{player} {player2} {team} {opp} {stat} {line} {price} {n} {sport}`), `verbatim` (Amyn's exact words, typos kept),
`pulls` (what to extract), `answers_from` (the data or engine), `good_answer` (what a good reply contains),
`follow_ups` (ids), `data` (`have|partial|missing`: does the data to answer exist), `freq` 1-5 (how often Amyn would ask),
`effort` S/M/L, optional `expect` (intents each engine should return) and `note`.
Add a type by editing the group file; ids are never reused.

## Coverage today (offline, fixtures; 2026-12-25)
Three engines exist: NFL pregame ticket talk, NBA live ticket talk, NFL live ticket talk: 3 of 24 sport-by-phase cells. Of 205 types, **19 parsed**
(70%+ of phrasings reach an expected handler), **85 weak**, **52 none**, **49 have no engine** (all of NHL, MLB, soccer, college, WNBA).
- **Dev set** (1,088 phrasings the parser author may tune on): 2,081 engine runs, 484 understood (23%).
- **Blind set** (263 phrasings picked by a hash rule, a fifth of each type; run `--set blind`; do not tune on it): 507 runs, 113 understood (22%), 30 parsed / 22 weak / 70 none. Same rate as dev, so the numbers are not flattered by the author's own wording. The holdout is a rule inside the repo, not a secret: keep the parser author on `--set dev`.
- **Wrong parses** (understood, but sent to a handler the type does not expect, or a question that records a bet): **73 dev, 14 blind**. They are printed first by the script. Examples: `i need 3 legs, +300` and `get me a +500 ticket` read as a typed price (NFL pregame); `follow my ticket` and `what does it need now` start a build; `they offered +300 to cash out` read as a ticket price. A few are judgment (`we lost Brunson, replace it` -> swap is arguably right); the expect lists are mine.
Read honestly: the talk engines are ticket conversations; the scenario page and older Ask path answer some game-level questions and are NOT measured. "Parsed" says the parser reaches the right handler, not that the answer is correct.

## Provenance and build tasks
Each type says `provenance`: **12** use Amyn's words; **91** are backed by public guides (prop, SGP, cash-out, hedge, live-betting, wind, rest/travel, NBA minutes/blowouts, NHL goalies, bowl opt-outs, college tempo, NFL key numbers, soccer markets); **9** by our own odds feed (the market exists there); **54** are invented and are about how this assistant is used (follow-ups, "why", legs, status: public betting guides do not cover them); **39** are invented betting topics with no source found. 14 invented, rarely asked types were dropped (by my frequency estimate). `build_with` names the repo files that could answer each type, so a gap becomes a build task; the loader test fails if a path disappears. Sport depth (types per sport in `sport_specific`): NFL 14, NBA 10, NHL 10, college football 9, college basketball 9, MLB 5, soccer 5, WNBA 2. The search tool could not reach forums, so no real forum threads back anything: "public" here means published guides.

## Ten gaps that matter most (frequency x data on hand / work)
1. **Plain-words build before a game** (BLD-001): `build me a parlay for Bears Packers` falls through in NFL pregame; only `open ...` works.
2. **Why, how sure, what would change it** (WHY-001/002/003): works only for a few phrasings; every answer should accept these in any wording.
3. **Price asks** (PRC-002/006, BNK-001, BNK-005): worst price worth taking, break-even, EV, stake size, and an explicit "no bet / pass".
4. **Live status family** (LV-001/002, FOL-005): score and clock, script so far, what each leg still needs.
5. **Follow-ups, shorthand and clarifying taps** (CTL-001/002/006): "and the under", "the second one", `kat u18.5`; touches every other type.
6. **Game markets inside the conversation** (GM-001..005): who wins, spread, total, halves, quarters, team totals; the totals engine exists on the scenario page.
7. **Cash-out and hedge** (FOL-002/003): cash-out is only a status line; hedge math is missing.
8. **Injury and lineup status** (INJ-001/003/004): official lists with source count and age; never from a single source.
9. **Record and trust, including the time dimension** (REC-001/002/003, TIM-001): data exists, no route; the time-in-game accuracy question is Amyn's own.
10. **Matchup, trend and setting lookups** (MAT-001/002/004, SIT-001/002, WHY-004): data on hand, no route in the talk engines.
Biggest by volume, not in the ten because of size: NHL, MLB, soccer, college and WNBA have no engine at all (6 of 8 sports).

## Data that does not exist (do not promise)
Public-vs-sharp betting splits (MKT-003), any book's SGP price or promo feed (PRC-004, MKT-005), per-venue settlement rules (RUL-001/002),
a glossary (WHY-007), play-caller and article-level injury news. Correction: forecast collectors DO exist (`scripts/collect_nfl_weather_forecast.py`, `collect_cfb_weather_forecast.py`, `fetch_mlb_weather.py`); SIT-001 is `partial`, not missing, and no engine reads them yet.

## Menu check from our own odds data (no scraping)
Read-only counts of market keys in `odds_events/` (6 sampled days, Oct-Dec 2026) and `nfl_source/oddsapi_player_props_2026_wk16.csv`. Types that map to a sport's menu carry `our_odds_feed` (markets we do and do not collect).
- **NFL props collected:** Anytime TD, receiving yards, receptions, rushing yards, rushing attempts, passing yards/TDs/attempts, interceptions. Not collected: completions, longest play, first TD, 2+ TDs, combos, half/quarter props. Books seen include DraftKings and Fanatics.
- **Soccer:** H2H, spreads, totals, shots, shots on target, anytime/first/last scorer, assists, to-receive card and red card. Not collected: BTTS, corners, team cards total, double chance, correct score.
- **NHL:** moneyline, spread, total, goals, assists, points, SOG, saves. No period lines or first goal.
- **MLB (Oct sample):** game lines, batter hits/HR/RBI/runs/TB/H+R+RBI, pitcher Ks/outs/earned runs/hits/walks. No first-5, NRFI.
- **NBA:** game lines in the sample plus points/rebounds/assists/threes/steals/blocks/combos in the code. **NCAAB, WNCAAB:** game lines only. A question about a market we do not collect cannot be priced; the answer must say so.

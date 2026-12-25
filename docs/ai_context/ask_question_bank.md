# Ask the Syndicate question bank

Every kind of question a bettor can put to the Ask page, as data, so the code-only conversation is built to answer them
and a test can say which ones it reaches. Written 2026-12-25 from Amyn's own messages plus public sportsbook and betting
guides (prop menus, SGP and cash-out guides, line-movement, injury-timing, CLV and Kelly write-ups).

## Where it lives
- `syndicate/features/ask_bank/bank/<group>.json` — 24 groups, 158 question types, 1,151 phrasings (stakes and account details are deliberately absent).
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
Only three engines exist: NFL pregame ticket talk, NBA live ticket talk, NFL live ticket talk. That is 3 of 24 sport-by-phase cells
(8 sports x pregame/live/after). Of 158 types: **18 parsed** (70%+ of phrasings reach an expected handler), **89 weak**, **37 none**,
**14 have no engine at all** for their sport/phase. Of 2,458 phrasing runs, 584 were understood and 519 reached an expected handler.

Read this honestly: the talk engines are ticket conversations, so game-level questions (who wins, total, matchups) are not in their
scope by design; the scenario page and the older Ask path answer some of those and are NOT measured here. "Parsed" says the
parser reaches the right handler, not that the answer is correct.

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
a glossary (WHY-007), weather forecast at game time (SIT-001, only actuals are stored), play-caller and article-level injury news.

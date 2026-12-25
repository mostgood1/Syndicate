# Ask the Syndicate as a ticket conversation (design, 2026-12-25; nothing built yet)

Requested by Amyn (relayed) after the Packers-Bears ticket talk. Own code and data, no AI credits at runtime. Default off. NFL pregame first, then NBA, then live.

## How a turn works
- The page keeps one **conversation state** in the browser and sends it with every turn: `{sport, event_id, legs[{kind, player/team, stat, side, line, price_seen}], boost, book, price_seen}`. The server is stateless; it returns `{state, blocks}` and logs the turn (question, state, answer) so replies can be graded later.
- Every reply block has buttons (a tap sends the same turn as typing): a leg's **Why**, **Line isn't offered**, **Find a better one**, **I see +150**, **How sure?**
- A code parser maps the text to one of 8 turns (below); anything it cannot place falls through to today's Ask. Teams, lines and prices come from the existing scenario parser.
- Chances come from matched players in history, not from the price: the alternate-line method in the parlay thread's `scripts/nfl_alt_price.py` (how past results landed from their main lines; player-yard chances pulled 30% toward 50%; independent legs except same-direction QB/WR pairs, rho 0.33). Its residual tables are one-off pickles, so I ship them as one small JSON (a few hundred numbers, no data rows). The consensus de-vigged price is shown beside every chance, never used as the reason.
- Strength label on every claim: **tested** (a held-out record exists for that leg family; shows n and the record), **judgment** (a rule of thumb with no record; says so), or **no better than the price** (the finding that our numbers add nothing beyond the price for that cell; says so). Today almost everything is "judgment" or "no better than the price"; saying that is the point.

## The 8 turns
1. **Open**: a game with a ready ticket: the game we expect (projected script: margin, total, pace from the scenario engine) and why, then 3 legs that follow from it (each from the story, not from the price).
2. **"Why do you like this?"**: per leg: the football reason, its number, sample size, what would beat it (e.g. "Watson 3+ rec: 4 of his last 5, line moves to 4 if Doubs is out").
3. **"That line isn't offered / lowest is 16+"**: re-price at the real line (or pick the nearest offered rung) or swap the leg; shows the chance change.
4. **"I like these two, find a better third"**: keeps the two, ranks replacements that fit the same story (same direction, not conflicting, not highly correlated with the kept legs), each with chance and price.
5. **"It shows +150 (boost 25% / 50%)"**: plain yes or no: boosted decimal = 1 + (dec-1) x (1+boost); break-even chance = 1/that; our joint chance vs break-even; "the lowest price worth taking is ...".
6. **"Do we feel strongly about this?"**: honest strength: tested or judgment, plus the one thing that would change it.
7. **Add / remove / swap a leg**, **change book/boost**: the same reply with the new joint chance.
8. **Different game / different sport**: new state; open turn.

## Worked example (Amyn's own messages as the script; numbers below that depend on the engine are marked `<engine>`, the arithmetic is real)
- Legs he named: Jacobs 16+ carries (said "the minimum"), Odunze 3+, Watson 3+ (receptions), game total under 57 (-135), and a Bears-win leg; price seen +138 with a boost, then +150 without and +188 with a 25% boost.
- Turn 1 (open) -> "Packers at Bears. We expect `<engine margin>` and `<engine total>`; legs that follow: ..." with 3 legs.
- Turn "Jacobs 16+ carries is the minimum" -> re-prices the carries leg at 16+ (nearest offered rung), chance `<alt-line model>` vs consensus `<price>`, strength label.
- Turn "Odunze 3+, Watson 3+, under 57 is -135" -> sets those legs/price; joint chance with the same-direction pair rho.
- Turn "this is +138 WITH the boost" -> a +138 boosted ticket means unboosted decimal 1+1.38/1.25 = 2.104 (about +110). Break-even with the boost: 1/2.38 = 42.0%; without: 1/2.104 = 47.5%. Reply: "yes only if our joint chance is above 42.0% (47.5% before the boost)", with `<joint chance>`.
- Turn "this is +150 w/o the boost, +188 with it. We feel this strong about a Bears win?" -> check: +150 is 2.5 decimal; 25% boost on the profit gives 1 + 1.5 x 1.25 = 2.875 = +188. Matches. Break-even 40.0% unboosted, 34.8% with the boost. Reply gives the Bears-win chance `<engine>` vs the price's implied (consensus de-vig), then the strength: "judgment: the spread side has no record of beating the price" (our own tests say so).
- Turn "i buy Watson and the under, we need a better 3rd leg" -> keeps those two, ranks replacements that fit "Bears win / controlled script" (same story, low correlation), each with chance, price and strength.
- Turn "I need a discussion like this in Ask" -> this is the product.

## Build order (each loadable alone, all default off: SYNDICATE_ASK_TALK, web-only)
S1 state + turns 1,2,5,6 on NFL pregame with the shipped residual JSON and today's candidates file for lines and prices. S2 turns 3,4,7. S3 NBA (same turns, NBA legs from the Most Likely candidates and the minutes/injury notes). S4 live (the scenario engine's live chance replaces the pregame chance).
New files only (features/scenario/ticket_talk.py, residual JSON, tests, a block in ask.js and /api/ask/talk in the scenario blueprint, both mine). No loans needed. No worker, env or betting change. Needs from the parlay thread: the residual tables as JSON, the rho table, and the candidate legs interface (read-only).

## Open questions for Amyn
1. Which book's prices to show first (DraftKings or Fanatics)? Default DraftKings, change by tap.
2. A leg price "seen" by Amyn is the truth for that ticket; the page will never override it with its own quote.

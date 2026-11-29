# Live bet-size step-up: a staged plan from 1x to 5-10x `[drafted 2026-11-29, lane live-stake-step-up]`

Asked by the user through the coordinator on 2026-11-29: raise live bet sizes. The user first asked for 5-10x. The
coordinator recommended 2x now and further steps as the scale-up gate grades more events, and the user said "plan
for the step up". **Nothing here is loaded or merged.** Step 1's code is on PR branch `claude/project-thread-tyafg0`,
default OFF. Every number marked *(guess)* is a judgement, not a measurement.

## USER DECISIONS `[2026-11-29 5:27 PM CST, thread "Plan the live bet size step-up"]`

The user's words, to the three questions this plan put (gate override for step 1, count restart for sizing-only
steps, the 20% / 30% drawdown step-backs): "move forward with your recomendations - if I need more capital on Kalshi
for 2X let me know (or if the capital is the issue for bet sizing tell me and Ill add funds)". So:

- **D1, gate override for step 1: YES.** Step 1 (2x) may load in the 12-08 window, overriding the 11-16 gate's
  "no stake increase until 1-4 pass". It still needs its own 12-07 `LOAD YES` line under its batch letter.
- **D2, sizing-only steps after the gate passes do NOT restart the 800-event count.** Each one opens a step
  segment with the minimum in section 3, and steps back under gate condition 5. Step 1 rides the 12-08 batch's
  one restart. Every other betting change still restarts the count as before.
- **D3, the drawdown step-backs are adopted as drafted.** Kalshi capital 20% below its reading at a step's load:
  back one step. 30% below step 1's load reading: back to 1x.
- NOT decided by this answer: the merge of PR #129, and whether a deposit counts as a betting change.

## 0. The conflict to settle first

The user adopted a scale-up gate on 2026-11-16 ("Adopt as drafted"; `state_portfolio.md`
`[live-book-edge-scale-gate]`). It says: **no live stake, cap or bankroll increase until conditions 1-4 pass on one
window.** Read on the fleet 2026-11-29 ~23:10Z (`scripts/live_book_edge_readout.py`):

| window | bets | events | ROI net of fees | 95% lower bound | fee-net same-book CLV | gate |
|---|---|---|---|---|---|---|
| since BC-071 (11-24 08:30Z, the clock) | 82 | 50 | +18.2% ± 10.5 | -2.3% | -1.31 pp | NOT MET (1, 2, 3 fail; 4 passes) |
| since 11-16 | 531 | 279 | +1.7% ± 4.3 | -6.7% | -1.16 pp | NOT MET (1, 2, 3 fail; 4 passes) |
| last 30 days | 1,558 | 717 | -6.5% ± 2.9 | -12.3% | n/a | n/a |
| all time | 2,479 | 1,340 | -9.9% ± 3.4 | -16.7% | n/a | n/a |

So **step 1 at 12-08 is an override of the adopted gate**, and that is the user's call. The case for it: it rides the
12-08 batch's one count restart (it adds no restart of its own), and its dollar cost is small. At today's pace (about
$37 a day staked since 11-16) and the all-time ROI of -9.9%, doubling the model-edge book costs about **$2-4 a day in
expected loss** if there is no edge *(guess: depends on the mix of floored bets, see section 1)*. The case against: the
evidence for edge is about 100 bets with a lower bound under zero.

The step-up also collides with the clock rule ("any betting change restarts the 800-event count"). If every step
restarts the count, the ladder never moves: at 9-20 events a day *(measured: 50 events in 5.6 days since BC-071; 279 in
14 days since 11-16)*, 800 events takes 40-90 days. **Proposal (user decision):** steps after the gate passes follow the
gate's own condition 5 ("raise caps one step at a time, stepping back when the rolling lower bound falls below 0").
A sizing-only step then opens a new *step segment* with its own minimum, instead of restarting the 800 count.

## 1. Where live size is set today (fleet readings 2026-11-29 ~23:10Z)

Two sizing paths place live money, and three layers of caps bound them.

**Model-edge path** (about 73% of dollars since 11-16): `pipeline/portfolio_commit.py` `commit_live_venue_plan`.
- `syndicate/features/bankroll_manager.py` `compute_board_stake` sets `stake_fraction`: quarter Kelly
  (`SYNDICATE_KELLY_FRACTION_MULTIPLIER`, absent = 0.25) times sample credibility.
- `_apply_compounding_bankroll` sets the dollars: stake = `stake_fraction` x the venue's capital, then rounds up to one
  contract. Fleet env: `REFRESH_WORKER__SYNDICATE_COMPOUNDING_BANKROLL=on`, `_BASIS=venue_total`,
  `_MIN_STAKE=floor_one_contract`, `_BANKROLL_MAX_DOLLARS=capital`.
- `live_stake_band` (the $5-$10 band) has been OFF since 11-02.
- **Measured since 11-24:** 47 Kalshi model-edge fills, 30 of them at exactly one contract (median $0.58, max $5.68).
  Polymarket: 26 fills, median $0.34.

**In-play entries** (about 26% of dollars since 11-16, and the best path at +17.6% ROI on 50 bets):
`syndicate/features/shared/inplay_entries_live.py`. The fleet sets `SYNDICATE_INPLAY_ENTRY_ORDER_DOLLARS=3` and
`_DAY_DOLLARS=100` on live-odds-worker. The code caps these at `ORDER_DOLLARS_CEILING = 5.0` and
`DAY_DOLLARS_CEILING = 100.0`, and env cannot raise them.

**Caps, in the order they bind:**

| cap | where set | value now |
|---|---|---|
| funding cash per order | Kalshi shard cash, compounding stamp | shards $228.29 / $75.07 / **$0.00** / $40.48 |
| balance cap per order | `venue_capital`, `order_pct` | 5% of capital: **$17.91 Kalshi, $0.47 Polymarket** |
| balance cap per day | `venue_capital`, `day_pct` | 50% of capital: **$179.10 Kalshi, $4.71 Polymarket** |
| event cap (one game, both venues) | `SYNDICATE_LIVE_EVENT_MAX_DOLLARS`, absent = $15 | $15, concentration `on` |
| user caps on /portfolio | `execution_limits_settings` (stored 10-21) | $100/order; $1,000/day per venue; $2,000 total; 250/250/500 orders |
| in-play order and day dollars | env plus code ceilings | $3/order, $100/day |

**Bankroll:** Kalshi capital $358.20 (cash $343.84 plus $14.44 in positions). Polymarket buying power $9.43. The
balance caps scale with capital, so **a deposit raises every model-edge stake and both balance caps with no code and
no env change.** Whether a deposit counts as a betting change is the user's call. It is not a fleet load, but it does
change sizing.

## 2. Step 1: 2x (built, default off; for the 12-08 window only on the user's load yes)

**Code (on the PR branch):** `syndicate/features/shared/live_stake_multiplier.py` plus one call in
`commit_live_venue_plan`, after compounding and the band. It multiplies each live model-edge stake, one-contract floors
included (so a floored bet becomes about two contracts). It never goes past the order's funding cash. It changes which
rows are bet in no case, and it refuses nothing. Paper and the main plan are untouched.
- Absent, blank or `1` means off and the plan is byte-identical. A value that does not parse, is below 1, or is above
  `HARD_CEILING = 2.0` also means off, and it is stamped `invalid` on the plan. So a typo of `20` cannot become 20x.
- Tests: `tests/test_live_stake_multiplier.py`, 20 tests, with reachability (`off != on`) on the real call path. The 8
  test files that call `commit_live_venue_plan` all pass (166 tests).

**The env lines (four, loaded together; absent = today):**
1. `REFRESH_WORKER__SYNDICATE_LIVE_STAKE_MULTIPLIER=2`. This doubles the model-edge book.
2. `LIVE_ODDS_WORKER__SYNDICATE_INPLAY_ENTRY_ORDER_DOLLARS=5`, up from 3. That is 1.67x, because the code ceiling is $5.
   A true 2x ($6) needs a ceiling change in `inplay_entries_live.py` (the live-rail owner's file).
3. `LIVE_ODDS_WORKER__SYNDICATE_LIVE_EVENT_MAX_DOLLARS=30`, up from the $15 default, so a 2x game is not trimmed back to
   1x. The executor runs on live-odds-worker, where the concentration mode line already sits.
4. Nothing on the user caps or the balance caps. At 2x, the largest model-edge bet since 11-24 ($5.68) becomes $11.36,
   under the $17.91 order cap. The day spend, about $74 a day *(guess: 2x today's average)*, stays under the $179 Kalshi
   day cap.

**Expected effect *(guess)*:** model-edge dollars rise 1.6-2.0x and in-play dollars 1.67x, so the whole book rises about
1.8x, from about $37 to about $66 a day. The worst day on record since 11-16 (11-22, -$12.67) would be about -$25.

**Load mechanics:** the line goes into the 12-08 batch as its own lettered item only if the user queues it. The batch
owner is lane `window-1208-batch`. Then it needs a 12-07 `LOAD YES` line under its letter
(`.syndicate/window_2026-12-08_batch.md`). It is a BETTING change; `--loaded-at` is refresh-worker's start. The PR must
merge to `main` first. It is default-off, so the merge alone changes nothing.

**Load check:** after the up, the next live plan for Kalshi carries `stake_multiplier.on = true`, multiplier 2, and
`multiplied > 0`. Then the first live order after the up has a stake about twice its compounded figure.

## 3. The later steps

Each step is its own windowed betting change. Each needs the previous step's exit criteria met **on the latest
reading**, and each step's code raises `HARD_CEILING` only to that step's value.

| step | size vs today | model-edge multiplier | in-play $/order | event cap | needs before loading | bankroll needed *(guess)* |
|---|---|---|---|---|---|---|
| 1 | ~2x | 2 | $5 | $30 | user override of the gate (section 0) | today's $358 is enough |
| 2 | ~3x | 3 | $8 (ceiling change) | $45 | **gate 1-4 PASS** on one window (800 events) | ~$500: top bet $17 against a 5% order cap |
| 3 | ~5x | 4, plus a deposit | $12 | $75 | ≥ 250 events at step 2; rolling 95% lower bound ≥ 0; drawdown < 15% | ~$1,000 |
| 4 | 7.5-10x | 4, plus a larger deposit | $20 | $150 | ≥ 400 events at step 3; same tests; fee-net CLV > 0 | ~$2,000-$2,500 |

**Why the multiplier stops at 4:** the base fraction is quarter Kelly, so a multiplier of 4 is about full Kelly. Past
full Kelly, expected growth falls even with a real edge, and the edge is not yet shown. So steps 3 and 4 get bigger
through **capital**, which compounding already scales, not through a bigger fraction. On $358, a 10x book would be
trimmed by the 5% order cap ($17.91) and the 50% day cap ($179) on most days anyway.

**Venue check for every step:** Polymarket holds $9.43, so its caps are $0.47 per order and $4.71 per day. It ran
-12.2% on 196 bets since 11-16. Every step above applies to Kalshi only, until Polymarket is funded and shows its own
result. Kalshi shard 2 holds $0.00, so any order routed there is refused. Check the shard split before each step.

## 4. Kill switches and step-back rules

The step-back is always allowed outside a window (`betting_change_windows.md` rule (b), a pure risk reduction).

| trigger *(the thresholds are guesses until the user sets them)* | action | how fast |
|---|---|---|
| anything looks wrong with money | **execution kill switch** (shared-state flag, read fresh by every live order; fails closed) | seconds |
| Kalshi capital falls 20% below its reading at the step's load | back one step: remove the line or lower it, then a drained down/up | same day |
| capital falls 30% below the reading at step 1's load | back to 1x on all lines | same day |
| one day's live P&L worse than -3x the step's average daily stake | hold at this step; no next step until 2 clean weeks | at the next reading |
| rolling 95% lower bound of ROI falls below 0 (gate condition 5; after the gate passes) | back one step | at the next window |
| unresolved unknown submits or grade conflicts older than 24 hours | back to 1x until resolved | same day |
| top-quartile stake ROI falls below flat ROI (gate condition 4 fails) | back one step: sizing is not earning its keep | at the next window |

**No code acts on these triggers today.** The `portfolio-monitor` owner reads them, and the user decides. An automatic
drawdown trip, a fail-closed check that drops the multiplier to 1 when capital falls below a stored floor, is a
reasonable follow-up. It would be its own risk-reduction change.

## 5. What is owed

- **The user's decisions:** (a) override the gate for step 1 at 12-08, or hold it until gate 1-4 pass; (b) whether
  sizing-only steps restart the 800 count; (c) the drawdown thresholds in section 4; (d) whether a deposit is a betting
  change.
- **Merge** of the PR, on the user's yes only.
- **Batch item** in `window_2026-12-08_batch.md`, only if the user queues it, through lane `window-1208-batch`.

## 6. Capital answer for step 1 `[read on the fleet 2026-11-29 ~23:10Z]`

**Step 1 needs no deposit.** At 2x, the largest model-edge bet since 11-24 ($5.68) becomes $11.36, under the
$17.91 order balance cap. A day's spend of about $66-74 *(guess)* fits under the $179 day balance cap. The live-odds-worker
log since 22:01Z shows 0 `insufficient_*` refusals. Kalshi shard 2 holds $0.00, so a market routed there can
never be funded. That is a funding split, not total capital.

**Capital is the main lever on bet size.** Model-edge stakes are `stake_fraction` x capital, so a deposit raises them
in proportion. A deposit also STACKS with the multiplier: doubling capital at 2x makes about 4x. Do not deposit before
step 1 has a reading, or the 2x and the deposit cannot be told apart. Capital becomes binding at step 3 (~$1,000).

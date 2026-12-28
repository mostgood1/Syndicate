# Findings: live-cell-scorecard (2026-10-24)

Lane `live-cell-scorecard`, session d57baa09 (side session of the portfolio endpoint a21617bf).
Harness: `scripts/live_cell_scorecard.py` (tests: `tests/test_live_cell_scorecard.py`, 9 pass).
Question: where does Kalshi / Polymarket US trading have real edge? Concentrate there and stop
funding cells that have none. Measured, never assumed. **No live behaviour was changed.**

## s0. Substrate and coverage

**Substrate: the fleet execution ledger, read-only.** It was read through
`execution_ledger.full_history_orders()` at nice 19 with the fleet venv
(`/home/amyn/.venvs/syndicate/bin/python`) and the refresh-worker state env (keyvalue
`redis://127.0.0.1:6379/0`). `read_json_file_result(...)[1] is True` was asserted before the
count was trusted. Read at **2026-10-24T22:02:27Z**: 15,136 orders, newest submit 21:45:03Z,
fleet HEAD `5f32d9c4f`.

**Reconciliation.** The scorecard reproduces the coordinator's 10-24 headline from
`/api/portfolio/live` to the cent:

| slice | coordinator | scorecard |
|---|---|---|
| Kalshi pregame, before 10-20 | 421 / $2,262.84 / -$361.07 | 421 / $2,262.84 / -$361.07 |
| Kalshi pregame, since 10-20 | 127 / $407.45 / -$54.22 | 127 / $407.45 / -$54.22 |
| Kalshi in-game | 31 / $12.67 / -$2.75 | 31 / $12.67 / -$2.75 |
| Polymarket pregame | 148 / $618.13 / -$178.40 | 148 / $618.13 / -$178.40 |

Settled rows, after drops:

| book:venue | settled | dates | window | in-game |
|---|---|---|---|---|
| live:kalshi | 579 | 38 | 08-06..10-24 | 31 |
| live:polymarket | 148 | 27 | 08-25..10-23 | 0 |
| paper:kalshi | 609 | 22 | 10-02..10-24 | 112 |
| paper:polymarket | 335 | 20 | 10-02..10-24 | 108 |
| ladder:kalshi | 673 | **5** | 10-20..10-24 | 138 |
| ladder:polymarket | 259 | **5** | 10-20..10-24 | 110 |

Drops: 261 paper and 107 ladder duplicate positions (the first submit is kept); 250 paper,
1,593 ladder and 36 live unsettled; 6 live not filled.

**Coverage caveats.**

- **The window is short.** Since 10-20 the paper:kalshi alongside-live book has only **15**
  settled rows; the 10-20+ evidence is mostly the ladder, which covers 5 dates.
- **Paper settlement is stuck.** 928 paper/ladder rows on games that commenced before
  10-23 06Z are still unsettled. Most are NBA: ladder `spreads_alt` 188, `player_threes` 64,
  `totals_alt` 59, other props ~130. Paper NBA is therefore under-counted and may be biased.
  Live is not affected, because the venue settles it. **This is a lead; no lane owns it.**
- **The 552 live rows before 10-19 are `venue_rebuild` rows** with no `market`, `event_id`,
  `ev_pct` or `commence_time`. Family and sport are parsed from the Kalshi series ticker or
  the Polymarket slug, and the game from its date+teams token. Their phase is pregame by
  construction, because in-game entries started 10-23.

**Phase rule.**

- A live row is `in_game` when it came from the in-game entry path: no `ev_pct` and not a
  rebuild. The first was 10-23T23:38Z. This reproduces the coordinator's 31.
- Four pregame-plan orders that filled 7 min after a 23:00Z kickoff on 10-20 carry ev, so
  they stay pregame.
- A paper row is `in_game` when it was submitted at or after `commence_time`.

## s1. Headline: no cell has demonstrated edge, live or paper

Flat ROI is net of fees, per bet. CI90 is a game-clustered bootstrap (2,000 reps, seeded).
**EDGE** or **LOSES** needs the CI90 to exclude 0 on at least 5 bets and at least 10 games.

| book | venue | phase | n | games | staked | pnl | ROI $ | ROI flat | CI90 flat | CLV same-book (n) |
|---|---|---|---|---|---|---|---|---|---|---|
| live | kalshi | pregame | 548 | 300 | 2,670 | -415 | -15.6% | **-11.8%** | [-20, -4] LOSES | +0.28 (70) |
| live | polymarket | pregame | 148 | 124 | 618 | -178 | -28.9% | **-18.2%** | [-34, -2] LOSES | +1.99 (7) |
| live | kalshi | in_game | 31 | 17 | 13 | -3 | -21.7% | -26.1% | [-59, +10] | - |
| paper | kalshi | pregame | 497 | 174 | 4,385 | +1 | +0.0% | -13.8% | [-24, -3] LOSES | +0.87 (391) |
| paper | polymarket | pregame | 227 | 118 | 2,332 | -288 | -12.3% | -9.3% | [-22, +3] | +3.35 (165) |
| paper | kalshi | in_game | 112 | 74 | 2,479 | -390 | -15.7% | -21.5% | [-35, -6] LOSES | +2.94 (31) |
| ladder | kalshi | pregame | 535 | 87 | 535 | +0 | 0.0% | 0.0% | [-6, +6] | +0.73 (285) |
| ladder | polymarket | pregame | 149 | 70 | 149 | -30 | -20.4% | -20.4% | [-31, -10] LOSES | +0.65 (89) |

Since 10-20, live Kalshi pregame is **-17.1% flat [-30, -6]** (127 bets, 41 games).

**Fees are not the problem.** Kalshi fees are 2.8% of stake all-time (2.0% since 10-20).
Before fees, Kalshi is still **-12.8%** and Polymarket **-28.6%**. The loss is in WHICH bets
get placed.

**The 40-75c price band did not rescue live.** Since 10-20, live Kalshi 40-55c is -23.9%
[-40, -8] LOSES (60 bets) and 55-75c is -15.3% [-34, +4] (55 bets). All-time, live Kalshi
55-75c is -22.3% [-37, -5] LOSES on 79 bets / 47 games.

**Price buckets, all-time.**

- **Under 40c loses everywhere it is measured:** paper:kalshi -42% [-63, -19], live
  Polymarket -53% [-79, -22].
- 75c+ loses on paper:kalshi: -14% [-27, -3].
- **55-75c is the only bucket with a non-negative point estimate in any book:** paper:kalshi
  +3.5% [-11, +17], paper:polymarket +9.8% [-11, +29], ladder:kalshi +1.7%. No CI excludes 0.

**The EV ranking is not picking winners.** The Kalshi ladder (below-floor EV bands, $1 flat)
breaks even (0.0% [-6, +6] on 535 bets). The above-floor bets that went live lost -11.8%.
Only 5 dates sit under the ladder, so read this as consistent with "claimed EV carries no
information at venue prices", not as proof of it.

**Positive CLV did not turn into profit.** Same-book CLV is positive on every book with
n > 50 (+0.3 to +3.4%), while ROI is negative. Either the CLV mark measures something other
than the realised edge, or the edge it shows is smaller than the noise plus fee. CLV is not
a sufficient gate on its own.

## s2. Cells (sport x family, all-time; the full cell table is in the report output)

**LOSES (CI90 upper < 0):**

| cell | flat ROI | CI90 | bets / games |
|---|---|---|---|
| live Kalshi NBA props | -34.8% | [-63, -13] | 35 / 13 |
| live Kalshi NCAAF h2h | -64% | [-102, -26] | 6 bets; thin by games |
| live Kalshi MVE parlays | -105% | — | 7 bets |
| live Polymarket soccer h2h | -55% | — | 12 bets |
| paper:kalshi MLB props | -26% | [-43, -11] | 213 bets |
| paper:kalshi NCAAF totals | -21.5% | [-42, -2] | — |

**Best point estimates, none of them proven:**

| cell | flat ROI | CI90 | bets / games | paper and ladder twins |
|---|---|---|---|---|
| live Kalshi NCAAF spreads | +19.0% | [-9, +45] | 36 / 33 | paper:kalshi -3.9%; ladder +3.0% |
| live Kalshi NBA spreads | -3.4% (+5.3% $) | [-25, +18] | 51 / 24 | ladder -0.4% |
| live Kalshi NCAAF totals | -2.3% | [-26, +22] | 56 / 49 | paper:kalshi **-21.5% LOSES** |

**The one EDGE cell:** live Polymarket NCAAF totals, +61% [+13, +102] on **10 bets / 7
games**. It falls under the 10-game minimum, and since 10-20 it reads -21% $ on 7 bets. **It
is noise.** About 100 cells are scored, so about 5 clear a one-sided 5% bar by chance alone.

**Conclusion: there is no cell to concentrate money in today.** The live book loses ~12-18%
per bet, net of fees, on 727 settled bets. That is significant on both venues, and it stays
negative after the price band and the per-venue net floors.

## s3. Does the optimizer's calibration shrink w* reach live sizing? **NO.**

**The chain, with file and line.**

1. `daily_optimizer.py` fits w* per cell `sport|market|segment|phase`. Fleet overlay read
   11:30Z 10-24: 25 `edge_shrink` entries, 0 `stake_scale`, 219 cells (167 insufficient, 27
   not_proven, 25 overconfident).
2. `optimizer_overlay.factor_for_row` (`optimizer_overlay.py:108`) multiplies into
   `portfolio_commit._sizing_skill_factor` (`portfolio_commit.py:330`).
3. That factor scales `_sizing_model_edge` (`:405-413`), and it becomes `raw_model` (`:766`).
4. **Then `STAKED_BASIS_MARKET` (#704, live since 10-19 22:43Z) replaces it: `model_probability
   = fair` (`:800-806`).** The shrunk model edge is computed and discarded.
5. `live_stake_band` reads `sizing.kelly_fraction` (`live_stake_band.py:170`), which is
   Kelly on that fair.

**Evidence on the fleet ledger.** Since 10-22, every one of the 62 live orders on the
`model_edge` basis carries `staked_probability_version = market_fair@staked_probability` or
`market_fair@unfitted`. The other 3 stamped rows are market-only (`market_fair` basis,
`unfitted`). w* reaches only the board RANK
(`layer2_board.py:995`), and through it the `max_positions` cut. In-game entries are
1 contract and are not sized at all.

**Should it be wired in? Not now.**

- Market mode is w = 0 everywhere. Wiring w* in can only ADD sim weight.
- **Every cell live actually trades has a w* CI that spans 0:**

  | cell | w* | CI95 |
  |---|---|---|
  | `ncaaf\|spreads\|full\|pregame` | 0.34 | [-0.65, 1.34] |
  | `ncaaf\|totals\|full\|pregame` | 0.16 | [-0.65, 0.99] |
  | `nba\|spreads_alt` | no fit | — |
  | `nba\|totals_alt` | -3.5 | [-16, +21] |

- The 17 cells with a CI95 lower bound above 0 are soccer props and NBA/MLB live props. Live
  places nothing in them (the in-game book is 1 contract).
- w* is fitted against the SPORTSBOOK consensus, while live trades at the venue price.

**What would earn wiring:** a traded cell whose w* lower bound is > 0 in the optimizer AND a
venue-priced forward record. The mechanism would then be `beta = w*_lo` in the
`STAKED_BASIS_BLEND` branch for that cell only.

**Lead (not proven to matter): under market mode, a model-backed row skips the fair-noise
penalty.** `_fair_noise_penalty_pct` returns 0 whenever `_sizing_model_edge` is not None
(`:388`), and market mode then stakes the raw `fair`. An otherwise identical market-only row
stakes `fair - 5/sqrt(books)`. So the mere presence of a sim view, whose measured w* is ~0 on
traded cells, enlarges the stake and widens admission.

- Live is 140 of 144 model-backed rows (10-02+), so nearly every live bet takes this path.
- On paper, model-backed rows average $14.22 a bet against $1.98 for market-only. This is
  confounded by the pre-#704 sim sizing.

## s3b. The live EV-floor stop, and attribution after the live filters `[added 2026-10-24 between 22:02Z and 22:37Z, coordinator request; an earlier "~23:20Z" stamp was an estimate, corrected]`

**How the stop works** (`pipeline/portfolio_commit.py:510-670`, read on origin/main `3798acef`).

- **Population.** Only the live positions the 0% floor ADMITTED: rows the Suggested flag
  refused for EV reasons alone (`live_ev_floor_rows`, `:526`). They are logged once each to
  `intelligence/live_ev_floor_positions.json` in keyvalue, capped at 5,000 entries, and
  joined to settled live orders on `(selected_date, position_key)`. **Suggested rows are not
  in it, and no realised-ROI rule gates them at all.**
- **Window.** Cumulative from the first floor position (10-20 21:29Z). There is no rolling
  window.
- **Threshold.** >= 100 settled AND dollar ROI < -5%. Cached 30 min. An unreadable ledger or
  log fails closed (Suggested-only).
- **Effect when tripped.** The live plans take Suggested rows only. It is not a stop on live
  trading.
- **Re-arm.** None. The log message says *"until the key is removed"*
  (`SYNDICATE_LIVE_EV_FLOOR`). Once tripped, no new floor positions are logged, so its ROI is
  frozen and it cannot un-trip by itself.

**Measured on the fleet** (keyvalue log read ok=True, 332 entries, 10-20 21:29Z..10-24 03:37Z;
refresh-worker log):

- Last untripped read: 03:46:10Z 10-24, settled 93, ROI -18.6%. That build's floor admitted
  2,175 EV-only extras against **133 Suggested** rows, so the floor WAS the live book.
- **First trip: 03:56:03Z 10-24, settled 103, ROI -19.2%.**
- My join reproduces the coordinator's figure: 125 settled, -$67.20 on $396.10 = **-17.0%**.

**What the trip handed live back to.** Suggested-only is the population live traded before the
floor existed. **Before 10-20, live Kalshi pregame was 421 bets, -$361.07, -16.0%**. The
config was different then (sub-$1 stakes, no band, no net floors), but it lost either way.
Since 10-20 the Suggested rows are 18 bets, -$1.11 on $59 (-2%, CI [-35, +24] on Kalshi),
which says nothing either way.

**By filter regime** (live pregame since 10-20, by submit time, env-backup timestamps):

| regime | bets | games | flat ROI | CI90 |
|---|---|---|---|---|
| floor 0, before the net floor (10-20 20:45Z) | 83 | 25 | -11.5% | [-28, +5] |
| + per-venue net floor (10-21 18:12Z) | 19 | 9 | -42.8% | [-70, -8] |
| + R1/R2 per-game (10-22 16:17Z / 23:24Z) | 35 | 20 | -11.5% | [-27, +3] |
| + 40-75c band (10-23 19:58Z) | **2** | 2 | both lost | — |
| stop tripped, Suggested only (10-24 03:56Z) | **1** | 1 | won | — |

**Under the full current filter stack there are 3 settled live pregame bets. Its record is
unmeasured.** No regime shows an improvement, and every regime has too few games to show one.

**The 40-75c band as a counterfactual over all live pregame since 10-20.** Inside the band,
Kalshi is **-20.3% [-32, -8]** on 90 bets; outside it is -9.6% [-33, +13] on 37 bets. On this
evidence the band selects nothing good on live. (On paper and the ladder, 55-75c was the only
non-negative bucket, see s1.)

**Cells after the band** (live pregame since 10-20, inside 40-75c):

| cell | flat ROI | CI90 | bets / games |
|---|---|---|---|
| Kalshi NBA props | **-38.3%** | **[-64, -15] LOSES** | 33 / 13 |
| Kalshi NBA spreads | +16.0% | [-11, +40] | 17 / 12 |
| Kalshi NCAAF spreads | -5.3% | [-48, +28] | 8 |
| Kalshi NCAAF totals | -11.8% | — | 6 |
| Polymarket NCAAF totals | +45% flat, -21% $ | — | 7 |

Everything else is under 10 games.

## s4. Proposed gate policy (for the USER, via the coordinator; nothing is changed by this lane)

**FOLDED INTO THE EXISTING STOP (coordinator, 10-24): no parallel gate.** The policy below is the
stop's own mechanism — same ledger join, same fail-closed read, same 30-min cache — changed in
three ways:

1. **Population.** EVERY live row (Suggested included) is keyed by cell
   (venue x sport x family x phase), not only the floor extras.
2. **Trip rule, per cell.** A cell trips at >= 40 settled bets / 15 games with CI90 upper < 0,
   OR a cumulative live loss >= $75, OR the stop's own global rule (>= 100 settled, ROI < -5%)
   over its whole population.
3. **Re-arm rule (missing today).** The forward paper record below, read off the paper twin,
   which keeps recording at the live price while a cell is tripped. It replaces "until the
   key is removed".

Option A below is that stop with every cell starting TRIPPED. B is it with three cells
starting armed. C is it with the trip rule only.

**The pre-registered rule, as first written:**

**Pre-registered rule.**

- **Gating cell:** venue x sport x family x phase. Price bucket is a filter, not a cell
  (pooling is needed for n).
- **Default state for every cell: PAPER.** The existing paper-alongside-live / ladder books
  record at the live price.
- **Promotion to LIVE** uses a FORWARD paper record only. The clock starts at the decision,
  so a cell gets no credit for the past: that would be selection on the same data this table
  was read from. The record needs:
  - >= 150 settled bets, >= 40 games and >= 14 days;
  - flat ROI net of fees with a game-clustered **95%** CI lower bound > 0 (95%, not 90%, for
    many cells and weekly looks);
  - same-book CLV mean > 0 where n_clv >= 50.
  - Maker cells follow their own pre-registration (CLV-blind).
- **Live size when promoted:** the band floor ($5) with a $50/day cell cap, under all the
  existing caps.
- **Demotion back to paper:** a live cell's own record at >= 40 bets / 15 games with CI90
  upper < 0, OR a cumulative live loss of >= $75 in that cell, whichever comes first. The
  weekly report evaluates it, and it is applied as a user decision until it is automated.

**Options.**

- **A (RECOMMENDED): all live entries, pregame and in-game, both venues, go paper-only now.**
  - Exits keep managing the held positions.
  - Cells earn live money back by the rule above. The maker shadow (36 counted orders; first
    look at 200) is the most plausible route to a GO.
  - Run-rate saved: ~ -$71 over 10-20..10-24 (Kalshi -54.22, Polymarket -14.10, in-game
    -2.75), about **-$100/week**.
  - **Why A even though the floor stop has already tripped:** the trip moved live back to the
    Suggested-only population, which lost -16.0% on 421 bets before 10-20 and is gated by no
    realised-ROI rule.
- **B: a live canary.** Keep only Kalshi pregame NBA spreads, NCAAF spreads and NCAAF totals
  live at the $5 floor, $25/day total; everything else goes paper.
  - It keeps the order, fill, cancel and settle paths exercised.
  - None of these cells is proven, they were picked from ~30, and paper does not confirm them
    (paper:kalshi NCAAF totals LOSES).
  - Expected cost at zero edge plus fee: ~3% of ~$150/week, so ~ -$5/week, with a wide spread.
- **C: cut only the LOSES cells.** That means Kalshi NBA props, Kalshi NCAAF h2h, under 40c
  everywhere, MVE parlays and Polymarket soccer h2h. Everything else stays live.
  - The remaining book is still -10% to -17% flat, so this cuts the bleed by perhaps a third.

## s4b. USER DECISION 2026-10-24 (relayed by the coordinator 332cb014): "Keep everything live"

Quoted from the coordinator's message: the user, *"shown your numbers and options A/B/C. Their
answer: 'Keep everything live' (no change; keep trading to gather live data)."* **No cell moves to
paper.** What this lane owes now:

- the weekly scorecard (W44 next), with a flag on any cell whose CI90 turns significantly negative
  or positive;
- watching the maker shadow alongside session maker-orders-study;
- the nightly job (s5);
- the two leads below.

## s4c. Leads

**L1. Under market mode, a model-backed row skips the fair-noise penalty.** s3 has the detail.
No change is proposed until a measurement shows that it costs money. The comparison owed is
model-backed rows staked at the raw fair, against the same rows at `fair - 5/sqrt(books)`, on
the live and paper books.

**L2. The unsettled paper rows DO bias the scorecard, for NBA only.** Measured 2026-10-24 23:5xZ
on the same ledger read.

| NBA paper orders, by commence date (UTC) | settled |
|---|---|
| 10-04..10-14 (preseason) | 0 of 50 |
| 10-20 | 0 of 19 |
| 10-21 | 0 of 144 |
| 10-22 | 0 of 249 |
| 10-23 | 117 of 204 |
| 10-24 | 194 of 255 |

- Grading starts with the 10-22 US-evening slate, when `bet_status_nba` gave
  `paper_settlement._default_resolver` an `nba` entry (notes: nba-portfolio-live-prop-status).
- No NBA `live_player_box_<date>` file exists on the fleet disk for 10-20..10-22, and no
  refresh-worker or live-odds-worker log line `NBA_LIVE_BOX_CAPTURED` exists either. **So
  those orders will not grade on their own.**
- Other sports: NCAAF paper is 13-21% stuck and soccer 20-54%; MLB, NFL and NCAAF totals are
  4-9%.
- **Consequence:** every paper and ladder NBA cell covers only games from 10-23 UTC. The first
  ~2.5 nights of the NBA season, when live NBA spreads/props were placed, have NO paper twin.
  Any paper-vs-live NBA comparison, and any future re-arm on an NBA paper record, rests on a
  shorter window than the live one.
- The scorecard prints the window per book (s0). It does not yet print the per-cell stuck
  count; that is the planned addition.
- **Fix, not this lane's:** backfill-grade the 10-20..10-22 NBA paper orders from final box
  scores. `paper_settlement` is shared, so this was brought back to the coordinator.

## s4d. THE PER-CELL LIVE GATE -- BUILT (user decision "Per-cell trip only (C)", relayed by the coordinator 2026-10-24)

The coordinator's message quoted the user's answer to the question "The tripped EV-floor stop is
stuck (no re-arm), keeping live at Suggested-only. What should it do?". The answer was **"Per-cell
trip only (C)"**, described as *"Replace the one global stop with per-cell trips: a cell pauses
only if its own record is significantly negative or loses $75; all else stays live. Adds the
missing re-arm."*

**Code.**

- `syndicate/features/shared/live_cell_gate.py`, NEW, holds the gate and its classifiers. The
  scorecard now imports them, so the two cannot disagree about which cell a bet is in.
- `pipeline/portfolio_commit.py` changes in two places, behind `SYNDICATE_LIVE_CELL_GATE=on`:
  1. `_live_ev_floor_population` no longer consults the global stop. It returns the floor
     population (Suggested + EV-only extras).
  2. The venue loop's live try runs `live_cell_gate.refresh()` (evaluate + persist, cached 30
     min) and then `filter_rows` on `live_scoped`, before `_write_live_venue_plan`. Refusals
     are counted with the scope refusals.
- Off (absent / anything but `on`): byte-identical, and the global stop still gates.

**Rules (as decided):**

- **Cell:** venue x sport x family x phase.
- **Trip:** >= 40 bets AND >= 15 games with a game-clustered CI90 on flat ROI wholly < 0, OR
  pnl since `armed_since` <= -$75.
- **Re-arm:** the paper twin since `tripped_at` (paper:<venue> + paper:<venue>:ladder,
  deduplicated by position) with >= 150 bets, >= 40 games and >= 14 days, and a CI95 lower
  bound on flat ROI net of fees > 0. Re-arming sets `armed_since` = now, so the old record
  cannot re-trip the cell.
- **Start:** every cell starts armed, evaluated on its WHOLE live record.
- **Fail closed:** a ledger or state read that is not ok gives `CELL_GATE_UNKNOWN`, and every
  row is refused for that build. A confirmed-absent state file means first run.
- **State:** `intelligence/live_cell_gate_state.json` in the refresh-state store.
- **Log lines:** `[live_cell_gate] CELL_TRIP` / `CELL_REARM` / `LIVE_CELL_GATE cells= tripped=` /
  `CELL_GATE_UNKNOWN`, and `[portfolio_commit] LIVE_CELL_GATE_APPLIED venue= kept= refused=`.

**Tests.** `tests/test_live_cell_gate.py` has 14:

- trip by CI, and trip by loss;
- the CI needs 40 bets and 15 games;
- re-arm only on the FORWARD twin, refused when too soon / pre-trip record / too few games /
  not positive;
- no re-trip after re-arm;
- fail closed on state and on the ledger;
- **reachability off != on, including the stuck-trip migration:** the global stop tripped,
  then off -> Suggested-only, on -> floor population;
- the hook is placed before the live plan is written.

Also run: `test_live_ev_floor.py`, `test_live_net_floor.py`, `test_portfolio_commit*.py` (59 +
81 pass) and the scorecard (13).

**What trips at once on today's ledger** (fleet ledger read 2026-10-24 22:37Z, 15,178 orders,
whole record, `evaluate(orders, None, now)`): **2 of 43 cells.**

| cell | bets | games | pnl | flat ROI | why |
|---|---|---|---|---|---|
| `kalshi\|mlb\|prop\|pregame` | 141 | 72 | -$177.90 | -12.0% | loss rule |
| `kalshi\|parlay\|parlay\|pregame` | 7 | 6 | -$92.47 | -105% | loss rule |

**Armed but close:**

| cell | bets | games | pnl | flat ROI | note |
|---|---|---|---|---|---|
| `kalshi\|nba\|prop\|pregame` | 35 | 13 | -$30.55 | -34.8% | under 40 bets; the scorecard's CI90 is [-63, -13] |
| `kalshi\|mlb\|total\|pregame` | 66 | 58 | -$60.36 | | -$14.64 from the loss trip |
| `polymarket\|mlb\|h2h\|pregame` | 33 | — | -$71.51 | | -$3.49 from it |
| `kalshi\|nba\|spread\|pregame` | 40 | 19 | +$9.50 | +7.0% | |
| `kalshi\|ncaaf\|spread\|pregame` | 33 | 32 | +$7.64 | | |

If cells started from a FRESH clock (`armed_since` = now), nothing would trip today. That is
not what was built: "start armed" was read as "judged on its own record".

**What the replacement does to volume.** The global stop's trip had cut live to Suggested rows.
Its last untripped build, 03:46Z 10-24, had **133 Suggested vs 2,175 EV-only extras**. Turning
the gate on brings the extras back under every existing cap (band, per-game R1/R2, per-venue
net floor, compounding, day caps).

**In-game entries are COVERED as of `e01524f6`** (lane in-game-trading, on main, verified in the
diff):

- `LiveEntryPlacer` refuses `live_cell_tripped` / `live_cell_gate_unknown` for
  `kalshi|<sport>|<family>|in_game`. It reads the persisted state (`_read_only_gate`), cached 60 s,
  and runs right after the price band check. With the gate off it makes no read at all.
- **It runs on the live-odds-worker, so the env key is needed on BOTH roles:**
  `REFRESH_WORKER__SYNDICATE_LIVE_CELL_GATE=on` (it evaluates and persists) and
  `LIVE_ODDS_WORKER__SYNDICATE_LIVE_CELL_GATE=on` (it reads).
- If only the live-odds-worker has the key, there is never a persisted state. Its read then
  returns ok + absent, which counts as "all armed": in-game entries go ungated, not blocked.
- If only the refresh-worker has the key, the pregame plans are gated and in-game is not.

## s6. NBA paper backfill -- DONE `[2026-10-24 23:57Z..2026-10-25 00:06Z, fleet; user "Yes, backfill" via the coordinator]`

The fix was paper only. `paper_settlement` was not edited, and the live ledger document was not
written by this lane. Script: `scripts/backfill_nba_paper_grades.py`, 2 tests; it previews by
default and writes only with `--commit`.

**1. Box artifacts.** `live_player_box.capture(date)` -- the live loop's own capture, pointed at a
past date -- wrote 10-20 / 10-21 / 10-22:

| date | games | final | players |
|---|---|---|---|
| 10-20 | 3 | 3 | 68 |
| 10-21 | 11 | 11 | 254 |
| 10-22 | 2 | 2 | 45 |

**2. Archive-only rows.** These were rows `dates_needing_settlement` never sees, because it walks
the live document only. They were graded with `paper_settlement._our_verdict` (the reading
`settle_orders` uses) and their graded copies were APPENDED to
`execution_ledger_archive/orders_2026-10.jsonl`. Readers keep the last copy per identity.

- Result: **333 graded, 0 refused, 219 won / 114 lost, -$5.09 on $384.19.** Tagged
  `graded_by=archive_backfill/live-cell-scorecard/2026-10-24`.
- Spot check of 6 rows against final scores: all correct, and P&L = price less fee.

**3. Live-document rows: the worker's own straggler pass graded them** once the boxes existed.

- 00:04:09Z `SETTLED date=2026-10-22 graded=320`.
- 00:05:30Z `SETTLED date=2026-10-21 graded=139`. Before this, the same date showed
  `no_live_box_for_date: 136`, now 0.

**Read-back (ledger 00:04:44Z), NBA paper on 10-20 / 10-21 / 10-22:** 77 / 382 / 300 graded,
**0 stuck.** (Earlier counts of 413 were by UTC commence date and three books only; by selected
date across all paper books the total was 759.)

**What the complete window says** (since 10-20, scorecard):

| cell | flat ROI | CI90 | bets / games | verdict |
|---|---|---|---|---|
| ladder Kalshi NBA props | **-13.1%** | **[-24, -4]** | 263 / 29 | LOSES; agrees with live NBA props -34.8% [-63, -13] |
| ladder NBA spreads | -0.7% | [-11, +9] | 335 | |
| ladder NBA totals | +12.6% | [+1, +26] | 141 / 26 | EDGE flag, chance-level among ~100 groups; re-check |

**Not done:** NBA preseason paper rows (10-04..10-16, about 60) are still ungraded. That was out
of scope.

## s7. Test B step 1 -- edge over Pinnacle at the decision, by decile x quote age `[2026-10-25 00:03Z, fleet]`

Script: `scripts/pinnacle_edge_deciles.py`, 4 tests. Definitions are in its docstring: edge =
de-vigged Pinnacle two-way fair at our line, minus (contract price + fee per contract), in
probability points. The CLV is recomputed against the Pinnacle close; the ledger's live
`clv_pct` is not used.

**Coverage, measured first, and it bounds the test.** October `book_quotes` shards hold
Pinnacle for:

| sport | Pinnacle quotes | dates |
|---|---|---|
| NCAAF | 33,061 | 18 |
| NHL | 27,577 | 24 |
| MLB | 13,164 | 19 |
| NBA (2.1M quotes) | **0** | 0 |
| NFL (1.55M) | **0** | 0 |
| soccer (2.97M) | **0** | 0 |
| WNBA | **0** | 0 |

- **This test says nothing about NBA, NFL or soccer.**
- Eligible orders: 1,712 settled venue-priced orders in NCAAF/NHL/MLB.
- **675 have a Pinnacle two-way at our line before submit** (NCAAF 641, MLB 34). Live MLB from
  Aug-Sep has no market or event, so it cannot join.

**Results (flat ROI net of fees, CI90 clustered by game):**

| edge over Pinnacle at submit | bets | games | flat ROI | CI90 | Pinnacle-close edge |
|---|---|---|---|---|---|
| **< 0 (60% of the joined book)** | 404 | 102 | **-10.6%** | **[-20.6, -0.6]** | **-2.6 pp** |
| 0 .. 0.4 pp | 72 | 45 | +5.2% | [-21, +31] | -0.5 pp |
| >= 0.4 pp (top 3 deciles) | 199 | 89 | +13.0% | [-4.5, +30] | +0.7 pp |
| >= 0.4 pp, NCAAF only | 177 | 77 | +18.2% | [-0.4, +35] | +1.0 pp |
| no Pinnacle quote | 1,037 | 160 | -13.8% | [-21.5, -6.8] | — |

**The robust part is the gradient, not any one decile.** Mean Pinnacle-CLOSE edge rises nearly
monotonically by decile: -3.9 / -3.3 / -3.7 / -2.5 / -1.5 / -0.5 / -0.5 / -0.2 / +0.1 / +2.2 pp.
Edge over Pinnacle at the decision predicts where the close goes. And **most of the book is bought
ABOVE Pinnacle's fair: 60% of joined orders have negative edge, and that group loses
significantly.** The single-decile ROIs are noisy (D08 +29.7% [+4, +54], D09 -7.3%, D10 +21.6%);
read them as one pre-specified split (>= 0.4 pp), not as ten findings.

**Quote age: the freshness condition is not testable on today's capture.** Median Pinnacle age at
the decision is **68 min** (deciles 4.6 min .. 45 h). Only **11 of 675** were <= 2 min old.

| age at decision | flat ROI | CI90 | bets |
|---|---|---|---|
| > 15 min | +4.4% | [-7, +17] | 481 |
| 2-15 min | -19.1% | [-31, -6] | 183 |

On this capture, fresher is not better. The reason is plausibly that the most active markets are
re-priced, so the recent quotes cluster where the line is moving against us. That is a reading,
not a test.

**This is a retrospective on ~3 weeks of mostly NCAAF**, with cut points chosen after seeing the
data. Step 2 is what decides it.

## s8. Test B step 2 -- design question back to the user (not built)

The approved forward cell ("Pinnacle <= 120 s, edge >= fee + H, depth >= stake") meets three facts:

1. Pinnacle <= 120 s held for 11 of 675 orders. The forward cell would accrue ~1 bet every 2 days
   and could not reach 150 bets / 40 games inside a season.
2. No Pinnacle is captured for NBA, NFL or soccer.
3. Depth at decision is not in the quote log.

**It also needs no new paper-row fields:** the join above grades any FUTURE settled order after
the fact. So step 2 can be "rerun this script on orders submitted after the pre-registration
time", with the rule and the bar frozen now.

Options (recommendation first):

- **(a)** Pre-register edge >= 0.4 pp (no freshness gate), NCAAF/NHL/MLB, graded forward by this
  script against the scorecard bar. Nothing is built; the clock starts at the registration commit.
- **(b)** As (a), plus a fresher Pinnacle capture and Pinnacle for NBA/NFL/soccer (EU region on
  their odds fetch). That is an OddsAPI credit decision, and only then is the <= 120 s rule
  testable.
- **(c)** Keep <= 120 s as approved; with today's capture it yields almost nothing.

## s9. Test B step 1, second arm -- CROSS-BOOK CONSENSUS (Kaunitz-style) vs Pinnacle `[2026-10-25 00:30Z, fleet]`

The arm was proposed by lane pm-trader-strategies, after Kaunitz, Zhong & Kreiner (arXiv 1710.02824), and covers the
sports Pinnacle misses.

**Definitions.**

- Consensus fair = MEDIAN of the per-book de-vigged two-way fair at our line. Every book counts except our own venues
  (Kalshi, Polymarket).
- A book is FRESH when its two-way at our line is still its latest capture of that market, i.e. it has not moved off
  the number.
- Age = the stalest leg among the books.

**Data and substrate.**

- Same script, `scripts/pinnacle_edge_deciles.py`; both arms are read on the same orders.
- 3,097 eligible settled venue-priced orders, all sports. Soccer h2h is excluded because it is 3-way.
- Consensus at submit for **3,009 (97%)**; Pinnacle for 721.
- Fleet ledger read 00:04:44Z. The join took 74 s, 882 MB RSS, at nice 19. It is a one-off and is not to be
  scheduled at that size.

**Consensus edge carries NO ROI gradient.**

- The decile cuts are -2.4 .. +1.9 pp.
- Every decile is negative: D01 -6.4%, D05 -12.5%, D10 -5.7%. No CI90 is above 0.
- Closing edge vs the consensus close DOES rise, -5.1 -> +1.8 pp. The consensus edge predicts where the consensus goes,
  and the money still does not follow.
- **The predicted winner, the top decile with >= 3 fresh books, is -8.2% [-21.9, +6.5] (164 bets / 81 games).**
- >= 3 fresh books overall: -7.3% [-12.3, -2.5].
- 0 fresh books: -30.5% [-42, -17].

By sport, consensus edge >= 0.4 pp:

| sport | flat ROI | CI90 | bets |
|---|---|---|---|
| NBA | -7.5% | [-20, +6] | 146 |
| NCAAF | -4.0% | [-16, +7] | 450 |
| MLB | **-20.9%** | **[-35, -7]** | 286 |
| NFL | +11.0% | [-12, +33] | 82 |
| soccer | -1.3% | — | 44 |

**On the same 721 orders, Pinnacle carries information the consensus does not.**

| split | bets | flat ROI | CI90 |
|---|---|---|---|
| Pinnacle >= 0.4 | 202 | +11.2% | [-7, +28] |
| consensus >= 0.4 | 175 | +3.0% | [-15, +22] |
| Pinnacle < 0 | 438 | -13.8% | [-25, -3.5] |
| consensus < 0 | 405 | -10.0% | [-20, +0.3] |
| **where they disagree:** Pinnacle >= 0.4 & consensus < 0.4 | 65 | +6.0% | — |
| **where they disagree:** consensus >= 0.4 & Pinnacle < 0.4 | 38 | **-35.6%** | **[-65, -3]** |

A consensus "edge" that Pinnacle does not share is the losing kind.

**Reading.** On venue prices, the averaging rule that worked in Kaunitz et al. (soft books vs their own average) does
not work here: our venues are not soft books lagging the average. The Pinnacle split is the one that discriminates.
That makes the 10-25 Pinnacle capture for NBA/NFL/soccer (`bbc90e69`) the precondition for testing it where live
actually trades. **Recommendation for step 2 is unchanged: (a), the Pinnacle >= 0.4 pp forward arm.** Add the
consensus arm only as a control.

**Faithfulness check (lane pm-trader-strategies, from the paper text, arXiv 1710.02824).** Kaunitz's alpha is NOT an
edge threshold. p_cons is the mean raw 1/odds (Eq. 4). Their regression of results on p_cons gives slope ~1.00 with
intercepts -0.034 / -0.057 / -0.037, so alpha is each outcome's average margin. The bet rule (Eq. 6) is "best odds >
1/(p_cons - alpha)": any positive edge over a margin-removed consensus. That is what this arm tests, so the negative
result stands as a test of their rule, not of a mis-set threshold. Their profit came from soft-book outliers in soccer
1X2; exchange-style venue prices offer no such outlier.

## s10. Kalshi MAKER PILOT -- P&L to date, held vs realised `[read 2026-10-30 15:23:30Z, fleet ledger, read-only]`

Coordinator 332cb014 relayed the user's request on 2026-10-30 ("Yes, send it"); the pilot reads were handed to this
lane on 10-26.

**Source.** `execution_ledger.full_history_orders()` rows with `execution_style == maker_pilot`, read with the fleet
interpreter after a live-document read ok=True.

**Two views of P&L.**

- **Realised** = `pnl_dollars` as booked. It includes the exit lane's in-play sale where one happened
  (`exit_applied`).
- **Held** = what holding to settlement would have paid: `contracts x (1 - price)` - entry fee if the bet won,
  `-(stake + entry fee)` if it lost.

The shadow study measured hold-to-settlement, so compare it against the **held** column.

**Posts and fills: 12 posts.**

| status | count | which |
|---|---|---|
| filled | 9 | |
| venue-canceled / expired unfilled | 3 | ILL@MD total, Murray pass TDs, MIN@CLE total |
| still resting | 1 | DET@BKN spread |

That is 9 fills out of 11 resolved posts.

**Maker/taker.** Every fill line in the log window (10-27 16:06Z onward, 7 lines covering 5 fills) says
`filled_as=maker`. Pollard and PHXOKC were verified maker on 10-25 and 10-26. **The 10-27 MIL@TB fill rotated out of
the logs before it could be read.** Its fee ($0.0259 on 12 @ 0.43) matches the verified 10-28 maker fill on the same
series ($0.0258 on 12 @ 0.42) and is far below a taker fee (~$0.21), so it is maker by inference, not by reading.
**0 taker fills seen; the stop rule is not triggered.**

**PHXOKC** (KXNBATOTAL-26OCT26PHXOKC-229, under 228.5, NO, 8 @ 0.67, maker fee $0.031): **outcome lost.**

- Held: **-$5.39** (-$5.36 stake - $0.031 fee). This matches the coordinator's cross-check: the resolver graded under
  228.5 lost.
- Realised: **+$0.84**. The exit lane sold all 8 in play @ 0.79 (proceeds $6.32, exit fee $0.093) before the under
  lost.

**Settled fills (6):**

| fill | outcome | held | realised |
|---|---|---|---|
| Pollard u1.5 rec, 12 @ 0.44 | lost | -$5.28 | +$1.39 (sold in play @ 0.573) |
| PHXOKC u228.5, 8 @ 0.67 | lost | -$5.39 | +$0.84 (sold in play @ 0.79) |
| MIL@TB 10-27 TB, 12 @ 0.43 | won | +$6.81 | +$6.81 (held) |
| MIL@TB 10-28 TB, 12 @ 0.42 | lost | -$5.07 | -$5.07 (held) |
| GSW@MIN o219.5, 8 @ 0.65 | won | +$2.77 | +$0.83 (sold in play @ 0.77) |
| Hubbard u2.5 rec, 10 @ 0.53 | lost | -$5.30 | -$5.30 (held) |
| **total, $31.34 staked** | 2 won / 4 lost | **-$11.45 (-36.5%)** | **-$0.49 (-1.6%)** |

**Pending:** FLA@UGA o55.5 (11 @ 0.47) and CHA@WAS o217.5 (9 @ 0.56), both filled maker.

**Reading.**

- n = 6 settled. **Nothing here is evidence either way about maker entry.**
- The held/realised gap (+$10.96) comes entirely from the exit lane's 3 in-play sales. Two of those sold losing bets
  at a profit, and one sold a winner early for less than holding would have paid. That is exit-lane behaviour, and it
  is measured in that lane's own exit-vs-hold study, not here.
- Fill rate is 9 / 11 resolved posts. That is higher than the shadow's ~45% pregame, because the pilot posts at
  or 1c above the bid inside a 1-3c spread
  (MIN@CLE posted 0.66 on a 0.65 bid; PHXOKC 0.67 on a 0.67 bid).

## s11. Test B LOOK 1 + W44 + the fair-cancel in practice `[read 2026-11-03 16:34Z, fleet ledger, read-only]`

Delivered a day late: owed Monday 11-02, run 11-03 after the coordinator's brief. The full weekly is in the coordinator's
notes folder as `weekly_2026-W44.md`.

**Capture-age reader (built today).** `scripts/pinnacle_edge_deciles.py` `capture_age` reads the F0 fetch heartbeat
(`read_fetch_heartbeats`). Capture age is the time from the last fetch at or before submit that SAW Pinnacle on the
event, to submit. It is `unknown` when there is no such heartbeat, never "fresh". Of the 11,899 eligible orders,
6,612 have a known capture age.

The frozen join and edge maths are untouched. Added: `submitted` on each row, and the `testb` subcommand, which applies
the prereg arms and bar to orders submitted in [REG, as_of).

**Look 1** (as_of 2026-11-02 00:00Z; 6,634 settled orders; 7.3 days of the 14-day bar):

| arm | n | games | ROI per bet | CI95 | mean close edge pp | status |
|---|---|---|---|---|---|---|
| P1 Pinnacle >= +0.4 | 332 | 108 | -3.9% | [-20.6, +14.5] | +0.34 | not sized; no pass, no futility |
| P2 Pinnacle < 0 | 1,414 | 166 | -3.5% | [-12.2, +3.9] | -2.09 | not confirmed |
| C1 consensus >= +0.4 | 1,131 | 194 | -4.6% | [-14.9, +5.4] | +0.38 | control |
| C1-only | 998 | 188 | -6.4% | [-17.7, +5.6] | +0.25 | C2 = +2.5pp |
| population | 6,634 | 272 | -6.0% | [-9.7, -2.1] | -1.62 | |

- P1 by capture age (secondary): <= 2 min n 101, +5.6% [-25, +35]; > 2 min n 223, -9.3% [-28, +11].
- **P2's retrospective -10.6% (significant) has not reproduced forward.**
- The next look is 11-09. It is the first look at which the 14-day bar can be met.

**W44 live** (submitted 10-26..11-01 UTC): 303 bets, $1,080.80 staked, **-$85.06 (-7.9%)**. No live book is
significant either way. One family is flagged: Kalshi NFL totals, n 14, -56% [-84, -28], 13 of them in-game, -$15.53.
That is below the gate's trip size. The gate's 3 trips are unchanged since 10-25 (state evaluated 11-03 16:12Z, 56
cells).

**Maker pilot, today.**

- 31 posts: 11 filled, 19 cancelled/expired, 1 resting. 0 taker fills.
- 11 settled fills (4 won) on $57.89: held -$18.56, realised -$4.24.

**The fair-cancel rule, in practice** (lane `maker-pilot-fair-cancel`, live 11-02 02:23Z):

- 13 `FAIR_CANCEL` lines from 11-02 00:34Z to 11-03 15:36Z. **All 13 are `reason=plan_dropped`, at edge +2.8..+4.3pp.**
  The +1pp edge floor has not fired once.
- Since 11-02, 1 of 15 posts has filled.
- So the plan-dropped branch, not the review's edge floor, is what ends pilot posts now. At this rate the review's
  30-timed-fill re-judge cannot be reached. This went to the coordinator as a user question with options; nothing was
  changed here.

## s12. Test B LOOK 2 + 2026-W45 `[read 2026-11-09 15:09-15:15Z, fleet ledger, read-only; scheduled Monday read]`

**Substrate.** Fleet ledger dump 15:09Z, 38,092 rows, `live_document_read_ok=True`. Pinnacle join 15:15Z: 18,376 orders,
5,425 with Pinnacle at submit, 17,471 with consensus. Test B as of 2026-11-09T00:00:00Z; W45 = submitted 11-02..11-09
UTC.

**Test B LOOK 2** (13,596 settled since REG, 14.35 days: the day bar is met for the first time).

| arm | n | games | staked | ROI flat | CI95 | close edge pp (n) | status |
|---|---|---|---|---|---|---|---|
| P1 | 708 | 242 | $1,094.84 | -6.4% | [-18.7, +6.3] | +0.51 (647) | sized; no PASS, no FUTILITY |
| P2 | 3,053 | 388 | $3,769.43 | -2.5% | [-7.5, +2.3] | -2.22 (2,990) | not confirmed |
| C1 | 2,290 | 520 | $3,237.37 | -4.6% | [-11.7, +2.3] | +0.36 (1,989) | control |
| C1-only | 1,985 | 502 | $2,800.22 | -5.8% | [-13.3, +1.7] | +0.19 (1,700) | |
| population | 13,596 | 762 | $16,891.28 | -4.1% | [-6.9, -1.5] | -1.72 (5,624) | |

C2 = -0.6pp (look 1: +2.5pp). **No verdict reached.** P1 capture age: <= 2m n 246 / 126 g -0.7% [-21.4, +19.4];
> 2m n 454 / 180 g -10.0% [-23.8, +4.6]; unknown n 8. NCAAB has 0 Pinnacle coverage (878 ladder orders).

**W45 live** (settled, net of fees, CI90 by game): Kalshi pregame 167 bets / 114 g, $232.08, -$20.02, -5.1% flat
[-14, +3]; **Kalshi in-game 151 / 91 g, $394.11, -$49.02, -12.9% [-25, -1] LOSES**; Polymarket pregame 120 / 83 g,
$101.96, -$13.33, -1.0% [-14, +12]. **Total 438 bets, $728.15 staked, -$82.37 (-11.3%).** Families n >= 8 flagged:
Kalshi NBA totals 62 -15.1% [-30, -2] LOSES; Kalshi NCAAF totals 16 -41.7% [-74, -5] LOSES; Polymarket NCAAB totals 12
-49.0% [-85, -0] LOSES; Kalshi NHL h2h 12 +46.5% [+18, +71] EDGE (thin). Ladder: no book significant (Kalshi pregame
2,706 -3.1% [-7, +1]).

**Gate** (evaluated 14:56:58Z, 64 cells): 4 tripped, **1 new: `kalshi|nba|spread|in_game` at 2026-11-07 02:49:19Z**,
CI rule, n 84 / 76 g, -$25.95, -17.0%, CI90 [-33.8, -0.0] (worker `CELL_TRIP` line 02:49:20.114Z). No re-arm.

**Nightly flags 11-09:** 119 (99 LOSES / 20 EDGE). New live EDGE family `kalshi|nhl|h2h` n 21 +31.3% [+5.5, +56.5];
`kalshi|ncaaf|spread|40-55c|pregame` holds at n 54 +21.6% [+3.5, +39.4]. Multiple-comparison caution applies.

**Maker pilot** (last copy per key): 45 posts, 21 filled / 24 cancelled; 19 settled fills (8 won), $100.77 staked,
**held -$25.91, realised -$8.05**; 2 unsettled. `taker_fill_cost_dollars` is None on every ledger row; the 9 retained
`MAKER_PILOT FILL` log lines (11-05..11-09) all read `filled_as=maker taker_cost=0.0`; the 3 fills of 11-03..11-04 are
unread. **0 taker fills seen.** 0 `FAIR_CANCEL` lines in the retained live-odds logs. Maker shadow 11-09: 630 counted,
all `CONTINUE`.

## s13. Test B LOOK 3 + 2026-W46 `[read 2026-11-16 15:10-15:20Z, fleet ledger, read-only; scheduled Monday read]`

**Substrate.** Fleet ledger dump 15:10Z, 52,081 rows, `live_document_read_ok=True`. Pinnacle join 15:19Z: 28,258 orders,
8,292 with Pinnacle at submit, 27,028 with consensus, 19,455 capture-age known. Test B as of 2026-11-16T00:00:00Z
(21.35 days since REG); W46 = submitted 11-09..11-16 UTC.

**Test B LOOK 3** (23,480 settled since REG).

| arm | n | games | staked | ROI flat | CI95 | close edge pp (n) | status |
|---|---|---|---|---|---|---|---|
| P1 | 1,231 | 367 | $1,805.07 | -7.2% | [-16.6, +2.0] | +0.61 (1,119) | sized; no PASS, no FUTILITY |
| P2 | 5,109 | 566 | $6,285.59 | -3.2% | [-6.9, +0.8] | -2.25 (4,985) | not confirmed |
| C1 | 4,005 | 861 | $5,314.77 | -2.1% | [-7.8, +3.3] | +0.51 (3,482) | control |
| C1-only | 3,476 | 841 | $4,615.87 | -2.8% | [-8.6, +3.2] | +0.37 (2,974) | |
| population | 23,480 | 1,248 | $28,507.09 | -3.9% | [-5.9, -2.0] | -1.75 (9,099) | |

C2 = -4.4pp (look 2 -0.6, look 1 +2.5). **No verdict reached.** P1 capture age: <= 2m n 456 / 216 g -1.0% [-15.2, +12.2];
**> 2m n 767 / 277 g -11.3% [-22.2, -0.8]**; unknown n 8. NCAAB still has 0 Pinnacle coverage (2,634 orders since REG).

**W46 live** (settled, CI90 flat by game): Kalshi pregame 271 bets / 159 g, $244.65, -$10.61, -7.6% flat [-14, -1]
LOSES; Kalshi in-game 32 / 28 g, $85.88, +$14.58, +17.3% [-7, +40]; Polymarket pregame 154 / 89 g, $86.09, +$5.36,
+2.9% [-12, +17]. **Total 457 bets, $416.62 staked, +$9.33 (+2.2%).** Kalshi in-game volume fell 151 -> 32 bets. One
family n >= 8 flagged: Kalshi NCAAB totals 22 / 21 g -30.2% [-58, -4] LOSES. Ladder: Kalshi pregame 3,554 / 501 g -4.2%
[-7, -1] LOSES; other ladder books unproven.

**Gate** (evaluated 14:51:35Z, 67 cells): the same 4 tripped as 11-09, no new trip, no re-arm; no anchored
`CELL_TRIP`/`CELL_REARM` lines 11-09..11-16.

**Nightly flags 11-16:** 140 (114 LOSES / 26 EDGE). New live EDGE since 11-09: `kalshi|nhl|h2h|55-75c|in_game` n 10
+52.9% [+43.9, +61.2] (narrow-bootstrap pattern) and `polymarket|nba|spread|40-55c|pregame` n 16 +45.5% [+4.7, +80.1];
last_7d `polymarket|nba|total|55-75c|pregame` n 24. New live LOSES: Kalshi NCAAB spread (31) and totals (26), Kalshi
NCAAF h2h (37), Kalshi NBA totals 40-55c pregame (23). Multiple-comparison caution applies.

**Maker pilot** (last copy per key): 60 posts, 32 filled / 26 cancelled / 1 failed / 1 resting; 31 settled fills
(15 won), $162.64 staked, **held -$17.79, realised -$2.27** (12 fills settled since 11-09: held +$8.12, realised +$5.78).
**0 taker fills**: `taker_fill_cost_dollars` None on every row; all 10 retained `MAKER_PILOT FILL` lines (11-12..11-16)
read `filled_as=maker taker_cost=0.0`; fills of 11-09..11-11 predate retained logs. 0 `FAIR_CANCEL` lines. Maker shadow
11-16: 678 counted, all `CONTINUE`.

## s14. Test B LOOK 4 + 2026-W47 `[read 2026-11-23 15:08-15:30Z, fleet ledger, read-only; scheduled Monday read]`

**Substrate.** Fleet ledger dump 15:08:39Z, 65,212 rows, `live_document_read_ok=True`, newest submit 15:06:07Z. Pinnacle
join 15:25:32Z: 37,049 orders, 10,989 with Pinnacle at submit, 35,611 with consensus, 26,342 capture-age known. Test B as of
2026-11-23T00:00:00Z (28.35 days since REG); W47 = submitted 11-16..11-23 UTC.

**Test B LOOK 4** (32,061 settled since REG).

| arm | n | games | staked | ROI flat | CI95 | close edge pp (n) | status |
|---|---|---|---|---|---|---|---|
| P1 | 1,704 | 500 | $2,621.09 | -5.9% | [-13.9, +1.7] | +0.66 (1,561) | sized; no PASS (lower < 0), no FUTILITY (upper > 0, edge > -0.5) |
| P2 | 7,015 | 764 | $8,481.29 | -2.7% | [-5.8, +0.6] | -2.23 (6,831) | not confirmed (upper +0.6) |
| C1 | 5,476 | 1,216 | $7,013.24 | -3.9% | [-8.2, +0.9] | +0.51 (4,799) | control |
| C1-only | 4,779 | 1,190 | $6,070.08 | -4.2% | [-9.2, +0.6] | +0.41 (4,125) | |
| population | 32,061 | 1,780 | $38,718.51 | -4.7% | [-6.4, -3.0] | -1.71 (12,242) | |

C2 = -1.7pp (look 3 -4.4, look 2 -0.6, look 1 +2.5). **No verdict reached.** P1 capture age: <= 2m n 691 / 305 g +1.5%
[-9.6, +14.1]; **> 2m n 1,005 / 375 g -11.3% [-19.9, -2.5]**; unknown n 8. NCAAB still has 0 Pinnacle coverage (4,056 orders
since REG).

**W47 live** (settled, CI90 flat by game): Kalshi pregame 203 bets / 138 g, $196.83, -$4.37, -9.6% flat [-19, -1] LOSES;
Kalshi in-game 24 / 23 g, $65.42, +$8.88, +14.7% [-11, +38]; Polymarket pregame 149 / 101 g, $73.81, -$10.03, -11.3%
[-24, +0]. **Total 376 bets, $336.06 staked, -$5.52 (-1.6%).** Drops: live not_filled 129, live unsettled 44. One family
n >= 8 flagged: Kalshi NHL props 51 / 30 g -21.4% [-36, -7] LOSES (cell 55-75c pregame 45 / 26 g -16.2% [-31, -2]). Ladder:
Kalshi pregame 3,098 / 539 g -5.5% [-9, -2], Polymarket pregame 2,133 / 475 g -9.2% [-13, -5], Kalshi in-game 1,066 / 237 g
-8.6% [-13, -4], Polymarket in-game 532 / 201 g -8.5% [-16, -1], all LOSES.

**Gate** (evaluated 14:38:49Z, 67 cells): **2 new trips**, 6 tripped in all, no re-arm.
- New: `kalshi|ncaab|spread|pregame` at 2026-11-20T07:06:41Z (n 42, 41 g, pnl +$1.10, roi_flat -22.85, ci90 [-43.8, -2.5]).
- New: `kalshi|nhl|prop|pregame` at 2026-11-22T03:44:06Z (n 187, 102 g, -$35.56, -7.64, ci90 [-14.9, -0.3]).
- Unchanged: mlb prop pregame, nba prop pregame, nba spread in_game, parlay.
- Both new trips have matching anchored `[live_cell_gate] CELL_TRIP` lines.

**Nightly flags 11-23** (13:30:02Z): 191 (166 LOSES / 25 EDGE), up from 140 (114 / 26) on 11-16. Changes vs 11-22: 28 new,
23 cleared. Live EDGE: `kalshi|nhl|h2h` n 24 +28.9% [+4.0, +52.3]; `kalshi|ncaaf|spread|40-55c|pregame` n 79 +17.0%
[+2.7, +30.7]; `kalshi|nba|h2h|55-75c|in_game` n 27 +24.9% [+6.4, +41.1]; `kalshi|nhl|h2h|55-75c|in_game` n 10 +52.9%
[+43.9, +61.2] (narrow-bootstrap pattern). The 11-16 live EDGEs on `polymarket|nba|spread|40-55c`, `polymarket|soccer|total|55-75c`
and the since-10-20 `kalshi|nfl|h2h` are gone. New live LOSES this week:
- `kalshi|nhl|prop|55-75c|pregame` n 160 -8.1% [-15.9, -0.7] (the gate tripped its family);
- `polymarket|soccer|total|40-55c|pregame` n 21 -43.1%;
- `live|polymarket|pregame` headline, all-time n 654 -8.0% [-14.1, -1.3].

Multiple-comparison caution applies.

**Maker pilot** (last copy per key): 73 posts, 40 filled / 30 cancelled / 1 failed / 2 resting. Since 11-16: 9 filled,
4 cancelled, 2 resting. 40 settled fills (22 won), $209.95 staked, **held -$2.47, realised +$2.82** (9 fills settled since
the 11-16 read, 7 won: held +$15.33, realised +$5.09). **0 taker fills**: `taker_fill_cost_dollars` None on every row, and all
7 retained `MAKER_PILOT FILL` lines (11-20..11-22) read `filled_as=maker taker_cost=0.0`. Fills of 11-16..11-19 predate the
retained logs (oldest 11-19 22:29Z). 0 `FAIR_CANCEL` lines. Maker shadow 11-23: 880 counted, all `CONTINUE`; soccer:totals
took its 200 threshold look (n 210 / 125 events, ROI -8.6% CI99 [-29.0, +11.5]) -> CONTINUE.

## s15. Test B LOOK 5 + 2026-W48 `[read 2026-11-30 15:07-15:40Z, fleet ledger, read-only; scheduled Monday read]`

**VERDICTS at LOOK 5: P1 FUTILITY and P2 CONFIRMED** (prereg bars). P1: n 2,244 >= 150, CI95 upper -0.2 < 0 (a narrow miss
of zero, but the bar). P2: n 9,171 / 979 g, CI95 upper -1.0 < 0. Per the prereg both are recommendations to the user;
nothing reads them, and nothing was acted on. Whether to end Test B early and whether to adopt P2 as a "never buy above
Pinnacle's fair" filter go to the user as questions. The filter would be a betting change, so it waits for a window.

**Substrate.** Fleet ledger dump 15:07:26Z, 77,622 rows, `live_document_read_ok=True`, newest submit 14:56:37Z.
**The single-process Pinnacle join was OOM-killed** at 15:12:15Z by a GLOBAL OOM on the fleet host (8.2 GB anon RSS). Only
that process was killed (the one `Killed process` kernel line in 40 min), and every role was up at 15:18Z. It was re-run as
6 submitted_at chunks, each under `prlimit --as=5GB`, nice 19, one after another (>= 7.5 GB available after each). Merged:
46,495 orders, 14,044 with Pinnacle at submit, 44,920 with consensus, 33,621 capture-age known.
- **Exactness:** all 37,049 rows of the 11-23 join reappear with identical edge / cons_edge / close_edge (0 differ).
- LOOK 4 re-run on the new join gives P1 1,706 vs 1,704 and P2 7,033 vs 7,015: late settlements only.
- **Owed:** a chunked/streaming `quotes` mode in `pinnacle_edge_deciles.py`, or the next read OOMs the host again.

Test B as of 2026-11-30T00:00:00Z (35.35 days since REG); W48 = submitted 11-23..11-30 UTC.

**Test B LOOK 5** (41,676 settled since REG).

| arm | n | games | staked | ROI flat | CI95 | close edge pp (n) | status |
|---|---|---|---|---|---|---|---|
| P1 | 2,244 | 645 | $3,342.17 | -6.8% | [-13.3, -0.2] | +0.68 (2,053) | **FUTILITY** (upper < 0) |
| P2 | 9,171 | 979 | $11,087.20 | -3.8% | [-6.7, -1.0] | -2.29 (8,933) | **CONFIRMED** |
| C1 | 7,156 | 1,611 | $8,975.78 | -4.6% | [-8.2, -0.8] | +0.60 (6,336) | control |
| C1-only | 6,233 | 1,574 | $7,699.03 | -4.2% | [-8.4, +0.1] | +0.51 (5,441) | |
| population | 41,676 | 2,407 | $49,947.88 | -4.7% | [-6.2, -3.1] | -1.71 (15,736) | |

C2 = -2.6pp (look 4 -1.7, look 3 -4.4, look 2 -0.6, look 1 +2.5). P1 capture age: <= 2m n 986 / 409 g -1.3% [-11.4, +8.4];
**> 2m n 1,250 / 481 g -11.4% [-19.8, -3.9]**; unknown n 8. NCAAB still has 0 Pinnacle coverage (5,718 orders since REG).

**W48 live** (settled, CI90 flat by game): Kalshi pregame 83 bets / 55 g, $101.38, -$3.64, -3.6% flat [-16, +10];
Kalshi in-game 30 / 30 g, $80.62, +$20.29, +25.6% [+5, +44] EDGE (one week, n 30); Polymarket pregame 45 / 32 g, $12.53,
-$1.31, -8.7% [-33, +16]. **Total 158 bets, $194.53 staked, +$15.34 (+7.9%)**, down from 376 / $336.06 in W47. Drops:
live not_filled 142. No live family n >= 8 is significant. Ladder: Kalshi pregame 3,444 / 594 g -6.2% [-9, -3] and Kalshi
in-game 1,247 / 317 g -6.8% [-12, -2] LOSES; Polymarket pregame 2,361 / 549 g -2.7% [-7, +2] and in-game 735 / 271 g -0.8%
[-7, +5] unproven. Paper Kalshi in-game 61 / 44 g -17.7% [-35, -1] LOSES.

**Gate** (evaluated 14:56:33Z, 67 cells): **1 new trip**, 7 tripped in all, no re-arm.
- New: `kalshi|ncaaf|h2h|pregame` at 2026-11-29T06:29:30Z (n 40, 40 g, -$29.18, roi_flat -14.65, ci90 [-29.8, -0.4]), with
  a matching anchored `[live_cell_gate] CELL_TRIP` line at 06:29:33.577Z.
- Unchanged: mlb prop pregame, nba prop pregame, parlay, nba spread in_game, ncaab spread pregame, nhl prop pregame.

**Nightly flags 11-30** (13:30:15Z): 205 (183 LOSES / 22 EDGE), up from 191 (166 / 25) on 11-23; vs 11-29, 24 new and 13
cleared. Live EDGE: `kalshi|nhl|h2h` n 27 +25.7% [+1.5, +48.4]; `kalshi|ncaaf|spread|40-55c|pregame` n 97 +14.4%
[+2.0, +26.7]; `kalshi|nhl|h2h|55-75c|in_game` n 13 +40.8% (narrow-bootstrap pattern); NEW `kalshi|nhl|spread|55-75c|in_game`
n 14 +36.0% [+9.2, +60.4]; since-10-20 `kalshi|nfl|h2h` n 29 +19.2% [+0.3, +37.0] is back. Gone: `kalshi|nba|h2h|55-75c|in_game`.
New live LOSES: `polymarket|nba|total|40-55c|pregame` n 34 -31.3% [-58.4, -4.8]; since-10-20 `kalshi|nfl|prop` n 99 / 49 g
-15.2% [-27.7, -1.7]. Multiple-comparison caution applies.

**Maker pilot** (last copy per key): 86 posts, 49 filled / 36 cancelled / 1 failed / 0 resting; since 11-23, 9 filled and
6 cancelled. 49 settled fills (28 won), $258.47 staked, **held +$8.29, realised -$0.16**. The 9 fills settled since the
11-23 read (6 won): held +$10.76, realised -$2.98. Four early exits on winners gave up $13.74, the whole gap. **0 taker
fills**: `taker_fill_cost_dollars` None on every row, and all 6 retained `MAKER_PILOT FILL` lines (11-26..11-29) read
`filled_as=maker taker_cost=0.0`. Fills of 11-24..11-25 predate the retained logs (oldest 11-25 17:19Z). 0 `FAIR_CANCEL`.
Maker shadow 11-30: 1,090 counted, all `CONTINUE`; soccer:totals (600 settled) still has only its 11-23 look.

## s16. Test B LOOK 6 + 2026-W49 `[read 2026-12-07 15:06-15:40Z, fleet ledger, read-only; scheduled Monday read]`

**Substrate.** Ledger dump 15:06:15Z: 88,872 rows, `live_document_read_ok=True`, newest submit 15:04:33Z. Join run chunked
from the start (7 chunks by submitted_at, each `prlimit --as=5GB`, nice 19; 15:06-15:23Z), because the single-process join
was OOM-killed at 77.6k rows on 11-30 and no chunked `quotes` mode has landed. Result 54,062 orders, 16,092 Pinnacle at
submit, 52,374 consensus, 39,330 capture-age known. **Exactness check:** all 46,495 rows of the 11-30 join reappear with
identical Pinnacle, consensus and close edges (0 differ). as_of 2026-12-07T00:00:00Z (42.35 days since REG).

**Test B LOOK 6** (49,020 settled orders since REG). Status unchanged from LOOK 5: **P1 FUTILITY holds, P2 CONFIRMED
holds.** Both remain recommendations to the user; nothing reads them and nothing was acted on.

| arm | n | games | staked | P&L | ROI flat | CI95 | close edge pp (n) | status |
|---|---|---|---|---|---|---|---|---|
| P1 Pinnacle >= +0.4 | 2,710 | 750 | $4,031.47 | -$276.29 | -6.8% | [-13.0, -0.6] | +0.73 (2,486) | FUTILITY (upper < 0); PASS false |
| P2 Pinnacle < 0 | 10,498 | 1,115 | $12,486.78 | -$532.22 | -3.8% | [-6.6, -1.3] | -2.30 (10,219) | CONFIRMED |
| C1 consensus >= +0.4 | 8,473 | 1,912 | $10,797.58 | -$497.23 | -4.7% | [-8.4, -1.2] | +0.64 (7,504) | control |
| C1-only | 7,345 | 1,862 | $9,278.04 | -$380.19 | -4.3% | [-8.1, -0.4] | +0.54 (6,407) | |
| population | 49,020 | 2,891 | $59,029.15 | -$3,031.20 | -4.6% | [-6.1, -3.2] | -1.70 (17,982) | |

C2 = -2.5pp (look 5 -2.6, look 4 -1.7, look 3 -4.4, look 2 -0.6, look 1 +2.5). P1 capture age: <= 2m n 1,227 / 485 g
-5.5% [-14.0, +3.5]; **> 2m n 1,475 / 565 g -8.1% [-16.0, -1.6]**; unknown n 8. The <= 2m arm fell from -1.3% at look 5;
the stale-capture gap narrowed. NCAAB still has 0 Pinnacle coverage (7,328 orders since REG).

**W49 live** (11-30..12-07, settled, CI90 flat by game): Kalshi pregame 18 bets / 17 g, $49.20, +$16.22, +13.6% [-12, +36];
**Kalshi in-game 31 / 31 g, $81.15, -$26.31, -34.4% [-57, -10] LOSES** (last week's +25.6% EDGE reversed; one week, n 31);
Polymarket pregame 17 / 15 g, $6.51, -$3.87, -37.9% [-64, -8] LOSES. **Total 66 bets, $136.86 staked, -$13.96 (-10.2%)**,
down from 158 / $194.53 in W48. Drops: live not_filled 154. Live families n >= 8: Kalshi NBA h2h 16 / 16 g -14.8%
[-48, +18] unproven; Kalshi NHL spread 8 / 8 g -38.9% [-83, +6] thin. Live Kalshi 55-75c 41 / 40 g -23.6% [-43, -4] LOSES.
Ladder: Kalshi pregame 2,664 / 488 g -7.5% [-11, -4] LOSES; Kalshi in-game 1,182 / 278 g -0.1% [-5, +5], Polymarket pregame
2,003 / 444 g -2.5% [-7, +2], Polymarket in-game 684 / 217 g -3.2% [-9, +1] unproven. Paper Kalshi 55-75c 69 / 48 g +14.4%
[+2, +27] EDGE; all paper headlines unproven.

**Gate** (evaluated 15:21:11Z, 68 cells): **0 new trips**, 7 tripped (same set as 11-30), no re-arm, and no anchored
`[live_cell_gate] CELL_TRIP|CELL_REARM` line dated 11-30..12-07 in the retained logs.

**Nightly flags 12-07** (13:30:05Z): 184 (161 LOSES / 23 EDGE), down from 205 (183 / 22) on 11-30; vs 12-06, 27 new and 30
cleared; vs 11-30, 47 new and 68 gone. Live EDGE now: all-time `kalshi|ncaaf|spread|40-55c|pregame` n 100 / 96 g +13.5%
[+1.3, +25.5] (lower bound down from +2.0); `kalshi|nhl|h2h|55-75c|in_game` n 17 +25.9% [+0.2, +48.6] (all-time and
since-10-20; thin). Gone since 11-30: `kalshi|nhl|h2h` family, `kalshi|nhl|spread|55-75c|in_game`, since-10-20
`kalshi|nfl|h2h`. New live LOSES: since-10-20 `kalshi|ncaaf|h2h` n 54 / 51 g -14.7% [-29.2, -0.1] (matches the 11-29 gate
trip); last_7d headlines `kalshi|in_game` n 28 -26.4% and `polymarket|pregame` n 23 -28.4%. Multiple-comparison caution
applies.

**Maker pilot** (last copy per key): 97 posts, 57 filled / 39 cancelled / 1 failed / 0 resting; since 11-30 by submit, 8
filled and 3 cancelled. 57 settled fills (34 won), $300.21 staked, **held +$26.24, realised +$15.96** (11-30: held +$8.29,
realised -$0.16). The 8 fills settled since the 11-30 read (6 won, $41.74): held +$17.95, realised +$16.12. Early exits this
week gave up $14.66 on 5 winners and saved $12.86 on 2 losers, net -$1.80. **0 taker fills**: `taker_fill_cost_dollars`
None on every row, and all 4 retained `MAKER_PILOT FILL` lines (12-03..12-06) read `filled_as=maker taker_cost=0.0`. Fills
of 11-30..12-02 predate the retained logs (oldest 12-03 08:32Z); the ledger covers them. 0 `FAIR_CANCEL`. Maker shadow
12-07: 1,214 counted, all `CONTINUE`; soccer:totals (696 settled) still has only its 11-23 look.

## s17. Test B LOOK 7 + 2026-W50 `[read 2026-12-14 15:04-15:40Z, fleet ledger, read-only; scheduled Monday read]`

**Substrate.** Ledger dump 15:05Z: 103,163 rows, `live_document_read_ok=True`, newest submit 15:02:23Z. Join chunked as on
12-07 (8 chunks by submitted_at, each `prlimit --as=5GB`, nice 19; 15:05-15:31Z; host available memory 2.1-2.5 GB around
the run). Result 64,714 orders, 19,496 Pinnacle at submit, 62,895 consensus, 47,858 capture age known. **Exactness check:**
all 54,062 rows of the 12-07 join reappear with identical Pinnacle, consensus and close edges (0 missing, 0 differ). as_of
2026-12-14T00:00:00Z (49.35 days since REG).

**Test B LOOK 7** (59,628 settled orders since REG). Status unchanged from LOOK 5 and 6: **P1 FUTILITY holds, P2 CONFIRMED
holds.** Both remain recommendations to the user; nothing reads them and nothing was acted on.

| arm | n | games | staked | P&L | ROI flat | CI95 | close edge pp (n) | status |
|---|---|---|---|---|---|---|---|---|
| P1 Pinnacle >= +0.4 | 3,533 | 877 | $4,898.12 | -$352.78 | -6.9% | [-12.3, -1.8] | +0.81 (3,296) | FUTILITY (upper < 0); PASS false |
| P2 Pinnacle < 0 | 12,639 | 1,247 | $14,799.21 | -$458.13 | -2.7% | [-5.3, -0.5] | -2.22 (12,335) | CONFIRMED |
| C1 consensus >= +0.4 | 10,486 | 2,219 | $13,098.72 | -$620.45 | -4.9% | [-8.0, -1.8] | +0.67 (9,315) | control |
| C1-only | 8,995 | 2,156 | $11,193.01 | -$457.20 | -4.4% | [-7.7, -1.0] | +0.58 (7,856) | |
| population | 59,628 | 3,324 | $71,196.19 | -$3,253.53 | -4.2% | [-5.5, -3.0] | -1.57 (21,910) | |

C2 = -2.5pp (look 6 -2.5, look 5 -2.6, look 4 -1.7, look 3 -4.4, look 2 -0.6, look 1 +2.5). P1 capture age: <= 2m n 1,555 /
577 g -7.0% [-14.9, +0.8]; > 2m n 1,970 / 680 g -6.9% [-13.4, -0.9]; unknown n 8. The fresh/stale gap is now 0.1pp (look 6
2.6pp, look 5 10.1pp): stale capture does not explain P1's loss. NCAAB still has 0 Pinnacle coverage (9,145 orders since REG).
P2's CI95 upper rose from -1.3 to -0.5 (W50's P2 adds were near flat); still below 0.

**W50 live** (12-07..12-14, settled, CI90 flat by game). Context: the live maker-only pause loaded 12-11 04:40Z (deploys.md,
BC-126); live Polymarket settles stop at 12-10, Kalshi live runs to 12-13. Kalshi pregame 15 bets / 13 g, $40.39, -$16.19,
-29.4% [-58, -2] LOSES; Kalshi in-game 8 / 8 g, $31.97, +$2.26, +13.7% [-26, +52] thin; Polymarket pregame 38 / 18 g, $27.16,
-$1.23, +1.1% [-18, +19] unproven. **Total 61 bets, $99.52 staked, -$15.16 (-15.2%)** (W49 66 / $136.86 / -$13.96). Drops:
live not_filled 156. Live families n >= 8, none significant: Kalshi NBA h2h 9 / 9 g +14.3% [-22, +47] thin; Kalshi NBA total
9 / 9 g -38.8% [-82, +1] thin; Polymarket NBA prop 24 / 7 g +9.7% [-14, +37] thin. Ladder: Kalshi pregame 3,398 / 430 g -4.1%
[-7, -1] LOSES; Polymarket pregame 3,782 / 415 g -4.0% [-7, -1] LOSES; Kalshi in-game 1,195 / 280 g -0.6% [-5, +4] and
Polymarket in-game 1,302 / 274 g -1.4% [-6, +3] unproven. Paper: all four headlines unproven (Kalshi in-game 46 / 41 g
+4.8%, Kalshi pregame 101 / 57 g -3.4%, Polymarket pregame 94 / 49 g +0.9%, Polymarket in-game 55 / 41 g +3.0%).

**Gate** (evaluated 15:01:55Z, 70 cells, up from 68): **0 new trips**, 7 tripped (same set as 11-29), no re-arm, and no
anchored `[live_cell_gate] CELL_TRIP|CELL_REARM` line dated 12-07..12-14 in the retained logs.

**Nightly flags 12-14** (13:30:43Z): 194 (171 LOSES / 23 EDGE), vs 184 (161 / 23) on 12-07; vs 12-13, 25 new and 20 cleared;
vs 12-07, 50 new and 40 gone. Live EDGE unchanged: all-time `kalshi|ncaaf|spread|40-55c|pregame` n 100 / 96 g +13.5% [+1.3,
+25.5] (no change since 12-07); `kalshi|nhl|h2h|55-75c|in_game` n 17 +25.9% [+0.2, +48.6] (thin). New live
LOSES: last_7d `kalshi|pregame` n 14 / 12 g -32.9% [-64.4, -4.1]. Gone: last_7d `kalshi|in_game` and `polymarket|pregame`.
Live LOSES now 26. New non-live EDGE: all-time ladder `polymarket|nfl|prop|55-75c|pregame` n 62 / 14 g +14.4% and ladder
`kalshi|soccer|total|40-55c|in_game` n 50 / 48 g +24.3%. Multiple-comparison caution applies.

**Maker pilot** (last copy per key): 104 posts, 63 filled / 40 rejected (venue `canceled`) / 1 failed / 0 resting; since
12-07 by submit, 6 filled and 1 rejected. (The 12-07 read labelled the 39 venue-cancelled posts `cancelled`; the ledger
status now reads `rejected` for all 40.) 63 settled fills (36 won), $330.99 staked, **held +$12.44, realised +$0.92**
(12-07: held +$26.24, realised +$15.96). The 6 fills settled since the 12-07 read (2 won, $30.78): held -$13.80, realised
-$15.04; one exit (MINSAC 1Q under, gave up $1.24). **0 taker fills**: `taker_fill_cost_dollars` None on every row, and all
6 retained `MAKER_PILOT FILL` lines (12-10..12-13, 5 tickers; CHAWAS filled in two pieces) read `filled_as=maker
taker_cost=0.0`. The 12-08 RUTG fill predates the retained logs (oldest 12-10 03:47Z); the ledger covers it. 0 `FAIR_CANCEL`.
Maker shadow 12-14: 1,316 counted, all `CONTINUE`; soccer:totals (778 settled) still has only its 11-23 look.

## s18. Test B LOOK 8 (NOT RUN: join OOM) + 2026-W51 `[read 2026-12-21 15:04-15:40Z, fleet ledger, read-only; scheduled Monday read]`

- **Test B LOOK 8: no arm table this week.** `pinnacle_edge_deciles.py quotes` was SIGKILLed (exit 137) twice. The first run overlapped my state reads. The second ran alone at ~5.4 GB RSS with ~1 GB free; the WSL VM is 15 GB and the fleet held ~11.8 GB. No `join_20261221.json`, so no testb. The LOOK 7 verdicts (2026-12-14) stand: P1 FUTILITY, P2 CONFIRMED. Chunking the join (as W50 did) needs a wrapper that does not exist in the script. Owed: a memory-safe LOOK 8 join; coordinator decision.
- **Weekly P&L (ledger report, 2026-12-14..12-21, by submitted_at):** live settled bets 0 ($0). The ladder/paper headline is not live money: ladder polymarket pregame n 3,939 / 436 g / $3,939, -2.1% [-5,+1]; ladder kalshi pregame n 3,738 / 429 g / $3,738, -2.0% [-5,+1]; paper kalshi pregame n 68 / 43 g, -15.7% [-32,-0] LOSES.
- **Gate:** 70 cells, 7 tripped, the same 7 as before (latest tripped_at 2026-11-29). 0 new trips.
- **Maker pilot:** 0 posts this week; last submit 2026-12-13T13:35:07Z. All-time 104 posts / 63 filled / 40 rejected / 1 failed. Settled 63 (36 won / 27 lost). Held +$7.28 vs realised +$0.92 on $330.99 staked. 0 taker-like fills (proxy: no fill at or above the submit-time ask). Stop rule not triggered.
- **Maker shadow:** counted_orders 1404 (12-21 12:30Z). soccer:totals one look at n 210 (threshold 200), CONTINUE.
- **Nightly flags (2026-12-21, 13:32Z):** 212 flags, 184 LOSES / 28 EDGE; 22 new, 14 cleared. Live-book EDGE: live|kalshi|ncaaf|spread|40-55c|pregame n 100 +13.5% [+1.3,+25.5]; live|kalshi|nhl|h2h|55-75c|in_game n 17 +25.9% [+0.2,+48.6]. Both are single cells among ~70 tested: unconfirmed. ladder|polymarket|ncaab|h2h|75c+|in_game EDGE cleared.
- Full report: `weekly_2026-W51.md` in the side-session-notes folder.

## s19. Test B LOOK 9 (NOT RUN: ledger dump refused, #658) + 2026-W52 `[read 2026-12-28 15:04-15:05Z, fleet ledger, read-only; scheduled Monday read]`

- **Test B LOOK 9: no arm table.** `live_cell_scorecard.py dump` on the fleet printed `live_document_read_ok=False` and `REFUSED: the live ledger document did not read; a count now would be the archive alone (#658)`, exit 2. Per the read's stop rule, nothing downstream ran: no join, no testb, no P&L, no gate or pilot reads. Memory was fine (13.1 GB free), so this is not the W51 OOM. Cause not diagnosed.
- **Test B status carried forward (not re-measured):** LOOK 7 (2026-12-14) P1 FUTILITY, P2 CONFIRMED. LOOK 8 (2026-12-21) also not run (join OOM, W51). P1 capture-age split: not measured this run.
- **Weekly P&L (2026-12-21..12-28):** not measured. Live totals: not measured.
- **Gate trips / maker shadow / nightly flags:** not read this run.
- **Maker pilot tallies / taker check:** not read this run. The pilot stop rule (any taker fill) is OPEN until the ledger reads.
- **Owed:** re-run the dump once the live ledger document reads; then the memory-safe join, testb, P&L and state reads. Coordinator decision: investigate #658 before the next look. Final look 2027-02-01; calendar stop 2027-01-31.
- Full report: `weekly_2026-W52.md` in the side-session-notes folder.

## s5. Running it

**NIGHTLY JOB (built 2026-10-24, NOT LIVE until the coordinator's restart).**

- `ScheduledJob("live-cell-scorecard", 13, 30, ("scripts/live_cell_scorecard.py", "nightly"))`
  in `scripts/local_production.py`. It runs with the refresh-worker env, like every job, and
  renices itself to 19.
- It writes `<SYNDICATE_REPORTS_ROOT>/intelligence/live_cell_scorecard/<date>.{json,md}`: three
  windows (all, since 10-20, last 7 days), plus flags for every headline, sport x family and
  full cell whose CI90 excludes 0, diffed against the previous night (`NEW_FLAG` / `CLEARED`).
- It prints `LIVE_CELL_SCORECARD date=... flags=N new=N cleared=N`. rc 2 means the live
  document did not read, and nothing was written.
- **Measured on the fleet ledger 2026-10-24** (worktree code, fleet venv and env, scratch output
  root): rc 0, 11.8 s wall, 188 MB max RSS, 15,177 orders, 31 flags.
- 2 of the 31 flags are EDGE: paper NCAAF h2h 55-75c on Kalshi (+27% [+2, +49], n 14) and on
  Polymarket (+31% [0, +57], n 12). With ~100 groups x 3 windows scored, about that many clear
  a one-sided 5% bar by chance. **A flag is a reason to look again, not a result.**

**On-demand dump, as before (WSL):**

**Fleet dump (WSL):**

```
cd ~/Syndicate && SYNDICATE_REFRESH_STATE_BACKEND=keyvalue SYNDICATE_REFRESH_STATE_URL=redis://127.0.0.1:6379/0 \
  SYNDICATE_REPORTS_ROOT=/home/amyn/syndicate-prod/data/reports SYNDICATE_DATA_ROOT=/home/amyn/syndicate-prod/data \
  PYTHONPATH=$HOME/Syndicate nice -n 19 /home/amyn/.venvs/syndicate/bin/python <checkout>/scripts/live_cell_scorecard.py \
  dump --out /mnt/c/tmp/lcs/ledger.json
```

**Report (anywhere):**

```
py -3 scripts/live_cell_scorecard.py report --ledger C:/tmp/lcs/ledger.json [--since 2026-10-20] --out-md ... --out-json ...
```

A nightly fleet job, a `ScheduledJob` in `scripts/local_production.py` beside
`kalshi-maker-shadow-eval`, is a fleet config change. It belongs to the coordinator and is
NOT done here. Outputs of this run: `C:/tmp/lcs/all.{md,json}` and `C:/tmp/lcs/s1020.{md,json}`,
with copies in the notes folder.

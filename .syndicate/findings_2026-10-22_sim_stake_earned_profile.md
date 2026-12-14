# Findings: sim-stake-earned-profile (2026-10-22)

Lane `sim-stake-earned-profile`, session bde77672. Harness: `scripts/fit_staked_probability_cells.py`
(it reuses `scripts/fit_staked_probability.py`'s row derivation, split, Brier and beta grid by import;
that file and `staked_probability_profile.py` are unedited, since they belong to lane
`sim-stake-unfitted-market-only`).

Question: can the sim EARN stake in any cell, instead of getting none (#704, live since
2026-10-19 22:43:52Z) or full weight (pre-#704)?

Substrate: the fleet execution ledger, read-only, through `execution_ledger.full_history_orders()`
at nice 19. The env was the refresh-worker state env: keyvalue backend,
`SYNDICATE_REFRESH_STATE_URL=redis://127.0.0.1:6379/0`,
`SYNDICATE_REPORTS_ROOT=/home/amyn/syndicate-prod/data/reports`, `PYTHONPATH=~/Syndicate`.
**The interpreter was the fleet's `/home/amyn/.venvs/syndicate/bin/python`, not the system `python3`
(s0).** The fleet's HEAD was `36eb357b9`, and the harness ran from this worktree's checkout against that
ledger. Read at 2026-10-22T16:46:29Z.

## s0. Coverage (printed BEFORE any outcome was scored; no outcome read)

**SUBSTRATE CORRECTION.** The first coverage pass in the pre-registration commit `a61332bf` read **only
the disk archive**. I had run the harness with the WSL system `python3`, which has no `redis` module. The
keyvalue read of the live ledger document failed (`read_json_file_result` -> ok=False, RuntimeError),
and `read_json_file` swallowed that failure as an EMPTY document (`#658`). The result was 9,178 orders
with 0 from the 3,000-row live document, no live venue order, and an apparent "order collapse" after
10-18 that was really missing data. With the fleet's interpreter, `/home/amyn/.venvs/syndicate/bin/python`,
the read returns ok=True, 3,000 live-document rows, and **12,175 orders** in all: 11,500 paper, 675 live,
newest submitted 2026-10-22T16:15:20Z. That matches lane `fitter-contract-price-units`'s 12,111 from
earlier today. Every number below is from the corrected read. The archive-only fit gave the same verdicts
(0 written cells, the same diagnostic cells), and **the s1 criteria were not touched.**

Of 12,175 orders, 6,222 are the venue-comparison book, dropped because each re-prices a portfolio
decision and would count one outcome several times. Further drops: 1,243 with no model edge (the
market-fair book, which says nothing about beta), 1,169 unsettled, 420 with no `ev_pct` (all live), 131
with no price (all live), 29 pushes, and 2 with a model probability out of range. **Usable: 2,959 settled
portfolio rows on 427 events, selected dates 2026-10-02..2026-10-21.** Of those, 2,885 are paper and
**74 are live**. The live trading book has 626 settled orders, but 551 of them carry no `ev_pct` or no
price, so the sim weight cannot be fitted on the live book at all (s6).

At the asked grain, **venue x sport x market x segment x season_phase, there are 321 cells.** The venue
is the order's `book`, where the bet was priced. Largest cells:

| cell | rows | events | dates | window |
|---|---:|---:|---:|---|
| prophetx / ncaaf / spreads / full / regular | 504 | 120 | 20 | 10-02..10-21 |
| prophetx / ncaaf / totals / full / regular | 202 | 68 | 16 | 10-02..10-21 |
| novig / ncaaf / spreads / full / regular | 147 | 75 | 18 | 10-02..10-21 |
| novig / ncaaf / h2h / full / regular | 124 | 61 | 18 | 10-02..10-19 |
| prophetx / ncaaf / h2h / full / regular | 70 | 43 | 15 | 10-02..10-17 |
| draftkings / nhl / sog / full / regular | 48 | 36 | 12 | 10-06..10-20 |
| (315 more) | <= 47 each | | | |

- **By sport x phase:** ncaaf regular 1,452; nfl regular 431; mlb postseason 344; nhl regular 267;
  wnba postseason 214; soccer regular 189; nba regular 58; nhl preseason 4. **Unknown phase: 0 rows.**
- **By venue:** prophetx 821, novig 363, kalshi 325, betmgm 258, draftkings 235, fanduel 227,
  betrivers 210, bovada 134, fanatics 104, polymarket 98, betonlineag 96, pinnacle 50, williamhill_us 38.
- **Venue-pooled (diagnostic grain):** ncaaf spreads regular 759 rows / 139 events; ncaaf h2h 344;
  ncaaf totals 293; nfl receptions 175; nhl sog 108; soccer h2h 105.

**Arithmetic, before fitting:** the floor is 200 HELD-OUT rows at a 70/30 chronological cut, so a cell
needs about 667 rows. **No cell at the asked grain has that many**; the largest has 504. With venues
pooled (phases still apart), only ncaaf / spreads / full / regular clears it. So data volume, not outcomes,
fixes the answer to "which cells earn beta > 0": **none can be written today.** The fit below runs
anyway, so that the per-cell numbers exist and the next fit has a baseline.

## s1. PRE-REGISTRATION (written and committed BEFORE `fit` was run)

1. **Cell** = `<venue>|<sport>|<market>|<segment>|<phase>`. The venue is the order's `book`, and the phase
   is `season_phase.season_phase(sport, selected_date)`. Phases are never pooled. An unknown phase is
   its own cell, and the harness reports it and NEVER writes it.
2. **Rows** = portfolio-book settled orders (won or lost) with a model edge. They are derived exactly
   as the sizer derives them: `fair` comes from `ev_pct` and `requested_price` (unit-aware), and
   `model = fair + model_edge_pct/100`. No market or family is excluded.
3. **Split** = chronological, cut at the date boundary at or after the 70th-percentile row, and computed
   per cell.
4. **Floors** = n_test >= 200 rows (the base harness constant, unchanged) AND n_test >= 30 events.
5. **Fit** = beta on the grid 0.00..1.00, step 0.05, chosen to minimise the train Brier. The smallest beta
   wins a tie.
6. **Gates.**
   - **WRITE beta > 0** only if the held-out `Brier(beta0) - Brier(fit) > 0` AND that delta's
     event-bootstrap 95% CI has its lower bound > 0. The bootstrap uses 1,000 draws over held-out
     events, with seed 20261022.
   - A point win whose CI includes 0 is `refused_point_win_ci_includes_zero` and is NOT written.
   - **WRITE market_only** if the train fit picks beta 0 AND the held-out `Brier(beta0) < Brier(beta1)`.
     This is the base harness's rule, unchanged.
   - Every other cell is not written.
   - Below the floors, cells with n_test >= 50 rows and >= 10 events are reported as DIAGNOSTIC: beta,
     the CIs and the deltas. They are never written, and no decision rests on them.
7. **beta CI** = 250 refits of the grid on train events resampled with replacement, giving the 2.5/97.5
   percentiles.
8. **A venue-pooled diagnostic** (`--grain pooled_venue`, phases still apart) is reported for context
   only. It can never be written, because the asked grain carries the venue.
9. **Hypothesis H-EARN** (expected NOT to hold): at least one cell passes the beta > 0 write gate.
   The prior is that the pooled sim weight on 4,876 orders was w = -0.27 [-0.78, +0.18]
   (`findings_2026-10-19_ev_overstatement_decomp.md`).
10. **Nothing is published.** The profile reader keys `<sport>|<market>|<segment>` (`portfolio_commit.py`
    ~776), so a 5-part candidate key is INERT until the reader learns venue and phase. Making it read
    them needs loans of `staked_probability_profile.py` (lane `sim-stake-unfitted-market-only`) and of
    the `portfolio_commit` seam, plus the user's decision.

## s2. RESULT at the asked grain -- NOTHING EARNS STAKE, AND NOTHING IS WRITTEN

`fit` on the corrected read, 2026-10-22T16:46:29Z, 1,000 bootstrap draws:

| verdict | cells |
|---|---:|
| `refused_n_test_below_floor` (n_test < 200) | 195 |
| `refused_no_chronological_split` (all rows on one date, or the cut lands on the first date) | 126 |
| `write` (beta > 0) | **0** |
| `market_only` | **0** |

The largest held-out set at the asked grain is 189 rows. **H-EARN is not tested, not falsified.** No cell
had the volume to be judged. The candidate profile is EMPTY:
`reports/staked_probability/candidate_profile_2026-10-22.json` has `cells: {}` and version
`staked_probability_cells_v1@2026-10-22T16:46:29Z`.

### Diagnostic cells (below the floor; reported, never written; no decision rests on them)

Delta = `Brier(beta0) - Brier(x)` on held-out rows; **positive means x beats the market alone**.
CIs are event-bootstrap 95%. Train ends 10-12 or 10-13 and test starts the next day in every row.

| cell | train rows / events | test rows / events | beta (95% CI) | Brier beta0 | Brier beta1 (raw sim) | delta beta1 (95% CI) |
|---|---|---|---|---:|---:|---|
| prophetx / ncaaf / spreads / regular | 315 / 97 | 189 / 45 | 0.00 [0.00, 1.00] | 0.25146 | 0.26225 | -0.0108 [-0.0328, +0.0123] |
| prophetx / ncaaf / totals / regular | 134 / 50 | 68 / 28 | 0.00 [0.00, 1.00] | 0.24864 | 0.24522 | +0.0034 [-0.0260, +0.0314] |

Venue-pooled (phases apart; **can never be written**, because the asked grain carries the venue):

| cell | train rows / events | test rows / events | beta (95% CI) | Brier beta0 | Brier beta1 | delta beta1 (95% CI) | verdict |
|---|---|---|---|---:|---:|---|---|
| * / ncaaf / spreads / regular | 508 / 113 | **251 / 53** | 0.00 [0.00, 0.65] | 0.24983 | 0.25306 | -0.0032 [-0.0236, +0.0164] | market_only (would-be) |
| * / ncaaf / h2h / regular | 225 / 74 | 119 / 41 | 0.00 [0.00, 1.00] | 0.22174 | 0.23765 | -0.0159 [-0.0387, +0.0039] | below floor |
| * / ncaaf / totals / regular | 192 / 63 | 101 / 35 | 0.00 [0.00, 1.00] | 0.24589 | 0.25477 | -0.0089 [-0.0387, +0.0169] | below floor |
| * / nfl / receptions / regular | 80 / 26 | 95 / 26 | 0.00 [0.00, 1.00] | 0.23959 | 0.23996 | -0.0004 [-0.0228, +0.0220] | below floor |
| * / nhl / assists / regular | 20 / 16 | 56 / 21 | 0.00 [0.00, 0.00] | 0.19948 | 0.20622 | -0.0067 [-0.0233, +0.0093] | below floor |

The pattern across all 7 measurable cells:

- **Every train fit picked beta 0.** The sim never earned weight in-sample.
- On the held-out rows the raw sim lost to the market in **6 of 7** cells, as point estimates.
- **No CI excludes 0 in either direction.** These cells cannot tell "the sim is mute" from "the sim
  slightly hurts".
- The beta CIs are mostly [0, 1]: at this volume, beta is **unidentified**, not measured to be 0.

This agrees with the 10-19 pooled w = -0.27 [-0.78, +0.18] and adds the per-cell, per-phase,
out-of-sample view. The only cell volume can support today, venue-pooled ncaaf spreads, says
market-only. Its beta upper bound of 0.65 rules out the old full-weight sizing (beta ~1) there.

## s3. SHADOW -- the expected stake change if the candidate were published: $0.00, by construction

- The candidate has **no cells**, so every row resolves exactly as it does today.
  - Under the live mode (`SYNDICATE_STAKED_PROBABILITY_UNFITTED=market`, since 2026-10-19 22:43:52Z),
    unfitted means the market fair.
  - Under `raw` or `market_only_cells`, an empty profile is the raw sim, also as today.
- **No cell would get beta > 0, so no row's stake changes.**
- Even a non-empty 5-part candidate would change nothing today: the reader keys
  `<sport>|<market>|<segment>` (s5). `tests/test_fit_staked_probability_cells.py::test_five_part_candidate_key_is_inert_to_todays_reader`
  pins this.
- No fleet plan was re-sized, because the delta is identically zero. That is arithmetic, not a measurement.
- **Nothing to publish, and no deploy was made.**

## s4. When can a cell first be judged

- **The asked grain.** prophetx / ncaaf / spreads / regular needs about 160 more settled rows to reach
  200 held out. 81 model-edge orders in that cell were already placed and still unsettled at the read.
  - Its settled flow by selected date was 32-38 a day on 10-14..10-17, then 3, 3, 2, 1 on 10-18..10-21.
    The drop is partly settlement lag (the NCAAF games are on the weekend) and partly the new paper
    selection: from 10-20, portfolio paper orders are tagged `selection=suggested_only` (227 of 294 on
    10-21).
  - **First refit worth running: after the 10-31 NCAAF slate settles, about 2026-11-01.** Run `coverage`
    first, and fit only if a cell shows >= 667 rows.
  - Even then it is ONE cell. The other 320 cells will not reach the floor this NCAAF regular season
    (it ends 12-12) at the current paper volume.
- **Venue-pooled.** ncaaf spreads regular already clears the floor, and ncaaf h2h and totals need about
  2-3x their rows.
- **The design question this raises (the user's).** At the per-venue grain, the paper ledger is too
  thin to ever earn stake for most cells. Two ways out:
  - fit at sport x market x segment x phase with venues pooled (closer to the reader's key, which
    lacks phase today);
  - or accept that the sim stays at beta 0 everywhere except where one venue dominates the volume.
  This harness supports both grains. Only the asked grain is written.

## s5. The reader cannot see venue or phase today

- `portfolio_commit.sizing_inputs_with_provenance` (~776) calls
  `profile.staked_basis(sport, market, segment)`, an EXACT 3-part key.
- A cell fitted per venue and phase can only take effect once two things change, each with a loan and the
  user's decision:
  - `staked_probability_profile.lookup` must accept the 5-part key. It belongs to lane
    `sim-stake-unfitted-market-only`, which is OPEN, so this needs a loan.
  - The `portfolio_commit` seam must pass `book` and the season phase.
- **Phase can never be pooled at application either.** Writing a 3-part cell from a regular-season fit
  would apply it to the postseason.
- So the reader change is the prerequisite for ANY phase-correct profile, not just for this lane's.

## s6. Side finding -- the live book carries no `ev_pct` on most orders

- 626 settled live orders. **420 have no `ev_pct` and 131 have no price**, and only 74 are usable for
  any fit that derives `fair` from `ev_pct`.
- So the live money book, the one the user's principle cares about most, is nearly invisible to the
  staked-probability fit, and to any other fitter using the sizer's derivation.
- The 74 usable live rows are mostly kalshi nba spreads_alt (29) and nba player props.
- Not investigated here; recorded as a lead.
- **RESOLVED 2026-10-22 (`e0f22300`, `findings_2026-10-22_live_order_ev_pct_gap.md`, todo #728 closed):**
  no live write path drops `ev_pct`. All 552 unusable settled live rows come from the 2026-10-02 venue rebuild
  of the Render-era book, which carries `ev_pct` null by design and cannot be recovered. All 125 live orders
  placed on the fleet carry `ev_pct` and a price. So the live book is fittable from 10-02 on, and it is
  simply young.

## s7. Tooling defect found on the way

The WSL system `python3` has no `redis`. With `SYNDICATE_REFRESH_STATE_BACKEND=keyvalue` it reads the
execution ledger's live document as EMPTY, with no error, and `full_history_orders()` returns the archive
alone. A fit, census or CLV read run that way **looks complete and is missing the newest 3,000 orders
and every live order.**

**Rule:** run fleet reads with `/home/amyn/.venvs/syndicate/bin/python`, and assert
`read_json_file_result(_ledger_path())[1] is True` before trusting a count. Recorded in `learnings.md`.


## s8. DECISION (21:00Z, owner lane min-ev-tuner-shadow after adoption)

**USER DECISION 2026-10-22 ~21:40Z (relayed verbatim by the fleet-watcher, session local_379fd729, typed in its chat ~4:40 PM CT): "go with (a)"** -- fit venue-POOLED at sport x market x segment x season_phase, with the stake reader extended to take season phase FIRST (loan from lane sim-stake-unfitted-market-only), pre-registered, shadow before any publish; nothing published without a further user yes. Order: (1) phase-aware reader, (2) pre-registration, (3) pooled fit, (4) shadow stake change, (5) user decision to publish.


## s9. PRE-REGISTRATION 2026-10-22T21:37Z: the VENUE-POOLED fit, written grain (user decision (a); committed BEFORE any pooled `fit` with `--profile-out`)

The phase-aware reader landed first (`f3bea489`): with a slate date, `commit_portfolio` reads ONLY `sport|market|segment|phase`.

1. **Cell** = `<sport>|<market>|<segment>|<phase>`, which is `--grain pooled_venue` with every venue's rows together and phases still apart.
   This is exactly the reader's 4-part key (`staked_probability_profile.cell_key(sport, market, segment, phase)`). An unknown phase is
   reported and NEVER written.
2. **Rows, split, floors, fit, gates, beta CI, bootstrap draws and seed** = s1 items 2-7, UNCHANGED. In particular:
   - floors n_test >= 200 rows and >= 30 events;
   - WRITE beta > 0 only when the held-out Brier delta's event-bootstrap 95% lower bound > 0;
   - market_only by the base rule.
3. **Output** = a CANDIDATE document only: `reports/staked_probability/candidate_pooled_<UTC date>.json` plus the fit table.
   It is NEVER written to the live path `calibration/staked_probability_profile.json`, so the sizer cannot read it.
4. **Shadow** = for a written beta > 0 cell, the expected stake change over that cell's recent plans: the stake on the blended probability
   vs the market fair the fleet stakes today (#704 `market`). Report it with n.
5. **Publish** = only on the user's explicit yes after the shadow, behind claim + restart, with a deploys.md entry.
6. **Hypothesis H-EARN-POOLED** (prior NOT expected to hold, given w = -0.27 [-0.78, +0.18] pooled on 4,876 orders): at least one
   pooled cell passes the beta > 0 write gate. A market_only cell changes nothing today, because the fleet already stakes the market fair
   on unfitted cells.

## s10. RESULT 2026-10-22T21:45:48Z: the VENUE-POOLED fit -- H-EARN-POOLED FALSIFIED; one cell written market_only; shadow $0.00

**Code and data.** The run used the worktree code at `0f4363b9`, the pooled writer, with the phase-aware reader `f3bea489`. It ran
read-only on the FLEET ledger with the refresh-worker state env:
- the live keyvalue document read OK (the s7 guard passed);
- `execution_ledger.json`: 12,512 records, of which 2,959 usable rows on 427 events.

Dropped, with denominators:
- not_portfolio_book 6,479
- unsettled 1,248
- no_model_edge_pct 1,244
- no_ev_pct 420
- no_price 131
- push 29
- model_out_of_range 2

**Coverage.** 95 pooled cells. Every cell is single-phase, and no unknown-phase cell appeared:
- mlb postseason
- wnba postseason
- nhl preseason + regular
- the rest regular

**Verdicts.**

| verdict | cells |
|---|---|
| refused_n_test_below_floor | 70 |
| refused_no_chronological_split | 24 |
| market_only | 1 |
| **write beta > 0** | **0** |

**The one written cell: `ncaaf|spreads|full|regular`.**
- Rows: 759 orders / 139 events. Train 508 rows / 113 events, 10-02..10-12. Test 251 rows / 53 events, 10-13..10-21.
- beta_fit 0.00, beta CI [0.00, 0.65].
- Brier: beta0 0.24983 vs beta1 0.25306, so delta_beta1 -0.00323 [-0.02356, +0.01642]. The full sim weight is not worse than the market
  with confidence, and not better.

**Diagnostic cells** (n_test >= the diagnostic floor; never written):

| cell | n_test / events | beta_fit | beta CI | delta_beta1 |
|---|---|---|---|---|
| ncaaf h2h | 119 / 41 | 0.00 | [0, 1.00] | -0.01591 |
| ncaaf totals | 101 / 35 | 0.00 | [0, 1.00] | -0.00887 |
| nfl receptions | 95 / 26 | 0.00 | [0, 1.00] | -0.00037 |
| nhl assists | 56 / 21 | 0.00 | [0, 0.00] | -0.00674 |

Every delta_beta1 is negative: the sim's full stake is not earned anywhere it can be read.

**Candidate.** `reports/staked_probability/candidate_pooled_2026-10-22.json` on the fleet.
- 993 B, one cell, version `staked_probability_pooled_v1@2026-10-22T21:45:48Z`, key `sport|market|segment|phase`.
- Beside it: fit_pooled_*, fit_pooled_diagnostic_* and coverage_pooled_* for 2026-10-22.
- It is NOT at the live path.

**Shadow (s9 item 4).** No beta > 0 cell exists, so the s9 shadow has nothing to measure. The market_only cell was still read through
the REAL seam: `sizing_inputs_with_provenance(..., selected_date=2026-10-24)` on four ncaaf spreads probes (prices -130..+120, edges
2..9 pp), with the profile absent vs the candidate pinned via `SYNDICATE_STAKED_PROBABILITY_PROFILE_PATH`.
- Under `market` (the fleet's live #704 mode): model_probability is identical on 4 of 4 probes and no refusal changes. The only
  difference is provenance: `market_fair@staked_probability_pooled_v1@...` instead of `market_fair@unfitted`. So the candidate IS read
  (reachable) and changes nothing.
- Under `raw`: also identical on 4 of 4, because a market_only cell acts only under `market_only_cells`.
- **Expected stake change if published today: $0.00, by construction.** Publishing would add a provenance label and nothing else.

**What this means.** Pooling the venues did not make the sim's stake earn its way back. In 10 days of in-season data, the one cell big
enough to judge says beta 0, which is what `market` already does.

**Recommendation to the user:** do NOT publish. There is no stake to gain, and a published file would become one more artifact to keep
in sync. Refit at the same grain on ~2026-11-01 (todo #727): the s4 arithmetic says ncaaf totals/h2h and nfl receptions should reach
the floor by then. Re-ask then only if a cell passes the beta > 0 gate.

## s11. REFIT 2026-11-01T15:25:44Z (09:25 CST): the VENUE-POOLED fit again -- still 0 beta>0; the same one cell market_only; shadow $0.00 by construction `[session 0ea4ac85, scheduled task staked-probability-pooled-refit-1101]`

**Code and data.** Read-only on the FLEET, fleet checkout `87ecf730c` (contains the pooled writer `0f4363b9`: `merge-base --is-ancestor` OK), refresh-worker state env, fleet venv, `nice 19`. The live keyvalue ledger document read OK (no exit 4; nothing fitted on the archive alone).
- `execution_ledger.json`: 26,009 records, of which **6,628 usable rows on 825 events**, dates **2026-10-02..2026-11-01 (30 slate dates)**. 10-22 was 2,959 / 427 over 10-02..10-21.
- Dropped, with denominators: not_portfolio_book 15,977; no_model_edge_pct 2,046; no_ev_pct 643; unsettled 515; no_price 131; push 64; model_out_of_range 5.
- Single source (the live ledger), so there is no per-family join: the coverage window IS the window the result rests on. Note the earliest usable date is still 10-02 in both fits.
- Artifacts (fleet, NOT the live path): `reports/staked_probability/{coverage_pooled,fit_pooled,fit_pooled_diagnostic,candidate_pooled}_2026-11-01.json`. `calibration/staked_probability_profile.json` was not touched (mtime still 2026-10-22 17:16 CDT).

**Verdicts (122 pooled cells; 10-22: 95).**

| verdict | cells 11-01 | cells 10-22 |
|---|---|---|
| refused_n_test_below_floor | 99 | 70 |
| refused_no_chronological_split | 22 | 24 |
| market_only | 1 | 1 |
| **write beta > 0** | **0** | **0** |

**The cells expected to reach the floor did not** (floor: n_test >= 200 rows AND >= 30 events; train share 0.7, so ~667 rows):

| cell | rows / events / dates | n_train | n_test / test events | verdict |
|---|---|---|---|---|
| ncaaf spreads full regular | 1,129 / 227 / 30 | 754 | **375 / 120** | market_only, beta 0 [0, 0.60], dFit CI [0, 0], dB1 -0.0395 |
| ncaaf h2h full regular | 550 / 156 / 30 | 374 | 176 / 75 | refused (rows) |
| ncaaf totals full regular | 470 / 152 / 30 | 314 | 156 / 65 | refused (rows) |
| nfl receptions full regular | 299 / 54 / 26 | 201 | 98 / 13 | refused (rows and events) |
| nba spreads_alt full regular | 360 / 78 / 12 | 243 | 117 / 27 | refused |

**Diagnostic (floor waived, never written), 14 cells with a train/test split and >= 50 test rows:**
- train beta > 0 in 6 of 14 (nba player_assists 0.45, player_points 0.60, player_threes 0.60, spreads_alt 0.20, totals_alt 0.55; soccer h2h 0.05); **every one of the 14 held-out dFit 95% CIs includes 0**, so none would pass the s9 write rule even with the floor waived.
- The raw sim (beta 1) loses to market on the hold-out in **12 of 14** (dB1 < 0), worst ncaaf totals -0.0405 and ncaaf spreads -0.0395; positive only in nba player_assists +0.0044 and soccer h2h +0.0166 (50 test rows).

**Candidate vs live.**
- Live: `staked_probability_pooled_v1@2026-10-22T21:45:48Z`, 1 cell `ncaaf|spreads|full|regular` market_only (n_test 251 / 53 events, beta CI [0, 0.65]).
- Candidate: `staked_probability_pooled_v1@2026-11-01T15:25:44Z`, the SAME 1 cell, market_only (n_test 375 / 120 events, beta CI [0, 0.60]).
- New cells: 0. Changed betas: 0 (0 -> 0). Dropped cells: 0. Only the version label and the cell's fit statistics differ.

**Shadow stake change: $0.00 by construction.** No candidate cell has beta > 0, and a market_only cell takes the same `market` branch as an unfitted one under the fleet's `SYNDICATE_STAKED_PROBABILITY_UNFITTED=market` (s10 measured this through `sizing_inputs_with_provenance`: 4/4 probes identical). No seam probe was run this time because there is no beta>0 cell to probe.

**Verdict.** H-EARN-POOLED still FALSIFIED at 30 dates. Publishing the candidate would change only the provenance label on new orders (`...@2026-10-22T21:45:48Z` -> `...@2026-11-01T15:25:44Z`), not one dollar of stake. **Recommendation: keep the current live file**; the user's call.

**Next refit.** At the 30-day row rates: ncaaf h2h needs ~117 more rows (~18/day -> ~7 days); nba spreads_alt ~307 more (~30/day -> ~10 days; test events already 27); ncaaf totals ~197 more (~16/day -> ~13 days); nfl receptions is event-bound (13 test events of 30 needed). **Refit about 2026-11-12..11-15.** The diagnostic CIs give no sign a beta>0 cell is coming; the refit is about the floor, not an expected change.

## s12. REFIT 2026-11-12T15:25:52Z (09:25 CST): the VENUE-POOLED fit again -- still 0 beta>0; the same one cell market_only; NBA spreads_alt reaches the floor and FAILS the CI rule; shadow $0.00 by construction `[session 03f91282, scheduled task staked-probability-pooled-refit-1112]`

**Run.** Fleet `~/Syndicate` at `0fe6631d7` (contains writer `0f4363b9`: `writer_present`), fleet venv, `nice -n 19`, keyvalue ledger read OK (no exit 4). Outputs in `~/syndicate-prod/data/reports/staked_probability/`: `coverage_pooled_2026-11-12.json`, `fit_pooled_2026-11-12.json`, `candidate_pooled_2026-11-12.json`, `fit_pooled_diagnostic_2026-11-12.json`. `calibration/staked_probability_profile.json` NOT touched (mtime still 2026-10-22 17:16 CDT).

**What it rests on.** execution_ledger records 43,952 -> **10,512 usable rows / 1,347 events / 41 dates (2026-10-02..11-11)** (11-01: 6,628 / 825 / 30). Dropped: not_portfolio_book 29,109, no_model_edge_pct 2,597, no_ev_pct 847, unsettled 640, no_price 131, push 111, model_out_of_range 5. Per-family coverage (rows / events / dates) of the cells near the floor: ncaaf spreads 1,282 / 271 / 40; ncaaf h2h 641 / 191 / 40; ncaaf totals 551 / 188 / 41; nba spreads_alt 817 / 152 / 22; nba totals_alt 696 / 141 / 22; nba player_points 406 / 109 / 22; nba player_assists 345 / 99 / 22; nba player_rebounds 337 / 100 / 22; nfl receptions 534 / 82 / 37; nhl assists 570 / 171 / 34; nhl sog 447 / 175 / 35; nhl points 427 / 150 / 29; soccer h2h 206 / 123 / 34. Full table in the coverage JSON.

**Verdicts, 134 cells:** market_only 1, refused_point_win_ci_includes_zero 1, refused_n_test_events_below_floor 1, refused_n_test_below_floor 111, refused_no_chronological_split 20. **beta>0 written: 0.**

| cell | train / test rows / test events | beta [CI] | dFit [95% CI] | dB1 | verdict |
|---|---|---|---|---|---|
| ncaaf spreads full regular | 855 / 427 / 127 | 0.00 [0, 0.75] | 0 [0, 0] | -0.0417 | **market_only** (written) |
| nba spreads_alt full regular | 548 / 269 / 36 | 0.40 [0, 0.95] | +0.0019 [-0.0110, +0.0154] | -0.0029 | **refused: CI includes 0** (first cell other than ncaaf spreads to clear the floor) |
| nba totals_alt full regular | 458 / 238 / 28 | 0.30 [0, 0.90] | -0.0019 [-0.0082, +0.0050] | -0.0137 | refused (events 28 < 30) |
| ncaaf h2h full regular | 445 / 196 / 81 | 0.00 [0, 0.55] | 0 | -0.0089 | refused (rows 196 < 200) |
| ncaaf totals full regular | 382 / 169 / 78 | 0.15 [0, 0.80] | -0.0025 [-0.0101, +0.0047] | -0.0408 | refused (rows) |
| nfl receptions full regular | 358 / 176 / 28 | 0.00 [0, 0.90] | 0 | -0.0121 | refused (rows and events) |

**Diagnostic (floor waived, never written), 16 cells:** train beta > 0 in 9 of 16 (nba player_assists 0.40, player_points 0.50, player_rebounds 0.20, player_threes 0.10, spreads_alt 0.40, totals_alt 0.30; ncaaf totals 0.15; nhl sog 0.10; soccer h2h 0.15, totals 0.35). **All 16 held-out dFit 95% CIs include 0** (largest point gain soccer totals +0.0091 [-0.0067, +0.0247] on 58 test rows). The raw sim (beta 1) loses to market on the hold-out in **14 of 16** (dB1 < 0; worst ncaaf spreads -0.0417, ncaaf totals -0.0408); positive only in nba player_points +0.0018 and soccer totals +0.0116.

**Candidate vs live.**
- Live: `staked_probability_pooled_v1@2026-10-22T21:45:48Z`, 1 cell `ncaaf|spreads|full|regular` market_only (n_test 251 / 53 events, beta CI [0, 0.65]).
- Candidate: `staked_probability_pooled_v1@2026-11-12T15:25:52Z`, the SAME 1 cell, market_only (n_test 427 / 127 events, beta CI [0, 0.75]).
- New cells 0, changed betas 0 (0 -> 0), dropped cells 0. **The candidate is the live cell set with only a new label and refreshed fit statistics, exactly as on 11-01.**

**Shadow stake change: $0.00 by construction.** No candidate cell has beta > 0. A market_only cell takes the same `market` branch as an unfitted one under the fleet's `SYNDICATE_STAKED_PROBABILITY_UNFITTED=market` (s10 measured it through `sizing_inputs_with_provenance`: 4/4 probes identical). No seam probe run: there is no beta>0 cell to probe.

**Verdict.** H-EARN-POOLED still FALSIFIED at 41 dates. The new fact: NBA spreads_alt now has enough held-out data (269 rows / 36 events) and its train-picked beta 0.40 does NOT beat market on the hold-out (dFit CI [-0.011, +0.015]); the raw sim loses there too. **Recommendation: keep the current live file** (publishing changes only the order provenance label); the user's call, as on 11-02.

**Next refit.** Measured 11-01 -> 11-12 pace (11 days) of held-out growth, slower than s11 projected: ncaaf h2h +20 test rows (needs +4: the 11-14/15 slate); nfl receptions +78 rows / +15 events (needs +24 rows / +2 events: ~4 days, the 11-16 Sunday); nba totals_alt needs +2 test events (~2-3 days); ncaaf totals +13 rows (needs +31: ~26 days, about 12-08, likely past the NCAAF regular season, so it may never fill in phase `regular`). **Next refit: 2026-11-18** (after the 11-14/15 NCAAF and 11-16 NFL slates settle). The diagnostic CIs give no sign a beta>0 cell is coming; the refit is about the floor, not an expected change.

## s13. REFIT 2026-11-18T16:22:27Z (10:22 AM CST): the VENUE-POOLED fit again -- still 0 beta>0; THREE cells now market_only (ncaaf spreads, ncaaf h2h, nhl assists); four cells clear the floor and all FAIL the CI rule; shadow $0.00 by construction `[session 86fb3c40, on the user's "yes, archive them and run both checks" relayed verbatim by the fleet watcher local_379fd729, ~10:00 AM CST]`

**Run.** Fleet `~/Syndicate` at `cdab875d5` (contains writer `0f4363b9`: `writer_present`), fleet venv, `nice -n 19`, keyvalue ledger read OK (no exit 4), 16:21:02Z..16:24:19Z. Outputs in `~/syndicate-prod/data/reports/staked_probability/`: `coverage_pooled_2026-11-18.json`, `fit_pooled_2026-11-18.json`, `candidate_pooled_2026-11-18.json`, `fit_pooled_diagnostic_2026-11-18.json`. `calibration/staked_probability_profile.json` NOT touched (mtime still 2026-10-22 17:16 CDT).

**What it rests on.** execution_ledger records 55,570 -> **13,081 usable rows / 1,634 events, 2026-10-02..11-17** (cells span up to 46 dates; 11-12: 10,512 / 1,347 / 41). Dropped: not_portfolio_book 37,750, no_model_edge_pct 2,795, no_ev_pct 865, unsettled 800, push 143, no_price 131, model_out_of_range 5. Per-family coverage (rows / events / dates) near the floor: ncaaf spreads 1,428 / 319 / 45; ncaaf h2h 733 / 234 / 46; ncaaf totals 628 / 219 / 44 (last 11-14); nba spreads_alt 1,077 / 192 / 28; nba totals_alt 881 / 179 / 28; nba player_points 576 / 146 / 28; player_assists 556 / 137 / 28; player_rebounds 468 / 134 / 28; player_threes 331 / 121 / 28; nfl receptions 653 / 95 / 44; nhl assists 697 / 211 / 40; nhl sog 596 / 218 / 41; nhl points 536 / 193 / 35; soccer h2h 206 / 123 / 34. Full table in the coverage JSON.

**Verdicts, 138 cells:** market_only 3, refused_does_not_beat_beta0 4, refused_n_test_events_below_floor 1, refused_n_test_below_floor 108, refused_no_chronological_split 22. **beta>0 written: 0.**

| cell | train / test rows / test events | beta [CI] | dFit [95% CI] | dB1 | verdict |
|---|---|---|---|---|---|
| ncaaf spreads full regular | 990 / 438 / 133 | 0.00 [0, 0.10] | 0 | -0.0173 | **market_only** (written) |
| ncaaf h2h full regular | 506 / 227 / 104 | 0.00 [0, 0.30] | 0 | -0.0021 | **market_only** (written, NEW) |
| nhl assists full regular | 465 / 232 / 62 | 0.00 [0, 0.00] | 0 | -0.0132 | **market_only** (written, NEW) |
| nba spreads_alt full regular | 752 / 325 / 49 | 0.45 [0, 1.00] | -0.0031 [-0.0093, +0.0037] | -0.0104 | refused: does not beat beta 0 |
| nba totals_alt full regular | 605 / 276 / 51 | 0.30 [0, 0.75] | -0.0045 [-0.0090, +0.0000] | -0.0194 | refused: does not beat beta 0 |
| nba player_points full regular | 359 / 217 / 47 | 0.45 [0, 0.95] | -0.0056 [-0.0140, +0.0028] | -0.0168 | refused: does not beat beta 0 |
| nhl sog full regular | 396 / 200 / 55 | 0.15 [0, 0.65] | -0.0010 [-0.0029, +0.0010] | -0.0134 | refused: does not beat beta 0 |
| nfl receptions full regular | 445 / 208 / 27 | (0.00 diag) | 0 | +0.0100 | refused (events 27 < 30) |

(dFit = Brier_beta0 - Brier_fit on the hold-out; dB1 = Brier_beta0 - Brier_beta1, so dB1 > 0 means the raw sim beats market.) Every cell whose train fit picked beta > 0 did WORSE than market on the hold-out (all four point dFit < 0).

**Diagnostic (floor waived, never written), 11 more cells:** nba player_assists (172 / 34), player_rebounds_assists (54 / 28), player_rebounds (173 / 44), player_threes (118 / 40); ncaab h2h (52 / 45), spreads (84 / 59), totals (71 / 46); ncaaf totals (190 / 86); nhl points (177 / 65); soccer h2h (66 / 46), totals (58 / 44). **No held-out dFit 95% CI excludes 0 from above in any of the 19 fitted cells.** One excludes it from BELOW: nba player_rebounds, dFit -0.0015 [-0.0029, -0.0001] (the train-picked beta is significantly worse than market). The raw sim beats market on the hold-out (dB1 > 0) in 4 of 19: nfl receptions +0.0100, soccer totals +0.0116 (58 rows), ncaab spreads +0.0054 (84 rows), nhl points +0.0014.

**Candidate vs live.**
- Live: `staked_probability_pooled_v1@2026-10-22T21:45:48Z`, 1 cell `ncaaf|spreads|full|regular` market_only.
- Candidate: `staked_probability_pooled_v1@2026-11-18T16:22:27Z`, 3 cells, all market_only, beta 0: `ncaaf|spreads|full|regular` (kept), **`ncaaf|h2h|full|regular` and `nhl|assists|full|regular` (NEW)**. Changed betas 0 (0 -> 0), dropped 0.
- **Unlike 11-01 and 11-12, the candidate is NOT only a new label: it adds two market_only cells. Neither changes a stake on the fleet as configured.**

**Shadow stake change: $0.00 by construction, in every role.** No candidate cell has beta > 0. `StakedProbabilityProfile.staked_basis` (`syndicate/features/shared/staked_probability_profile.py:239`) returns BLEND only for a fitted cell; for a market_only or an absent cell it returns the same basis, decided by the mode alone, except under `market_only_cells`. Fleet env read right after the fit (~16:25-16:30Z) from `/proc/<pid>/environ` (key names only): refresh-worker 5/5 processes `SYNDICATE_STAKED_PROBABILITY_UNFITTED=market` (market_only and unfitted both -> market); live-odds-worker 6/6 and web 3/3 carry NO key (absent = `raw`, and under `raw` market_only and unfitted both -> raw). No role runs `market_only_cells`, the only mode in which a market_only cell differs from an absent one. No seam probe run: there is no beta>0 cell to probe. Publishing would change only the order provenance label.

**Verdict.** H-EARN-POOLED still FALSIFIED at 13,081 rows. New facts: four cells now have enough held-out data to judge (nba spreads_alt, totals_alt, player_points; nhl sog); in all four the train-picked beta LOSES to market on the hold-out. **Recommendation: keep the current live file** (nothing a stake reads would change); the user's call, as on 11-02 and 11-15.

**Lead (not acted on, outside this lane):** live-odds-worker carries no `SYNDICATE_STAKED_PROBABILITY_UNFITTED`, so any model-edge order it sizes stakes the RAW sim, while refresh-worker stakes market fair. Whether live-odds-worker sizes model-view rows through this seam at all was not checked here.

**Next refit.** Pace 11-12 -> 11-18 (6 days) on total cell rows: nba ~+22 rows/day per prop family, nhl points ~+18/day, nfl receptions +13 events in 6 days, ncaaf totals ~+13/day. Needed: nfl receptions +3 test events (~+10 total events: the 11-22/23 NFL weekend); nba player_rebounds +27 and player_assists +28 test rows (~4 days); nhl points +23 test rows (~4-5 days); ncaaf totals +10 test rows (the 11-21 slate). **Next refit: about 2026-11-25** (after the 11-21/22 NCAAF and 11-22/23 NFL slates settle). The diagnostic gives no sign a beta>0 cell is coming; NFL receptions (raw sim beats market on the hold-out, +0.0100) is the one to watch once it clears the event floor.

## s14. REFIT 2026-12-09T22:22:37Z (4:22 PM CST): the VENUE-POOLED fit, fifth look -- still 0 beta>0; SEVEN cells market_only; no held-out win clears its CI `[decision-engine owner, session fdde2391 thread "Syndicate Oversight", owner round; overdue since the 11-25 target]`

**Run.** Fleet `~/Syndicate` at `013d3ce2d` (writer `0f4363b9` present), fleet venv, `nice -n 19`, env keys copied from the refresh-worker's /proc environ (data root, reports root, refresh-state backend + URL; names only), keyvalue ledger read OK (first attempt without the URL key exited 4 as designed), 22:20:52Z..22:24:46Z. Outputs in `~/syndicate-prod/data/reports/staked_probability/`: `coverage_pooled_2026-12-09.json`, `fit_pooled_2026-12-09.json`, `candidate_pooled_2026-12-09.json`, `fit_pooled_diagnostic_2026-12-09.json`. `calibration/staked_probability_profile.json` NOT touched (mtime still 2026-10-22 17:16 CDT).

**What it rests on.** 20,460 usable rows over 143 cells (11-18: 13,081 / 138). Dropped: not_portfolio_book 66,111, no_model_edge_pct 3,947, no_ev_pct 950, unsettled 715, push 247, no_price 131, model_out_of_range 6.

**Verdicts, 143 cells:** market_only 7, refused_point_win_ci_includes_zero 3, refused_does_not_beat_beta0 2, refused_n_test_below_floor 113, refused_no_chronological_split 18. **beta>0 written: 0.**

| cell | train / test rows / test events | dFit (Brier_b0 - Brier_fit) [95% CI] | dB1 | verdict |
|---|---|---|---|---|
| nba player_assists | 609 / 314 / 98 | +0.00117 [-0.00087, +0.00352] | -0.00123 | refused: point win, CI includes 0 |
| nba player_points | 667 / 326 / 81 | +0.00041 [-0.00195, +0.00312] | -0.00695 | refused: point win, CI includes 0 |
| nba spreads_alt | 1,077 / 491 / 117 | +0.00016 [-0.00281, +0.00330] | -0.00282 | refused: point win, CI includes 0 |
| nba totals_alt | 949 / 413 / 94 | -0.00001 [-0.00091, +0.00093] | -0.00479 | refused: does not beat beta 0 |
| nfl receptions | 726 / 333 / 42 | -0.00065 [-0.00430, +0.00303] | -0.01501 | refused: does not beat beta 0 |
| nba player_rebounds | 538 / 237 / 73 | 0 | | market_only (NEW) |
| ncaaf h2h / spreads / totals (NEW) | 637 / 273 / 116; 1,307 / 565 / 167; 557 / 250 / 111 | 0 | | market_only |
| nhl assists / points (NEW) / sog (NEW) | 697 / 299 / 118; 546 / 242 / 112; 596 / 265 / 121 | 0 | | market_only |

The 11-18 watch cell, NFL receptions, cleared the event floor (42) and its raw sim now LOSES to market on the hold-out (dB1 -0.0150, was +0.0100 at 27 events). Three NBA cells now show a point win for the fitted beta for the first time, but every CI is wide and centred near 0 (largest +0.0012). Diagnostic (floor waived, never written): soccer totals is the only cell whose dFit CI excludes 0 from above, +0.0099 [+0.0008, +0.0186], on 109 test rows / 82 events (below the 200-row floor).

**Candidate vs live.** Live `staked_probability_pooled_v1@2026-10-22T21:45:48Z` (1 cell market_only). Candidate `...@2026-12-09T22:22:37Z`: 7 cells, all market_only, beta 0. **Shadow stake change $0.00 by construction** (s13: market_only and unfitted map to the same basis in every role). Recommendation: keep the live file; nothing a stake reads would change. Publishing is the user's call and only worth asking on a beta>0 cell.

**Verdict.** H-EARN-POOLED FALSIFIED a fifth time (10-22, 11-01, 11-12, 11-18, 12-09) at 20,460 rows. **Lane closed** on this refit (goal met since 10-27; this is maintenance). Future refits: lead to the decision-engine owner, next about 2026-12-30, with soccer totals (needs ~+90 test rows) and the three NBA point-win cells as the ones to watch.

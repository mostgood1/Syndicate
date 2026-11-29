# PRE-REGISTRATION (DRAFT): a calibrated fair for NFL player props priced on the market alone — candidate for the 12-22 window

**Status: DRAFT, not approved.** Written 2026-11-29 5:55 PM CST by session e32fef1a (decision-engine owner), lane
`fair-price-v2`, on the user's "Yes, draft it". That answered "Draft a pre-registered NFL prop over-side fair correction
for the 12-22 window?". This file changes nothing.

Nothing is built, pushed, scheduled or loaded. Each of those needs its own yes from the user, and the load needs a
`LOAD YES` in the 12-22 window. It is a **betting change**: it changes which live NFL prop bets are placed and how they
are sized.

## 0. Why

Evidence: `.syndicate/findings_2026-11-29_fair_price_v2_football_overlean.md`.

- The board's fair for NFL player props leans toward the over:
  - every graded two-sided over row on the cheat sheets, 10-15..11-27: −3.4 [−6.7, −0.1] pts (3,722 rows / 89 games);
  - the executor's own paper NFL prop orders, 10-02..11-30: overs −4.8 [−8.4, −1.1], unders +4.5 [+0.8, +8.3]
    (125 games).
- Live money acts on it. There have been 101 live Kalshi NFL prop orders since 10-20, all priced on the market fair
  alone. The live overs ran −13.4 [−25.8, −0.4] pts against their fair: $93.94 staked, −$35.80.
- **This is a per-line calibration of each line's fair, not a market rule** (prime directive, learnings 2026-10-05;
  `feedback_every_line_its_own_decision`).
  - Every NFL prop line is still decided on its own, on a corrected probability.
  - Nothing is withheld, paused or capped.
  - The correction is two-sided in probability: it lowers an over's fair and raises its under's. At this seam it can
    only refuse or resize, and cannot admit a new under (section 1).

## 1. The change (the mechanism)

For a row in scope, with board fair `f` for its side and s = +1 for an over, −1 for an under:

    f_cal = sigmoid(logit(f) + s * LAMBDA)
    LAMBDA = -0.141   (frozen below; at f = 0.50 this is -3.5 pts on the over, +3.5 on the under)

The row's market-fair EV becomes `f_cal * decimal(price) - 1`. The change in EV points,
`(f_cal - f) * decimal(price) * 100`, is applied in the same two places the fair-noise penalty already acts:
- **admission:** `_effective_ev_pct`, `portfolio_commit.py:399`, read at `:1221`;
- **the Kelly probability** of a market-only row: `sizing_inputs_with_provenance`, the `model_edge_pct = ...` line
  after `_fair_noise_penalty_pct`, about `:795-803`.

Noise penalty and calibration add. The receipt carries `provenance["fair_lean_pct"]`, the EV points applied, beside
`fair_noise_penalty_pct`.

**At this seam, admission is one-sided. The probability is not.**
- `portfolio_commit` first refuses a row on its RAW `ev_pct` (`:1215`, `below_min_ev_pct`), and only then on the
  effective EV (`:1221`, `below_min_ev_pct_after_fair_noise`). The board's own pick of candidate rows also uses the raw
  EV.
- So here the calibration can refuse or shrink an over. It can size up an under whose raw EV already clears the cut.
  It cannot admit an under whose raw EV did not.
- A fully two-sided correction needs the calibration in the board's fair (`layer2_board._resolve_fair`, board area).
  That is a later step, not registered here.
- The overs' refusals are counted under their own name, `below_min_ev_pct_after_fair_lean`, so the counter says how
  many bets the calibration alone removed. It is checked after the noise gate.

**Scope: all of these must hold, else the row is unchanged, bit for bit.**
- `sport == "nfl"`;
- a player prop: `_market_fair_family(row) == "prop"` (`portfolio_commit.py:516`), side `over` or `under`. This
  excludes yes/no markets such as Anytime TD;
- the quote's fair is two-sided: `quote.fair_method` in {`consensus`, `sharp_anchor`};
- a **market-only** row (`_sizing_model_edge(row) is None`). Model-backed rows are not in this registration;
- `season_phase("nfl", selected_date) == "regular"`. Today's calendar runs the regular season through 2027-01-10. The
  postseason is a different model (`feedback_season_phase_models`), and the cell does not carry into the 2027 season
  without a re-fit.

**The switch:** `SYNDICATE_PORTFOLIO_FAIR_LEAN`.
- Absent, empty or unparseable means OFF, the old behaviour bit for bit. An unknown value must not default permissive.
- `nfl_props` turns the cell ON.
- LAMBDA and the scope are constants in code, not numbers in the env, so the frozen value cannot drift at load.

**Seam and area.** The seam is `syndicate/features/shared/portfolio_commit.py`, in the **execution** area. So the lane
must carry `- Cross-area: execution` and a pointer line in the execution owner's block (`portfolio-monitor`) before any
edit. Its `Files:` gains that path, edits limited to this calibration.

**Not covered:**
- the board's displayed EV and the cheat sheets, which keep the raw fair. Board area: a later step;
- model-backed NFL prop rows;
- NCAAF. No live NCAAF props exist, and its lean was midweek-only and absent before 11-13;
- every other sport.

## 2. The frozen estimate

- LAMBDA is the maximum-likelihood intercept of a logistic recalibration, `logit(p') = logit(p) + LAMBDA`. It was fitted
  on every graded two-sided NFL prop OVER row on the fleet's cheat sheets, 10-15..11-27 (21 dates, 89 games, 3,722
  rows): no side selection, the review's own join.
- Script `C:\tmp\fpv2_overlean\fit_lambda.py` (sha256/16 `79c81d9981a603b0`), output `fit_lambda_out.txt`
  (`fd45de6dc57e1c47`).
- Fit: LAMBDA −0.1411. 95% bootstrap over games, 1,000 resamples: [−0.277, −0.009], which at f = 0.50 is [−6.9, −0.2]
  pts. Mean |shift| over the rows: 3.44 pts.
- **Frozen at −0.141, unshrunk. The read below decides only load or no-load. It does not re-fit.** A different value
  would be a new registration.
- Readings, not used for the freeze:
  - by window: fit 10-15..11-12 −0.094, holdout 11-13..11-26 −0.188, 11-27 (one game) −0.810;
  - by fair band: < 0.45 −0.014 (425 rows), 0.45-0.60 −0.168 (2,790), > 0.60 −0.088 (507).
  - The lean sits in the middle band. A constant logit shift is the simplest curve that fits, and a band-shaped curve
    is not registered.

## 3. Tests before any push (the model-engine standard's order: reachability first)

1. **Off is old.** With the flag absent, a fixture board's sizing inputs, admissions and receipts are byte-identical
   to the current code.
2. **Reachability, on != off.**
   - An NFL prop over at −110 with f 0.55: its effective EV drops by `(sigmoid(logit 0.55 − 0.141) − 0.55) * 1.909 * 100`
     points, and `fair_lean_pct` is on the receipt.
   - Its under rises by the mirror amount.
   - An over whose calibrated EV falls below the cut is refused `below_min_ev_pct_after_fair_lean`. The same over
     with the flag off is admitted.
3. **Scope is unchanged, flag on:** NFL game lines, Anytime TD (yes/no), a one-sided fair, a model-backed NFL prop, an
   NFL prop dated in the postseason, and an NBA prop.
4. **Unknown is off:** `SYNDICATE_PORTFOLIO_FAIR_LEAN` set to `yes`, `1`, `nfl` or garbage.

## 4. The forward read (registered now, before any forward outcome exists)

The 11-29 NFL sheet had no `reconciled.json` at registration (fleet listing 2026-11-29T23:55Z: `2026-11-29.json` only).

- **When:** Mon 2026-12-21, 10:00 AM CST or later. This is after the fleet's morning reconcile, about 6:50-7:00 AM CST,
  of the 12-20 games.
- **Data:** the fleet's `~/syndicate-prod/data/cheatsheets/nfl/<date>.json` plus `.reconciled.json`, dates
  2026-11-29..2026-12-20.
- **Population:** every graded two-sided NFL prop OVER row, with the same loader and join as the fit (`fit_lambda.py` /
  `decomp.py`). Intervals: 95% bootstrap over games (`event_id`), seed 20261129.
- **Coverage floor:** at least 25 forward games. Fewer is NOT READ: no load, and the same rule carries to the next
  window.

**Gating:**
- **G1:** the frozen shift improves forward log loss. Mean per row of LL(LAMBDA) − LL(0) > 0 (point estimate).
- **G2:** the lean persists in the pooled data. Mean over-excess against the raw fair, 10-15..12-20 pooled: the 95%
  game-bootstrap upper bound < 0.
- **PASS** = G1 and G2: load-eligible, still only on the user's own `LOAD YES`.
- **Anything else** is FAIL: no load, recorded as "lean not confirmed forward".

**Reported, not gating:**
- G1's interval;
- the forward over-excess alone;
- forward paper NFL prop orders: over and under excess against the raw fair;
- the counterfactual on forward paper and live NFL prop orders: how many the calibrated EV would have refused, and
  those orders' outcomes and P&L. Orders the calibration would have added cannot be observed from the ledger; the
  cheat-sheet under rows stand in for them;
- forward live NFL prop orders: count, staked, P&L.

**Power, said plainly.** About 45 forward games. If the true lean is about half the fitted one, G1 fails more often
than not. A FAIL then means "not shown", not "absent".

## 5. Load, verify, revert

- **Build:** code on main **default-off** (window rule 2) after the user's push yes, with section 3's tests passing.
- **Load:** in the 12-22 window, 2-7 AM CST, on a `LOAD YES` dated 12-21 or later, and only after a PASS.
  - `SYNDICATE_PORTFOLIO_FAIR_LEAN=nfl_props` in `~/syndicate-prod/local_production.env`, for the role or roles that
    run the portfolio commit. The window batch names the role.
  - The window's drained down/up.
  - `scripts/betting_change.py add --kind yes`.
- **Verify** (the READING that proves it):
  - On the first NFL slate after the load, NFL prop orders' receipts carry `fair_lean_pct != 0` (count > 0).
  - An over row's effective EV equals its raw EV minus section 1's amount, within 0.01 pts.
  - Every non-NFL receipt carries no `fair_lean_pct`.
- **Revert:** remove the key. A revert is allowed outside a window (window rule 5(a)).
  - No performance-based revert before 30 settled post-load NFL prop orders: too few to read.
  - At the end of the regular season (2027-01-10), record the post-load NFL prop orders' calibrated-fair excess and
    P&L. The cell then lapses by its own phase scope.

## 6. What it is worth, said plainly

- At canary stakes the money is small: live NFL props staked $150.85 in six weeks.
- If it loads 12-22, it covers about three weeks of regular season.
- The value is a correct fair for the bets the system already places, and a tested, flag-gated seam for calibrating a
  market-only fair. The next season's NFL, and any other sport with a measured lean, can reuse it with their own
  registration.

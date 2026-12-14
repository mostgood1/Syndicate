# One shared per-cell grade: design (draft 2026-12-07)

Owner: evaluation (lane `product-optimization-program`). Status: DESIGN, nothing built. Asked by Amyn via the
coordinator 2026-12-07 11:31 PM CT ("Do 2 and 3 first").

## 1. Today: five systems, five rules

| # | System (owner) | Where | Unit graded | Metric | "Proven" rule |
|---|---|---|---|---|---|
| 1 | Sim accuracy scorecard (evaluation) | `model_scorecard.py` -> `reports/model_scorecard/model_scorecard_latest.json` `cells` / `price_cells`, `model_cell_calibration.json` | sport\|market\|segment\|phase, earliest sighting, 7d/28d | Brier vs market; return at shown price; EV gap; k | `beats_market` / `edge_holds`, BH q 0.10, LODO stable, coverage >= 0.5 |
| 2 | Rail greens (live rail) | `intelligence.html` `liveRailCellFor` <- `/api/model-scorecard/rail-cells` + rail band grades | same cell as #1, live and pregame | reads #1 | green = `beats_market` OR `edge_holds`; yellow = parity / positive-unproven; NBA no colour (hand rule) |
| 3 | Cheat sheet section grades (cheat sheets) | `scripts/cheat_sheet_scorecard.py`, `review_cheat_sheets.py` -> `cheatsheets/reviews/latest.json` | section x sport x rules version | ROI and excess over `p_market`, CLV; game bootstrap | interval excludes 0; flag at 30+ bets and z >= 2 |
| 4 | Cell tournament (decision engine) | `scripts/cell_tournament.py` -> `state.json`, `scoreboard_<date>.json` | rule x cell, pregame | fee-net CLV vs sharp close, event-clustered SE | BH discovery, then forward CONFIRMED at 100 bets / 30 games and z 2.326 (or 300 / 90 at 1.96); DROPPED at 28 d |
| 5 | Bet slip promotion (decision engine / surfaces) | `bet_slip.py` `effective_level` | rule at these books | realised ROI, per-pick CI | `bet` at 100 picks / 30 games and lo95 > 0; `dropped` at 30 games and hi95 < 0 |

They disagree on four things: the unit (market cell vs rule x cell vs section), the metric (Brier, CLV, ROI, excess),
the bar (BH vs a plain CI vs a z with a fixed n), and the window (7d/28d vs forward-since vs season). That is why the
same market can be green on the rail, unproven on the scorecard and losing on the slip.

## 2. The record

One row per **cell x rule x venue x window**. `rule` is `model` for the bare sim (systems 1-2); a section or rule id
for 3-5. That one extra key is what lets all five live in one file without forcing a section into a market cell.

```
cell_key      "nba|totals|full|live"         sport|market (incl. _alt)|segment|phase
rule          "model" | "slip:<id>" | "tournament:P1_ev_lb" | "sheet:value@v4"
venue         "consensus" | "<book>" | "kalshi" | "polymarket" | "all"
window        "28d" | "forward_since:<date>" | "season"
sample        {bets, games, dates, first, last}
metrics       {brier_skill, logloss_delta, clv_pct, roi_pct, ev_claimed_pct, ev_gap_pct, k}   each {value, ci95}
                (absent metric = not measured, never 0)
status        PROVEN_BEATS | PROVEN_LOSES | PARITY | UNPROVEN | INSUFFICIENT
status_basis  which metric and test set the status ("clv/forward_z", "brier/bh", "roi/ci")
flags         [overstated, coverage_limited, conflict, stale, retired]
source        {system, artifact, grader_version, as_of}
expires_at    as_of + 72 h; a consumer treats an expired row as INSUFFICIENT
```

**One status rule**, applied by the combiner rather than by each source:

- PROVEN needs **all** of these: an out-of-sample or forward window, at least 100 bets and 30 games, a family-wise BH
  at q 0.10 on that night's family, a CI that excludes 0, and LODO stability.
- PARITY means the CI includes 0 at full sample.
- UNPROVEN means positive or negative but not past the bar.
- INSUFFICIENT means the row is below the sample floor.
- The metric order for a priced decision is **CLV first** (it settles soonest), then **ROI**, then **Brier** (which
  tells you about the sim, not the price). `status_basis` names which metric set the status.
- `conflict` is raised when two metrics on the same row point in opposite directions beyond noise, such as Brier beats
  while realised return loses (§20: ncaab live totals). A conflicted row can never be PROVEN_BEATS.

## 3. One file, one API

- **Builder:** `scripts/publish_cell_grades.py`, a new fleet job at about 12:45Z, after the scorecard (11:30Z) and v2
  (12:30Z). It is a read-only aggregator. It re-grades nothing; it reads each system's published artifact and applies
  the one status rule. Its cost is a few JSON reads, with no state file.
- **File:** `<data root>/evaluation/cell_grades/cell_grades_latest.json`, plus a dated copy. The pattern is
  allowlisted in `HOT_ARTIFACT_PATTERNS`.
- **API:** `GET /api/evaluation/cell-grades?sport=&phase=&rule=&venue=`. It is a web read with no computation.
  `/api/model-scorecard/rail-cells` stays as it is until the rail switches.
- **Daily diff:** a section in the scorecard skill reports rows whose status changed, and every `conflict`.

## 4. How each consumer switches (each switch default-off)

| Consumer | Switch | What changes when on | Betting change? |
|---|---|---|---|
| Rail colour | `SYNDICATE_RAIL_UNIFIED_GRADES` | green = PROVEN_BEATS; yellow = PARITY or UNPROVEN-positive; red = everything else. NBA rule becomes data: its live row is INSUFFICIENT or `conflict` | Display only, unless rail greens drive live orders. Live rail owner to confirm |
| Cheat sheet section grade | `SYNDICATE_SHEETS_UNIFIED_GRADES` | the review shows the shared status beside its own; sections stay featured by their rules | no (a reading) |
| Decision engine tournament | none needed | it stays a PRODUCER: its scoreboard feeds rows `rule=tournament:*`. Only its own selection of which rule to act on reads the file, behind `SYNDICATE_DE_UNIFIED_GRADES` | yes, if it selects |
| Bet slip promotion | `SYNDICATE_SLIP_UNIFIED_GRADES` | `effective_level` reads the slip rule's row: PROVEN_BEATS -> bet, PROVEN_LOSES -> dropped | yes (window + LOAD YES) |
| Scorecard | none | it stays a producer | no |

Every switch ships with a reachability test (off != on on a fixture) and a shadow count before it is turned on, for
example how many rail greens would change today and which ones. Betting switches load only in a window with LOAD YES.

## 5. Order

1. **Shadow (about 1 week).** Build the aggregator, the file, the API and the disagreement report. No consumer reads
   it. Deliverable: a list of every cell where the five systems disagree today.
2. **Display switches.** The rail colour and the sheet grade, once their owners agree, after a shadow count.
3. **Betting switches.** The slip and the decision engine selection, in a window with LOAD YES.
4. **Retire** each consumer's private rule once its switch has been on for 2 weeks with no revert.

## 6. Open points for owners

- **Live rail:** do greens gate any live order, or only colour? That decides whether rail is a betting change.
- **Decision engine:** the tournament's metric is CLV and the slip's is ROI. Under the one rule, CLV leads when both
  exist. Agree, or keep ROI for the slip?
- **Cheat sheets:** a section's cell is `sport|<section market mix>`. Is one row per section x sport enough, or do you
  want per-market rows?

# Pre-registration: M3-explore paper book + nightly cell tournament (2026-12-06)

Lane `syndicate-decision-engine` (decision-engine owner). **User decision 2026-12-06 21:50:59Z (Amyn, "yes to both")**
to the coordinator's (a) "Start M3 now as paper, independent of M2" and (b) "A nightly cell tournament ... with a
false-discovery control". Registered on `origin/main` BEFORE any M3-explore replay is run and before the tournament
reads any data. Nothing here places, sizes or changes an order; both are read-only paper/shadow instruments.

## A. M3-explore (M3X)

Everything is the registered M3 (`.syndicate/findings_2026-11-17_m3_paper_book.md`, "LIVE: the rule" through
"What the live half cannot test") **except the eligibility clause**, which no longer reads an `M2_VERDICT PASS` line:

- **Eligible strata:** every `<sport>|<family>|live|a<=60(outcome)` stratum M2 JUDGED on 11-24 for a sport the
  in-play recorder polls (NBA, NFL, NCAAF; NHL live stays excluded by Amendment 1), **minus `nba|totals|live|a<=60`**,
  the stratum M2's read found HARM on. The list is materialised from the 11-24 read's `learner_outcome.json` into
  `m3x_strata.txt` and its sha256 is recorded in the lane before the first replay. Pregame is not in M3X (the #738
  paper track P1/P2 covers pregame).
- **Model:** M2's fit exactly as frozen 11-24 (pinned `981ef14f6`, tau 0.5, applied weights); the fit-reproduction
  precondition stands. Never re-fit.
- **Slates:** the first M3X slate is **2026-11-25** (the first slate after the fit froze; every slate from it on is
  out of sample for that fit). Slates 11-25..(the day the backfill runs) are replayed in one pass from recorded
  inputs, then nightly. A slate whose recorder file, evidence rows or pinned-expert reproduction is missing places no
  bet and is counted by reason; it is never filled from anything else.
- **Arms, entry, price, fee, limits, truth (+300 s fee-net mark-out; outcome), the game-clustered z, the looks
  (L1 400/100 z 3.935; L2 800/200 z 2.783; L3 1,200/300 or 2027-01-31 z 2.272), CONTRADICTION, per-stratum HARM and
  NOT_A_VERDICT:** unchanged from M3. Counts only until a look is due.
- **Label:** every M3X result is EXPLORATORY: M2 failed, so a M3X PASS permits only a user decision on a fresh,
  separately registered confirmation (M4 is not reachable from M3X directly).

## B. Nightly cell tournament

**Purpose:** test many candidate rules across many cells at once, so winners surface in days, with false-discovery
control. It replaces nothing already registered (P1/P2, M3X, #162 and the PR #174 shadow all keep their own gates).

- **Inputs (read-only, fleet data root):** the decision-policy paper book (`decision_policy_paper/bets.jsonl` +
  `grades.json`), settled live orders (the execution ledger), and the opportunity population ledger
  (`reports/intelligence/opportunity_population/`) scored as hypothetical 1-unit bets at the venue's ask plus fee
  where a venue quote exists.
- **Cells:** sport x market family x phase (pregame / live) x venue x board-EV band ([2,3), [3,5), [5,8), >=8) x
  price-age bucket where recorded. Coarser parents (dropping one dimension at a time) are cells too.
- **Candidate rules (week 1 family, frozen in `cell_tournament_candidates_v1.json`, sha256 in the lane before the
  first run):** C0 Suggested-at-venue; P1 `ev_lb`; P2 `net_floor_719`; venue-net-EV >= 0; venue-net-EV >= 2; the
  PR #174 cell-CLV rule; the #162 consensus-lead guard (live); M3X A1 (live). New candidates enter only in a new
  versioned family file committed before the data it is scored on.
- **Metric:** pregame, the fee-net CLV against the sharp close per bet; live, the fee-net mark-out at +300 s where a
  recorded quote exists, else outcome ROI (labelled). Means are per bet with the standard error clustered by event.
- **Discovery:** each night, every (rule, cell) with >= 30 events in the DISCOVERY span (all slates up to 8 days
  before the run) gets a one-sided p for "beats" (mean > 0) and, separately, for "loses" (mean < 0).
  Benjamini-Hochberg at **q = 0.10** across all pairs of that night, each direction separately.
- **Confirmation (forward only):** a discovery survivor is frozen with the date it survived; only slates AFTER that
  date count toward it, never reused. CONFIRMED when, on those slates, >= 100 bets / >= 30 games and z >= 2.326 (beats)
  or z <= -2.326 (loses); else continue to >= 300 / >= 90 at |z| >= 1.96; dropped after 28 days without either.
- **What a result permits:** a confirmed BEATS (rule, cell) goes on a record-only shadow list; a confirmed LOSES cell
  goes on the list the PR #174 cell-CLV rule reads. **No money moves on any tournament result**: each cell needs a
  betting-change window and the user's LOAD YES. It never excludes a line or a market (2026-09-16 decision): it moves
  a cell's bar or proposes a shadow, cell by cell.
- **Output:** one nightly JSON + text scoreboard (discovery survivors, confirmation progress, confirmed list) under
  the data root's `reports/intelligence/cell_tournament/`, and a panel row in Owner Watch. Code default-off; it runs
  as a Windows-side read-only job at Idle priority (no fleet change, betting change: no).
- **First scoreboard:** by Tue 2026-12-08.

betting change: no

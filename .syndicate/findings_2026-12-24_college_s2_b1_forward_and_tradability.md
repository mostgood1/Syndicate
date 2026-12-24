# College live greens B1 and S2: forward recording check and S2 tradability (2026-12-24, ncaab-games owner)

Read-only, betting change no. No outcome of a flag first sighted on or after 12-22 was read for the verdicts. (One accident: the header of
`live_edge_accuracy.py`, run to test the pipeline on 12-22..12-23, prints an all-flags hit-minus-fair table. It is not the B1F or S2F cell and
is not used anywhere below.)

## 1. Is the forward data recorded on the laptop, and do the graders run there?
- **Ledgers present, nothing missing:** `ncaab_source` and `wncaab_source` `live_gameline_ledger_<date>.jsonl` exist for every day 12-08..12-23
  (12-24 has not started; no games yet). Rows per UTC hour for 12-22 and 12-23 are continuous through every game window: no empty hour between
  first and last row (NCAAB 12-22 17Z..07Z, 12-23 18Z..03Z; WNCAAB 12-22 16Z..02Z, 12-23 17Z..20Z).
- **Coverage against ESPN (all D1):** NCAAB 12-22 ledger 75 events of 87 ESPN games, 12-23 9 of 10; WNCAAB 12-22 25 of 37, 12-23 6 of 6. The
  missing games are most likely games no book lists (not checked: the odds feed is not queryable from here). Inside a game the longest gap
  between full-game quotes has median ~6 min (halftime/timeouts included), longest 16 min; 8 of 114 live events had a gap over 10 min.
- **Graders:** `live_edge_accuracy.py` -> `live_edge_context.py` -> `live_edge_prereg_1222.py` (B1F) and `live_edge_prereg_1222_spread.py` (S2F) run
  to completion on copies of the laptop's 12-22/12-23 ledgers plus ESPN finals (`--count-only`, 3 s of CPU). **Counts so far:** B1F 45 flags /
  20 games (floor 100); S2F 14 flags / 13 games from 21:00Z 12-22 (floor 100). Both are on pace to reach the floor by 01-04 only if holiday slates
  hold; a THIN verdict repeated weekly to 02-01 is a real possibility, especially B1F.
- **Open:** fleet ops' handoff lists "live edge daily" as NOT yet ported to the laptop, so no scheduled job produces these counts there. The 01-05
  grade is a one-shot run and needs no PC: copy the ledgers 12-22..01-04 for ncaab and wncaab, run the three scripts above (commands in this
  file's section 4). Owed: that run on 01-05, by this lane, unless someone schedules it first.
- The in-play recorder (`research/inplay_recorder`, separate from the ledger) has dated folders for 12-22 and 12-23 on the laptop; its older gaps
  (12-18, 12-19, 12-21) are PC-era and not part of B1F/S2F, which read only the ledger.

## 2. Could the S2 shown price have been bet? (ledger-only; 12-08..12-21; 1,518 first-sighting flags / 337 games; no outcomes)
Population: NCAAB full-game `spreads` rows, `edge_pp` >= 10 on the flagged side, quote age <= 30 s, game live, first sighting per (game, team, team
line). This is the raw gap, so looser than the registered S2 (served gap, ESPN-matched); script `scripts/ncaab_s2_tradability_ledger_read.py`.
1. **The "price" is a consensus, not a book's price.** `books_key` lists 7-14 books (betmgm, betrivers, bovada, caesars, draftkings, fanatics,
   fanduel, often kalshi/polymarket/mybookie). `market_fair_prob` is the no-vig consensus. The hit-minus-fair grade says the side wins more than
   the consensus says; it does not say any one book offered that price, or at what vig.
2. **The gap does not shrink with quote age** (mean raw gap 13.9 pp under 10 s, 13.4 at 10-20 s, 13.2 at 20-30 s). The near-zero result for
   under-10-s quotes (+0.7 pp over 28 games, owner's sign proof) is therefore about outcomes on a small sample, not a smaller gap: 260 of the 1,518
   flags are under 10 s, so there are enough to grade more precisely on 01-05 (recorded, not in the verdict).
3. **Persistence is poor.** The ledger takes a snapshot per event about every 60 s (median 60, p90 120). The flagged line is still listed in the
   first snapshot at or after +45 s in 52% of flags (gap there median 10.6 pp), at +90 s in 36% (8.6 pp), at +180 s in 31% (5.5 pp). So the
   earlier "spreads hold 45-180 s" is true only for the half that survive; for the other half the line moved or was dropped within about a
   minute. A bet placed 45 s or more after the flag has about a coin-flip chance the line exists, and the gap is smaller when it does.
4. **State-time oddity (not explained).** `live_state_as_of` is OLDER than `quote_updated_at` on every flag (median 99 s, p90 16 s, none
   positive). Read literally, the model's game state lags the book, which should make the flags worse, not better. It may be how the stamps are
   defined. Not chased.
5. **Cannot be settled from existing data.** The in-play recorder, which keeps raw per-book quotes with each book's `last_update`, records only
   nba, nhl and ncaaf; no per-book NCAAB or WNCAAB quotes exist. Probe: PR adds `ncaab` and `wncaab` to the recorder's `SPORTS` (opt-in, default
   `--sports` unchanged). Proposed run: 3 nights, `--sports ncaab --books-seconds 15 --regions us`, about 5,000 credits a night at most (3 markets x 1 region x
   ~1,700 in-play polls over 7 hours), then replay S2 flags at +15/30/45 s latency against the best single-book price with its own vig. NEEDS: Amyn's or fleet
   ops' yes to spend the credits and start a second recorder run on the laptop; not started.

## 3. Women's Q2/Q3 offset (due 01-05)
Nothing run. The previous owner settled that the offset is applied in Q3; the recent Q3 bias (about -3.45 vs fitted 2.2) goes into the 01-05 gate.

## 4. 01-05 one-shot commands (from a worktree at main, `~/venv/bin/python`, ledgers copied under ROOT/<sport>_source/data/live_gameline_ledger/)
    live_edge_accuracy.py --ledger-root ROOT --sports ncaab,wncaab --start 2026-12-22 --end 2027-01-04 --cache-dir CACHE --flags-out flags.jsonl
    live_edge_context.py --flags flags.jsonl --cache-dir CACHE --sports ncaab,wncaab --context-out ctx.jsonl
    live_edge_prereg_1222.py --context ctx.jsonl            (B1F)
    live_edge_prereg_1222_spread.py --context ctx.jsonl --ledger-root ROOT   (S2F)

## 5. The "state is older than the quote" oddity: explained, and it matters (12-24 ~10:30 AM CST)
- **Not a stamp quirk.** `live_state_as_of` is the sim lane's ESPN fetch time (`ncaab/live_resim.py` `resume_from_summary`, as_of = `state.built_at`); the lane ticks
  every 120 s (`SYNDICATE_NCAAB_LIVE_RESIM_INTERVAL_SECONDS`), so the state a row is priced on is a median 115 s old (p10 38, p90 256, all 117,305 priced
  live spreads rows 12-08..12-21). Flags are no fresher (median 121 s). The lane-age gate (600 s) and the college end-game gate already refuse the worst.
- **The S2 edge is concentrated in fresh states** (EXPLORATORY, post hoc, IN-SAMPLE: the same 359 flags / 175 games as the registered S2; outcomes of 12-08..12-21 only,
  none forward): state age < 120 s: +21.9 pp hit-minus-fair [+15.1, +29.5] on 172 flags / 105 games; 120 s or older: +7.6 [+0.1, +15.4] on 187 / 104
  (by 60 s bands: 0-60 +23.6, 60-120 +20.4, 120-180 +12.3, 180+ +3.2). The raw gap does NOT depend on state age (13.1-13.8 pp in every band): the model
  is just right less often when its state is old.
- **Registered before any forward outcome:** `scripts/live_edge_prereg_1224_spread_stateage.py` (2 tests): S2F flags split at 120 s, verdict on the fresh arm
  (S2 bar, floor 60 games), stale arm and the contrast recorded. Graded once on or after 2027-01-05 with the other forward reads. Counts so far
  (12-22 21Z..12-23): fresh 9 flags / 9 games, stale 5 / 5.
- **Why it could matter:** if it holds, the cheap lever is a display ceiling on state age for the S2/B1 greens (no betting path), and the costlier one is a faster
  ncaab re-sim tick, which costs CPU on a laptop with a 4 GB cap and is not proposed until the forward read.

# Syndicate TODO — closed items archive

Record of shipped work, split out of `docs/ai_context/todo.md` on 2026-07-26 to
keep the working list readable. **`todo.md` remains canonical for anything
outstanding** — start there, not here.

This file is a *record*. Any lesson from a closed item that should still change
what a future session does was deliberately **left in `todo.md`**, under
"Operational notes worth not rediscovering", so that it is read regardless of
whether anyone opens this file. If you find yourself needing to read this
archive to avoid repeating a mistake, that lesson was filed in the wrong place —
promote it back to `todo.md`.

**IDs are stable and never reused.** An ID appearing here is closed forever; new
work takes the next free number (see the counter at the top of `todo.md`).

---

### `#556` — **CLOSED 2026-12-03 (OVERTAKEN):** **Layer 2 NCAAF candidate generation is ALIVE: `rows=0` -> 32. Spread rows blocked by a shared-contract key collision, NOT fixed.** — lane `ncaaf-oddsapi-game-lines`, 2026-08-25, measured
- **CLOSED 2026-12-03 12:4x PM CST (OVERTAKEN: NCAAF spreads reach Layer 2 by the market-fair path) by owner lane `football-owner` (session 537a24f9; owner triage group C, one check).** Served `/api/board/layer2-shortlist?sport=ncaaf` 2026-12-03 ~18:4xZ: 190 NCAAF rows, of them `spreads` 19 and `totals` 13 (e.g. WF @ MIA 12-05, `ev_basis` market_fair, `fair_method` consensus). The `home.py` `_game_bet_candidates_from_game` Spread branch still gates on `*_puck_line` (`home.py:2888`), so that one path still emits no NCAAF Spread; the board no longer depends on it. Read-only; betting change no.

Production measured `GAME_CANDIDATES_EXIT sport=ncaaf rows=0` with
`game_candidate_inputs blocks={betting:0, gameMarkets:0,
game_market_recommendations:0, ...}`. The `betting` block `#552` added is one of
the four sources `_game_bet_candidates_from_game` reads, and it was the missing
one.

**Measured on the priced board: 32 candidates from 8 priced games** (Home ML,
Away ML, Over, Under), where the same cards with the `betting` block removed
yield **zero** — asserted both ways.

**NO `*_ev` EDGE IS EMITTED, DELIBERATELY.** The builder takes
`edge=betting.get("away_ml_ev")` etc. Computing an EV from a model measured at
15.775 MAE against the market's 12.212 would be a manufactured number, and
Layer 2 ranks on edge. The model PROBABILITY is carried instead — the same
treatment `#555` gives it on Layer 1. `layer2_shortlist.py` refuses such rows
downstream with `no_model_edge_pct` (`LAYER2_BOARD_HEALTH rows=14 edged=10` on
MLB shows edge-less rows DO reach the board), so these appear and cannot be
traded. That is the correct end state while picks are suppressed.

**THE SPREAD GAP IS A KEY COLLISION AND IS NOT MINE TO RESOLVE.**
`_game_bet_candidates_from_game` gates its Spread branch on
`betting["home_puck_line"]`/`["away_puck_line"]` — the MARKET line — while
reading `betting["home_spread"]` as the model's PROJECTED spread
(`home_spread_projected = _numeric_value(betting.get("home_spread"))`,
`home.py:2671`). But `publication_adapter._shared_markets` reads that SAME
`home_spread` as the MARKET spread, and that is what makes the cards board's
market block correct (verified: `markets.spread.home = -14.875`).

One key, two meanings, two consumers. Setting `*_puck_line` would produce Spread
rows whose `projected` is the market line wearing the model's label — the
2026-08-21 FORBIDDEN naming rule. Resolving it properly means splitting the
contract across every sport that emits `betting`, so the honest state is pinned
by test instead: no Spread candidate rather than a mislabelled one.

(`puck_line` is hockey vocabulary doing duty as the generic market-line key,
which is likely how the two meanings drifted together in the first place.)


### `#633` — **CLOSED 2026-12-03 (GOAL MET):** **NCAAF SEASON PROJECTIONS CANNOT REFRESH: the CFBD monthly quota is exhausted and the artifact is 5+ days stale** — lane `game-market-entry-roi-curve` (the owed reading from `ncaaf-no-orders`, taken rather than filed), 2026-09-01 — **OPEN**
- **CLOSED 2026-12-03 12:2x PM CST (GOAL MET / overtaken by the season) by owner lane `football-owner` (session 537a24f9; owner triage group C, one check: PREGAME_PROJECTION_JOIN with projected > 0 on a Saturday).** Fleet role log: `2026-11-28T05:36:42Z [layer2_shortlist] PREGAME_PROJECTION_JOIN sport=ncaaf considered=4493 projected=2210` (and 2,204 at 05:39Z, 1,452 at 05:46Z). Served `/ncaaf/api/cards` 2026-12-03 ~18:2xZ: week 14 (championship week), 9 of 9 cards `ncaaf_main` with a projection `total_mean`. The prescribed counting fix (`selected_date` scoping the counters) is on main in `attach_ncaaf_game_projections` (`ncaaf/game_projections.py:729-790`), called with `selected_date` from `board_enrichment.py:2058`. Read-only; betting change no.


> **BOTH HALVES OF THIS HEADLINE ARE FALSE AS OF 2026-09-03, and the item is
> kept with the correction beside it rather than deleted.**
> `[systems-engineer subagent, read-only; parent session 3492626c]`
>
> **THE QUOTA IS NOT EXHAUSTED.** `cfbd_quota_latch` expires at the MONTH ROLL
> (00:00 UTC on the 1st), so it cleared 2026-09-01. Production, independently
> corroborated: `[ppa] season=2025 source=api` on 09-01, 09-02 and 09-03, and
> **zero `cfbd_quota` log lines since the roll**.
>
> **THE PROJECTIONS ARE NOT STALE.** The generator ran three times since 09-02
> (`projections_written=51`, `=16`, `=51`), each with `artifact_published=True`,
> and `ncaaf_source/data/smartsim2_projections_2026_wk1.csv` carries
> `generated_at` timestamps from hours before kickoff.
>
> **WHAT THE 9.3% ACTUALLY WAS: A COUNTING BUG, NOT A PRODUCER FAILURE.**
> `_attach_projections_over_window` calls
> `attach_projections(grid, sport="ncaaf", selected_date=date_key)` on the SAME
> unfiltered shared grid once per date in a 7-day window, and
> `attach_ncaaf_game_projections` resets `considered = 0` and counts EVERY
> qualifying row in the whole grid rather than only rows whose own kickoff date
> matches that call. Summed across the 5 non-empty dates that inflates the
> denominator ~5x: **3,625 / 5 = 725, exactly the shared grid's size.**
> `rows_with_projection` is NOT similarly inflated -- a row can only match the
> one date equal to its own kickoff -- so the ratio collapses.
>
> Re-derived from a per-date-scoped source (`/api/board/book-grid`):
> **327 of 692 rows (~47%) carry a projection**, matching the model's own
> documented FBS-vs-FBS boundary (51/99 = 51.5%) almost exactly.
>
> **SECOND BUG, same function:** the merged `reason` is set from the first
> non-falsy value in date order and never overwritten unless the WHOLE window
> sums to zero. A trailing empty week-2 date (no CSV yet -- legitimate) leaves
> *"no NCAAF SmartSim2 projections for this date"* stamped on a window that
> mostly succeeded. That string is what made this item read as a producer gap.
>
> **Row-level attachment was never affected.** Verified on the served board for
> 2026-09-03: Rutgers/UMass, Wake Forest/Akron, Georgia Tech/Colorado and
> Illinois/UAB each carry a full SmartSim2 projection; the seven FBS-vs-FCS
> money games correctly carry none, with a stated reason. `model_edge_pct` stays
> `None` regardless, by separate already-shipped policy -- not this item.
>
> **PRESCRIBED FIX, NOT IMPLEMENTED:** thread `selected_date` into
> `attach_ncaaf_game_projections` and `continue` BEFORE any counter increment
> for rows whose own `commence_time` date != that call's date. Scope it to
> `syndicate/features/ncaaf/game_projections.py` and the `ncaaf` branch of
> `board_enrichment.py`, NOT the shared window wrapper, so NFL and soccer are
> untouched. Same class as `#513`. Land it as a ridealong on a routine deploy;
> nothing about tonight requires it.
>
> **THE SAME BUG INFLATES SOCCER**, whose window is 7 dates: `considered`
> 140,924 / 7 = 20,132 exactly, the merged `rows_by_league` sum. Ratios survive,
> absolute counts do not. See `log/2026-09-03.md`.


**THE READING `ncaaf-no-orders` WAS WAITING ON IS TAKEN, and it passes the lane's
test while revealing a different and larger problem.** Render logs API,
`srv-d91dpertqb8s73co8ls0` (refresh-worker), window 2026-08-30T20:20Z..09-01T00:21Z.

**First: the two mechanisms that lane shipped DO work.** Its pass condition was
*"a `[cfbd_backoff] ... status=429 ... sleeping=` line followed by a run that
COMPLETES, or `SEASON_PROJECTION_RELAUNCH_HELD` with `SEASON_PROJECTION_LAUNCHING`
falling to ~1/hour"*, and *"a quiet log is not a pass"*. The log is not quiet:

    [cfbd_backoff] GET /ppa/teams status=429 attempt=1/5 sleeping=0.4s slept_total=0.0s
    [cfbd_backoff] GET /ppa/teams status=429 attempt=2/5 sleeping=1.8s slept_total=0.4s
    [cfbd_backoff] GET /ppa/teams status=429 attempt=3/5 sleeping=1.5s slept_total=2.2s
    [cfbd_backoff] GET /ppa/teams status=429 attempt=4/5 sleeping=0.6s slept_total=3.7s

    SEASON_PROJECTION_LAUNCHING sport=ncaaf  07:33 08:33 09:33 10:50 11:51 12:52
      -> ~1 per hour, which is the second branch MET
    SEASON_PROJECTION_RELAUNCH_HELD sport=ncaaf artifact_stale_relaunched_recently
      -> firing continuously; 100 lines across the window

**Second, and this is the finding: the blocker is not the 429 rate limit, it is
the MONTHLY QUOTA.**

    syndicate.features.ncaaf.cfbd_quota_latch.QuotaExhausted:
      CFBD monthly quota exhausted; not issuing GET /ppa/teams
    [cfbd_quota] LATCHED_SKIP GET /ppa/teams clears_in_hours=1.7

The latch that `ncaaf-cfbd-quota-latch` (CLOSED) shipped is working exactly as
designed — it is refusing to spend a quota that is already gone. **The
consequence is that the NCAAF projection artifact cannot be rebuilt**, and its
age climbs monotonically across the window:

    age_seconds 428,209 (4.96 d) at 08-31T20:18Z   ->   443,140 (5.13 d) at 09-01T00:21Z

**WHAT IS NOT ESTABLISHED, and do not skip these.** Whether the quota is
exhausted by legitimate demand or by a retry storm predating the latch; what the
monthly allowance is and when it resets (`clears_in_hours=1.7` reads like a
rolling window, not a calendar month, and the two should not be conflated); and
whether `SEASON_PROJECTION_COMPLETE` is even the completion marker's name — it
returns **0 lines**, which is absence of that STRING and not evidence the run
never completes. The artifact age is the outcome measure; use it, not the marker.

**WHY IT IS NOT URGENT, stated so nobody sizes it wrong.** NCAAF serves **zero
orders** and will keep doing so regardless: `football/pick_gate.py` denies the
model claim on a measured 17-sigma out-of-sample loss, and
`portfolio_commit.py:267` refuses all 480 served rows for `no_model_edge_pct`
(0 of 480 carry one). **Stale projections are therefore costing DISPLAY accuracy
on the board, not money.** That is the reason to fix it calmly and the reason
not to spend CFBD quota fixing it in a hurry.


> **THE LAST LIVE HALF IS FIXED AND LANDED `353650c7` — DEPLOY PENDING (user: "deploy it with the next one"), 2026-09-09.**
> `[lane ncaaf-window-reason, session 2edf8b82]`
>
> **CFBD IS STILL NOT EXHAUSTED — re-checked before touching this, because it is
> the item's premise.** Zero `cfbd_quota` lines on refresh-worker since the 09-01
> month roll, and `[ppa] season=2025 source=api` succeeded 2026-09-10T02:26:09Z.
>
> **Bug 1 (`considered` counting every grid row on all seven passes) was verified
> ALREADY FIXED on main**, not assumed: `ncaaf/game_projections.py` filters on
> `commence_time` before `considered += 1`.
>
> **Bug 2 was only HALF fixed, and the live half was the common one.** The
> existing code replaced the merged `reason` only when the window produced
> NOTHING. The case this item actually describes is a window that MOSTLY
> SUCCEEDED with one trailing date that legitimately has no CSV yet; that date's
> reason is admitted by "first non-falsy wins" and nothing overwrote it.
>
> **Measured live 2026-09-10 02:41 CT, six days after the first half was recorded
> as fixed:**
>
>     PREGAME_PROJECTION_JOIN sport=ncaaf considered=590 projected=329
>       reason=no NCAAF SmartSim2 projections for this date
>
> **329 of 590 rows (55.8%) had a projection and the same line said there were
> none.** That contradiction is what made this item read as a producer outage and
> get filed under a headline both halves of which were later refuted.
>
> A reason is for a failure, so a window that produced rows now DROPS the field
> rather than rewording it — any string there reads as "this join did not work".
> The empty dates are named in `empty_window_dates` instead. 3 tests,
> mutation-checked; the zero-rows branch and the single-date case are both pinned.
>
> **REMAINING ON THIS ITEM: the deploy, then one reading** — `PREGAME_PROJECTION_JOIN
> sport=ncaaf` on a window with `projected > 0` must carry NO `reason`.


### `#671` — **CLOSED 2026-12-03 (GOAL MET):** **NFL per-game player stats never reach web, so every NFL prop answer has an empty recent-form layer** — FOUND 2026-09-17, lane `prop-evidence-parity`, NOT STARTED, no owner
- **CLOSED 2026-12-03 12:0x PM CST (GOAL MET) by owner lane `football-owner` (session 537a24f9; owner triage group C, one check).** Done-when reading: `scripts/prop_evidence_checklist.py --base-url http://127.0.0.1:10000 --sports nfl` -> `[production] nfl: PASS pregame_props=1233 answered=8/8 ... recent_form=100%`. The checker's overall FAIL was its own title map (two Ask table titles with no layer), not NFL data; the offline `recent_form=artifact_missing` is the local checkout. Read-only; betting change no.

- **Measured.** `nfl_source/fantasy/nfl_fantasy_usage_*.json` IS allowlisted in `HOT_ARTIFACT_PATTERNS`, and the production export listing returns **0 files**; `nfl_source/tracking/nflverse/` on web holds only `injuries_2026.csv`, `roster_2026.csv`, `schedules_games.csv` — no pbp, no player_stats. So over the 40 real NFL board prop rows sampled 2026-09-17, `recent_form` is `artifact_missing` on 40/40, while the other six layers fill.
- **Why it matters.** Recent form plus the hit rate against the row's own line is the layer a human checks first. NFL is the only sport with a live slate that cannot show it.
- **The fix is one worker run, not new code.** `scripts/build_nfl_fantasy_usage.py --seasons 2025,2026` produces the file (`fantasy_usage.py:680-706` writes per-game targets, receptions, rec/air yards, carries, rush/pass yards, red-zone and goal-line use). Verified locally: with that file readable, NFL `recent_form` goes 40/40 filled. It needs play-by-play on the worker's disk and it has no publish call today — both are the work.
- **Done when** a production NFL prop Ask shows a last-N table with a hit rate, and `scripts/prop_evidence_checklist.py --base-url ... --sports nfl` reports `recent_form` filled > 0.

- **ROOT CAUSE, found in the code 2026-09-17 ~22:0xZ (lane `nfl-usage-publish`), and it is NOT what this item assumed.** I filed this as "nothing publishes it". `usage_artifact_path()` called `default_nfl_source_root()`, a READ selector that picks a root by probing for `upcoming_recs_*.csv` — a file the repo mirror ships and the mounted disk does not. On refresh-worker it therefore resolved to `/opt/render/project/src/data/nfl_source`, the EPHEMERAL CHECKOUT. So the artifact was erased by every deploy, rebuilt on every run (the "only when absent" check read the same doomed path), and **could never be published at all**, because `publish_hot_artifact` addresses files relative to `SYNDICATE_DATA_ROOT`. `#389` fixed this for the SmartSim2 writers and `#441` for the pbp READ path; this family was left behind.
- **FIX LANDED `e2104fcd`, NOT YET RUN IN PRODUCTION.** Write path moved to `nfl_artifact_output_root()`; `existing_usage_artifact_path()` resolves reads per file across the real candidate roots; the builder publishes what it BUILDS and what it KEEPS (the steady state is "already built", so a build-only publisher would have changed nothing); `_prepare_inputs` now builds the CURRENT season too, rebuilding when the pbp file is newer than the artifact. 8 tests, including the `#389` trap reproduced.
- **Owed reading:** the fantasy autorun is DAILY and last ran 2026-09-17T21:31:49Z, so the first run carrying this fix is ~21:30Z on 09-18. Then: `nfl_fantasy_usage_2026.json` present in the export listing, and `scripts/prop_evidence_checklist.py --base-url <web> --sports nfl` showing `recent_form` filled > 0 (it is 0 of 5 today).


### `#646` — **CLOSED 2026-12-03 (GOAL MET):** **NFL SERVED THE GENERIC BOARD PARTIALS WHILE NCAAF SERVED THE FOOTBALL ONES — one string, three surfaces** — lane `nfl-ncaaf-ui-parity`, 2026-09-07 — **FIXED AND LANDED; DEPLOY + SERVED-PAYLOAD READING OWED**
- **CLOSED 2026-12-03 12:0x PM CST (GOAL MET) by owner lane `football-owner` (session 537a24f9; the owner's 11-29 triage group C, user "Yes, close them" for A/B with C owed one check each; user 12-03 "when idle, pick the next optimization or useful new item and start on it").** Served-payload reading on the fleet (`http://127.0.0.1:10000`, 2026-12-03 ~17:55Z): `/nfl/api/cards` week 13 card_variant `nfl_main` 14/14 with `shared_predictions.probabilities.home_cover`/`total_over` on 14/14; week 12 `nfl_main` 16/16 with status `Final` 15 + `Final/OT` 1 (the ESPN status stamp, not "Week N"); `/nfl/cards` page carries 58 `<img>` tags. Read-only; betting change no.

`shared/_game_card.html` and `shared/_scoreboard_strip.html` branch on
`card_variant` and NOTHING else. NFL emitted `shared_default` from all three of
its card builders, so both dispatchers fell through to their GENERIC branch —
on a payload that already carried crests, a real book spread (`-3.5`), a real
total (`44.5`) and a full projection.

Measured on production (web `81213a32`) 2026-09-07, the two served pages side
by side in a browser:

    surface                        NCAAF                    NFL
    card_variant                   ncaaf_main x51           shared_default x16
    compact card height            181px, UNIFORM x51       643-1085px, SIXTEEN
                                                            distinct heights on
                                                            16 cards
    crest <img> in the strip       102                      0
    shared_predictions home_cover  51/51                    0/16
    shared_predictions total_over  51/51                    0/16
    kickoff / venue on the card    51/51                    no such key
    ESPN status when started       "Final" / "14:40 - 3rd"  never written
    live-lens row eyebrow          "Q2 · 7:31" / "Final"    "Week 1" x16

A uniform height is direct evidence nothing wraps; sixteen distinct heights on
sixteen cards is direct evidence each card was sized by a different-length
paragraph of prose.

**NFL's live/final read 0 because 2026 week 1 had not kicked off**, so the
missing ESPN-status stamp was LATENT rather than visible — a live NFL card
would have rendered its eyebrow as "Week 1" while the clock ran.

**Why every test stayed green:** no test asked which PARTIAL a variant reaches.
`card_variant` is a plain string and the branch that reads it lives in a
template. `tests/test_nfl_ncaaf_ui_parity.py` now pins the whole CHAIN —
producer emits the variant → dispatcher routes it → partial reads the key the
producer sets — because a test on any ONE of those three passes while the chain
is broken.

Landed: `shared/football_cards.py` (NCAAF **delegates** to it, so two sports
cannot become two copies); `nfl_main` from all three builders; both dispatchers
routing the two football variants to one branch; sport-generic partials; an
`nfl_card` block with kickoff+venue from `schedule_2026.csv`, cover/over
probabilities and model-against-market tiles; a Team Context panel from
`nfl/game_context.py` (real, production-available, never read by a board
before); `status` stamped on started games; live-lens phase counts; and
`show_matchup_context` on `/nfl/game/<id>`, without which that panel was
shipped to the browser and unreachable.

**OWED, and it needs a deploy of web + refresh-worker** (no `render.yaml`, so
no `blueprint_sync`): on the served `/nfl/api/cards`, `card_variant ==
"nfl_main"` on every game and `shared_predictions.probabilities.home_cover`
non-null **as n/N, never as a boolean**. The after-numbers recorded in
`state_football.md [nfl-ncaaf-ui-parity]` are substrate `checkout` — evidence
about the CODE, and they say nothing about what production serves.


### `#743` — **CLOSED 2026-12-03 (GOAL MET): SGP `p_joint` CALIBRATION (from E4 `#740` c-ledger): NOT SHOWN miscalibrated — pooled +1.7 pts [-3.1, +6.4] on 971 clean tickets / 139 games. The lead's 3-6 pt over-prediction was mostly the GRADER: a ticket with an unresolved leg can be LOST but never WON (+2.4 pts [+1.3, +3.5] pooled, +4.3 [+2.6, +6.3] NHL), and 34% of NHL sheet-row SGP legs never grade (no `player_id`). Fix the calibration read + leg grading; keep `p_joint` as built** — 2026-10-27, lane `sgp-pjoint-calibration`, session 138eb1d7 (side session of local_668211d5); `.syndicate/findings_2026-10-27_sgp_pjoint_calibration.md`
- **CLOSED 2026-12-03 10:05 AM CST (GOAL MET) by owner lane `syndicate-decision-engine` (session e32fef1a).** Every part is shipped or read:
  - (a) calibrate on fully resolved tickets, and (b) id-less correlation legs graded by name and own team (`84967f75`): on the fleet since 2026-10-27 16:16:15Z, measured on the 10-28 nightly line;
  - (d) the V-initial name key (`f2062fb3`) and (e) the NHL pool team match (`c1a2fb4a`): both are ancestors of fleet HEAD `190ab973f`, read 2026-12-03 10:04 AM CST, and every role has restarted many times since;
  - (c) the registered forward read, 2026-12-02 (`899c34b06`): NOT SHOWN in every gated cell, `gap_is_real` FALSE, so `p_joint` stays as built.
  - **Left open, not owed:** NBA (+7.5 [-0.7, +15.6]) and NFL (+6.2 [-0.6, +13.1]) lean high, unproven. Settling that would be a new pre-registered test on tickets after 11-15, so a new item. Nothing changed on the fleet; betting change no.
- **STATUS 2026-12-02 1:16 PM CST: (c) the registered forward read is DONE, read late (the 11-24 run recorded nothing; re-armed on Amyn's "yes to all", run by owner lane `syndicate-decision-engine`, session 3ad51ed8). NOT SHOWN in every gated cell, `gap_is_real` FALSE:** FREEZE 11-15 (trigger branch; NFL bound); pooled +1.4 [-1.3, +4.1] on 3,014 tickets / 284 games, NHL -1.1 [-4.2, +2.0] on 2,024 / 141, NBA +7.5 [-0.7, +15.6] on 517 / 99, NFL +6.2 [-0.6, +13.1] on 442 / 40; Holm smallest 0.29. Keep `p_joint` as built. The censoring term fell to +0.7 pooled (was +2.4) with (a)+(b) on the fleet. (a), (b), (d) and (e) are done and (d) is on the fleet (fleet `190ab973f` contains `f2062fb3`), so **#743 can close**. Lead, not owed: NBA and NFL lean over (NFL in the legs, g_m +4.1 [+0.3, +7.9]); it would need a new pre-registration on tickets after 11-15. `.syndicate/findings_2026-11-24_sgp_pjoint_forward_read.md`.
- **STATUS 2026-10-28 9:48 AM CT (14:48Z): (e) NHL hit-rate pool team match -- on main `c1a2fb4a`, NOT on the fleet; changes 0 legs on 12 days of history** -- lane `nhl-hitrate-pool-team-match` (session a6134f5b), CLOSED.
  - **The defect:** `sgp_pool.GameLog.resolve` compared raw team strings, and the NHL log spells one club several ways ('MIN' / 'Minnesota Wild'; 'St. Louis Blues' where the board writes 'St Louis Blues'). So 90 in-lineup player-days in 12 days were never evaluated for the pool.
  - **The fix:**
    - match by club (`canonical_team`; an exact match still counts);
    - among 2+ same-key hits, only players with a game in the log's latest season count;
    - every pool leg carries the board's team string, because tickets tell teammate from opponent by string.
  - **Pre-registered, and the first build was FALSIFIED** (`9bf4c00f`): Jaccob Slavin stopped resolving on 6 day-games. A past-season namesake ('CAR', 2 games, the last 2026-04-11) now tied him. The season filter is amendment A1 (`626867c6`), registered before re-measuring.
  - **Measured with A1** (10-28 read-only fleet snapshot, 12 sheet days, raw vs A1, both on the post-(d) key):
    - 90 player-days newly resolved; 0 lost; 0 pid changed (2,721 same); `no_game_log` 340 -> 53;
    - 22 multi-hit cases: the season filter resolves 6 (Slavin); 16 still refuse (Pettersson, Johansson: both active);
    - **pool 173 = 173 legs, tickets 23 = 23.** The newly resolved players' 865 extra rungs fail the gates, 833 of them the market gate. So the fix widens what is EVALUATED, and no leg or ticket in this history changes;
    - 0 kept-leg changes; 0 legs with a non-board team; 0 relation disagreements over 896 pairs.
  - Tests: `tests/test_nhl_sgp_pool_team_match.py`, 7. 4 of them fail on the raw-string resolve. 140 passed across the NHL SGP, leg-grading and cheat-sheet suites.
  - **Fleet:** rides the same user-decided fleet ff as (d) (a SHA at or after `c1a2fb4a`, then a full down/up).
- **STATUS 2026-10-28 8:51 AM CT (13:51Z): (d) FIXED on main `f2062fb3`, NOT on the fleet; (c) SCHEDULED** -- lane `nhl-v-initial-name-key` (session a6134f5b, side session of local_898e5510), CLOSED.
  - **(d)** `prop_evidence.common.name_key_loose` no longer drops the FIRST token as a suffix, so `initial_key("V. Trocheck")` == `"v trocheck"`. Real suffixes after the first token still drop ("Kenneth Walker III", "Some Name V"). Tests: `tests/test_name_key_leading_initial.py`, 18 pass, and 6 fail on the old code, `GameLog.resolve` included. 316 passed across the callers' suites.
  - **Measured on a read-only fleet snapshot** (10-28 8:36-8:39 AM CT, fleet `84967f75`), old key vs new. Scratch: `C:\tmp\nhlvkey\` (`snap_manifest.txt`, `measure.py` / `measure2.py` and their `.json`).
    - **Scratch DELETED `[2026-11-17, C: disk cleanup, user request; lane c-drive-cleanup-record]`:** `C:\tmp\nhlvkey\` is gone. The numbers here stand as recorded; a re-measure needs a new fleet snapshot.
    - Key map over 11,548 distinct names (NHL log / rates / lineups / alt ladders, every sport's cheatsheets): **36 changed, and all 36 lead with a suffix token.** Every one is a `V.` NHL name. 0 `names_match` partner changes.
    - NHL game log: 25 V-initial players rekeyed, 0 other players. Lineup V names that resolve to the log: 13 -> 32 of 47.
    - SGP ledger replay, tickets <= 10-27; the old-key replay equals the graded file on disk exactly:
      - unique pending NHL legs **15 -> 7**, and all 8 resolved are V-initial;
      - 0 actuals changed or lost; 7 new actuals equal the sheet's own graded value, 0 mismatch;
      - tickets pending 9 -> 3 (+5 won, +1 lost);
      - `SGP_PAPER` NHL 22.77% vs 22.12% (908 settled, 34 with an unresolved leg) -> **22.87% vs 21.99%** (914, 22).
    - Hit-rate pool (`sgp_pool.legs_by_game`, 12 sheet days): legs 167 -> 173. All 6 added are V players; 0 removed.
  - **Fleet:** a user decision, under the deploy locks: a fleet ff to a SHA at or after `f2062fb3`, then a full down/up. Not done.
  - **Still pending after (d):** 7 NHL legs (Cagnoni, Zacha, Foerster, Bolduc, Malkin x2, Hall).
  - **(c) SCHEDULED:** one-time task `sgp-pjoint-forward-read-1124`, 2026-11-24 9:40 AM CT. It computes the §8 trigger date from the graded file and freezes the window there, so "whichever comes first" holds.
    - Clean games since 10-27, read 10-28: NHL 11, NBA 4, NFL 0. NFL adds about 12 a week, so the trigger should land near 11-15/16.
    - The read runs the script unchanged except FREEZE / SEEN_LAST, in a scratch copy, on a snapshot filtered to tickets >= 10-27. Rehearsed on the 10-27 snapshot: it reproduced every primary line.
  - **New lead, not fixed (outside this lane):** `sgp_pool.GameLog.resolve` compares RAW team strings; `leg_player_id` already canonicalises.
    - On the snapshot, 90 in-lineup player-days over 12 days missed the hit-rate pool on team spelling alone, e.g. "St Louis Blues" vs "St. Louis Blues".
    - 219 of 1,038 log players carry an abbreviated latest team ("MIN", "NYR").
- **STATUS 2026-10-28 12:08 AM CT (05:08Z): (a) + (b) DEPLOYED and MEASURED on the first nightly reconcile** (NHL 22.5% vs 22.0% on 853 resolved; was 19.4% vs 22.1%). Lane `sgp-leg-grading` CLOSED. **Still open:** (c) the forward read (>= 30 new clean games each in NHL / NBA / NFL, or 2026-11-24) and (d) the V-initial lead. Nobody holds either.
- **STATUS 2026-10-27 9:55 AM CT (14:55Z): (a) and (b) are BUILT and on main, NOT on the fleet** (`84967f75`, lane `sgp-leg-grading`, user: "proceed next action").
  - **What changed:**
    - `grade_sgp_paper.summarize` calibrates on resolved parlays only and adds `unresolved_leg`.
    - `nhl` / `nfl` `sgp_pool.leg_actuals` resolve an id-less leg by name and its own team. Ambiguous names stay pending. NFL anytime TD reads rush + receiving TDs.
  - **Read-only replay on the fleet ledgers (<= 10-26):**
    - pending legs NHL 493 -> 32 and NFL 46 -> 6;
    - right-player check: 1,265 / 1,265 NHL and 246 / 246 NFL id-less legs match the value the sheet graded itself;
    - `SGP_PAPER` NHL 19.4% vs 22.1% -> **22.3% vs 22.0%** (799 tickets);
    - NFL 29.4% vs 34.5% -> 30.1% vs 32.8%.
  - **DECIDED 2026-10-27 ~10:45 AM CT** (user, verbatim): "Don't ff the fleet yourself. Let the fix ride the next fleet ff (the one that ships 06378fa9), then do the one-off leg-actuals backfill to 10-16 and read the next nightly SGP_PAPER."
    - **The premise moved before the decision arrived.** The `06378fa9` ff ran at 14:59:41Z, two minutes after `84967f75` landed. It stopped at `06378fa9`, by the own-SHA rule, so the fix did NOT ride it. The fleet is at `06378fa9`.
    - **So the fix rides the NEXT fleet ff to any SHA at or after `84967f75`.** From `06378fa9`, that ff adds only `84967f75` plus the read-only `149936fe`.
    - **To the next fleet-ff shipper:** this lane consents to `84967f75` riding along. It touches the nightly reconcile's SGP grading only, and no service loads it.
  - **Backfill, ready and user-approved:** `C:\tmp\sgpcal\backfill_apply.sh` runs the reconcile's own `refresh_leg_actuals` back to 10-16, with the fleet's code.
    - **Script DELETED `[2026-11-17, C: disk cleanup, user request; lane c-drive-cleanup-record]`:** `C:\tmp\sgpcal\` is gone. Nothing is owed from it: the backfill ran 2026-10-27 (below). The 11-24 forward read (`sgp-pjoint-forward-read-1124`) builds its own `C:\tmp\sgpfwd\` and reads nothing from `sgpcal`.
    - It REFUSES unless fleet HEAD contains `84967f75` and no reconcile is running.
    - Dry run, writes intercepted: 15 reconciled files gain leg actuals and none loses a key. Six of them lie outside the nightly 7-day window (NHL 10-16..10-19, NFL 10-18 / 10-19).
  - **Then:** read the next nightly `SGP_PAPER`.
  - **DEPLOYED 2026-10-27 11:16 AM CT (16:16:15Z).** The user then said: "Go ahead: ff the fleet to 84967f75 yourself under the deploy locks (claim + preflight), no restart, then run the backfill and read tonight's SGP_PAPER." See deploys.md 16:16:15Z.
    - Fleet ff `06378fa9` -> `84967f75`, no restart; claim on web, preflight CLEAR 16:15:24Z.
    - Backfill done: 15 files, keys added only.
    - Verified by a read-only regrade with the fleet's code: NHL pending legs 493 -> 32, NFL 46 -> 6, `summarize` NHL 22.3% vs 22.0%.
    - **MEASURED 2026-10-28 04:50Z (11:50 PM CT reconcile), the first nightly line from the fix** (deploys.md 2026-10-28 05:08Z): NHL **22.5% vs 22.0% predicted** (888 won/lost, 35 left out for an unresolved leg -> 853 resolved, 76 games; gap +0.5, SE 2.0); NFL 30.1% vs 32.8% (195 - 2 = 193, 25 games; gap -2.8, SE 4.1); NBA 40.5% vs 45.3% (277 - 15 = 262, 39 games; gap -4.8, SE 6.2); MLB 43.3% vs 46.6% (30); WNBA 36.8% vs 46.9% (38). Before, the last pre-fix line (12:45Z 10-27) read NHL 19.4% vs 22.1% on 666 with 150 pending; NFL 29.4% vs 34.5% on 180 with 17 pending; NBA 39.6% vs 45.2% on 268. Lane `sgp-leg-grading` CLOSED, GOAL MET.
  - **(d) LEAD, not fixed (shared helper, outside this lane):** `prop_evidence.common.initial_key("V. Trocheck")` returns `"trocheck"`, because `name_key_loose` drops a "v" token as a roman-numeral suffix.
    - So every NHL player with a V first initial never matches the NHL game log, in the hit-rate pool as well.
    - It accounts for 5 of the 8 NHL legs that still do not resolve.
- **Pre-registered** `1e7793e3` before any outcome join; A1 `cfee6f28` with the code before the run. Code: `scripts/sgp_pjoint_calibration.py` with 13 hermetic tests. Read-only snapshot of the fleet ledgers (graded 13:09Z 10-27, tickets dated <= 10-26).
- **Primary result.** The test is calibration-in-the-large = mean `p_joint` - realised, game-clustered, Holm over {pooled, NHL, NBA, NFL}, on CLEAN tickets (every leg won or lost):
  - pooled +1.7 [-3.1, +6.4], MDE80 6.8;
  - NHL -1.6 [-7.1, +4.0] (482 / 65);
  - NBA +4.8 [-7.2, +16.9] (262 / 39);
  - NFL +3.6 [-5.5, +12.7] (160 / 24);
  - every Holm p = 1.0;
  - slope pooled 0.92 [0.66, 1.18].
- **Where the lead came from.** As-graded pooled +4.0 [+0.0, +8.1], which reproduces E4's table. 488 of the 493 pending NHL legs are correlation-family legs with no `player_id`, which `leg_actuals` cannot grade, and they date back to 10-17. Post hoc, the "book rule" (drop unresolved legs, re-price the resolved sub-ticket) gives pooled +2.0 [-2.2, +6.2] over 1,290 tickets.
- **Components (descriptive; nothing rejected, so no attribution):**
  - **Leg marginals are calibrated:** `p_market` - realised = -0.4 pts [-2.4, +1.7] over 1,703 legs; the de-vig slope is about 1.
  - **The k=40 nudge is not worse than the market:** leg log loss -0.0039 [-0.0071, -0.0007].
  - **The copula beats independence on pairs:** `D_K` -0.0061 [-0.0102, -0.0020], same-player -0.070, with no excess co-occurrence.
  - **The 18.5% haircut never enters `p_joint`.** A test shows `pair_legs` is identical at discounts 0, 0.185 and 0.5.
- **OWED (owner: lane `cheat-sheets`, session 9e18a0e7; this lane edited none of its files). Each change is per ticket or per leg:**
  - **(a)** `scripts/grade_sgp_paper.py` `summarize`: calibrate only on tickets whose every leg resolved, or by the book rule. Keep `cheat_sheets.sgp_results`' WON / LOST / VOID status for the record and P&L.
  - **(b)** Carry the game-log `player_id` on correlation-family legs (`nfl/sgp.py` `_leg` / `rung_leg`, `nhl/sgp.py` `_leg`), so `leg_actuals` can grade them.
  - **(c)** The registered forward read (prereg §8): same script, tickets >= 10-27, at >= 30 new clean games each in NHL / NBA / NFL, or on 2026-11-24. Watch NBA: its nudge adds +4.7 pts per ticket, its MDE80 is 17, and 10-26 read 26% vs 46% on 42 tickets.
- **(a) is on the fleet since 2026-10-27 16:16:15Z.** The nightly `SGP_PAPER` line from 2026-10-28 04:50Z on calibrates on resolved parlays only; `unresolved_leg` counts the rest. Lines before that are biased toward over-prediction by about +2 pts pooled and +4 in NHL.

### `#823` — **CLOSED 2026-12-02 (criterion (c) RETIRED by the user; every freshness test MET): NFL IN-PLAY GAME CARDS DROP OFF THE GAMES RAIL ABOUT HALF THE TIME: quarter/half lines are fetched every 600 s (`segment_odds_fetch.DEFAULT_LIVE_INTERVAL_SECONDS`, `:324`, the October credit cut) while the in-play overlay keeps only rows seen within 300 s (`book_grid_artifact.py:917`), and each overlay build replaces the last. MNF 11-16: 67 of 136 NFL overlay builds and 100 of 191 minutes (52%) had no fresh quarter/half row; those builds made 0-6 game cards vs 13-30. DECISION OWED (user).** `[2026-11-17, lane nfl-rail-segment-cadence, diagnose only]`
- **CLOSED 2026-12-02 1:15 PM CST by football-owner** (user "yes to all" 12-02 1:13 PM CST, answering the coordinator's list item 3 "Close football #823 with its quarter-quote check retired?"). Criterion (c) measured the books pulling Q4/2H prices near the end (11-30 check), not our capture; A (every lines run) stays loaded since 11-17. The NCAAF version of the same gate (600 s) was never measured; it is not carried as an item.
- **READ 2026-11-29 10:34 PM CST, SNF LV @ CLE (lane `football-owner`, deploys.md 2026-11-30 04:34Z, pre-registration `90d75bddb`): NOT MET as pre-registered, on criterion (c) alone, by 48 s; every freshness test MET.** Gaps > 300 s 0 of 144 (p50 68 s); wall time without a fresh quarter/half row 5% (9.6 of 182.3 min; MNF 11-16 under the gate 52%); rail 0 of 177 live polls empty. (c): the last quarter/half instant (04:11:40Z, the two-minute warning of a 3-point game) was 10 min 48 s before the first final poll, against a 10 min bar, at 60 s poll resolution. Second reading in a row decided by (c) alone. **Owed: the user's call** -- close the reading on MET-1..3 with (c) retired, or take a third reading with (c) replaced.
- **CHECKED 2026-11-30 9:55 AM CST (user "Yes, check it"; deploys.md 2026-11-30 15:55Z): criterion (c) measures the books, not our capture.** After the last quarter/half instant (04:11:40Z), NFL lines runs kept going every 1-2.5 min to 04:27Z, and full-game rows from 24 books kept changing to 04:21:55Z. The only three books pricing Q4 / 2H in the fourth quarter stopped one at a time: BetRivers at Q4 6:42, DraftKings at 6:28, FanDuel 2H at 3:55 and Q4 at 2:06. TNF 11-19 the same (BetRivers, FanDuel, DraftKings + Fanatics, staggered 03:50-04:00Z). **Still owed: the user's call** on closing with (c) retired.
- **TNF READING 2026-11-19 10:48 PM CST: NOT MET** -- gaps p50 117 s (0 of 88 over 300 s); builds without fresh quarter/half 4 of 144, 17% of wall time in the pre-registered 01:15-04:40Z window (2% to the 04:08Z final; MNF under the gate 52%); rail 0 of 30 polls with 0 NFL game rows, quarter/half on 30 of 30; ~590 segment credits per live game-hour (lower bound, est. ~430); missed only "capture stopped before 04:05Z": last quarter/half instant 04:00:14Z, game final 04:07:48Z (HOU 26-3), so the 04:05Z bar sat 2 min before the real end; deploys.md 04:48:22Z.
- **DECISION 2026-11-17 9:5x AM CST: A** (user "A: every lines run"). ON MAIN `c70674e3b` (lane `nfl-live-segment-every-run`): `DEFAULT_LIVE_INTERVAL_SECONDS` drops `"nfl": 600`, so NFL live quarter/half lines are bought on every lines run; `SYNDICATE_NFL_SEGMENT_LIVE_INTERVAL_SECONDS=600` restores the gate; NCAAF unchanged. No fleet layer sets the key (local_production.env, render_env, render.yaml and the running live-odds-worker's environ all checked). 76 tests pass; the reachability test fails under the old default. **NOT LOADED.** It takes effect at the next fleet ff (the fetch is a fresh subprocess, no restart) and only while an NFL game is live: next is TNF Thu 11-19 7:15 PM CST. **Betting change: no** -- NFL quarter/half lines have no live order path (Kalshi KXNFL1Q/1H/2Q are unregistered, so `kalshi_catalogue.segment_for_series` refuses them; on MNF the venue join matched only full-game NFL series); display, overlay and quote capture only. Owed after the load, on TNF: quarter/half capture gaps < 300 s, share of NFL overlay builds with fresh quarter/half rows (MNF 69 of 136), rail polls serving NFL game rows, NFL segment credits per live game-hour (est. ~+430).
- **LOADED 2026-11-17 17:25:58Z** (riding `nba-grid-check-after-build`'s ff to `3d3c0a426`; verified 17:32:25Z: the fleet's live_interval_seconds nfl 0, ncaaf 600; deploys.md 17:32:25Z, betting change: no). **Reading owed on TNF 11-19**, the same night: `C:\tmp\nflrail817\nfl_seg_reading.py 2026-11-19 2026-11-20T01:15 2026-11-20T04:30`. Expect quarter/half gaps at the lines-run cadence and NFL overlay builds without fresh quarter/half rows near 0 (MNF baseline 67 of 136, 52%).
- **TNF READING SCHEDULED 2026-11-17 12:47 PM CST** (user "Yes, schedule it"): one-time tasks `nfl-823-tnf-rail-poll-1119` (9:15 PM CST 11-19, rail polls) and `nfl-823-tnf-segment-reading-1119` (10:45 PM CST: the reading, the ledger record, and the lane closed if MET), both bypassPermissions. Pre-registered MET: gaps > 300 s at most 10%, in-play wall time without a fresh quarter/half row at most 10% (MNF 52%), at most 1 empty rail poll.
- **Findings:** `.syndicate/findings_2026-11-17_nfl_rail_segment_cadence.md` (mechanism file:line, the 18 capture instants 610-660 s apart, per-build reconstruction, the four builds whose game-card state is known all match, an instrument note on the capped `odds_refresh.stderr.txt`).
- **Options (none applied):** A = NFL live quarter/half on every lines run (undoes the credit cut; ~2.8k/h measured with the gate vs ~8.6k/h estimated without on a Sunday, linear in live games); B = A only when <= 2 NFL games are live (primetime), 600 s otherwise; C = per-segment overlay age limit ~700 s (no credits, shows up-to-11-min-old quarter prices as in-play); D = leave it. A, B and C change which in-play prices exist, so classify them with `betting_change.py` if NFL segment lines are bet live.
- **Same gate on NCAAF** (`DEFAULT_LIVE_INTERVAL_SECONDS["ncaaf"] = 600`): expected to flicker on college Saturdays, not measured. NFL props show the smaller version on the Layer 2 board (fetched only by `--mode full` runs, ~18 MNF builds held few or no props), not the rail.

### `#674` — **CLOSED 2026-12-02 (GOAL MET): NHL `raw/player_game_stats.csv` has no scheduled producer, and the season starts 2026-09-19** — FOUND 2026-09-17, lane `prop-evidence-parity`, NOT STARTED, no owner
- **CLOSED 2026-12-02 8:15 AM CST (GOAL MET), lane `nhl-owner` (session db579b68).** The writer was built 2026-09-18 (`0bbdbcf2c`): `syndicate/features/nhl/boxscore_log.py`, called once per NHL refresh from `scripts/refresh_nhl_oddsapi.py` inside refresh-worker's queued refresh job. The item was never closed. Reading (read-only, the fleet disk): `nhl_source/source_artifacts/data/raw/player_game_stats.csv` was rewritten 2026-12-02 00:05 CST, 2,480,882 B, 543 games; its newest rows are the 12-01 evening games (`date` `2026-12-02T03:00:00Z`), within a day of today's slate, which is this item's "Done when".

- **Measured.** The file is on web (202,067 B, modified 2026-06-19) and covers 2026-05-01..06-15 — playoffs only. Its only writer is the vendor CLI `collect_player_game_stats` (`vendor/nhl_betting_repo/nhl_betting/data/collect.py:165`), and no caller exists in `scripts/`, `.github/` or `render.yaml`.
- **Consequence.** NHL prop evidence fills recent form from last season today; once games start it is stale-by-design, and the staleness row will say so on every answer.
- **Also.** A blank `shots` cell means zero (the vendor parser's `or` chain, `collect.py:114`): 411 of 1,476 skater rows are blank and no row holds `0.0`.
- **Done when** a scheduled job refreshes that file for the 2026-27 season and the NHL recent-form table's newest game is within days of the slate.

### `#864` — **CLOSED 2026-12-02 (GOAL MET): NFL MADE ESPN CALLS INSIDE WEB REQUESTS (40 `nfl_espn_game_state_fetch` + 35 `nfl_espn_player_box_fetch` lines on 11-27, 00:00Z-16:39Z), which stall in DNS whenever the host's network is down. FIX LOADED on web 11-27 18:55:05Z (`a99dc4492`, BC-076, not a betting change): web reads the workers' record or a final-week / final-event disk archive and never fetches. MET at the load; the per-day reading is owed** `[2026-11-27, lane nfl-request-path-espn, session 34a25e50, started by session 313ab61c after `c2fb7f49b`'s "Not covered" line; deploys.md `2026-11-27 18:46:53Z`]`
- **CLOSED 2026-12-02 8:07 AM CST (GOAL MET; user "Yes, close it", answering "Close #864 and its lane?" after the 12-01 7:10 PM CST re-read (`aed074860`); lane `nfl-request-path-espn` CLOSED): no NFL ESPN call inside a web request since the load.** `a99dc4492` loaded on web 11-27 18:55:05Z (BC-076, betting change no). Verification: request-path `nfl_espn_game_state_fetch` + `nfl_espn_player_box_fetch` per CST day 11-28 0 + 0 (1,229 web NFL builds), 11-29 0 + 0 (4,600), 11-30 0 + 0 (1,895); the 11-08 past-date GET went from 2 ESPN fetches to 0 with the same 15 finals scored; past-date finals with a score never dropped (11-26/11-27 5/5 on 11-28, 6/6 after); worker record week 12 present (16 games, 16 final). The week-12 archive (16/16 final and scored; player boxes 16/16) was written 2026-12-01T04:16:57Z by WEB outside a request (`web.log:327916`, most likely its combined-board overlay warmer), not by a worker as this lane's Verification line assumed. So the 12-01 NOT_MET was the checker's scope (`archived_line_absent`: it reads worker logs only) plus the board's later-dated chip splice on 11-26/11-27 (10 of 16 chips `pregame`), which stays with lane `past-date-chips-latency` (lead `42b3ed963`). Outside the goal: web's own background thread does fetch ESPN, cache TTL 20 s.
- **RE-READ 2026-12-01 7:10 PM CST** (user "Yes, look into it", answering "Look into why the #864 week-12 archive check came back NOT_MET?"; deploys.md 2026-12-02 01:10Z): the week-12 NOT_MET is not a #864 defect. `archived_line_absent`: the line is in web.log at 04:16:57.637Z, because web wrote the archive outside a request (most likely its overlay warmer), and the checker read worker logs only. Probes 11-26/11-27 (10 of 16 chips `pregame`): the board's later-dated chip splice, lead `42b3ed963` for lane `past-date-chips-latency`. No backfill is needed. Closing #864 is the user's call.
- **UPDATE 2026-12-01 9:34 AM CST: WEEK 12 ARCHIVE CHECK NOT_MET** (task `nfl864-w12-archive-1201`): week 12 archive written 2026-12-01T04:16:57Z, games 16, final 16, scored 16; player boxes 16 of 16; week-12 game-chips, finals with a score / finals of chips: 11-26 6/6 of 16, 11-27 6/6 of 16, 11-29 16/16 of 16, 11-30 16/16 of 16; 12-01 grader hour: web lines=763 week 12 from archive=0 from record=0 unknown=0 player boxes absent=0 nfl_espn=0; day readings: 11-28 MET (0 + 0 lines), `249ea4236`; 11-29 MET (0 + 0 lines), `11277cd11`; 11-30 MET (0 + 0 lines), `0d4051d34`. The lane stays OPEN: not every owed reading is MET. deploys.md `2026-12-01 15:34:18Z`.
- **UPDATE 2026-12-01 9:31 AM CST: DAY READING OF 2026-11-30 MET** (task `nfl864-w12-archive-1201`): request-path `nfl_espn_game_state_fetch` 0 and `nfl_espn_player_box_fetch` 0 over 1895 web NFL builds; past-date probes, finals with a score / finals: 11-27 6/6, 11-26 6/6, 11-23 13/13, 11-22 13/13, 11-08 15/15; week 12 archive PRESENT. deploys.md `2026-12-01 15:31:58Z`.
- **UPDATE 2026-12-01 9:31 AM CST: DAY READING OF 2026-11-29 MET** (task `nfl864-w12-archive-1201`): request-path `nfl_espn_game_state_fetch` 0 and `nfl_espn_player_box_fetch` 0 over 4600 web NFL builds; past-date probes, finals with a score / finals: 11-27 6/6, 11-26 6/6, 11-23 13/13, 11-22 13/13, 11-08 15/15; week 12 archive PRESENT. deploys.md `2026-12-01 15:31:24Z`.
- **HANDED 2026-11-29 2:51 PM CST to `football-owner`** (session 34a25e50 archived, user "Hand off now"). 11-28 day reading MET (`249ea4236`). Still owed: 11-29, 11-30 and the week-12 final archive, read by scheduled task `nfl864-w12-archive-1201` on 12-01 9:30 AM CST (backup 11:30 AM); closing waits for the user's own words. Lane `nfl-request-path-espn`, line `handed to football-owner 2026-11-29 20:51:45Z`.
- **UPDATE 2026-11-29 9:04 AM CST: DAY READING OF 2026-11-28 MET** (task `nfl864-day-reading-1129`): request-path `nfl_espn_game_state_fetch` 0 and `nfl_espn_player_box_fetch` 0 over 1229 web NFL builds; past-date probes, finals with a score / finals: 11-27 5/5, 11-26 5/5, 11-23 13/13, 11-22 13/13, 11-08 15/15; week 12 archive not yet written. deploys.md `2026-11-29 15:04:38Z`.
- **Mechanism:** the workers already build NFL outside any request, about 200 times an hour. After each fetch they now write a worker record per week (`nfl_source/api/game_state_index/`) and per event (`player_box/`), in the keyvalue store with no TTL. Once a week or game is all final they also write a disk archive (`game_state_final/`, `player_box_final/`). In a request: cache -> archive -> record -> state unknown. `SYNDICATE_REQUEST_PATH_ESPN_FETCH=on` restores the fetch.
- **Backfill:** 2026 regular weeks 1-11 and preseason 1-4 were archived before the load, with 212 final boxes (`scripts/backfill_nfl_final_archives.py`).
- **Measured at the load:** a past-date GET (11-08) went from 2 ESPN fetches to 0, with the same 15 finals with scores.
- **Owed:**
  - 0 `nfl_espn_*` request-path lines per CST day from 11-28. **SCHEDULED** for 11-29 9:00 AM CST as the one-time task `nfl864-day-reading-1129`, with a backup at 11:00 AM (`-backup`, a no-op if the first recorded). Reader `C:\tmp\nfl864\read_day.py`, ledger helper `C:\tmp\nfl864\record.py`. The reader was dry-run on 11-26, before the fix: NOT_MET with 45 + 11 lines.
  - ~~The week record stays under ~60 s old during a live game~~ READ 11-27 2:28-2:30 PM CST with DEN @ PIT live: 184, 196, 14, 39, 6, 2, 27 s (deploys.md `2026-11-27 19:15Z`, `f85d4b25d`).
  - `NFL_GAME_STATE_ARCHIVED ... week=12` after MNF 11-30. **SCHEDULED** for 12-01 9:30 AM CST as `nfl864-w12-archive-1201` (backup 11:30 AM), with the 11-29 and 11-30 day readings; it asks the user before closing (`C:\tmp\nfl864\check_w12.py`, `record_w12.py`, `close_864.py`).

### `#842` — **CLOSED 2026-12-01 (GOAL MET): REFRESH-WORKER'S DAY-2 LOOK-AHEAD IS PHASE-LOCKED OUT BY ITS OWN DAY-1 RUN: both look-ahead decisions stamp their marker BEFORE launching, so a `lane_busy` refusal waits a full 3,600 s and meets the next day-1 run again. Day 2 refused 115 of 127 attempts over 7.6 days, 114 of them held by the same hour's day-1 run. Fix on main behind `SYNDICATE_LOOK_AHEAD_LANE_WAIT` (absent = OFF). Switching it on is a betting change (window); restore day 2, fix day 1 only, or leave it -- the user's call** `[2026-11-18, lane lookahead-day2-phase-lock]`
- **CLOSED 2026-12-01 10:10 AM CST (GOAL MET; READING 12-01, task lookahead-b-reading-1201, lane lookahead-day2-phase-lock): option (b) held for the week after the 11-24 load.** Pb0 (keys live; day-2 reasons only disabled 12,995 + day1_launched_this_tick 89 of 13,084 ticks), Pb1 (day-2 launches 0, refusals 0), Pb2 (0 look-ahead refusals on each Central day 11-24..12-01), Pb3 (day-1 refusals 0 in 175.5 h; wait-streak p90 647 s of 5 streaks in the week, <= 900 s), Pb4 (70 day-1 launches / 65 idle hours = 1.077 over 11-25..11-30 CST, >= 0.95), Pb6 (projected_30d_credits 4,878,214 < 5M; headroom only 0.12M, not from day 2) and Pb7 (0 NCAAB book_quotes for today+2 12-03) all HOLD. 0 of 76 refresh-worker Tracebacks touch the look-ahead. deploys.md 2026-12-01 16:10:47Z.
- **READING 11-25 10:05 AM CST (first day after the 11-24 load): C live, no prediction fails.** Pb0/Pb1/Pb2/Pb6/Pb7 HOLD, Pb3 holds so far (0 day-1 refusals, wait p90 98 s), Pb4 not yet (1.00 launches/idle hour so far, 23/23) over 31.5 h from L 2026-11-24 08:30:36Z; numbers in lanes.md and deploys.md 2026-11-25 16:04:54Z. Next: 12-01 reading (task lookahead-b-reading-1201) judges Pb3/Pb4.
- **LOADED 2026-11-24 08:30:37Z (2:30 AM CST) in the 11-24 window batch** (deploys.md 2026-11-24 08:30:10Z (the 11-24 window batch DEPLOY entry); register BC-061): refresh-worker environ SYNDICATE_LOOK_AHEAD_LANE_WAIT=on, SYNDICATE_LOOK_AHEAD_48H_ENABLED=false. Option-(b) readings owed (task lookahead-b-reading-1125).
- **USER DECISION 2026-11-18 3:08 PM CST: "Fix day 1, retire day 2"** (option (b)): `REFRESH_WORKER__SYNDICATE_LOOK_AHEAD_LANE_WAIT=on` + `REFRESH_WORKER__SYNDICATE_LOOK_AHEAD_48H_ENABLED=false`, betting change yes. **QUEUED** as droppable CHANGE C of the 11-24 window batch task `nfl-level-refit-load-1120` (Tue 11-24 2:15 AM CST, one ff + one drained down/up); otherwise the 12-08 window. Predictions Pb0-Pb7 in lane `lookahead-day2-phase-lock`; readings by tasks `lookahead-b-reading-1125` and `lookahead-b-reading-1201`. The code (`2aff90c36`, default off) is on the fleet checkout since the 3:02:52 PM CST ff; it is not yet in the running refresh-worker. **USER 2026-11-18 ~4:10 PM CST: "Keep it in the batch"** (typed in session f9057c3a, after being told the merge into the batch was my call): CHANGE C stays in `nfl-level-refit-load-1120`'s single down/up; the batch prompt now quotes it (read back identical 4:12 PM CST).
- **Measured** (fleet refresh-worker logs 11-10 11:14 PM .. 11-18 12:55 PM CST; `.syndicate/findings_2026-11-18_lookahead_day2_phase_lock.md`):
  - day 2: 12 launched, 115 refused; refusal p50 165 s after the day-1 launch; 108 of 114 next tried >= 3,600 s later;
  - day 1: 121 launched, 6 refused (5 held by the weekly soccer autorun), each costing it an hour; one more live at 1:08:30 PM 11-18.
- **The soccer date anchor (`640c6d4fd`) does not break the lock:** day-1 runs are back to ~386 s, but the offset is ~165-220 s (12:10:59 PM 11-18, refused).
- **Value of day 2 is small:** its only-writer outputs at D-2 are earlier odds snapshots (NCAAB odds + book_quotes, opening/movement baselines, `odds_events` line-history points, soccer props markets) plus near-empty NBA/NHL files. The board seats D+2 only for soccer/NFL/NCAAF, which other producers feed. One past harm: `#721`'s D-2 NBA anchor (fixed).
- **Fix (`SYNDICATE_LOOK_AHEAD_LANE_WAIT`, on main, default off):**
  - ON: a due look-ahead whose lane is busy waits (no stamp, no fetch, no launch) and launches on the first free tick, at most once per interval;
  - a racing `lane_busy` refusal re-arms in 300 s, and any other refusal keeps the full interval;
  - day 1 is decided first and gets the same wait.
  - Tests: `tests/test_lookahead_day2_phase_lock.py` (off reproduces the lock; on launches day 2 hourly; off != on).
- **Load:**
  - The code load is `betting change: no` and rides the next refresh-worker restart.
  - Switching ON is `betting change: YES` (conservative), first window Tue 11-24 2-7 AM CST:
    - set `REFRESH_WORKER__SYNDICATE_LOOK_AHEAD_LANE_WAIT=on` in `local_production.env`;
    - then a drained full `down`/`up`.
  - Option (b) also sets `REFRESH_WORKER__SYNDICATE_LOOK_AHEAD_48H_ENABLED=false`, which retires day 2 and keeps the day-1 fix.
- **Cost of restoring day 2 (measured on the 1:11 PM 11-18 day-2 run, n = 1):** ≈ 950-1,070 OddsAPI credits per run, ~75% soccer, and 615 s of lane. At 10-18 idle-hour runs a day that is +0.3-0.57M credits per 30 days, taking the projection from 3.64M to ~4.0-4.2M of the 5M cap. Recommendation: (b).
- **Owed:** the user's choice (a / b / c), then P0-P7 in the lane block after the load.

### `#873` — **CLOSED 2026-12-01 (GOAL MET): THE SOCCER LIVE LENS LOSES 42-57% OF ITS TICKS TO A RENDER-ERA MEMORY BUDGET: on the fleet its gate compares live-odds-worker's summed process-tree RSS with the declared 3,072 MB (`SYNDICATE_LOCAL_MEMORY_LIMIT_MB`, nothing enforces it) and skips under 300 MB left. 581 of 1,028 ticks on 11-28 (56.5%), 334 of 788 by 1 PM CST 11-29; frozen 12:15 PM to 1:02 PM+ on 11-29 with six matches in play (2 dark). FIX ON MAIN, DEFAULT OFF: `SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB` lets a refused tick run when the HOST's MemAvailable covers the reserve plus the tick's floor. Not a betting change (soccer is paper-only)** `[2026-11-29, lane layer2-live-rail, session f5ac7c0d; user "proceed with solving all the issues"; diagnosis lanes.md layer2-rail-monitor 11-21 RESULT; findings `.syndicate/findings_2026-11-29_layer2_live_rail.md` sections 2 and 4]`
- **CLOSED 2026-12-01 ~1:24 AM CST (GOAL MET; owner lane `layer2-rail-monitor`, session d58574cb).** LOADED 2026-11-30 16:32:46Z in lane fleet-ops-owner's drained down/up (deploys.md "2026-11-30 16:32:46Z", user "proceed"), not in this item's own 3:30 AM runs: the 11-30 run stopped (deploys.md "2026-11-30 09:47:04Z"), and the 12-01 re-run stands down at its STEP 0. Functional reading MET (deploys.md "2026-12-01 07:24:11Z"): 80 of 80 judged soccer lens ticks granted, 0 `low_headroom` refusals, 0 tracebacks; 0 stale soccer lens snapshots at 46 readings on 11-30 (11-29: 7). Not yet run under the reserve: a European afternoon with the tree over budget.
- **RE-ARMED 2026-11-30 10:30 AM CST for 12-01 3:30 AM CST, carrying the college end-game gate** (the user answered "Carry it" (~9:49 AM CST 11-30, session d58574cb) to "Should tonight's 3:30 AM run carry the college end-game gate?"; the answer came after the 11-30 run had stopped at 3:47 AM CST (deploys.md 2026-11-30 09:47:04Z), so the rail monitor read "tonight's 3:30 AM run" as the next one): task `w873-soccer-reserve-load-1201` (backup 4:15 AM), no ff, #877's web line rides as before, refresh-worker's boot on `75ff08ce2` is BC-081's load (risk reduction outside a window) unless lane college-basketball-owner loads it first. Kit README "12-01 re-run".
- **3:30 AM LOAD 2026-11-30: NOT LOADED** (deploys.md 2026-11-30 09:47:04Z): the ride-along check stopped it. The fleet checkout is `75ff08ce2` (college end-game freshness gate, BC-081, `betting change: yes`, pending), so a down/up would load a betting change the task may not carry. No claim, no env edit, no down. Waits for the user's next decision.

- **AMENDED 2026-11-29 5:58 PM CST: #877 rides the same down/up** (the user answered "Yes, add #877" (~5:50 PM CST 11-29, session d58574cb) to "Add #877 to tonight's run as an exact ff to 07f8e0eab plus its web line?", after "Yes, next down/up" in session db579b68): an exact ff to `07f8e0eab` (only `syndicate/features/nhl/cards.py`, default off) when the fleet HEAD is still in `ac0ef86ea..07f8e0eab`, plus one `WEB__SYNDICATE_NHL_CARDS_SCOREBOARD_STATE=on` line; dropped on its own if anything about it is off. The fleet moved to `ac0ef86ea` after the bullet below was written (two ffs, both betting change no; README "Re-read").
- **LOAD SCHEDULED 2026-11-30 3:30 AM CST** (user "Schedule 3:30 AM", ~4:31 PM CST 11-29, session d58574cb, to "Schedule #873's load as a one-time task at 3:30 AM CST tonight?"; the earlier "Tonight ~3 AM CST (Recommended)" in session f5ac7c0d): task `w873-soccer-reserve-load-1130` + a 4:15 AM backup; one drained full down/up, NO ff (`d4fc4b0ae` is already on the fleet checkout `fd18080c7`). It waits for the supervisor's jobs and that day's data-backup first (a `down` kills a running job and it does not rerun that day: the 08:23Z 11-29 down killed ci-suite). Kit + ride-along classification: `C:\tmp\w873_load\README.md`.
- **The code:** `live_lens_loop._soccer_live_lens_host_override` (soccer branch of `_run_live_lens_tick_for_sport` only) + `memory_observability.host_mem_available_bytes` (a `/proc/meminfo` reader). Absent / 0 / junk = OFF = the gate exactly as before (the same object is returned). Set below 1,024 it is raised to 1,024. Only on the declared-budget path (`_local_memory_limit_active`): under a real cgroup it never applies. Host unreadable refuses. Every refused tick it judges prints `[LIVE_LENS_TICK_DIAG] SOCCER_LENS_HOST_RESERVE granted=... host_available_mb=... needed_mb=...`, so a reading counts both outcomes.
- **Why a host floor and not removing the gate:** the host is genuinely tight at peak (15.7 GB; MemAvailable 2,674 MB at 1:45 PM CST 11-29), and the soccer poll child costs ~450 MB a league (11-21 RESULT). The recommended value 2048 mirrors the board child's host reserve (`board_build_process.HOST_RESERVE_DEFAULT_MB`): it would have granted the 1:45 PM tick (2,674 >= 2,348) and refuses below 2,348 MB available.
- **Tests:** `tests/test_soccer_lens_host_headroom.py` (14): off != on through the real tick; on with host room builds and writes; one MB short refuses; host unreadable refuses; a real cgroup never overrides; sufficient and unmeasurable snapshots unchanged; MLB's gate untouched; the switch parse and floor; the meminfo reader. 136 existing live-lens-loop and memory tests pass (`test_live_lens_loop*.py`, `test_memory_observability*.py`).
- **Betting change: no**, by the evidence: soccer placed 8,371 of 8,371 November orders on paper, and `pipeline/portfolio_commit.py` (~line 2008) withholds soccer from the Kalshi venue resolvers by design. It moves soccer's live model and paper book only. The user decides the class at load time.
- **The load:** a fleet ff to a SHA carrying it (live-odds-worker reads `live_lens_loop.py`) and `LIVE_ODDS_WORKER__SYNDICATE_SOCCER_LIVE_LENS_HOST_RESERVE_MB=2048` in `~/syndicate-prod/local_production.env`, on a drained full `down`/`up`, behind the claims and preflight. The user's call.
- **After the load (prediction):** on the next slate with soccer live while live-odds-worker's tree is over 2,772 MB, `SOCCER_LENS_HOST_RESERVE granted=True` lines appear, soccer `TICK_COMPLETE` False falls from 42-57% to the share of ticks with MemAvailable under 2,348 MB, and no soccer `snapshot_stale` lasts beyond 900 s while MemAvailable stays above that.

### `#881` — **CLOSED 2026-11-30 (GOAL MET): THE NHL PAGES CALL THE NHL API INSIDE WEB REQUESTS: `/nhl/api/scoreboard` (`blueprints/nhl.py _load_scoreboard_rows`) and the live lens (`nhl/live_lens.py _load_scoreboard_index`, plus one `/gamecenter/<id>/boxscore` per game in `_live_game_payload`) fetch `api-web.nhle.com` for today's date. Measured 11-25..11-30 web.log: today-dated `/nhl/api/live-lens` mean 2.0 s on a 2-game slate vs 108 ms past-dated; `/nhl/api/scoreboard` p50 573 ms. The boxscore call uses the cards' row counter (`/gamecenter/1/boxscore`), so it never returns data. Demand is small (85 such requests in 5 days, 80 of them one measurement session), so the cost is the rule (web does no fetching), not load** `[2026-11-30, lane nhl-web-api-offload (area nhl), session db579b68; user "Yes, start it"]`
- **CLOSED 2026-11-30 ~6:35 PM CST (GOAL MET; lane `nhl-web-api-offload`, session db579b68).** Loaded 20:48:24Z (user "Do it now"). The first NHL evening met P1-P5 (deploys.md "2026-12-01 00:25Z"; findings section 8): `after_up_881.py` MET at 00:07Z and 00:11Z, today-dated scoreboard p50 42 ms and live lens p50 33 ms, the worker payload never older than 87.4 s. Follow-ups: lane `nhl-owner` QUEUE (7).
- **LOADED 2026-11-30 20:48:24Z** (user "Do it now"; exact ff `f72ad57a8..f57fcd828` + drained full down/up, deploys.md "2026-11-30 20:48:24Z"). P1 MET at the load (WRITTEN rows=6 at 20:49:51Z). Route times: scoreboard 488 -> 182-187 ms, live lens 3,395 -> 32-36 ms. `after_up_881.py` read NO_POPULATION (no live game). OWED: the live-game reading tonight (P2-P4, `after_up_881.py 2026-11-30` while NHL games are live), then close.
- BUILT ON MAIN `f57fcd828` 2026-11-30 ~12:20 PM CST. Findings `.syndicate/findings_2026-11-30_nhl_web_api_offload.md`. Read-only fleet replay 18:11:54Z: 6 of 6 names equal the CSV, join keys 18 = 18, 0 `NhlWebClient`. Kit `C:\tmp\w885_nhl_webcalls\kit_env_nhl881.sh` + `after_up_881.py` (lane STATUS).
- The fix, both switches default off (absent = today), not a betting change: the live-odds-worker's 60 s NHL tick already fetches `/v1/score/<date>`; behind `SYNDICATE_NHL_WEB_SCOREBOARD_WRITE` it writes those rows to `live/nhl_scoreboard.json` (no extra API call). Behind `SYNDICATE_NHL_WEB_DISK_ONLY`, web reads that file when it is fresh, else the sweep's `scoreboard.csv`, and drops the boxscore call.
- Owed: the first NHL evening against findings section 6 (P2-P4 live; P5 the tick's elapsed time). The load is done (see the LOADED line).

### `#877` — **CLOSED 2026-11-30 (GOAL MET): NHL CARDS SAID "SCHEDULED" FOR FINAL AND LIVE GAMES, AND THE PAGE'S PUCK DROP WAS A DAY EARLY: THE SCOREBOARD SNAPSHOT WRITES `gameState`/`gameDate`, THE PAGE'S BUNDLE JOIN READS `game_state`/`scheduled_start_utc`, AND `/nhl/api/cards` NEVER JOINS IT. FIX ON MAIN, DEFAULT OFF; LOAD IS WEB ONLY, NOT A BETTING CHANGE** `[2026-11-29, lane nhl-cards-game-state (area nhl), session db579b68; lead from surface-consistency-oversight; findings `.syndicate/findings_2026-11-29_nhl_cards_game_state.md`]`
- **CLOSED 2026-11-30 ~6:35 PM CST (GOAL MET; lane `nhl-cards-game-state`, session db579b68).** LOADED 2026-11-30 16:32:46Z in lane `fleet-ops-owner`'s drained down/up (deploys.md 16:32:46Z), not in #873's run (the NOT LOADED line below is the 09:47Z state). MET at the load (16:34Z, 17:52Z) and on the first NHL evening (deploys.md "2026-12-01 00:25Z"; findings section 9).
- **NOT LOADED in #873's 11-30 down/up** (deploys.md 2026-11-30 09:47:04Z): #873's run stopped at its ride-along check on `75ff08ce2` (a betting change, BC-081), so there was no down/up. `07f8e0eab` is already in the fleet checkout (no ff needed). Waits for the next drained down/up whose checkout contains 07f8e0eab.

- **Measured, read-only, 11-29:**
  - At 23:05:42Z, `/nhl/api/cards` said Scheduled for MIN @ CHI (final 3-2) and VAN @ BOS (live). Layer 1 had them final and live.
  - The `/nhl/cards` page fixed the badges client-side but showed "PUCK DROP 11/28, 6:00 PM CST" for both (real starts 19:00Z and 22:00Z on 11-29) and a stale "FUT" badge.
- **Cause:** one artifact, two readers, neither correct.
  - (a) `_prediction_bundle_rows` matches the snapshot row (the real `gamePk` lands) but reads keys it never has, so the state stays FUT and the start stays the bare date.
  - (b) `_games_from_artifact` builds the API cards from the predictions row alone.
- **Fix:** `SYNDICATE_NHL_CARDS_SCOREBOARD_STATE` (absent = today).
  - (a) reads the snapshot's own column names.
  - (b) `_apply_scoreboard_state` copies state, scores and start time onto prediction-row games. It reads disk only and leaves `gamePk` alone.
  - Tests: 22 new; 40 of 40 NHL cards tests pass.
  - Fleet replay (23:20Z): off is byte-identical to the fleet's current code; on reads Final / Live P2 with the real starts.
- **Why web only:** the BOARD is built from the same `build_cards_page_context` on refresh-worker, and its game state reads `shared_game_state.final`. `WEB__SYNDICATE_NHL_CARDS_SCOREBOARD_STATE=on` reaches web only: checked 11-29 against the loaded `WEB__` key, present on web and absent on both workers.
- **OWED:**
  - the user's load decision: one `WEB__` line at a drained full down/up (not a betting change, so no window needed);
  - after the load, the findings section 5 prediction on the first NHL evening.
- **2026-11-29 ~5:50 PM CST:** the load is in #873's 3:30 AM CST drained down/up (user "Yes, add #877" in session d58574cb's chat): an exact ff to `07f8e0eab` plus the `WEB__` line.
- **FOLLOW-UPS BUILT 2026-11-30 ~00:10Z** (user "Yes, build both"; findings sections 6-8). Both are behind the same switch, display only and web only:
  - (1) the live-lens "Open game detail" links use the real NHL id instead of the row counter (`/nhl/game/1` opened the cards page with no game selected);
  - (2) a snapshot frozen at `LIVE`/`CRIT` past 8 h after the start reads Final with no frozen score (11-28: EDM @ SEA).
  - The API's live games keep the row counter on purpose: a real id would start an NHL boxscore fetch inside each web request.
  - Tests: 105 of 105 pass. Fleet replay of 11-28: off identical; on reads 13 Final and 13 of 13 real-id links.
  - Load: an ff past the follow-up commit plus reload-web; check with `after_reload_877b.py`. Not in tonight's exact ff.

### `#678` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF pregame and live now price from different ratings: the live re-sim still uses SP+, the pregame generator the season-to-date blend** — FOUND 2026-09-18, lane `ncaaf-sim-inseason-ratings` — **CLOSED 2026-09-19 (lane `ncaaf-live-resim-blend`): refresh-worker `c03351aa`, first tick 00:57:50Z `sp_ratings_source inseason_blend_wk3`, 138 teams, `live_resimmed 2`**
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group A (the item's own text already records it closed or verified): its heading reads "CLOSED 2026-09-19".
- `run_refresh_worker._run_ncaaf_live_resim_tick` loads SP+ via `load_sp_ratings` (plus the market-implied FCS rating); from week 3 the pregame CSV is priced on `inseason_blend_ppa`. A game's pregame and live numbers therefore rest on different team ratings. Wiring the live re-sim to `sp_ratings_inseason_blend_<S>.json` (already allowlisted and written by the generator) needs `scripts/run_refresh_worker.py` and a measurement per `model_engine_standard.md`.

### `#676` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF player prop projections: take the first production reading after the ~22:48Z daily player-stats run** — FOUND 2026-09-18, lane `ncaaf-player-data`, session 259d6003 — **CLOSED 2026-09-18: `[ncaaf_prop_projections] WRITTEN season=2026 week=3` 22:57:37Z; artifact on web; 197/209 (94%) NCAAF prop rows `projected` on the first board after it; Ask projection layer live (`deploys.md` 23:16:09Z)**
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group A (the item's own text already records it closed or verified): its heading reads "CLOSED 2026-09-18".
- The projection build is chained onto the player-stats refresh, which launches daily at ~22:48Z (`NCAAF_PLAYER_STATS_LAUNCHING`; `NCAAF_PLAYER_STATS_ENABLE_REFRESH_WORKER_AUTORUN` is already `true`). Reading: refresh-worker logs `[ncaaf_prop_projections] WRITTEN season=2026 week=3`; web's `/api/ops/artifacts/export?pattern=ncaaf_source/data/ncaaf_prop_projections_*&names_only=1` count >= 1 (0 at 18:07:52Z); on the first board after it, >= 50% of NCAAF prop rows on `/api/intelligence/query` carry `projected` (0/460 at 18:07:52Z). Production's snapshot holds 2026 weeks 1-2 only (8,115 rows, no 2025), so every projection's last-season prior falls back to the role prior -- say so in the reading. Record in `deploys.md` against the 2026-09-18 18:09:25Z entry.

### `#672` — **CLOSED 2026-11-29 (football-owner triage)** — **The NFL prop model artifact stops at week 1, and the board prices every later week from it** — FOUND 2026-09-17, lane `prop-evidence-parity`, NOT STARTED, no owner
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): the board no longer prices later weeks from one week-1 file. The fleet disk holds per-week `nfl_prop_projections_2026_wk10/wk11/wk12.json`; wk12 carries `week` 12 and 732 `sim_rows`, and the service rewrites it through the slate (`generated_at` 2026-11-29T23:17:32Z; an earlier write 16:08 CST). Not shown from file times alone: that the week's FIRST build lands before its first kickoff.

- **Measured 2026-09-17.** `ls nfl_source/nfl_prop_projections_*` → one file, `_2026_wk1.json` (476,295 B, 09-10 00:09). All 40 sampled week-2 board rows are priced from it; 26 of them under week 1's `game_id` (Gibbs receptions carries `New Orleans Saints|Detroit Lions`). All 1,140 rows are `rate_source=prior_season_fallback`, i.e. 2025 rates. `smartsim2_projections_2026_wk2.csv` is also stale (generated 2026-08-01, 47-50 days before kickoff) and `smartsim2_segment_distributions_*` exists for week 1 only.
- **Ask now says so** (every NFL prop table carries a STALE WEEK row, and `nfl_prop_projections.py`'s week fallback is surfaced instead of living only in `index.resolution`), but the BOARD still prices and stakes off it silently.
- **Done when** the week's own prop artifact is rebuilt on a service before that week's slate, or the board withholds a projection whose artifact week is not the game's week.

### `#618` — **CLOSED 2026-11-29 (football-owner triage)** — **The NFL/NCAAF season projections publish into an allowlist pattern that never existed. Both generators have been no-ops for 13 days.** — lane `football-projection-publish-allowlist`, 2026-09-01 — **FIXED AND LANDED (`fcbbcc62`), NOT DEPLOYED — DELIBERATE RIDEALONG, NO DEDICATED DEPLOY**
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): the fix `fcbbcc62` is an ancestor of the fleet head `6f7066bfc` (read 2026-11-29). Its one residual, `smartsim2_preseason_projections_*_wk*.csv` with no `publish_hot_artifact` call, is carried as a 2027-preseason line under todo.md's "Later forward reads". It is moot while the fleet's roles share one disk.

Both `generate_smartsim2_ncaaf_projections.py` and its NFL sibling have called
`publish_hot_artifact` on their output since 2026-08-19. Every call returned
False, because neither output path was in `HOT_ARTIFACT_PATTERNS`. The NFL
generator's own comment says *"Fixed in both generators together because the
allowlist pattern covers both"* — **the pattern it names does not exist.** That
sentence is why nobody looked: the publish side was written, reviewed and
believed, and the half that PERMITS it was never written. `#208` in reverse —
the usual failure is allowlisting something nothing publishes; this is
publishing something nothing allowlists, and it is exactly as silent.

Measured on refresh-worker 2026-09-01, while verifying the CFBD quota-latch roll:

    2026-09-01T00:33:24Z  projections_written=51
    2026-09-01T00:33:24Z  artifact_path=/opt/render/project/data/ncaaf_source/data/smartsim2_projections_2026_wk1.csv
    2026-09-01T00:33:24Z  artifact_published=False

No `artifact_publish_error`, so this was the clean "not allowlisted" return, not
a network failure. Meanwhile `/ncaaf/api/cards` was serving values
byte-identical to the CSV committed on 2026-08-19
(`generated_at=2026-08-19T22:00:39Z`). **The board only ever moved when someone
COMMITTED a regenerated CSV and rode a web deploy** — a deploy per model change,
which is precisely what the worker autorun exists to avoid. NFL is the same
(`2026-08-31T21:28:40Z artifact_published=False`).

FIX (`fcbbcc62`): two entries, `ncaaf_source/data/smartsim2_projections_*_wk*.csv`
and `nfl_source/smartsim2_projections_*_wk*.csv`. Depths differ because `#389`
put NFL's output a level shallower; NOT collapsible into one `*_source/`
wildcard. `tests/test_football_projection_publish_allowlist.py` derives the path
from the WRITER functions, never a literal — a hardcoded relative path would
keep passing after a writer moved, which is `#389` exactly. Verified `off != on`.

**RIDEALONG, BY DECISION [2026-09-01, user]. Do not schedule a deploy for this.**
It is two allowlist strings; it costs nothing to carry and does not justify
restarting a worker running an MLB sim. `nfl-props-odds-allowlist` closed the
identical situation the same way and its prediction held.

**THE TRAP, AND IT IS THE WHOLE REASON THIS ITEM IS LONG: THIS NEEDS *BOTH*
SERVICES, AND A PARTIAL RIDEALONG IS INDISTINGUISHABLE FROM THE UNFIXED BUG.**
The SENDER (`artifact_publisher.publish_hot_artifact`) and the RECEIVER
(`ops._write_published_artifact`) each call `is_hot_artifact_relative_path`.
So:

  - web alone at a SHA containing `fcbbcc62` -> worker still refuses locally,
    logs `artifact_published=False`.
  - refresh-worker alone -> web answers **403**, logs `artifact_published=False`.

Both partial states produce the SAME log line as doing nothing at all. **Before
concluding this failed, read the live SHA on BOTH services** — the natural
reading of "still False" is "the fix does not work", and it will usually mean
"only one side has it yet".

AND EVEN WITH BOTH: nothing republishes retroactively. There is no blanket
sweep on refresh-worker (`sweep_changed_hot_artifacts`'s only production caller
is `live_lens_loop`), so the CSV already on disk is NOT picked up. It publishes
when the GENERATOR next runs — ncaaf on the 86400s interval, nfl likewise.

VERIFY (all three, in order — reusing `nfl-props-odds-allowlist`'s own recipe,
which caught this class once already):
  1. both services live on a SHA containing `fcbbcc62`;
  2. `artifact_published=True` in the generator's log for that run;
  3. `/api/ops/artifacts/export?path=ncaaf_source/data/smartsim2_projections_2026_wk1.csv`
     returns `count=1` with a **FRACTIONAL** mtime — a whole-second mtime is a
     boot copy, not a publish.
A fresh mtime alone could be a rewrite of stale bytes, and the generator is
DETERMINISTIC (`seeds_used=300`, stable `rating_source`), so identical served
values would NOT disprove a successful publish. Do not grade this on the board
values alone.

NOT DONE, DELIBERATELY: `nfl_source/smartsim2_preseason_projections_*_wk*.csv`.
That generator has no `publish_hot_artifact` call at all, so an entry would be
the inert half of this same defect. Wire the publisher in the same change.

### `#593` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF bets could never be graded, and an NFL-shaped fix would have graded them against the WRONG GAME.** — lane `ncaaf-settlement-resolver`, 2026-08-28 — **SHIPPED (`234c9e81`); CLOSED 2026-09-01 AS UNVERIFIABLE, NOT AS DONE `[user decision]`**
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group A (the item's own text already records it closed or verified): its heading reads "CLOSED 2026-09-01 AS UNVERIFIABLE, NOT AS DONE [user decision]". Archived as the user closed it, not re-judged.

`paper_settlement._default_resolver` had no `ncaaf` builder. Unlike `#592`, the
counter never showed it: NCAAF orders have not reached the ledger, though NCAAF
reaches the board today (2026-08-28T02:10Z `VENUE_REPRICE_KEYS`: kalshi offered
**524 ncaaf quotes**, `wanted_overlap` 32, **52 selected**). So this is the
first of the three fixed BEFORE the volume landed — and a zero counter today is
**not evidence**.

**WHY IT IS NOT A COPY OF `#592`.** `team_aliases._alias_map("ncaaf")` is `{}`,
so `teams_match` falls through to heuristics ending in
`len(token) >= 3 and any(word.startswith(token))`. Over ~130 FBS teams that
matches **"Michigan" -> "Michigan State"**, "Ohio" -> "Ohio State", and each
Miami to the other. On a settlement path that writes a confident won/lost
verdict for the wrong fixture.

**The registry existed; the index over it was not safe.**
`ncaaf_team_registry.csv` carries 684 teams and is already allowlisted, but
`ncaaf/cards.py::_team_registry_index` uses `setdefault`, so the first row wins
every collision. Measured over that same key construction: **2,342 keys, 128
owned by more than one `team_id`**, worst `tigers` -> **25 teams**;
`_resolve_team("Wildcats")` returns Abilene Christian. New
`shared/ncaaf_team_registry.py` drops ambiguous keys instead of picking a
winner, and **that refusal was measured to be free before it was written**: on
the live 2026-08-29 ESPN slate, **16/16 names resolve, 0 unresolved**; the index
keeps 2,214 of 2,342 keys.

**Reachability proven `off != on`:** with the one-line wiring removed, **2**
tests fail — the dispatch test and `#592`'s traded-sports tripwire, correctly
detecting `ncaaf` back in the missing set. Its first real catch.

**OWED, and it is not a formality.** The JOIN is verified against real ESPN
names; the GRADING is not — no NCAAF game had finished at build time (08-22/08-23
return 0 games; 08-29 returns 8 with 0 finals), so grading is unit-tested on
synthetic scores only. The reading needs a finished game AND a real NCAAF order.

**RESOLVED 2026-09-01 — CLOSED AS UNVERIFIABLE, NOT AS DONE `[user decision]`.**
That reading can never be taken, and the reason is not a defect. **NCAAF places
ZERO orders** — `/api/portfolio/paper` `by_sport` over 2026-08-26..09-01 returns
`ncaaf 0 settled / 0 orders` on all seven dates, and **0** ncaaf rows in
`orphan_orders`, while NCAAF is simultaneously on the board at 373 rows.
**TWO GATES HOLD, BOTH BY DESIGN:** `football/pick_gate.py` denies the NCAAF
model claim on a **17-sigma out-of-sample loss**, and `portfolio_commit.py:267`
refuses all **480 served rows** for `no_model_edge_pct` — 0 of 480 carry a model
edge, every row is `market_fair` basis. NCAAF is **373 rows, 0 covered, 0.0%, in
every market**.

So the code SHIPPED and whether it WORKS has never been observed. **A zero
counter here is still not evidence** — it now reads zero for a SECOND,
independent reason (no input at all), which is exactly the ambiguity `#592`'s
traded-sports tripwire exists to prevent. This is blocked on a **PRODUCT
DECISION** — a model that beats the close, or an explicit choice to size on
market basis — not on any lane's work. Re-entry is `#627`'s **LIFT_CONDITION**
tripwire, which fires on that decision. The date-based scheduled task
`verify-ncaaf-settlement-593` was **DISABLED 2026-09-02**: with both gates
holding it was guaranteed to report PENDING forever, and a recurring PENDING
report is not a verification.

---

### `#592` — **CLOSED 2026-11-29 (football-owner triage)** — **Every NFL bet was ungradeable, and writing only the resolver would have shipped a reader with no producer.** — lane `nfl-settlement-resolver`, 2026-08-28 — **FIXED AND VERIFIED IN PRODUCTION 2026-08-28T03:59:18Z** (refresh-worker `5a5efa8d`)
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group A (the item's own text already records it closed or verified): its heading reads "FIXED AND VERIFIED IN PRODUCTION 2026-08-28T03:59:18Z".

`paper_settlement._default_resolver` had builders for `mlb`, `wnba` and
`soccer` only. Measured before the fix, 2026-08-28T02:37–02:50Z:

```
SETTLED date=2026-08-28 orders=21  graded=0  no_resolver_for_nfl: 6   (29% of slate)
SETTLED date=2026-08-27 orders=158 graded=2  no_resolver_for_nfl: 8
BET_STATUS orders=158 resolved=98            no_resolver_for_nfl: 16
```

The `#547` shape one sport over — soccer sat on `no_resolver_for_soccer` with
**0 settled all-time** while being ~97% of the board.

**TWO STAGES, NOT ONE.** `poll_soccer_live_state.py` was the only live-state
poller; `nfl/live_game_state.py` fetches ESPN at call time, is keyed by
`(season, week, seasontype)` while a resolver takes a DATE, and its only callers
are `preseason_cards.py` with `SEASONTYPE_PRESEASON` — the regular season was
never wired. So `scripts/poll_nfl_live_state.py` is the missing producer, keyed
by `?dates=` (which also means the date→week mapping is never asked for), and
persisted through `refresh_state_store` because settlement runs on
refresh-worker and Render cannot share a disk between services.

**VERIFIED:** `no_resolver_for_nfl` 16 → **absent**; `BET_STATUS resolved`
98 → **114**, i.e. **+16 against a counter that read 16**; `SETTLED 08-27
graded` 2 → 9. The 9-0 was challenged before it was banked — against the real
slate the resolver returns `-6.0` for the losing Raiders moneyline and `55.0`
against `over 200.5`, both of which must grade as losses.

**Also fixed, and larger than the headline:**
`test_a_sport_with_no_resolver_is_named_not_silent` used NFL as its stand-in for
"unwired", having used **soccer** until `#547`. Both times a REAL sport was the
stand-in, and both times that is what let a live gap read as correctly-reported
in a green suite. It now names a sport the platform does not trade, and a new
test pins the traded sports lacking a resolver at **`{nba, nhl, ncaab}`** — so
adding a sport to the board without a resolver FAILS instead of quietly
demonstrating the bug.

**RESIDUAL:** `SETTLED 08-26` now reports `game_not_in_nfl_live_state: 1` where
it read `no_resolver_for_nfl: 1` — the resolver runs and fails at the JOIN,
likely date-bucket skew (a 00:00Z kickoff belongs to the previous day locally).

---

### `#575` — **CLOSED 2026-11-29 (football-owner triage)** — **NFL had ZERO chips against 106 cards, and my own `#542` had doubled the soccer home rail. One root: `games()` served two callers needing different horizons.** — lane `layer2-sim-view-and-live-projection`, 2026-08-26 — **VERIFIED IN PRODUCTION 2026-08-26T19:15:44Z**
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): `/api/board/game-chips` at 2026-11-29T23:11:58Z served 16 NFL chips (3 live, 11 final, 2 pregame); its own heading already records it verified in production 2026-08-26.

**MEASURED, both services live:** `CHIP_JOIN_COVERAGE sport=nfl chips=16
chip_dates=['2026-08-27','2026-08-28','2026-08-29'] cards=106 by_matchup=106
no_chip_available=0` — **106 -> 0**, matching the local reading exactly.
`GAME_CHIPS_PUBLISHED chips=246 sports=8` (up from 230). Soccer held at
`no_chip_available=0`; mlb and wnba unchanged at 0.

**The soccer home-rail regression this also repaired was MINE**, introduced by
`#542` widening a method the home page shares and never checking the caller:
98 -> 210 games with a count badge claiming 210 today. Found only when this
task forced a proper read of the call graph.

**I called this done while the sweep was still running**, and it then failed
four tests I had caused — three in my own `#542` file, which asserted the
unconditional behaviour `#575` deliberately made opt-in. Re-run clean at 1340
passed. The measurements were real; the completion claim was premature. Same
shape as the `|`-alternation log query the same day: acting on a result before
confirming the method behind it.


**THE NFL DEFECT, measured 2026-08-26T17:16:23Z by `#541`'s telemetry on its
first real run:**

```
CHIP_JOIN_COVERAGE sport=nfl chips=0 chip_dates=None cards=106
  no_chip_available=106
```

Every NFL compact card printed full club names. Traced, not guessed: on 08-26
`preseason_week_for_date` is None (no preseason game that day) AND
`regular_season_game_ids_for_date` is None (season not started), so
`games()` falls to `preseason_target_week`=4 and then
`_nfl_games_on_requested_date` narrows week 4 to games played ON 08-26 — of
which there are none. **Correct for a rail meaning "today". Fatal for a strip
serving a board whose cards run weeks ahead.**

**AND I FOUND A REGRESSION OF MY OWN WHILE LOOKING.** `#542` widened soccer to
two matchdays UNCONDITIONALLY. `games()` is shared with `_load_home_games`, and
soccer falls through `_load_home_game_items` to
`_compact_game_cards(home_games)` which renders every one — so the home rail
went **98 -> 210 games**, with a count badge claiming 210 games today. Measured
here before the fix. I shipped `#542` without checking its other caller.

**THE FIX: the horizon is the CALLER's to ask for.** `games()` takes
`include_upcoming: bool = False`. The rail keeps today; `build_game_chips`
passes True.

  * soccer: `week_offsets = (0, 1) if include_upcoming else (0,)`
  * NFL: `include_upcoming` returns the resolved week UNFILTERED, skipping
    `_nfl_games_on_requested_date` (kept, and pinned by test, for the rail)

**PROBED, NOT ASSUMED.** `home.py` and `game_chip_scoreboard.py` are separate
blobs and either can be a deploy behind — an unguarded kwarg would raise
TypeError against an older provider and blank EVERY sport's strip, strictly
worse than the narrow chips it replaces. `_games_accepts_include_upcoming`
inspects the signature, cached per provider TYPE, and an unintrospectable
provider assumes the OLD signature (False costs the horizon; True would raise).
Same pattern as `layer2_board._blended_score_accepts`.

**MEASURED AFTER, all three at once:**

```
NFL chips              0  -> 16
soccer chips         210 -> 210   (coverage preserved)
soccer HOME rail     210 ->  98   (regression repaired)
NFL    HOME rail       0 ->   0   (unchanged; no NFL game on 08-26)
```

And on the REAL board fixtures from the production log
(`Houston Texans @ Carolina Panthers`, `New York Giants @ New York Jets`,
`Washington Commanders @ Baltimore Ravens`,
`Cincinnati Bengals @ Philadelphia Eagles`, `Atlanta Falcons @ Miami Dolphins`),
driven through the real `layer2_rows_to_board_cards` and `chip_join_coverage`:
**`no_chip_available` 106 -> 0, `by_matchup=5`.**

**A WRONG READING I CORRECTED MID-TASK, worth recording.** I first concluded the
106 NFL board cards were REGULAR-SEASON week 1 and started building a
preseason+regular union. Checked instead of assuming: all five sampled board
fixtures are in **preseason week 4**, and none is in regular week 1. The union
was unnecessary and would have added a second week of chips for no reason.

**Tests:** `tests/test_chip_horizon_opt_in.py` (6) — rail vs strip for soccer,
the signature default, the probe against an old/new/unintrospectable provider,
and NFL's rail filter surviving while the strip is not narrowed.

**Verify after deploy:** `CHIP_JOIN_COVERAGE sport=nfl` with `chips>0` and
`no_chip_available=0`, while `sport=soccer` keeps `no_chip_available=0`.

### `#558` — **CLOSED 2026-11-29 (football-owner triage)** — **PR #61 is deployed and captures nothing: NCAAF is excluded from the sweep by `SYNDICATE_ACTIVE_SPORTS`, an env var, not by the season calendar.** — lane `ncaaf-oddsapi-game-lines`, 2026-08-25, measured — **NEEDS A USER DECISION**
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): NCAAF is in the sweep: the fleet holds NCAAF `book_quotes` shards for every week wk4..wk14 (2026-11-29), so the `SYNDICATE_ACTIVE_SPORTS` exclusion no longer applies.

State: `state.md` `[ncaaf-sweep-env-gate]`. Deploy: `deploys.md` 2026-08-25T20:31Z.

Measured in production `2026-08-25T20:36:57Z`, both workers, every cycle:

```
[live_refresh_loop] SWEEP_OWNERSHIP_EXCLUDED date=2026-08-25
  kept=mlb,wnba,soccer
  dropped=nfl:not_in_SYNDICATE_ACTIVE_SPORTS ncaaf:not_in_SYNDICATE_ACTIVE_SPORTS
```

`#557`'s blocker is fixed in code and the code is LIVE on all three services.
`ncaaf_game_lines_oddsapi` will still never execute, because the sweep drops
NCAAF before it builds any steps.

**The trap, and I walked into it before the log corrected me.**
`ops_refresh._active_sports_for_date` (`syndicate/features/shared/ops_refresh.py:1150`)
is a CALENDAR window: `(month == 8 and day >= 15) or (9 <= month <= 12) or month == 1`.
Read on its own it says NCAAF has been active for ten days. The env var is
consulted first and overrides it. **A season window in code is not evidence a
sport is being swept.** Same shape as `#547`: a value that is literally true
about the code and false about production.

**The change, if approved.** `SYNDICATE_ACTIVE_SPORTS` is NOT in `render.yaml`
(grep returns nothing), so this is `update_environment_variables` per service,
NOT a blueprint push — `#284`'s whole-env-block blast radius does not apply.

    refresh-worker    srv-d91dpertqb8s73co8ls0
    live-odds-worker  srv-d91dpertqb8s73co8lt0
      SYNDICATE_ACTIVE_SPORTS: mlb,wnba,soccer -> mlb,wnba,soccer,ncaaf

Note it restarts each service it is set on, which is a deploy-equivalent
interruption — see `#324`, and see this same day's ledger for two MLB sims
killed by exactly that.

**Why it is not done here.** Turning it on starts spending OddsAPI credits on
a sport that has never been fetched even once, and the first fetch is also the
first live test of the team resolver — `UNRESOLVED_TEAMS` is the failure mode
the design cannot distinguish from "no book quoted it". The right order is the
`--report` run (one credit, no writes) BEFORE the env flip, not after.

**NFL is dropped by the same gate**, four days from its own opener. Whoever
decides NCAAF should decide NFL in the same breath.

### `#557` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF's board has a model on all 51 games and a price on none: `cfbd_lines_{season}_wk{week}.json` has NO PRODUCER on any service.** — lane `ncaaf-readiness-assessment`, 2026-08-25, measured
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): the board's NCAAF prices no longer wait on `cfbd_lines`: the OddsAPI capture fills `ncaaf_source/tracking/book_quotes/` (weekly shards wk4..wk14 on the fleet, 2026-11-29).

> **Renumbered from `#546` on 2026-08-25.** Two lanes took 546 the same day in
> parallel branches; `kalshi-registry`'s reached `main` first and is cited from
> `.syndicate/deploys.md` under `461ee74be`, so it kept the number. PR #61's body
> and commit messages still say `#546`–`#554` for this block; read them as
> `#557` + `#547`–`#554`.

Full assessment: `docs/ai_context/ncaaf_readiness_assessment_2026_08_25.md`.
State: `state.md` `[ncaaf-readiness-2026]`.

`_smartsim2_standalone_market_lines` (cards.py:237) reads exactly one path,
`data/ncaaf_source/data/cfbd_lines_{season}_wk{week}.json`. It is written only
by `fetch_ncaaf_market_lines.py` / `fetch_cfbd_lines.py`, and **both have ZERO
callers** — not `refresh_odds_sources.py`, not either worker, not any `.ps1`.
**Zero `cfbd_lines_*.json` exist in git at any SHA.** Consequence, measured
`[local]` and matched by production: **markets non-null 0 of 51 games**, and so
`GAME_CANDIDATES_EXIT sport=ncaaf rows=0` / `candidate_generation generated=0`
`[prod 2026-08-25T14:21:27Z]`.

**Do NOT conflate this with the sweep exclusion.** That one is the gate working
(see `#547`) and self-clears 08-28. This one does not.

**PREDICTION to be READ, not believed, on 08-28/29:** the sweep arms,
`book_quotes`/`book_grid` fill, Layer 1 may populate, and the cards' `markets`
block STAYS NULL. Tokens: `markets.total.line` on `/ncaaf/api/cards?week=1`,
and `GAME_CANDIDATES_EXIT sport=ncaaf rows=`.

Not fixed here — this was an assessment, and picking a producer (fold
`cfbd_lines` into the odds sweep vs. rebase the cards board onto the same
OddsAPI `book_grid` Layer 1 uses) is a design call with a deploy attached.

### `#552` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF game lines: OddsAPI capture built and proven off-line; `markets` 0 -> 51, Layer 1 grid rows 0 -> 32. NOT WIRED INTO THE SWEEP (cross-lane).** — lane `ncaaf-oddsapi-game-lines`, 2026-08-25, user request ("oddsAPI is back online - use this to build the odds out")
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): NCAAF game lines are captured and filed: the fleet's `ncaaf_source/tracking/book_quotes/` holds weekly shards wk4..wk14 and daily files 11-20..12-12, and NCAAF live pricing (`#835`, `#852`) runs on them.

Closes the `#557` blocker in code. **Nothing is deployed and no live fetch has
run** -- this session had no egress to `api.the-odds-api.com` (proxy 403) and no
`ODDS_API_KEY`, so every number below is from a replayed fixture built on the
REAL 8-game 08-29/08-30 slate, not from OddsAPI.

**What was built**
- `scripts/fetch_ncaaf_oddsapi_game_lines.py` -- h2h/spreads/totals for
  `americanfootball_ncaaf`, every book kept, appended to the SHARED quote log.
  `--report` prints team-name resolution without writing; `--events-json`
  replays a captured response with no credits spent.
- `syndicate/features/ncaaf/oddsapi_lines.py` -- team resolver + line index.
- `syndicate/features/ncaaf/cards.py` -- reads the index (CFBD kept as a
  per-game fallback), emits the `betting` block the shared publication adapter
  actually reads, and leads the compact card with the market.

**Why the quote log and not a new file.** `HOT_ARTIFACT_PATTERNS` is written in
sport-agnostic globs and two ALREADY match NCAAF --
`*_source/tracking/book_quotes/*.jsonl` and
`*_source/data/book_grid/book_grid_*.json`. So the capture crosses
worker->web with **no allowlist edit** (which also avoids the `artifact_publisher.py`
collision with `basketball-live-momentum`), and `run_refresh_worker.py`'s
book-grid pass already loops over `ncaaf`, so Layer 1's
`no_precomputed_grid_artifact` should clear on its own. **This corrects `#547`:
"0 NCAAF patterns of 155" was true and materially misleading.** What is genuinely
unallowlisted is `cfbd_lines_*` and `smartsim2_projections_*`.

**Measured on the fixture**
    markets non-null          0 of 51  ->  51 of 51   (8 carrying a real book line)
    Layer 1 market-board rows 0        ->  32         (ML/ML/spread/total x 8)
    team-name join            94 of 94 on the real week-1 slate, both directions
    tests                     354 ncaaf + 411 shared-contract, all green

**TWO BUGS THE REACHABILITY TEST CAUGHT, both silent:**
1. The quote log normalises `selection` to `home`/`away`; the first version
   matched it against the TEAM NAME, so every spread and moneyline vanished
   while totals (outcome name literally "Over") kept working. Reads as thin book
   coverage, not a bug.
2. Even with a correct index, `markets` stayed null on all 51 because the card
   never emitted the `betting` block `publication_adapter._shared_markets` reads.
   The line existed and the board could not see it.
Also caught by reading output, not by a test: `p_home_cover` came out **0.97**
for a game the model has the home side losing to the spread by 4.6 -- the cover
line was passed negated. Now pinned by a test asserting direction, not value.

**WIRED INTO THE SWEEP 2026-08-25**, on user instruction:
`ncaaf_game_lines_oddsapi` is now the first of two steps in
`_build_ncaaf_steps`, phases `(pregame, live)`. Cross-lane take of
`scripts/refresh_odds_sources.py` (held by `layer2-sim-view-and-live-projection`),
scoped to one appended `RefreshStep`, recorded in `lanes.md`; revert = delete
that one block.

Verified by RUNNING the sweep against a local fake OddsAPI, not by reading the
builder: **192 quote rows** written across the two kickoff shards, board then
`priced=8 of 51`, `layer1_rows=32`. `return_code=0` was not treated as the
acceptance reading.

**STILL OWED — a LIVE run, and it is the only thing left:**
- Nothing in this item has touched real OddsAPI. Egress was 403'd and no
  `ODDS_API_KEY` was present.
- **Run `--report` first on the worker.** OddsAPI's exact NCAAF spellings are
  unverifiable from here; `UNRESOLVED_TEAMS` names every school that will
  silently show no line, and `_ODDSAPI_NAME_SUPPLEMENT` is where they go.
- Nothing is deployed. `autoDeploy` is off, so this ships only when someone
  deploys live-odds-worker.

### `#547` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF's 155-pattern artifact allowlist contains ZERO NCAAF patterns. Fourth failed handoff, now load-bearing.** — lane `ncaaf-readiness-assessment`, 2026-08-25, measured
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): `HOT_ARTIFACT_PATTERNS` (`syndicate/features/shared/artifact_publisher.py:37`) now holds 8 string patterns naming `ncaaf`.

`HOT_ARTIFACT_PATTERNS` holds **0 NCAAF patterns of 155**, checked with
`fnmatch` in both directions. Unallowlisted: `smartsim2_projections_*.csv` AND
`cfbd_lines_*.json`.

Effect, measured: refresh-worker regenerates the projections daily
(`SEASON_PROJECTION_LAUNCHING sport=ncaaf … age_seconds=86552`,
`[prod 2026-08-24T20:43:54Z]`) **into a file web never reads.** Web's live SHA
`0e0017d7` serves the git copy — `generated_at 2026-08-19T22:11:51Z`, committed
`46ca8445` on 08-24. Since `32148cac` the bootstrap is SEED-ONLY, so a
regenerated file for a week already on disk cannot overwrite; the allowlist is
now the ONLY update path, which is why this stopped being tidy.

**Only week 1 exists** anywhere in git or on disk. Week 2 requires a manual
commit + web deploy.

Silver lining, and worth not re-deriving: `age_seconds` sitting at one interval
rather than growing unbounded is evidence the generator **succeeds** — so
`CFBD_API_KEY` IS present on refresh-worker as a service env var (it is in no
`render.yaml`), and `#458` looks resolved there.

### `#458` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF serves 16 games with a NULL model on every one; ONE absent env var is why. Opener 2026-08-29** — ROOT-CAUSED AND MEASURED 2026-08-18, lane `football-model-owner`, DEPLOY REQUEST FILED
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): NCAAF has served a model all season: weekly SmartSim2 projections on the fleet through wk13 (2026-11-28 12:27 CST), `#801` CLOSED 11-14 GOAL MET on kickoff-time model coverage, and the `#835`/`#852`/`#859` live re-sim work is built on served NCAAF models.

**CORRECTION — the first version of this item was WRONG.** It said "the NCAAF
feature loader returns zero games". That is true of a **local checkout** and
**false of production**, which serves **16** on `GET /ncaaf/api/cards?week=1`,
all of them real games on the CFBD 2026 wk1 slate. The `data/**` lossy-mirror
trap, hit exactly as CLAUDE.md describes. The checklist's level-2 failure message
now names the trap so it cannot recur.

**What is actually wrong:** all 16 served games carry an entirely null
`predictions` block — `home_mean`, `away_mean`, `margin_mean`, `total_mean` and
all six probabilities `null`, `smartsim_reasons` `[]`. **The NCAAF board renders
and shows no model output at all.**

**Cause: `CFBD_API_KEY` is ABSENT on all three Render services** (enumerated from
live `/v1/services/<id>/env-vars`, not from `render.yaml`).
`generate_smartsim2_ncaaf_projections.py:57` raises on it, the autorun dies before
fetching a game, the projection artifact is never written.

Production logs 06:00Z–15:34Z 08-18: **21 of 21 `SEASON_PROJECTION_ARTIFACT_MISSING`
are `sport=ncaaf`, 0 `sport=nfl`** — positive control that the guard is not
misfiring. `interval_seconds=86400`, so a **once-daily** failure, **not** a
relaunch loop; it is not burning worker cycles.

**Two-arm test against the real CFBD API:** without the key, immediate
`RuntimeError`. With it — 99 CFBD games → **51 FBS-vs-FBS** rows via the `#445`
fallback → **136** PPA teams (`cfbd_ppa_season_2025_fallback_for_2026`) → **50 of
51** home teams resolve to a non-zero rating. **Everything downstream of the key
already works**, including `#445`'s guard (confirmed by content in the deployed
blob `00e9a49f`, not by ancestry).

**Deploy request filed:** `.syndicate/deploy/requests/20260818T154432Z-football-model-owner.md`.
Env-only, one key, one service. **Do not touch `render.yaml`** — `blueprint_sync`.
**Verify on the served payload, not a log line:** `predictions.home_mean` non-null
on `/ncaaf/api/cards?week=1`. Today that is `0 of 16`.

**OPEN sub-question, do not wave through:** the board serves **16** while CFBD
lists **51** FBS-vs-FBS for the same week. The cards context reads a saved
recommendations summary (`ncaaf/cards.py:2196-2198`), not CFBD, so after the key
lands the artifact should carry ~51 rows against a 16-game board. `16 of 16`
populated is **not** proof the slate is covered.

**Not a defect, recorded because it looks like one:** USC, San José State and
Eastern Michigan each appear twice in the served week. Both of each pair are in
CFBD's own week-1 response — upstream schedule data for an unfinalised 2026
season.

**Still unmeasured for NCAAF:** the three NCAAF-only blocks
(`returning_production`, `coach_continuity`, `transfer_impact`) have builders
whose output has never been shown to reach the engine — no NCAAF entrypoint
passes a payload at all (`#457`).

### `#445` — **CLOSED 2026-11-29 (football-owner triage)** — **NCAAF SmartSim2 projections crash on a MISSING, HARD-CODED 2025 INPUT — the `#441` shape, 13 days before the season opens** — FOUND 2026-08-16, NOT STARTED, no owner
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group B (overtaken by the season; fleet evidence read 2026-11-29): the close condition its own 08-16 UPDATE named is met: the season's NCAAF SmartSim2 projections exist on the fleet (`ncaaf_source/data/smartsim2_projections_2026_wk12.csv` 2026-11-22 01:12 CST, `_wk13.csv` 2026-11-28 12:27 CST), and the 11-28 NCAAF live re-sim rows that `engine-ncaaf-checks-1130` grades rest on them.

Found while verifying `#441` on refresh-worker. Same family, different sport,
and it is currently in a relaunch loop.

**THE CRASH, from production 2026-08-16 18:33:00Z:**

    [refresh_worker] SEASON_PROJECTION_LAUNCHING sport=ncaaf season=2026 week=1
        reason=artifact_missing_no_prior_launch
    Traceback (most recent call last):
      File ".../scripts/generate_smartsim2_ncaaf_projections.py", line 225, in main
        schedule_rows = load_engine_schedule(args.season, args.week)
      File ".../scripts/generate_smartsim2_ncaaf_projections.py", line 76, in load_engine_schedule
        with ENHANCED_CSV.open("r", encoding="utf-8-sig", newline="") as handle:
    FileNotFoundError: [Errno 2] No such file or directory:
      '/opt/render/project/data/ncaaf_source/data/college_football_schedule_2025_predicted_totals_enhanced.csv'

**TWO DEFECTS, AND THE SECOND IS THE INTERESTING ONE:**

1. The file is absent from the mounted disk — the `#441` shape.
2. **`ENHANCED_CSV` IS HARD-CODED TO A 2025 FILENAME** and is season-blind:

       scripts/generate_smartsim2_ncaaf_projections.py:44
       ENHANCED_CSV = DATA_ROOT / "college_football_schedule_2025_predicted_totals_enhanced.csv"

   It is being asked for `season=2026 week=1`. So even if someone drops the 2025
   file onto the disk, the generator would rate the 2026 season from 2025
   predicted totals and never notice. **Fixing only (1) produces a silently
   wrong artifact rather than a crash**, which is worse — the crash is currently
   the only thing making this visible.

**Deadline:** NCAAF opens **2026-08-29**, 13 days out. Unlike `#441` there is no
degenerate-run guard on this path that I have verified, so it is worth checking
whether a missing/wrong input here would produce league-average projections
silently the way NFL's did on 2026-08-13.

**Do NOT copy the `#441` fix blindly.** NFL's answer was a fetcher, because
nflverse publishes pbp per season. NCAAF's input is a *predicted-totals* CSV that
looks like pipeline OUTPUT, not a public dataset — find out what produces it
before assuming it can be fetched.

**Next steps, reads before changes:**
1. What writes `college_football_schedule_2025_predicted_totals_enhanced.csv`?
   `git log` the path; grep for writers as `#441` did (ten readers, zero writers
   was the finding there).
2. Is the 2025 filename deliberate (a fixed historical baseline) or drift? The
   NCAAF profile is `ncaaf_v2` and calibrated; the input naming may predate it.
3. Only then decide fetch vs generate vs parameterise-by-season.

#### `#445` UPDATE 2026-08-16 21:2xZ — SHIPPED, AND **NOT VERIFIABLE TODAY**. Do not close it.

Live on refresh-worker (`c324447d` -> `a9e5d3d6`, marker `ENGINE_SCHEDULE_ABSENT`
present on both, confirmed by content on the deployed SHA).

**Why the fix cannot be proven today, structurally — this is not a defect:**

- `/api/board/layer1?sport=ncaaf` returns `games=0` with
  `empty_reason=no_precomputed_grid_artifact`, and `layer2-shortlist` reports
  `ncaaf grid_rows=0` while mlb/nfl/soccer are in the thousands.
- That is EXPECTED. This ticket was filed "13 days before the season opens" —
  there is no NCAAF slate on 2026-08-16, so today's board cannot exercise the
  path at all.
- The proof would have to come from the projections JOB dispatching, but
  `SEASON_PROJECTION_LAUNCHING sport=ncaaf` has not appeared in ~50 minutes of
  watching. Before the fix it was launching EVERY tick in a relaunch loop.

**The two candidate readings, still not separated:**
1. The fix worked, the artifact was produced once, and the staleness gate now
   correctly declines to relaunch. (Would be a full pass.)
2. `season_projections` sits at position 7 of 8 in the autorun `elif` chain and
   is simply STARVED — the `#341` mechanism this very ticket's sibling `#441`
   was about. Then it is not launching for a reason unrelated to `#445`.

**Why I could not settle it from here:** the artifact is written on
refresh-worker's disk and the web service cannot read it (separate disks — the
same constraint recorded for worker counters). `/api/ops/*` has no
artifact-listing route. `scripts/render_logs.py` coverage is far too partial to
argue from a null (a REQUESTED 3-min window returned 0.23s of logs).

**HOW TO ACTUALLY CLOSE IT** — either:
- catch one `SEASON_PROJECTION_LAUNCHING sport=ncaaf` followed by
  `ENGINE_SCHEDULE_ABSENT` and NO `FileNotFoundError`, or
- wait for the season (~2026-08-29) and confirm ncaaf `grid_rows > 0`.

**DO NOT close this on the absence of the old crash line.** Absence here is
consistent with "never ran", and the instrument that would show the crash drops
most lines anyway.

#### `#445` UPDATE 2 — 2026-08-16 22:0xZ — **WHY IT IS UNTESTED IS NOW KNOWN, AND SO IS WHEN IT WILL BE TESTED**

Measured on refresh-worker `a9e5d3d6`, full untruncated log line:

    22:02:49Z [refresh_worker] SEASON_PROJECTION_ARTIFACT_MISSING sport=ncaaf
      artifact_missing_after_launch since_launch_seconds=12588 interval_seconds=86400
      path=/opt/render/project/data/ncaaf_source/data/smartsim2_projections_2026_wk1.csv

**Both earlier hypotheses are now settled, and BOTH were wrong:**
- NOT `#341` starvation. `season_projections` reaches ncaaf on essentially every
  tick — this line repeats every few minutes.
- NOT "fixed, ran, and quietly satisfied". The artifact is still MISSING.

**What is actually happening:** the last ncaaf launch was
`22:02:49Z − 12588s ≈ 18:33Z`, which is the SAME timestamp as the pre-fix crash
recorded in this ticket. The fix went live at 20:33:23Z — **two hours after that
launch**. The relaunch gate is `interval_seconds=86400`, so the next launch, and
the first one to run the fixed code, is due at **~2026-08-17 18:33Z**.

Note this contradicts this ticket's original "relaunched it indefinitely": the
gate is a 24h interval, not every-tick. The relaunch loop was a burst, not a
permanent state.

**SO: `#445` cannot be confirmed or refuted before ~18:33Z on 2026-08-17.** At
that moment expect `SEASON_PROJECTION_LAUNCHING sport=ncaaf` followed by
`ENGINE_SCHEDULE_ABSENT` and NO `FileNotFoundError`. If the artifact is still
missing after that launch, the fix reached the CFBD fallback and the fallback
returned nothing — a DIFFERENT defect from the one this ticket describes, and the
one nobody has ever observed running.

Instrument note for whoever checks: read these lines with
`--width 200000`. I truncated one at 125 chars and read `interval_s=8640`
instead of `86400` — a 10x error that would have predicted the relaunch 18 hours
early.

### `#424` — **CLOSED 2026-11-29 (football-owner triage)** — CLOSED-VERIFIED 2026-08-13. The NFL day-of-game engine: game state never left `pregame`, and the board served one projection for every game
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group A (the item's own text already records it closed or verified): its heading reads "CLOSED-VERIFIED 2026-08-13"; its "STILL OPEN" note names `#377`, a separate id.

Filed at closure rather than at discovery, per `#71` — shipped work must reach
this file. Four changes, three deploys, all measured in production against the
live 6-game preseason slate.

**THE TWO DEFECTS, both measured on the served payload:**

    by_state          {pregame: 6, live: 0}   with 5 games genuinely in progress
    projected_raw     ONE value (44.38) across 16 games and FOUR dates

DET @ CIN was carrying **117 live in-game market rows at 1.3-minute freshness**
while the board called it `pregame`. The board was taking live odds on a game
it believed had not kicked off.

**CAUSE 1 — one missing field, not five broken surfaces.**
`_NFLDataProvider.games()` (`home.py:5704`) hands `build_game_chips` the
week-scoped projection cards, and those carry no game state at all: `status` is
a plain STRING, there is no `live_state`, no score, no clock, no kickoff time.
So `game_chip_scoreboard._game_flags` returned `(False, False)` for every NFL
game, forever, and every consumer inherited it — board `state`, `by_state`, the
live lens, the cards' own `shared_is_live`. Fixed at the choke point both
`publication_adapter._shared_game_state` and `_game_flags` already read
(`live_state`), so zero call sites changed. `syndicate/features/nfl/live_game_state.py`.

**CAUSE 2 — the constant was NEVER a model defect.** Running the real generator
with empty `prior_season_plays` reproduces `margin 0.960 / total 44.380 /
home_win 0.5267` EXACTLY, on all four preseason weeks and any matchup.
Corroborating tell: the four weeks carry different shrinkage factors
(0.92/0.80/0.55/0.92) and 0.0 shrunk by any of them is still 0.0, so a
degenerate input silently makes the week-specific adjustment a no-op. Meanwhile
the CARDS surface — reading a file of the SAME NAME — served 16 distinct totals
with `prior_season_fallback` on nearly every club. Two copies existed;
`load_nfl_game_projections` deduped candidates by **NAME across source roots**,
so only the first root's copy was ever opened.

**WHAT SHIPPED**

| origin SHA | change | deployed |
|---|---|---|
| `e29b807f` | `live_state` stamped onto NFL cards from ESPN; preseason market board falls back to the live book grid; `_score_value(0)` no longer returns None (cross-sport — a real 0 score rendered blank) | web 18:54 |
| `98950c6d` | dedupe on resolved PATH not filename; drop both-sides-`neutral_no_data` rows; newest `generated_at` wins | worker 19:10 |
| `111a5000` | `team_rating` translates `LAR`/`WSH` into the pbp's `LA`/`WAS` | worker 19:13 |
| `c7cff28c` | the WRITER refuses: no plays -> fail before the sim; all-degenerate -> write nothing, preserving the last good artifact | worker 20:29 |

**VERIFIED IN PRODUCTION**, on an artifact `generated_at 00:36:18Z` — 23 minutes
AFTER the deploy instant, which is what makes it a reading of the new code:

    by_state        {pregame:6, live:0}  ->  {live:5, pregame:1, final:0}
    projected_raw   1 distinct  ->  6 distinct, 44.38 gone
    board vs cards  disagreed  ->  AGREE 6/6 to three decimals

Real scores and clocks (`DET@CIN 3-10 Q2 0:07`). The two-sided control is the
game that had NOT kicked off: still `pregame`, now with a real start time — a
blanket relabel could not produce that.

**STILL OPEN, and deliberately not closed here:**
- `111a5000` and `c7cff28c` are both **inert until the next season-projection
  autorun (~2026-08-14 16:00 CDT (21:00Z))**. Neither has been observed doing anything.
  Expected then: `MIA@WSH` / `LAR@KC` `rating_source` flips off
  `neutral_no_data`, and no `DegenerateProjectionRun` fires. **OWNER UNASSIGNED.**
- `#377` can now be closed by someone who owns it: it sat OPEN and UNOWNED for
  days as a product decision about what a betting board may assert, and it was
  file selection the whole time.

**TWO EXISTING TESTS HAD TO CHANGE, and that is the finding worth keeping.**
`test_main_falls_back_when_no_pbp_exists_yet` and
`test_main_writes_artifact_for_real_schedule_rows` both ran `main()` with no
play-by-play at all and asserted only that an artifact existed and named the
game — **so the degenerate-write behaviour was pinned by passing tests.** Their
fixtures now supply synthetic prior-season plays with distinct per-club EPA,
which is what their names always described. Still hermetic; no test touches the
real `pbp_2025.csv`. No assertion was weakened.

### `#389` — **CLOSED 2026-11-29 (football-owner triage)** — FIXED, DEPLOYED, AND CONFIRMED WORKING IN PRODUCTION. NFL SmartSim2 ran ~90×/day against a 24-hour TTL, because a missing artifact read as "not stale"
- **CLOSED 2026-11-29 5:38 PM CST by the football-owner triage** (user "Yes, close them", answering "Close the 15 old football items in groups A and B?"; lane `football-owner`, session 617b553b). Group A (the item's own text already records it closed or verified): its heading reads "FIXED, DEPLOYED, AND CONFIRMED WORKING IN PRODUCTION".

Full evidence: `docs/reports/sim_execution_observability_report.md` §4.

**WHAT CHANGED** (`scripts/run_refresh_worker.py`, + `tests/test_season_projection_staleness.py`):

`_season_projection_should_launch(sport, artifact_path, season=, week=)` is now
the single staleness decision, used by **both** `_launch_autorun_season_projections`
and `_launch_autorun_preseason_projections` — they had the identical defect, and
fixing only the one you can see is how it survives.

**The fix is NOT "fail closed" in the naive sense.** A first-ever run has no
artifact either, so refusing on absence replaces a busy loop with a dead one.
Instead, when the artifact cannot answer "how old is this", the guard asks a
question that can be answered: **when did we last LAUNCH this target?**

| artifact | last launch | decision |
|---|---|---|
| fresh | — | skip (`artifact_fresh`) |
| stale | — | launch (`artifact_stale`) |
| **missing** | none for this target | **launch** (`artifact_missing_no_prior_launch`) — cold start |
| **missing** | < interval | **skip** (`artifact_missing_after_launch`) — THE BUG |
| **missing** | ≥ interval | launch (`artifact_missing_retry`) — backoff, not abandonment |

`SEASON_PROJECTION_ARTIFACT_MISSING` is logged on the third row, rate-limited to
once per 600s per sport — the condition was silent for the whole life of the
bug, but it is evaluated every ~30s tick and would otherwise be ~2,880
lines/day. `artifact_fresh` is deliberately not logged; it is the healthy state
and would drown the line that matters.

**A REGRESSION THE FIX ITSELF INTRODUCED, and the reason the marker changed
shape.** The launch marker is one file per sport, so a marker from week 1 would
read as "already tried" for week 2 and suppress the new week's first run for a
full 24h. `_record_season_projection_launch` now records `season`/`week`, and a
marker for a different target — **or a pre-`#389` marker with no such fields** —
returns `None`, i.e. "nothing tried yet". Mapping that unknown onto the
suppressing branch would have been the same defect wearing the opposite sign.

**VERIFICATION — and one honest caveat about it.** 12 tests. Ten drive
`_season_projection_should_launch` directly and **all ten fail against `HEAD`
merely because the function does not exist there** — that proves the helper is
new, *not* that behaviour changed. The two that matter drive the **real**
`_launch_autorun_season_projections` with `subprocess.Popen` patched:

- `test_autorun_does_not_spawn_when_artifact_missing_after_recent_launch` fails
  against `HEAD` with `Expected 'Popen' to not have been called. Called 1 times.`
  — the measured bug reproduced at the call site.
- `test_autorun_still_spawns_on_a_cold_start` passes against `HEAD` too, which is
  correct: it is the guard against turning the busy loop into a dead one.

Existing `test_run_refresh_worker_season_projections.py` + `test_nfl_preseason_calibration.py`:
41 passed, no regressions.

**STILL NOT ESTABLISHED: why the artifact is absent.** I did not read the worker
disk. The 5-minute relaunch cadence proves only that the predicate never
evaluated to "fresh". This fix stops the busy loop and **makes the condition
visible** — after deploy, `SEASON_PROJECTION_ARTIFACT_MISSING` naming
`data/nfl_source/smartsim2_projections_2026_wk1.csv` is the confirmation that
the path is wrong or the script is not writing it. That is the follow-up, and it
is now diagnosable instead of silent.

Separately, still true: the season script is pinned to `--week 1` in mid-August.

**DEPLOYED AND CONFIRMED WORKING IN PRODUCTION** — refresh-worker went live on
`239b5eba` at 20:32:22Z. The mechanism is visible, not just the outcome:

    20:57:17  SEASON_PROJECTION_LAUNCHING sport=nfl  reason=artifact_missing_no_prior_launch
    20:59:10  SEASON_PROJECTION_LAUNCHING sport=nfl_preseason  reason=artifact_missing_no_prior_launch
    21:01:21  SEASON_PROJECTION_ARTIFACT_MISSING sport=nfl  since_launch_seconds=244  interval=86400
    21:03:38  SEASON_PROJECTION_ARTIFACT_MISSING sport=nfl_preseason  since_launch_seconds=268
    21:13:44  SEASON_PROJECTION_ARTIFACT_MISSING sport=nfl  since_launch_seconds=987

**2 launches in 62 minutes instead of ~12**, one cold start per sport then
suppression by name. Zero `generate_smartsim2` processes across 100 process-table
samples.

**The `SEASON_PROJECTION_ARTIFACT_MISSING` line was checked deliberately, not
the process count.** "0 launches" reads identically whether the guard suppressed
them or NFL simply is not active — only the named reason discriminates.

#### FOLLOW-UP to `#389` — **CLOSED 2026-08-13. CONFIRMED WORKING IN PRODUCTION on its first real run.** An unrelated file decided where NFL projections were written, so the guard never saw them

**MEASURED, from the generator's own log line — not inferred:**

    script writes:  /opt/render/project/src/data/nfl_source/smartsim2_projections_2026_wk1.csv
    guard  reads :  /opt/render/project/data/nfl_source/smartsim2_projections_2026_wk1.csv

`src/data` is the **repo checkout** — ephemeral, replaced on every deploy.
`data` is the **mounted disk**. So the sim ran to completion ~90×/day, wrote a
real artifact every time, and every one was invisible to the guard and
discarded on the next deploy. `#389` stopped the busy loop; **this is why the
loop existed.**

**CAUSE.** `default_nfl_source_root()` returns the first candidate root
containing `upcoming_recs_*.csv`. The repo mirror ships that file; the mounted
disk does not. **An unrelated artifact's presence decided where projections
were written.** The probe is correct for READS — find the root that actually
holds your input — and wrong for WRITES, where the answer must be the
configured root. `source_roots.preferred_artifact_roots` already says this
about `#310`: *"does this directory contain anything" is not "does it contain
the file you asked for"*. This is the write-side corollary of a lesson already
written down and not applied.

**FIX.** `nfl_artifact_output_root()` — env var, else the shared data root, **no
filesystem probing**. Both generators and **both** guard paths call it, so
writer and reader cannot diverge again; the divergence was the whole defect and
either half alone was defensible. Resolved at call time, not import, so it
follows the environment instead of freezing at module load.

NCAAF deliberately left on its existing path — its generator has not been
audited, and generalising one sport's bug to another sport's layout would be
inventing a fact.

**HOW IT WAS FOUND, worth more than the fix.** The generator prints
`artifact_path=` and the autorun does not redirect its stdout, so the answer
was in Render logs the whole time. I had assumed the worker disk was unreadable
and that the destination would have to be inferred. **Reading the emitter beat
reasoning about it** — the same shape as `#388`, where the wrapper's own
START/END lines were being redirected into a file nobody read.

**TWO EXISTING TESTS CHANGED, deliberately.**
`test_main_writes_artifact_for_real_schedule_rows` and
`test_main_falls_back_when_no_pbp_exists_yet` redirected the WRITE by patching
`DATA_ROOT`, the READ root. **That conflation is the defect**, so they had to
change; they still assert the artifact is written with correct content, only
where they point it moved. No assertion was weakened to get green.

`test_guard_and_writer_resolve_the_same_path` fails against the pre-fix guard
with `C:/mnt/disk/nfl_source != C:/elsewhere/nfl_source`. 76 passed across the
NFL projection, season-projection and staleness suites.

**NOT YET CONFIRMED, and the three zeros do not count.** As of 23:40Z:

    artifact_path=                      0 since deploy
    SEASON_PROJECTION_LAUNCHING         0 since deploy
    SEASON_PROJECTION_ARTIFACT_MISSING  0 since deploy

No generator has run since the fix, because `#389`'s own backoff suppresses
relaunches for 24h and the last runs were 20:59 / 21:01. **The confirming
observation is a POSITIVE emission** — an `artifact_path=` line reading
`/opt/render/project/data/...` with no `/src/` — due ~21:00 on 2026-08-13. The
absence of `SEASON_PROJECTION_ARTIFACT_MISSING` is NOT confirmation: it is
absent right now only because nothing ran.

**CONFIRMED 2026-08-13 — the predicted emission arrived, on schedule and at the
right root.** The block above is left standing because it named the one
observation that would settle this, in advance, and it is worth seeing that the
prediction was met on its own terms rather than reinterpreted after the fact:

    2026-08-13T20:59:41Z  SEASON_PROJECTION_LAUNCHING sport=nfl season=2026 week=1
                          reason=artifact_missing_retry since_launch_seconds=86543
    2026-08-13T21:00:11Z  SEASON_PROJECTION_LAUNCHING sport=nfl_preseason season=2026 week=2
                          reason=artifact_missing_retry since_launch_seconds=86461
    2026-08-13T21:02:06Z  artifact_path=/opt/render/project/data/nfl_source/
                          smartsim2_preseason_projections_2026_wk2.csv

**`/opt/render/project/data/`, NOT `/opt/render/project/src/data/`.** Writer and
guard resolve the same root, which was the entire defect.

**Corroborating, and deliberately reported SECOND** — this ticket was right that
an absence cannot confirm it, so the absence is not carrying the verdict:
`SEASON_PROJECTION_ARTIFACT_MISSING` fired **30 times before** the 21:02:06Z
write and **0 times after**. Queried as its own window
(`2026-08-13T21:02:10Z -> 2026-08-14T01:07Z`) rather than inferred from result
ordering — Render returns logs oldest-first regardless of `direction`, and an
ordering-based read has produced wrong conclusions here before. A positive
control in the same window returned 5 `[refresh_worker]` rows, so the zero is a
quiet guard and not an empty window.

**Third, independent signal — the artifact's CONTENT.** The file that run
produced carries a real rating on **16 of 16** games (`rating_source` =
`prior_season_fallback`, both-sides-neutral: 0). So the run did not merely write
*somewhere*; it wrote a healthy artifact, which also proves the worker reads
`pbp_2025.csv` from the root it resolved.

**Two facts this closure establishes for whoever needs them later:**
- The ~90 discarded sims/day are gone. The busy loop existed because the guard
  could never see the output; it can now.
- The mounted disk holds the nflverse pbp on the worker's resolved root.
  Therefore a future "NFL projections are degenerate" report is **NOT** this
  defect and should be traced to file SELECTION on the READ side. That is
  exactly what happened on 2026-08-13: `load_nfl_game_projections` deduped
  candidate files by NAME across source roots and preferred a same-named
  degenerate copy, serving one constant to the board while the cards served 16
  distinct values from the healthy copy. Fixed separately.


### `#868` — **CLOSED 2026-11-28 (GOAL NOT MET): THE PROP PROJECTIONS DO NOT FOLLOW RECENT FORM TOO FAR. THEIR GAP TO THE LINE IS 50-90% NOISE. Section 8's L10-at-line slope (cheat-sheet findings 2026-11-27) is the line-ranked artefact: holding the projection and the line fixed, recent form predicts the actual POSITIVELY in NBA, NFL and NCAAF, and the actual lands 0.5-0.8 of the way back to the line. NO form-shrink built. The line anchor the user then asked for ("Build the anchor") was built and FAILED its pre-registered bar in all three sports: not on main, kept at `refs/keep/prop-line-anchor-868`** `[2026-11-28, lane sim-form-regression, session 9abb92a5, started by session local_fe0cefa8 (lane cheat-sheet-optimization, todo #862 proposal 1); findings `.syndicate/findings_2026-11-28_sim_form_regression.md`]`
- **CLOSED 6:35 PM CST 11-28, GOAL NOT MET**, on the user's "Close the lane" (session 9abb92a5, answering "Close the sim-form-regression lane as is, or override the bar for NBA?"). Lane `sim-form-regression` CLOSED. Nothing landed on main and nothing loaded; no override of the bar. The code stays at `refs/keep/prop-line-anchor-868` (`a503d67d5`). The lesson is in `learnings.md` (2026-11-28, a line anchor flattens only line-ranked tables). The open leads went to `.syndicate/leads.md` (2026-11-28, sim-form-regression): the NFL pregame game-context multiplier may be inert; the inputs the line has that the engines lack; Sim vs the line compares a mean with a median-like line. #862 already carries the falsification of section 8's engine reading.
- **Status 2026-11-28 2:00 PM CST: THE ANCHOR FAILED ITS BAR; nothing landed.** The user typed "Build the anchor" (session 9abb92a5, before 1:42 PM CST).
  - Built: `prop_line_anchor.apply`, which pulls the pregame prop MEAN (`projection.projected`) toward the group's main line by a per-sport LAD g. It is called from `board_enrichment.attach_projections`, behind `SYNDICATE_PROP_LINE_ANCHOR` (absent = off). 15 tests pass, plus the fitter `scripts/fit_prop_line_anchor.py`. Kept at `refs/keep/prop-line-anchor-868` (`a503d67d5`); NOT on main.
  - Fit g: NBA 0.49, NFL 0.90 (ceiling), NCAAF 0.51. Holdout against the bar pre-registered in `985aee384`:
    - bar 1 holds: section 8's 0.7-1.0 bucket goes -20.8% -> -3.4% (by construction, a line-ranked table);
    - bar 2 fails in NFL and NCAAF: 0.440 / 0.404 of actuals above, against the line's own 0.446 / 0.407;
    - bar 3 fails: the x_f-ranked table worsens, pooled +19.9 pts [+6.1, +24.8] and NBA alone +3.5 [+0.6, +5.7];
    - bar 4 fails in NFL: it keeps 16% of the sim-backed set.
  - ROI is unchanged within noise (pooled -6.2% -> -5.8%).
  - For lane cheat-sheet-optimization: the football Sim-vs-the-line holdout splits by side (NCAAF overs -25.2% on 232, unders +11.0% on 172). `sim_edge` compares a MEAN with a median-like line. The structural question is theirs. No side is proposed for exclusion.
  - An override of the bar is the user's call (findings, last section).
- **Status 2026-11-28 11:00 CST:** pre-registered H-A FALSIFIED in all three sports, both windows; H-B holds.
  - The fleet cheat sheets 10-15..11-27: 13,010 rows. Fit 10-15..11-12, holdout 11-13..11-27.
  - b_l = NBA 0.54 / 0.59, NFL 0.80 / 0.75, NCAAF 0.50 / 0.76, NHL 0.30 / 0.31 (fit / holdout).
  - Per market, b_l ≈ 1 for NBA points, P+R and rebounds and for NFL receiving and rushing yards: no information beyond the line.
- **Decision (ANSWERED 11-28, "Build the anchor"; built, FAILED, see the 2:00 PM status):** whether to build a per-sport trust weight toward the line, default-off and window-gated.
  - Measured on the mean: it flattens section 8's holdout table (0.7-1.0 bucket -20.8% to -3.1%) and improves Brier beyond noise (NBA -0.0071, NFL -0.0259, NCAAF -0.0114).
  - Against it: still worse than the market, no ROI gain on the sim-backed side, and the naive mean pull biases football's mean +9-10% low (lines sit near the median).
  - So it would go on the probability or a median.
- **Engine owners (the real lever is the inputs the line has):**
  - NBA minutes and teammate availability (`basketball-scenario-calibration`, `nba-lineup-pools`).
  - NFL: no target or snap-share step. The pregame game-context multiplier may be inert (an inference from code, unverified; a population check is owed).
  - NCAAF: receptions stand in for targets.
- **For lane cheat-sheet-optimization:** #862's status line and section 8's engine read ("follows recent form further than outcomes do") are overturned by this test. That lane owns that text.

### `#860` — **CLOSED 2026-11-28 (GOAL MET): EVERY ST. LOUIS BLUES GAME MISSES ITS NHL LIVE LANE: the lens names the club "St. Louis Blues", the odds rows say "St Louis Blues", and `live_gameline_join._norm_team` keeps the period, so a Blues game's moneyline and puck-line rows never carry a live model (fleet 11-21 6:43 PM CST: every other live NHL game all, New Jersey @ St. Louis 0 of 1; 11-22's Edmonton @ St. Louis the same). Fix ON MAIN `cb98b201a`, DEFAULT OFF: NHL opts into the existing team-alias fallback behind `SYNDICATE_LIVE_GAMELINE_NHL_TEAM_ALIASES` (absent = OFF); switching it on is a BETTING CHANGE, the user's call, queued for the 11-24 window** `[2026-11-22, lane nhl-live-join-stl-alias, session d58574cb (rail monitor); user "Yes, build it" 11-21 ~8 PM CST; findings `.syndicate/findings_2026-11-21_layer2_rail_monitor.md` flag 4]`
- **LOADED 2026-11-24 08:30:37Z (2:30 AM CST) in the 11-24 window batch** (deploys.md 2026-11-24 08:30:10Z (the 11-24 window batch DEPLOY entry); register BC-069): SYNDICATE_LIVE_GAMELINE_NHL_TEAM_ALIASES=on in refresh-worker and web. The reading at the first live St. Louis Blues game is owed.
- **IN THE 11-24 WINDOW BATCH (2026-11-23 8:10 AM CST)** as CHANGE M of task `nfl-level-refit-load-1120` (2:15 AM CST 11-24; droppable). User "yes, have the rail monitor add J to the batch" (to the fleet-watcher) and "Yes, add it" (session d58574cb), ~8:05-8:07 AM CST. The load is verified when the first live St. Louis game reads N of N modelled (`kit_after_up_stl.sh`, the rail monitor). Lane `nhl-live-join-stl-alias`.
- **Mechanism:** `team_aliases.chip_join_key("nhl", ...)` (map from `local_nhl_odds.TEAM_NAME_TO_ABBR`) folds both spellings to one key; the fallback is read only on an exact miss, so every pair that joins today joins identically. NCAAF's own switch (absent = ON) is unchanged; `SYNDICATE_LIVE_GAMELINE_TEAM_ALIASES=off` still turns every sport off.
- **Tests:** `tests/test_live_gameline_nhl_team_alias.py` (13: off != on, on == the same game spelled alike, exact identical on/off, NCAAF unchanged, no other sport reads it, no two NHL clubs share a key); 206 neighbouring join tests pass.
- **Replay (read-only, real fleet names, the 11-22 lens's 5 games with a stand-in live lane):** off 4 of 5 odds pairs match, on 5 of 5; the one change is Edmonton @ St Louis Blues via `team_alias`.
- **Load kit:** `C:\tmp\w1124_stl\kit_env_stl.sh check|apply|restore` (one GLOBAL line in `local_production.env`, then the window's drained down/up; self-tested 11-22 11:18 AM CST on a dummy file, real file unchanged, key ABSENT on all three roles). After the load, during a live Blues game: `kit_after_up_stl.sh` must read St. Louis N of N h2h/puck rows modelled, like every other NHL game. If not loaded 11-24, 12-08.
- **Not covered by this fix:** NHL live TOTALS stay unpriced by design (no total distribution, findings 11-13).
- **11-24: no St. Louis Blues game**, so CHANGE M's live reading waits. The first game since the load is STL @ NYI, 6:00 PM CT 11-25. The rail monitor's one-shot runs `kit_after_up_stl.sh` at 7:07 PM CST, during the game.
- **11-25 7:12 PM CST (01:12:00Z 11-26): READING MET** at STL @ NYI (P2 18:48): the kit read St. Louis 2 of 2 rows with a live model, like every other live NHL game (11-21: 0 of 1); on the full grid the moneyline is priced by the live lane and the puck line is display-only, as on every game. Two not-misses: the first intermission at 01:07Z, and a moneyline quote over the 120 s ceiling at 01:11:31Z (fresh 19 s later). Closing lane `nhl-live-join-stl-alias` (and this item) is the user's call. deploys.md 2026-11-26 01:12Z; `.syndicate/findings_2026-11-25_layer2_rail_monitor.md`.
- **CLOSED 10:10 AM CST 11-28** on the user's "3: yes if completed" (session d58574cb). Completed: tests, the 11-24 window load (BC-069) and the 11-25 live reading (St. Louis 2 of 2 with a live model) all ran. Lane `nhl-live-join-stl-alias` CLOSED (GOAL MET).

### `#837` — **CLOSED 2026-11-19 (GOAL MET): NHL LIVE PROPS LEAVE THE BOARD WHENEVER THEIR ONE CAPTURE CLOCK LAPSES PAST 300 s: they rode only the shared live sweep (median gap 335 s), so 33 of 76 NHL overlay builds on 11-17 carried no props. An NHL in-play props pull (`9f911cb98`) is LOADED since 2026-11-18 14:05:39Z (BC-047); the first NHL night's reading (11-18) MET all 5 registered metrics: 2 drop builds of 315, 0% of in-play time without fresh props (a lapsed line keeps dropping, user 11-18)** `[2026-11-17, lane nhl-inplay-props-drop; `.syndicate/findings_2026-11-17_nhl_inplay_props_drop.md`]`
- **STATUS 2026-11-19 7:45 AM CST: GOAL MET, closed** (user "Close and archive"; lane `nhl-inplay-props-drop` CLOSED). The scheduled reading `nhl-inplay-props-first-night-reading-1118` (main `a24c7c7b2`) met all 5 registered metrics on the 11-18 night. The 2 whole-overlay empties (props < 60 s old) are an untraced lead in `.syndicate/leads.md`, not part of this item. The switch stays ON; rollback = remove the env line + a drained full down/up (a revert may load outside a betting-change window, `--outside-window "revert: ..."`).
- **Cause (measured 11-17, read-only):** NHL's live props are written only by `refresh_nhl_oddsapi.py` inside the live sweep. The overlay keeps a live row while `seen_age_seconds <= 300` (`book_grid_artifact.is_inplay_fresh_row`).
  - 18 captures, median gap 335 s, max 1,869 s.
  - 76 of 76 builds split at 300 s: 43 with 464-956 rows (capture 3.8-298.3 s old), 33 with 0-99 rows (327.8-1,825 s).
  - No fresh props for 53% of the in-play window, 22% before the NHL step hangs began.
- **Built, OFF:** `syndicate/features/nhl/inplay_props_lane.py` + `scripts/refresh_nhl_inplay_props.py`, on the live-odds-worker's capture thread.
  - Every 120 s, live games only, one call each, the sweep's own prop markets and books, through the sweep's own writer.
  - Never calls either NHL API (api-web or the stats REST, where the 11-17 sweep stalled; todo #838).
  - Switch `SYNDICATE_ENABLE_NHL_INPLAY_PROPS_AUTORUN` (absent = OFF); interval `..._INTERVAL_SECONDS` (120), kill `..._TIMEOUT_SECONDS` (90).
- **Cost:** ~5 credits per live game per pull. That is ~4,300 on an 11-game night (upper estimate), 0.09% of the 5M monthly cap.
- **LOADED 2026-11-18 14:05:39Z (8:05 AM CST), user "Yes, load it":** `LIVE_ODDS_WORKER__SYNDICATE_ENABLE_NHL_INPLAY_PROPS_AUTORUN=1` in `local_production.env`, then a drained full `down`/`up` at `2ae0c646a` (no ff), BC-047; deploys.md 2026-11-18 14:05:18Z. Rollback: remove the line and run a drained full `down`/`up`.
  - The code also needs the fleet at `9f911cb98` or later.
  - Claims + preflight; `betting change: yes`, because live NHL prop prices reach the board and its in-play rows.
- **Verify:** `NHL_INPLAY_PROPS_LAUNCHED` / `[nhl_inplay_props] PULL` lines in live-odds-worker.log, plus the findings file's join on the next NHL night.
  - Predicted: <= 1 drop build per hour and <= 5% of in-play time without props, vs 11-17's 9-13 per hour.
- **READING 11-18 night (read 2026-11-19 12:30 AM CST): MET.** 0 of 157 live pulls with errors; live-pull gap median 125 s, max 154 s (n=156); 1,166 credits over 173 pulls; drop builds per hour <= 1 (2 of 315 builds, both whole-overlay empties with props 55-57 s old, at a game coming live and the last game ending); 0 of 19,605 s without fresh props (11-17: 53%). Safety clean. Closing the lane is the user's call; deploys.md 2026-11-19 06:35Z.
- **Display, DECIDED 2026-11-18 7:42 AM CST** (the user, this session: "Drop it (today)"): a lapsed line keeps dropping. No carry of the last price is built.
- **Related:** I-22 (lane odds-lane-sport-deadline) owns the sweep hang. After the first failed full generation, every later live sweep was `--mode full` again, because predictions stayed > 30 min old. That loop was sent to that session 11-17 ~02:50Z.

### `#849` — **CLOSED 2026-11-18 (MEASURED, NOT BUILT): BACKGROUND BUILDS AT FULL PRIORITY SLOW THE LAYER 2 BOARD -- far-dated soccer builds cost the evening board ~6 s per build and ~19 s of a 371 s publication gap, but the board is not waiting for a CPU (run-delay share 0.005-0.007), so `nice` cannot buy it back** `[2026-11-18, the rail monitor's lever L-d, recorded by lane product-optimization-program (M4); taken and closed by lane board-build-priority, session b2be7822]`
- **Verdict: do not build the `nice 10` switch.** Findings: `.syndicate/findings_2026-11-18_board_build_priority.md`; scripts and data `C:\tmp\bbp_849\`. Fleet read-only, nice 19, 7:16-7:55 PM CST.
- **Launcher (confirmed):** refresh-worker's soccer WEEKLY autorun (`run_refresh_worker._launch_autorun_soccer_weekly_refresh`), one league-date unit per launch (`--phase live --soccer-leagues L --soccer-date D`), 30 units, 300 s spacing. The 4:22 / 4:55 / 6:14 PM builds were units eredivisie 11-22 (pid 282290), championship 11-24 (290890) and epl 11-23 (342046). Not #840. 387 of 391 units 11-16..11-18 were dated today+2 or later.
- **Cost (762 board builds 11-16..11-18, within Central hour):**
  - A build fully overlapped by a far unit: +12.9% [+5.6, +20.2] wall. The extra is board CPU-seconds (+23.4 s), not off-CPU (-1.3 s [-3.7, +1.0]).
  - Evenings 5-11 PM: 2.4% = 6.1 s per build. Far units are 0.13 of one core there.
  - Publication gap (the rail monitor's metric): +36% [+4.4, +67.5] per full overlap, mean 5.2% = 19.4 s of 371 s.
- **Mechanism:** a slower CPU-second, not a queue. The board child's run-delay share was 0.007 with a nice-0 unit beside it and 0.005 without; PSI cpu some 0.017; 12 vCPUs at load 5-10. Windows read 67.5% of nominal clock with a unit vs 74.8% without (descriptive, one window). `nice` leaves the build on its own vCPU at the same power.
- **Not worth a window slot:** `nice 10` ON would still be a betting change (a niced build can finish later and delay priced inputs for today+2 and later; learnings 11-18), for a predicted < 2% board change (P1). The only lever that could recover the cost is holding far units out of 5-11 PM: worth at most ~19 s of gap, also a betting change, and it does not reach the 300 s target (P2). That is the user's call if wanted in a batch.
- **Where the load really is:** today's live work plus the Windows side and the host clock. Each co-running busy core costs the board ~13% per build, whatever its nice value. Pre-registered P1/P2: findings §5.

### `#829` — **CLOSED 2026-11-18 (GOAL MET): WNBA BOX-SCORE POLLS ASKED FLEET WEB ABOUT DATES WITH NO WNBA GAMES: 29,449 of 100,005 web requests (29.4%) 10-31..11-17, 1,614 of 2,408 (67.0%) on 11-17. Now decided PER DATE from `schedule_<YYYY>.csv`; an unknown schedule polls and says why. The June 03-05 calls were TESTS reaching the fleet, not a stuck backfill** `[2026-11-17, lane wnba-boxscore-polling-per-date; rail monitor I-14, user "start the WNBA box-score polling session"]` — ON MAIN `920c19e70`; **LIVE-CAPTURE HALF LOADED 2026-11-17 23:22:26Z** (claimed live-odds-worker TERM, user "Load it"): `live_player_boxscore` to web 43/h -> 0 (deploys.md 23:22:26Z + 23:54Z); **settlement half NOT LOADED** -- loads at the next refresh-worker restart (refresh-worker was never idle in the live evening, deploys.md 23:46Z)
- **STATUS 2026-11-18 4:21 PM CST (22:21Z): GOAL MET, closed** (scheduled task `wnba-829-readings-1118`, read-only; deploys.md 2026-11-18 22:21Z; lane `wnba-boxscore-polling-per-date` CLOSED).
  - Settlement half LOADED by the 08:02:54Z refresh-worker TERM at `3920a2d4d`. First `WNBA_BOXSCORES_COUNT_SKIPPED date=2026-11-18 reason=schedule_has_no_games` at 08:10:14Z; 354 skips by 22:17Z, 0 SLATE_UNKNOWN, 0 DISAGREES. `count_only` to web went 30-32/h -> 0 after 08:10:14Z.
  - Live capture: still 0 `live_player_boxscore` on 11-18.
  - Suite window 08:00-09:30Z: 0 fixture-date requests (80 on 11-17), on a PARTIAL run. Chunks 1-2 of 8 completed and chunk 3 stopped at 86% at 08:27:54Z; the leak-spy file ran in chunk 1. Daytime fixture requests: 549 on 11-17, 0 on 11-18.
  - Recycles 19:51-21:52Z: 10.46 -> 3.96/h, NOT attributable. The `db6a395ed` hard-recycle stagger loaded on web at 19:14:22Z, and non-WNBA requests halved. WNBA share of web requests 58.0% -> 0.0%.
  - The January 2027 `schedule_2027.csv` check below stays scheduled. It is copied into todo.md's "Operational notes worth not rediscovering", so it is read without opening this archive.
- **Callers:**
  - live-odds-worker's live capture (`live_lens_loop._run_live_lens_tick_for_sport` -> `/wnba/api/live_player_boxscore`): ~1,000-1,160 a day, p50 731 ms;
  - refresh-worker's settlement count (`intelligence_state._refresh_wnba_boxscores` -> `/wnba/api/final_player_boxscore?count_only=1`, today + yesterday): ~550-770 a day;
  - tests: ~76 a day in the nightly suite's 08:14-08:58Z shards plus daytime runs. They fell back to `http://127.0.0.1:10000`. Postgame backfill EXONERATED (ESPN direct, settled hourly).
- **Fix:**
  - `syndicate/features/wnba/slate_schedule.py` `wnba_slate_verdict`: skips only on a readable schedule with rows and none on the date; `date_est` OR `date_utc`; the cards context can only un-skip;
  - both callers log `*_SKIPPED` / `*_SLATE_UNKNOWN` by reason;
  - ungraded WNBA orders on the date overrule an empty schedule;
  - `tests/conftest.py` pins `SYNDICATE_WNBA_LIVE_BOX_BASE_URL` to `127.0.0.1:9`.
- **Tests:** 24 in `test_wnba_slate_schedule.py` + `test_wnba_box_polling_per_date.py`; both reachability tests fail on the pre-change code.
- **Validated on the fleet schedule:** 0 dates where ESPN had finals and the schedule lists none (75 producer dates, 132 box files).
- **Load:**
  - an ff of `~/Syndicate` plus a TERM of live-odds-worker (live capture) and of refresh-worker (settlement; check for an in-flight MLB sim first);
  - web is not touched; betting change: no;
  - the test-leak half needs no deploy (`ci-checkout` follows main).
- **Owed after a load:** WNBA box share of web requests and web recycles per hour, before vs after (`C:\tmp\wnba_boxpoll\measure.py`). Before, 19:52-21:52Z 11-17 (to the 21:52:41Z down/up): 224/386 = 58.0%, 10.46 recycles/h; 92 of the 224 were test leaks. Also owed: tonight's suite window (08:14-08:58Z 11-18) with 0 June/September `final_player_boxscore` requests.
- **SCHEDULED CHECK, first week of January 2027:** `schedule_2027.csv` will not exist, so every 2027 date is UNKNOWN and polls at the old rate (`reason=schedule_absent`) until `fetch-schedule` writes one with rows. This is deliberate (unknown never skips). Count `WNBA_LIVE_BOX_SLATE_UNKNOWN` in `live-odds-worker.log`; if `fetch-schedule` never writes 2027 in the offseason, decide what may stand in for it (per date, never a season flag).
- Findings: `.syndicate/findings_2026-11-17_wnba_boxscore_polling.md`.


### `#822` — **CLOSED 2026-11-16 (GOAL MET): THE SESSION-START HOOK RAN PAST ITS 20 s TIMEOUT (primary tree 16.1-25.1 s, 3 of 5 runs over), AND A KILLED HOOK DELIVERS NO DIGEST. Every python check now starts at once through `scripts/session_start_jobs.py`, and one `wc` replaces 30 forks: 2.5-5.8 s, stdout byte-identical** `[2026-11-16, lane session-start-hook-runtime, session 2f342db9; lead from lane betting-change-session-check (#815)]`
- **STATUS 2026-11-16 8:05 PM CST (02:05Z 11-17): GOAL MET, closed.** On main `73398cdf4`, and on the primary tree since the 01:57:41Z `primary_tree_ff.py --apply`.
  - Same-instant A/B on the primary, 5 pairs: old 10.9-12.3 s, new 2.7-5.4 s, stdout `cmp`-identical every pair (2056 B).
  - Worktree, 3 pairs: old 15.5-23.2 s, new 3.5-5.8 s.
  - The new hook ran 2.5-2.9 s untraced in 5 runs on the primary. The baseline was 16.1-25.1 s, at higher load.
  - 29 tests pass (`tests/test_session_start_jobs.py`): fail-open with no python, with the runner missing or dead, and with each script missing; off != on for every result.
  - Tables: `.syndicate/findings_2026-11-16_session_start_runtime.md`.
- **Why:** nine python calls ran serially (coherence alone 5.5-14 s; `check_lane_invariants` 2.7-6.8 s, CPU-bound in `lane_claims.sections_are_disjoint`). The state-size loop also forked `wc` + `tr` per file: 30 forks, 3.6-13.7 s.
- **Not done (lead):** `lane_claims.sections_are_disjoint` is now the critical path (1.7 s concurrent) and also runs in `lane-guard`; memoising `_mask_backticked` per section looks like most of it.
- **LEAD FOLLOWED 2026-11-17 10:00 AM CST (16:00Z), lane `lane-claims-parse-memo` CLOSED, GOAL MET, on main `39d144d7c`:** `check_lane_invariants.py` serial 1.91 -> 0.63 s (3.0x, primary tree, 7 alternating pairs; 4.3x and 3.2x in two more windows), 2.35 -> 0.96 s alongside the other eight checks (all nine done 2.35 -> 1.25 s). All three tools are byte-identical, and 60 historical `lanes.md` revisions gave 0 differences. Three levers: `sections_are_disjoint` parses once per text, `_mask_backticked` is a split/join, and `upstream_lane_slugs` makes one `git cat-file --batch` call. `lane-guard` never called the text form: its parser cost is ~25 ms of a 0.44-0.68 s Edit. New critical path: `check_lane_claims.py` (1.2-1.3 s concurrent). Findings: `.syndicate/findings_2026-11-17_lane_claims_parse_memo.md`.
- **AND `check_lane_claims.py` 2026-11-17 10:35 AM CST (16:35Z), lane `lane-claims-checker-speed` CLOSED, GOAL MET, on main `3eacafa2a`:** serial 1.29 -> 0.59 s (2.2x, primary, 9 alternating pairs), 1.85 -> 0.94 s alongside the other eight checks, and all nine done 1.85 -> 1.04 s. stdout + rc were identical in every pair. The lever: `_near_miss` ran difflib over all 21,556 basenames for each of 19 unresolved claims (409,564 candidates). `_close_basename` now drops beforehand only candidates difflib would drop itself (its length window, plus an absent-character bound on `quick_ratio`), which leaves 8,288. Findings: `.syndicate/findings_2026-11-17_lane_claims_checker_speed.md`.
- **AND `check_lane_invariants.py` AGAIN 2026-11-17 11:20 AM CST (17:20Z), lane `lane-invariants-speed-2` CLOSED, GOAL MET, on main `c90cf454e`:** serial 0.84 -> 0.47 s (1.8x, primary, 9 alternating pairs), 1.21 -> 0.81 s alongside the other eight checks, and all nine done 1.21 -> 1.01 s. stdout + rc were identical in every pair. Four exact rewrites:
  - archive headings found in the raw bytes (no 9 MB decode and newline translation);
  - origin/main's `lanes.md` fetched first, the other ledger files only when a wanted slug is missing;
  - `claim_groups` compares only same-basename or directory spellings;
  - `sections_are_disjoint` shares one cached `_claims` walk and checks only the holders that can match.
  `check_lane_claims.py` is the critical path again. Findings: `.syndicate/findings_2026-11-17_lane_invariants_speed_2.md`.

### `#775` — **CLOSED 2026-11-14 (GOAL MET): NBA prop rows for book-named players the engine spells differently (Herb/Herbert Jones, Paul Reed Jr, Bobby Portis/Portis Jr., ...) get the pregame model, edge, face, side and recent form, from one resolution stamped at the NBA prop join (`c468657e5` + the face fix `c8d79b8ee`, both loaded). The last owed reading: Bobby Portis's served rows on DET @ MIA 11-14, 20 reads, his face on every row** `[2026-11-10, lane nba-prop-engine-name-join, session 2ba5509d]`
- **STATUS 2026-11-14 7:25 PM CST (01:25Z): GOAL MET, closed.** Served board, tonight's DET @ MIA (tip 01:10Z 11-15), read-only watcher every 15 min from 15:28Z 11-14 to 01:21Z 11-15: 40 reads, Portis rows on 20 of them (3 rows from 20:32Z, 6 from 22:03Z, 7 from 00:05Z, 4 live after tip). **Every Portis row on every read carried his face** (`.../headshots/nba/latest/1040x760/1626171.png`, his NBA id; `props_predictions` files him as 1626171), with `engine_player_name` `Bobby Portis Jr.`, `player_side` home, and a `sim_projection`. The pregame rows carried `model_edge_pct` (e.g. rebounds 4.5: -1.01). On his 4 live rows at 01:22Z, `sim_projection`, `sim_ladder`, `projected`, `player_side`, `headshot_url` and `recent_values` were 4 of 4. Every NBA prop on every read had a face (e.g. 488 of 488 at 01:21Z). **Lead, outside this lane's pregame goal (being read):** on live NBA props at 01:22Z (5 games, 488 rows), `model_edge_pct` was on 1 of 16 rows of split-name players against 284 of 472 plain-name rows. Per player, 4 of 5 split-name players had no live edge row, against 16 of 66 plain. The field that separates them is `actual` (the live stat so far): Portis None, Herb Jones 5.0, Bam Adebayo 0.0. That is confounded: 4 of the 5 (Portis, Paul Reed, G.G. Jackson, Ron Holland) are bench players 12 min after tip, and the one starter, Herb Jones, has a live edge. Two more read-only reads at 02:05Z and 02:35Z (`C:\tmp\nbaname\liveedge_watch.sh`, log `liveedge_watch.out`) tell "not in the game yet" from a live-stat name miss.
- **Lead RESOLVED 2026-11-14 8:36 PM CST (02:36Z): timing, not a name miss -- no item opened.** Two later read-only reads (`C:\tmp\nbaname\liveedge_watch.out`): at 02:05Z every split-name player on the live board had a live stat and a live projection (3 of 3: Bobby Portis -> Bobby Portis Jr., Paul Reed Jr -> Paul Reed, Ron Holland -> Ronald Holland II), and so did every plain-name player (62 of 62); live `model_edge_pct` on split-name rows 13 of 16. At 02:35Z: 3 of 3 and 58 of 58, edges 15 of 16. Portis's `actual` went None at 01:22Z -> 5.0 / 2.0 / 7.0 / 5.0 at 02:05Z, i.e. he had not entered at the first read. The 01:22Z gap was bench players not yet in the game.
- **STATUS 2026-11-14 9:29 AM CST (15:29Z): the face reading is still owed; tonight's game is watched.** Last night's CLE @ MIA (tip 01:10Z 11-14): Portis played (ESPN recon: 15 min, 5 pts). His props posted by the 22:47Z opening snapshot (94 quote rows), and 11 of his lines were on the board from 23:07Z to 01:07Z, each with the engine's `p_model` (`nba_smart_sim_ladder`, `model_probability_cal`), as teammate Bam Adebayo's lines are (decision record `2026-11-13.pregame_lines.jsonl.gz`, 11 of 11 with a `p_model`). **The face is still unread:** `headshot_url` is stamped only on the served board, and no saved artifact keeps it (searched the decision records, opportunity_population, clv_price_trail, clv_departures, venue_odds, execution_exits_archive: 0 `headshot_url`). The only served read, 19:58Z 11-13, came before his props posted (0 Portis rows). Tonight's DET @ MIA (tip 01:10Z 11-15): at 15:28Z the served board had 37 MIA props for 10 players, all with a face, and 0 Portis rows. A read-only watcher (`C:\tmp\nbaname\portis_watch.sh`: one board read per 15 min, log `portis_watch.out`) runs until the first read after 01:20Z. Exit 0 = Portis rows seen; exit 3 = never seen.
- **STATUS 2026-11-11 5:52 PM CST (23:52Z): `c8d79b8ee` LOADED BY RIDE-ALONG: fleet ff `5c8eec41a` 18:11:22Z (lane live-gameline-quote-ceiling-120) carried it; the face is stamped in the board build (`layer2_row_context` -> `headshot_url`), and refresh-worker restarted 22:58:07Z (role_restarts.jsonl, holder live-props-evidence), web workers after 23:46Z. Read 23:50Z: Portis is MIA on the current ESPN roster and MIA has no 11-11 game, so 0 served Portis rows. Owed: Portis's served rows on MIA's next slate.**
- **STATUS 2026-11-11 11:55 AM CST (17:55Z): Portis face regression FIXED ON MAIN `c8d79b8ee`, NOT LOADED.** `nba_player_identity.join_name_candidates` gives (engine spelling, book spelling), and `headshot_url`/`_player_team` take the first that resolves. Fleet replay: Portis face False -> True, the other 9 split pairs unchanged (9 resolve only on the engine spelling), today's 331 served NBA prop rows 0 changed. Load: user 2026-11-11 "Ride the next deploy": no dedicated deploy. Owed once a fleet ff carries it and its roles reload: read Portis's served rows on MIA's next slate for a headshot. His side stays None: `_basketball_teams` has no Portis under either spelling.
- **STATUS 2026-11-10 4:54 PM CST (22:54Z): served reading.** Derrick Jones (LAC@PHX) has 4 of 4 served rows with `engine_player_name`, `sim_projection`, `model_edge_pct` and a headshot. His `player_side` is None, as on every LAC row including plain names. **Regression:** `headshot_url`/`_player_team` look up `player_ids.csv` by the engine name only. The fleet csv has "BOBBY PORTIS", so `'Bobby Portis Jr.'` resolves to None where `'Bobby Portis'` gave 1626171, and his 5 served rows lost their face. Fix: try the engine name, then the book name. Not done (deploys.md 22:54Z).
- **STATUS 2026-11-10 11:06 AM CST (17:06Z): LOADED on web + refresh-worker (deploys.md 2026-11-10 17:06:54Z).** ff `c468657e5` 16:44:56Z, `reload-web`, refresh-worker TERM 17:05:11Z (drained after TOO_SOON/HOLD). Mechanism MET: the new worker's first NBA build printed `via_engine_name=0`; 0 tracebacks. live-odds-worker loads the cards-page part at its recycle. Owed: the served reading once tonight's LAC sim builds ("Derrick Jones" -> "Derrick Jones Jr.", 19 rows).
- **Why:** every name-keyed join on an NBA prop row keyed the BOOK spelling with its own key, and none knew the engine's aliases:
  - the pregame sim join (`nba_projections._match_player`, `_norm_name`);
  - face and side (`player_ids.csv` via `_mlb_name_key`);
  - recent form (`prop_evidence` `names_match`);
  - the OUT flag (`player_key`);
  - the NBA cards-page board (casefold).
  - Only the live join resolved them (`e2558013c`). The live EDGE also needs the pregame join's `market_fair_prob_over`, which is why Herb Jones's live rows showed a Live proj. but no edge.
- **Measured** (fleet book grids 11-04..11-10, fleet code `564f8dbde`): 15 player-slates and **610 prop rows** missed the sim only by spelling, 8 players, **0 ambiguous**.
- **Fix:**
  - `nba_player_identity.resolve_engine_name` (NEW) applies the live join's rule with its own key function: exact first, then a unique engine key; ambiguity refuses.
  - `nba_projections.stamp_engine_player_names` runs at the top of `attach_nba_prop_projections`, which all three grid producers reach. It stamps `engine_player_name` ONLY where the exact key misses.
  - The engine-data readers read the stamp: `_match_player`, face/side, `PropSubject`, vs-position, the Layer 2 candidate and card.
  - `player_name`/`pick_id` are unchanged.
  - The OUT flag (NBA) also matches the stamp and a unique engine key; it only ever adds a flag.
  - The cards board attributes split-name quotes.
  - New line `[nba_projections] NBA_PROP_ENGINE_NAME`.
- **Tests:** `tests/test_nba_prop_engine_name_join.py` (32, off != on, including the Gary Payton II / Gary Payton ambiguity). Neighbouring suites pass (609).
- **Replay, fleet artifacts, fleet code vs fix:** rows with an edge +66 / +57 / +130 / +239 on 11-04 / 07 / 08 / 09. 501 of 27,961 rows changed, every one stamped, and none had a value before. Face/side/recent form: OFF none, ON present (Herb Jones recent games 0 -> 10).
- **Expected on load (stated before deploy):**
  - ~60-240 more NBA prop grid rows per slate carry a projection and edge, plus those players' live rows become live-priceable. 0 other rows change.
  - Served Layer 2 gains the subset that ranks. They can be suggested and reach the venue plan, which is the money path.
  - `NBA_PROP_ENGINE_NAME ambiguous_rows=0`; `OUT_PLAYER_PROPS_FLAGGED via_engine_name=0`.
- **Load:** fleet ff + refresh-worker (Layer 2 / book grid) + `reload-web` (serve-time grid, cards page) + live-odds-worker (cards context; can ride its recycle). Claims + preflight.
- **Reading owed after the load:** the next slate where one of the 8 has props, after the sims build. Served rows carry `engine_player_name` + `sim_projection` + `model_edge_pct` + `player_side` + `headshot_url`.
- Findings: `.syndicate/findings_2026-11-10_nba_prop_engine_name_join.md`.

### `#800` — **CLOSED 2026-11-13 (GOAL MET): the shared primary checkout keeps itself on origin/main. `scripts/primary_tree_ff.py` (`d692f4e6a`) fast-forwards it only when every guard passes, and every session start launches it (`2c773a9cb`). A real session start moved it 2c773a9cb -> 10a2155b3 on its own** `[2026-11-13, lane primary-tree-auto-ff, session 386d4115; user "Push: session start"]`
- **Why:** every session loads its hooks, its git hooks and the digest from the primary checkout, and nothing moved it. It was fast-forwarded by hand 12 times 09-15..11-13 at 190-2,539 commits behind; meanwhile a hook landed on main was not live and the digest read stale ledger content.
- **Guards:** it refuses, touching nothing, on any of:
  - a linked worktree, a branch other than main, or an operation in progress;
  - staged or unmerged paths, or HEAD not an ancestor of an exact origin/main SHA;
  - a local edit the target does not carry, or a local edit to a file the target deletes;
  - an untracked or IGNORED file the target adds with other content (plain git overwrites an ignored file silently: a test shows it);
  - a file where the target needs a directory, or a case-only rename.
  A blocker or collision already equal to the target is backed up and reset or moved. Hashes are re-checked right before acting, and a failed merge rolls back.
- **Trigger:** the last command in `session-start.sh`. It runs detached at Idle priority, after 20 s, at most once per 10 min. A refusal, or no run for 24 h, prints one digest line. Off switch: `SYNDICATE_PRIMARY_FF=off`.
- **Verified:** 25 tests, 9/9 guard mutations caught, an end-to-end spawn on a throwaway checkout, the install run (29 commits, 7.5 s), and the first automatic run (4 commits, 19.4 s).

### `#798` — **CLOSED 2026-11-13 (GOAL MET): women's college basketball rows get team crests. Fix `0eb6f8d99`, LOADED 19:19:16Z (fleet ff 866e0e18e -> 0eb6f8d99 + reload-web, user "Yes, load it"). Served: WNCAAB rows with no crest 6 -> 0 of 6, NCAAB 3 -> 0 (Lindenwood); each new crest is the school's ESPN id** `[2026-11-13, lane wncaab-team-crests, session 2ba5509d; found verifying #796; user "Do this task here"]`
- **Cause:** `syndicate/features/shared/team_logos.py` `_SPORTS = ("mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab")`, so `logo_url("wncaab", ...)` returned None, and `scripts/build_team_branding_snapshot.py` had no `wncaab` entry. NCAAB's 3 crest-less rows: the fleet reads the July men's snapshot from its data disk (`~/syndicate-prod/data/ncaab_source/...`, ahead of the repo copy), and it lacks Lindenwood / Queens / Southern Indiana and has West Florida with no URL. ESPN's list today has all four.
- **Fix:**
  - `build_team_branding_snapshot.py`: `wncaab` -> ESPN `basketball/womens-college-basketball`. Snapshot `data/wncaab_source/source_artifacts/data/processed/team_branding/wncaab_team_branding.csv`: 363 teams, all with a logo URL, dated 2026-11-13. It is tracked through a narrow `.gitignore` exception, like the other sports. The fleet reads it from `~/Syndicate/data` after an ff: a candidate root under the worker's environ, measured.
  - `team_logos`: `wncaab` added to `_SPORTS`. `_COLLEGE_SIBLING` holds ncaab <-> wncaab: when the own league has no crest for a name, the other league is asked. If the school it names (same ESPN id) is in the own league with a crest, the own crest wins.
- **Why own-first and the id check:** both snapshots hold 360 of the same ids, and 358 of them have the same URL. Tennessee's women's crest is `2633_ncw.png` (the Lady Vols mark), and the men's snapshot has West Florida with no URL.
- **Tests:** `tests/test_team_logos_wncaab.py`, 10; the 4 behaviour tests each have an OFF arm (off != on). 6 source mutations each caught: no wncaab sport, no sibling, no own-id check, sibling always, id maps swapped, sibling first. 1,803 passed (2 skipped) across 84 logo, side, game-chip and branding test files.
- **Replay** (fleet, worker environ, served board 17:59Z, 3,946 rows, fleet code reproduces served crests 3,953 of 3,953 on the 17:58Z read):
  - WNCAAB rows lacking a crest 34 -> 0 of 34; NCAAB 2 -> 0 of 198; every other sport 0 -> 0. 70 crests gained, 0 already set changed, NBA prop sides unchanged.
  - All 14 schools that gained a crest map to the right ESPN id in the registries: 12 WNCAAB, plus NCAAB Lindenwood 2815 and West Florida 2697.
- **Load (as planned):** fleet ff to `0eb6f8d99`, then `reload-web`. Read at 18:13Z from fleet `866e0e18e`: 16 commits; runtime is this fix plus `engine_experts.py` (`2f4dea263`, lane live-resim-join-unscaled, CLOSED: the live_resim expert's join check reads the unscaled #780 number) and the offline `scripts/live_mechanism_outcome_gate.py` (#765). Crests are stamped in web's `_hydrate_board_response_payload` and the game chips. No refresh-worker restart: `player_side` uses crests only for props, and the college rows are games. **Owed after load:** served WNCAAB and NCAAB rows lacking a crest -> 0.
- **Not done (separate):** the fleet's men's snapshot stays July's; no job refreshes branding (only UEFA's).
- **LOADED and MET** (deploys.md 2026-11-13 19:19:16Z):
  - Served board 8 s after `reload-web`: WNCAAB rows with no crest 6 -> 0 of 6, NCAAB 3 -> 0 of 153; every other sport 0.
  - Crests by school: LSU 99, Denver 2172, West Virginia 277, Northwestern 77, Lindenwood 2815, each its ESPN id.
  - Correction to **Load** above: `engine_experts.py` is imported by no role (only the read-only CLI `scripts/engine_experts.py`), so `team_logos.py` was the only change a role loaded.

### `#799` — **CLOSED 2026-11-13 (GOAL MET): a commit that would record NEW escape damage in a ledger markdown file is refused, and a shell write that lands it is warned about at once. Guard `f636b7128`, LOADED in the primary checkout 12:08:59 PM CST; refused a damaged commit live** `[2026-11-13, lane ledger-mangled-path-guard, session 386d4115; user "Push and load it"]`
- **Why:** a Windows path that goes through string-escape processing on its way into the ledger loses its backslashes: `\t` becomes a TAB, `\202` an octal control, `\r` a CR, `\n` a line break. Repairs: `06fd70625` (108 paths, 36 files) and `962cfd89a` (66 edits, 7 more files). A new damaged path (todo #797's) landed between the two.
- **What:** `.claude/hooks/ledger_bytes.py` is the shared predicate: a C0/C1 control, a lone CR, a double-encoded UTF-8 character, or a TAB inside a `C:` path. Only damage HEAD's copy of the same file does not already carry counts.
  - `ledger-commit-guard.py` refuses the commit. Override: `SYNDICATE_ALLOW_LEDGER_COMMIT=1`.
  - `ledger-postwrite-check.py` warns after the Bash/PowerShell command that wrote it. Measured: +20 ms median per call.
  - Not flagged, on purpose: U+FFFD (todo.md quotes it in prose), other TABs, and a bare `\n` split.
- **Verified:** `test_ledger_bytes.py` 42/42, with all 10 block/warn cases failing when `introduced()` is disabled. Live after the load: the post-write warning fired and `git commit` was refused, through the hooks every session loads.
- **Loading it took a primary-tree ff first** (lane primary-tree-ff-1113, `9936ef1fb` -> `5ede12329`, 425 commits, 599 dirty files backed up, 0 lost). Hooks load from the primary checkout, so a hook landed on main is not live until that tree moves.

### `#796` — **CLOSED 2026-11-13 (GOAL MET): an NBA club the odds feed names differently from ESPN ("Los Angeles Clippers" vs ESPN "LA Clippers") gets its crest, and its players their side. Fix `eb4a43688`, LOADED 15:47:13Z (ff a133df703 -> eb4a43688 + reload-web + refresh-worker TERM 15:59:49Z, user "Yes, load it"); served: NBA rows with no crest 145 -> 0, NBA props with no side 19 -> 0 of 354, Clippers props home 18 / away 27** `[2026-11-13, lane team-logo-canonical-names, session 2ba5509d; user "Yes, fix it here"]`
- **Cause:** `team_logos._index` keys ESPN's branding snapshot only (display name, location, abbreviation: "LA Clippers", "LA", "LAC"). `logo_url`'s alias pass maps the odds feed's "Los Angeles Clippers" to the canonical "los angeles clippers" and looks THAT up in the same index, which never held it. `player_headshots.player_side` matches a player's team to a side by crest, so the roster's "LAC" (#793) found no side. Not #793's code: its roster lookup returned LAC for all 6 players.
- **Fix `eb4a43688`:** `_index` also keys each branding row's `team_aliases.canonical_team` name. ESPN's own keys win (setdefault); a canonical name two crests claim is left out; no alias map is the old ESPN-only index. Tests `tests/test_team_logos_canonical_names.py`, 8, off != on; 4 source mutations each caught; 941 passed across 54 logo / side / game-chip files.
- **Replay** (fleet `a133df703` + the file, worker environ, served board 14:34Z, 3,807 rows): fleet code reproduces served crests 3807/3807 and NBA prop sides 356/356. With the fix: NBA rows lacking a crest 176 -> 0 of 1,559; NBA props with no side 22 -> 0 of 356; crests or sides already set changed 0, every sport. New index keys: nba 1 (`losangelesclippers` -> LA Clippers), ncaab 2 (`lsuneworleans` -> New Orleans Privateers, `stthomas` -> St. Thomas-Minnesota), the rest 0.
- **Not fixed (not in the branding snapshot at all):** NCAAB Lindenwood Lions (5 rows), West Florida Argonauts (2).
- **Load (as planned):** fleet ff `a133df703` -> `eb4a43688` (38 commits; runtime: this file only, plus 22 offline scripts no role runs, read 14:36Z). refresh-worker restart (the side is stamped in the board build) and `reload-web` (crests are stamped in web's `_hydrate_board_response_payload`, and the game chips). **Owed after load:** served NBA rows lacking a crest and NBA props with no side -> 0. Tonight's Thunder @ Clippers tips 03:40Z 11-14 (9:40 PM CST).
- **LOADED and MET** (deploys.md 2026-11-13 15:47:13Z):
  - Web half, same board build 8 s after `reload-web`: NBA rows with no crest 145 -> 0 of 1,453.
  - Worker half, after the new worker's first build (16:20:13Z): NBA props with no side 19 -> 0 of 354, Tracebacks 0.
  - Crest = web and side = refresh-worker is now measured.
  - Seen, not this change: WNCAAB rows have no crest (`_SPORTS` excludes `wncaab`; no WNCAAB branding snapshot on the fleet).

### `#791` — **CLOSED 2026-11-12 (GOAL MET): NCAAF live rows whose ESPN team name differs from the odds feed's now join their live re-sim lane, through the vetted canonical-pair map (exact key first, ncaaf only). LOADED 15:25:08Z 11-12 (user "Load all three"). Served Louisiana Ragin' Cajuns @ UL Monroe (alias-only): 10 of 10 / 13 of 13 / 19 of 19 rows with a Live proj., the shortlist joining 55-65 rows a read through the alias; the exact-match control unchanged** `[2026-11-12, found by lane ncaaf-live-segment-display while reading #785; fixed by lane ncaaf-live-join-team-alias, session d979fc08]`
- **Measured** (served board, `C:/tmp/ncaafseg/matchup_probe.py` 02:46Z 11-12 + `seg_probe.py` 01:05Z / 01:50Z): UMass @ Toledo live rows with a Live proj.: full-game totals 0 of 4, spreads 0 of 1; segment 0 of 12. The other two live NCAAF games: full-game 23 of 23, segment 28 of 28 of the rows the #785 grade allows.
- **Cause, traced:** the fleet's NCAAF live lens (keyvalue `live/ncaaf_live_lens.json`, generatedAt 2026-11-11T20:45:59-06:00) holds a `live_resim` lane, with all 6 segment blocks, for `Massachusetts Minutemen @ Toledo Rockets`. The board's odds rows say `UMass Minutemen`. `live_gameline_join` keys the index and the row lookup on exact normalized names (`_norm_team` :1731; index :1917; lookups :2052 / :2085 / :2178), so every row of that game refuses `no_live_gameline_projection` (20 of 172 considered at the 02:45:06Z `LIVE_GAMELINE_JOIN sport=ncaaf`).
- **Size, one read (11-12 02:5xZ):** of the board's NCAAF team pairs, 2 miss the lens on exactly ONE name: (`umass minutemen`, `toledo rockets`) and (`louisiana ragin cajuns`, `ul monroe warhawks`). The rest miss on both names because their games were not in that night's lens, so this read cannot size the gap beyond those 2.
- **Pre-existing**, not caused by #785: full-game rows miss the same way. **Prior art, read first:** `todo_closed.md` (~line 263): a registry with no `UMass` alias, where a loose fix made `MAS` resolve to `UMass Dartmouth`. An alias here must be an explicit pair, never a fuzzy match.
- **Sized over the season** `[2026-11-12, lane ncaaf-live-join-team-alias]`.
  - Method: the fleet, read-only, `C:/tmp/ncaafseg/alias_size.py`. Every non-inplay NCAAF book grid 2026-10-01..11-21 (34 dates) against the producer's own ESPN read (`poll_ncaaf_live_state._fetch_scoreboard` + `_game_from_event`).
  - Result: 433 odds-feed game pairs; 390 match exactly; **43 (9.9%) match ONLY through `team_aliases.chip_join_key`**; 0 match neither way; 0 alias keys ambiguous.
  - All 43 read correct by eye: App State, Hawai'i, Ragin' Cajuns, Southern Miss, San José State, Sam Houston, McNeese, The Citadel, UMass. About 1 NCAAF game in 10 could never join its live lane.
- **Fix (`0fe6631d7`)**, `live_gameline_join` only:
  - The exact-name key is tried FIRST, unchanged.
  - Only on an exact miss, and for ncaaf only, the lookup reads the lens games filed under the row's CANONICAL pair (`team_alias_pair_key` -> `team_aliases.chip_join_key`: the CFBD registry + hand-verified supplement, behind its collision pass; `MAS` -> None).
  - Both teams on both sides must resolve. Two games under one canonical pair are refused `team_pair_covers_more_than_one_game`, never picked.
  - All three row lookups use it (full-game, segment display, first5 observation).
  - Counted: `index_diagnostics.alias_keys` (in `LIVE_GAMELINE_JOIN index_why=`) and `rows_joined_by_team_alias` (shortlist coverage).
  - Switch `SYNDICATE_LIVE_GAMELINE_TEAM_ALIASES=off` restores exact-only (absent = on).
- **Tests:** `tests/test_live_gameline_team_alias.py`, 18.
  - Through `board_enrichment.attach_live_gamelines_for_sport` on the real producer: a renamed game's 6 rows come out identical to the same game spelled alike; an exact join is identical on or off; off != on; ambiguity is refused; an unresolvable name stays a miss.
  - 4 of 4 source mutations caught. 1,270 passed across the 63 test files that touch the join.
- **Reachability on production inputs, before the load:** the sizing ran `chip_join_key` under refresh-worker's own environ against the fleet's registry, and all 43 pairs resolved.
- **Loaded** 15:25:08Z 11-12: fleet ff `5b30d2415` -> `0fe6631d7` + a claimed refresh-worker TERM (user "Load all three"; deploys.md 2026-11-12 15:25:08Z).
  - Boot MET: `alias_keys` in the join line, 0 tracebacks.
  - It is a live-money change: a renamed game's full-game rows are priced exactly as a matched game's are.
- **Reading MET** (served board, 11-13 02:40Z / 03:30Z / 04:20Z; deploys.md 2026-11-13 05:43:14Z):
  - Louisiana Ragin' Cajuns @ UL Monroe (ESPN `Louisiana Ragin' Cajuns`, odds feed `Louisiana Ragin Cajuns`): rows with a Live proj. 10 of 10 / 13 of 13 / 19 of 19 of the rows the grade allows. Before: UMass @ Toledo 11-11, 0 of 17.
  - Shortlist `rows_joined_by_team_alias` 63 of 126 / 55 of 121 / 65 of 128 considered.
  - Priced like the matched control (Memphis @ South Florida, unchanged at every read): Louisiana full-game 10 of 13 rows with an edge field (Memphis 9 of 13); segment rows 0 with an edge field.
  - 0 tracebacks since the boot.

### `#795` — **CLOSED 2026-11-12 (GOAL MET): college odds-feed team names that matched no ESPN school ("CSU Bakersfield Roadrunners" both leagues, WNCAAB "Montana Grizzlies", "Western Kentucky Hilltoppers") resolve by two derivation rules; LOADED 22:02-22:04Z (user "Yes, load it"); served CSUB rows 0 of 5 -> 3 of 3 keyed, both rail cards on their chips, both live re-sims anchored at tip; the audit runs hourly in the fleet watchdog, emailed on any new name (user "run the audit before each slate automatically")** `[2026-11-12, lane college-odds-feed-team-names, session 0f519972; user "still have college teams not matching" + a screenshot of CSUB @ WIU (NCAAB) and CSUB @ WASH (WNCAAB), 11-12]`
- **Cause:** the cards are real games (ESPN `401920135`, tip 00:00Z 11-13, and `401921495`, tip 03:00Z), but ESPN's registry says "Cal State Bakersfield" and the odds feed says "CSU Bakersfield". `chip_join_key` returned None, so the board rows carried no `away_key`, and the card found no chip. The same key feeds the slate's odds join and the live re-sim's margin anchor (`no_margin_anchor`).
- **Audit** (`scripts/college_team_name_audit.py`, fleet, every quote shard): ncaab 2 of 550 events, wncaab 3 of 173, on 3 names. With `986a718fd`: 0 and 0.
  - The ESPN evidence pairs each name through its opponent: Cal State Bakersfield 2 games, "Montana Lady Griz", "Western Kentucky Lady Toppers".
- **Fix:** two derivation rules in `ncaab_team_registry._odds_feed_spellings`.
  - "CSU X" for ESPN "Cal State X".
  - For wncaab, the men's registry mascot (same ESPN id) in COMPOSITE spellings only. 29 women's schools carry a different mascot, e.g. "Texas Tech Red Raiders", "UMass Minutemen", "Oklahoma State Cowboys".
  - The 11-03 one-offs these now derive are removed: "CSU Fullerton Titans", "Penn State Nittany Lions".
  - Maps: ncaab 2,018 -> 2,021 keys, wncaab 2,083 -> 2,123; 0 lost, 0 changed school.
  - Tests: `tests/test_college_odds_feed_team_names.py`, 18; 3 mutations each caught; 1,418 passed over the 57 alias test files.
- **Why it kept recurring:** 11-03 and 11-07 were the same report, each fixed by hand after a user spotted the card. The 11-03 deploy entry already said to audit the quote logs before a big slate. The audit now exists as a script: exit 1 on any unresolved name, with the ESPN spelling to alias it to.
  - **Now automatic** (user "run the audit before each slate automatically"; deploys.md 2026-11-12 22:53:02Z): the fleet watchdog audits hourly over shards from yesterday on. Any unresolved name is an EMAILED `exec:team_names:<league>` warn naming the team and ESPN's spelling (`scripts/college_team_name_watch.py`). Live since the 22:55:55Z watchdog run: 219 events, 0 unresolved.
- **LOADED** (deploys.md 2026-11-12 22:02:53Z): rows keyed 22:14:12Z; rail read 22:16:09Z with both CSUB cards on their chips. **Owed:** at the 00:00Z / 03:00Z tips, both games' live re-sims publish with a margin anchor (`no_margin_anchor` before; the anchor key is present on production quotes with the new code).
  - **Tip reading 1 of 2: MET** (deploys.md 2026-11-13 00:05:34Z). NCAAB CSUB @ WIU's first live re-sim, 00:04:46Z (6:04 PM CST), published anchored: home margin -7.475 vs raw -0.94. The offset is -6.71, from a 9-book close of WIU +9.0 and a pregame sim of -2.29, and it re-derives by hand. **Reading 2 of 2: MET** (deploys.md 2026-11-13 03:04:41Z): WNCAAB CSUB @ WASH's first live re-sim, 03:03:18Z (9:03 PM CST), published anchored: 43.31 vs raw 42.03. The offset is 1.29, from a 4-book close of WASH -43.5 and a pregame sim of 42.21, and it re-derives by hand.
- **Load** (done; tonight's tips are 00:00Z and 03:00Z):
  - fleet ff `0fe6631d7` -> `986a718fd`. Runtime: this change plus a docstring-only `nba/live_resim.py`.
  - refresh-worker TERM: Layer 2 stamps the row keys, which drive the rail.
  - live-odds-worker TERM: the college pregame sim and the live re-sim's margin anchor run there.
  - Precedent: 11-03 (`9d47c77b5`).

### `#793` — **CLOSED 2026-11-12 (GOAL MET): NBA prop rows the 2025-26 player table cannot place get their side and face from the current ESPN roster. Fix `4b9553b93`; LOADED BY RIDE-ALONG 15:25:08Z (lane ncaaf-live-join-team-alias, ff 5b30d2415 -> 0fe6631d7 + refresh-worker TERM, user "Load all three"); served: no `player_side` 111 of 339 -> 0 of 337, no headshot 26 -> 0, re-read 21:58:59Z 0 and 0 of 337** `[2026-11-12, lane nba-prop-side-face-current-roster, session 2ba5509d; user "Yes, fix it here"]`
- **Cause (fleet probe 11-11 23:49-23:51Z):** `player_headshots._player_team` / `headshot_url` read only `player_ids.csv` with a lowercase-only key. Of the 36 side-less players: 17 are filed under two teams (traded: Tyler Herro MIA/MIL, Julius Randle, DeMar DeRozan), 11 are absent (rookies, Damian Lillard), 6 miss on spelling (Luka Doncic, Michael Porter Jr), 2 are filed on their old team (Anthony Davis DAL, Nic Claxton BKN). The fleet's own `rosters_2026-27.csv` (`nba_current_rosters`, written by the props refresh) placed all 36 in their game and held a stats.nba id for all 18 faceless players.
- **Fix `4b9553b93`:** NBA side = the current roster's team FIRST, then the table; NBA face = the table's id first, then the roster's stats id (`RosterIndex.stats_id_by_key`, a key on two ids dropped). Re-read when the roster file changes; the producer's switch `SYNDICATE_NBA_CURRENT_ROSTERS` and its one-day replay rule apply. WNBA untouched. 14 tests (off != on), 283 pass across the headshot / side / roster suites.
- **Replay (fleet `5b30d2415` + the two files, served 11-12 board read 14:56Z, 339 rows):** fleet code reproduces served 339/339; with the fix face 313 -> 339 and side 228 -> 339; 0 faces or sides already set changed; OFF arm == fleet 339/339.
- **Load (as planned):** the face and side are stamped in the board build (`layer2_row_context.row_identity`), i.e. refresh-worker: an exact-SHA ff plus a refresh-worker restart (claim, idle after save). **Owed after load:** served NBA prop rows with no `player_side` and with no `headshot_url` -> 0 (or name each remaining player).
- **LOADED and MET:** the ff to `0fe6631d7` at 15:25:08Z carried `4b9553b93`; refresh-worker restarted on it (`==== start` 15:25:15Z, pid 78399). Served readings: 15:34:56Z (lane ncaaf-live-join-team-alias, the first snapshot after the boot) no `player_side` 111 of 339 -> 0 of 337, no `headshot_url` 26 -> 0; 21:58:59Z (this lane) 337 rows / 55 players on 11-12, 0 and 0. Recorded in deploys.md 2026-11-12 15:25:08Z.

### `#794` — **CLOSED 2026-11-12 (GOAL MET): fleet `local_production.py status` named the PRE-ff commit for a role restarted just after an ff once the role had aged, because WSL's /proc start time drifts ~1 s/min. It now reads the supervisor's own spawn record. On main `373a2d911` (user "Yes, push it"); takes effect at the next fleet ff, no restart** `[2026-11-11, lane fleet-status-start-drift]`
- **Symptom (live, 11-11):** refresh-worker restarted 22:58:12.6Z, 10 s after the 22:58:02Z ff to `1225c3418`, but `status` printed `code=a4127d11 STALE`. Preflight parses the same line, so a deploy could be refused, or a pointless restart run, on a false STALE.
- **Cause:** `linux_start_epoch` maps /proc start ticks to wall time with TODAY's wall-minus-boottime offset. On WSL that offset drifts: live-odds-worker pid 246202 read 22:34:48.9Z at ~22:46Z and 22:33:44.4Z at 23:39Z (64.5 s in 54 min, before its own 22:34:21Z ff). Every pid shifts alike, so ORDER read at one instant is right; the absolute time against the reflog is not.
- **Fix (`scripts/local_production.py`):** workers read `RENDER_INSTANCE_ID`'s `local-<role>-<epoch>` stamp, which the supervisor sets right before each spawn (`role_spawn_stamp`); web reads its oldest gunicorn worker's own `Booting worker with pid: N` line in web.log / web.log.1 (`gunicorn_worker_boot_epoch`), because web workers inherit the master's stamp. A record is used only if it is within max(300 s, 5% of the process age) of the /proc estimate (`_plausible`); otherwise the old estimate. `cmd_status` passes its logs dir.
- **Verified:** spawn stamps match the role logs' `==== start` lines to the second (refresh-worker 22:58:12 vs 22:58:12.6; web 08:32:11 vs 08:32:11.1). Read-only fleet run of the fixed code: refresh-worker -> `1225c3418` (deployed code says `a4127d11 STALE`); live-odds-worker and web unchanged. Tests: `tests/test_local_production.py` 53 + `tests/test_deploy_preflight.py` (106 together after the rebase), 451 across the 26 files that touch the script, Linux /proc tests on the fleet venv; 6 of 6 mutations (5 in the logic, 1 at the call site) caught.
- **Not done / not claimed:** the fleet runs the old file until someone fast-forwards `~/Syndicate`; the supervisor itself does not import this code. Measured: lanes.md / deploys.md 2026-11-11 23:5xZ.

### `#774` — **CLOSED 2026-11-12 (GOAL MET): a college game still live at midnight Central keeps its live re-sim. Fix `97cb5d477`, loaded 16:18Z 11-10; reading 1 MET 06:00Z 11-11; reading 2 MET 11-12 for the re-sim and the board's live lane (USC @ CAL: 7 post-roll ticks `prior_resimmed=1`, join `games_in_snapshot=1`). Its lines priced 0 because the college in-play odds lane stops at the roll: `#792`** `[2026-11-10, lane college-live-resim-midnight, session 8062940b]`
- **Cause:** `ncaab/live_resim.run_live_resim_tick` takes its date from `central_today_iso()`. At 00:00 CT it switches to the new date's ESPN scoreboard, so a game tipped late on the previous date is never re-simmed again. The same function runs both college loops (men's and women's).
- **Measured** (read-only; fleet live-odds-worker + refresh-worker logs 11-05 16:23Z..11-10 15:21Z = 5 midnights; ESPN `groups=50` scoreboards and summaries for 7 slates, 11-03..11-09):
  - Men's: on **2 of 7 slates** a D1-vs-D1 game was live at the roll.
    - WICH vs USC (11-08): tipped 04:00Z, last play 06:30:22Z, so **30.4 min** without a re-sim.
    - PORT @ HAW (11-09): tipped 04:59Z, at halftime at the roll, last play 07:18:29Z, so **78.5 min** (the whole second half).
  - Women's: 0 of 7. (A non-D1 game, BTHS @ HAW 11-06, ran to +78 min; it is not on the board.)
  - At both rolls the last pre-midnight NCAAB tick read `live=1 resimmed=1`. Every NCAAB/WNCAAB tick from 06:00Z to 10:00Z on all 5 midnights read `live=0`.
- **Downstream, same nights:** Layer 2's carryover (`[layer2-prior-date-carryover]`) kept rebuilding the previous date while its chip read live (11-09 06:08-06:37Z; 11-10 06:05-07:19Z, `chips_live=1`).
  - But every NCAAB `LIVE_GAMELINE_JOIN` after 06:00Z read `games_in_snapshot=0`: `no_live_gameline_projection` on every live row, `priceable=0`, `display=0`.
  - The last pre-roll joins on 11-10 priced 3-12 rows and displayed 31-42. The chip fell back to its pace block.
  - The join and the chips key `live/<league>_live_resim.json` by TEAM NAMES and never read its `date`, so the lane was the only missing piece.
- **Fix (code default ON; no env change needed to load it):**
  - The LOOP's tick (no explicit date) re-sims the previous Central date's in-progress board games first, for `SYNDICATE_COLLEGE_LIVE_RESIM_PRIOR_DATE_HOURS` after midnight CT: absent = 4 h, `0` = off, capped at 12. The latest end measured was 1:18 AM CT.
  - It runs on THAT date's inputs (odds names, anchor quotes and pregame sims, priors) and publishes those games in the same snapshot, each row stamped `slateDate`. Today's slate gets the budget they leave.
  - A quiet night costs one scoreboard fetch per tick, and nothing once every event on that date is final (`_PRIOR_SLATE_FINAL`, per process).
  - The tick line gains `prior_date= prior_live= prior_resimmed= prior_carried_forward= prior_skip=`, inside the window only and placed before `refusals=`. `live=` and the other counts include those games.
  - An explicit `date_str` re-sims that date only, as before.
- **Tests:** `tests/test_ncaab_live_resim_midnight.py`, 15, all through `run_live_resim_tick` with no date (the loop's call):
  - off != on through the env;
  - the published lane indexed by the board's own `build_live_gameline_index` on the carryover date (the hop that read 0);
  - the window (incl. the DST night), the final-slate skip, the budget split, the carry across ticks, the women's loop, the failure isolation and the tick-line field order.
  - 5 source mutations each fail at least one test. 364 passed across 15 college live / join / chip / evidence test files.
- **Loads with:** a fleet ff to a SHA containing it, then a live-odds-worker restart: its own uptime recycle, or a claimed TERM. Needs the user's yes.
- **Reading 1, MET** `[2026-11-11 06:12Z]`: every college tick 06:00-06:08Z 11-11 (10 of 10, both leagues) read `prior_date=2026-11-10 prior_live=0 prior_resimmed=0 prior_skip=slate_final`; no D1 game was live at the roll. 0 `prior_error`, 0 `worker_errors>0` in 709 college ticks, 0 Traceback frames in college code. deploys.md 2026-11-11 06:12Z.
- **Reading 2, 11-12 roll (USC @ CAL, tip 04:00Z), read 06:16Z** (deploys.md 2026-11-12 06:16Z):
  - **Re-sim MET:** 7 of 8 college ticks 06:01-06:15Z read `prior_date=2026-11-11 prior_live=1 prior_resimmed=1`. The 06:15:26Z tick read `prior_skip=slate_final`. 0 `worker_errors`.
  - **Board lane MET:** 5 of 5 NCAAB `LIVE_GAMELINE_JOIN` lines 06:02-06:13Z read `games_in_snapshot=1` from `live_resim`, displaying 4-36 rows. Before the fix, every post-roll join read `games_in_snapshot=0`, display 0.
  - **The pre-registered `projected>0`: NOT MET** (0 of 5). Every row was refused for quote age (`quote_older_than_live_pricing_ceiling` 3 of 4, `quote_older_than_the_score_the_model_saw` 1). The NCAAB in-play odds lane stopped launching at the roll (last 05:58:49Z), so the game's sportsbook quotes froze at 05:58Z. That is a different stage, filed as `#792`.
- **Same date choice elsewhere (not fixed here):**
  - **NBA** `nba/live_resim.run_live_resim_tick` (`central_today_iso()`): **2 of 7 NBA slates** had a game end after the roll (MIA @ LAC 11-04 +21.1 min, POR @ LAL 11-06 +4.9 min). At the 11-07 roll the last NBA ticks read `games=1-2`.
  - **NHL** is driven by `live_lens_loop._run_live_lens_tick` with today's date: 0 of 7 slates crossed (NYI @ SJ 11-09 ended 1.0 min before).
  - **NCAAF and NFL** re-sims are week-scoped (`run_refresh_worker._run_ncaaf_live_resim_tick`), so the roll does not hit them.
  - **`live_evidence_log`** files every row under the snapshot's `date`, so a prior-date game's rows land in the new date's file. A one-line follow-up for lane `live-evidence-log`: `game.get("slateDate") or date_str`.

### `#785` — **CLOSED 2026-11-12 (GOAL MET): live NCAAF SEGMENT rows (h1 h2 q1-q4) show a display-only Live proj. on the served board: 28 of 28 rows the grade allows on the games the join matches, 0 of 48 carrying an edge. The NCAAF live re-sim publishes per-segment blocks and the board builds NCAAF segment indexes; graded per segment** `[2026-11-11, lane ncaaf-live-segment-display (CLOSED), session d979fc08]`
- **READING 02:55Z 11-12 (8:55 PM CST 11-11), GOAL MET** (deploys.md 2026-11-12 02:55Z): served board 01:05Z / 01:50Z / 02:45Z, BUFF @ BALL, SAC @ CMU, MASS @ TOL.
  - Segment rows with a Live proj.: 1 of 6, 21 of 35, 6 of 7. On the two games the join matches, every row the grade allows shows one: 28 of 28 (the h1 spread at 01:05Z; 21 totals at 01:50Z, the 2 q4 rows mean only; 6 at 02:45Z incl. 3 q3 spreads). The misses: q1 totals (withheld by the grade), segment moneylines (0 of 6, by design) and every UMass @ Toledo row.
  - 0 of 48 segment rows carry `model_edge_pct` / `edge_vs_market_pct` / `model_ev_pct` / `live_aware`.
  - Join: `segment_is_not_full_game` 2,825 of 4,892 (11-11, 43 lines) -> 0 of 2,180 (11-12 00:33-02:45Z, 14 lines); `segment_pricing_disabled` 0 -> 1,288.
  - UMass @ Toledo showed nothing on ANY row, full-game included: ESPN's `Massachusetts Minutemen` vs the odds feed's `UMass Minutemen` under the join's exact-name key. Pre-existing; filed as `#791`.
- **Spreads loaded:** `96131f985` by a claimed refresh-worker TERM 20:15:54Z 11-11 (deploys.md 2026-11-11 20:15:54Z). Both commits are in `1225c3418`, which refresh-worker has run since 22:58:13Z (pid 250882).
- **Measured** (fleet refresh-worker log, 11-11 00:08:21-04:45:10Z, MACtion): 43 non-empty `LIVE_GAMELINE_JOIN sport=ncaaf` lines, 2,825 of 4,892 considered rows refused `segment_is_not_full_game` (25-104 per pass), display 481 (all full-game), 0 lines with a segment index. Served board 00:16-00:21Z (lane live-display-other-sports): 0 of 37 / 18 / 18 segment rows with a Live proj.
- **Cause, traced** (fleet `4793d823c`): `ncaaf/live_resim.build_game_lens` published no `projection.segments` (0 occurrences in the file); `board_enrichment` built segment indexes for ncaab/wncaab (2989) and nba (3007) only, so `live_gameline_join` saw no own index (2046), refused `segment_is_not_full_game` (2066) and never reached the display branch (2070). The inputs existed: smartsim2's per-seed `quarter_log` and the live record's ESPN linescores.
- **Fix:** segment = points already in it (score split by linescore only where needed; a hole is a named refusal) + the sim's quarters from the resume point + overtime for h2 only, binned as `segment_actuals` settles; `board_enrichment` builds NCAAF per-segment indexes with segment pricing OFF -> rows refuse `segment_pricing_disabled` and carry `live_display` only. Switch `SYNDICATE_NCAAF_LIVE_SEGMENTS` (absent = on; 0 restores the old lane and label).
- **Grade** (`.syndicate/findings_2026-11-11_ncaaf_live_segment_grade.md`; shipped function, 287 games, 6 Saturdays 10-03..11-07, 120 sims, production SP+; bar 0.150): totals h1 / h2 / q2 / q3 PASS (worst 0.141); **q4 FAILS 0.240** at quarter-end (mean kept, histogram withheld); **q1 FAILS 0.186** at kickoff, mean +1.41 high (both withheld). Margins: all six PASS (worst 0.144). Moneylines: blank by design (football quarters tie).
- **Loaded:** claimed refresh-worker TERM 18:45:45Z (pid 200205, deploys.md entry 18:45:45Z); the first post-load build (18:53:14Z) serves NCAAF `segment_index_sizes` with 6 keys (0 before). No ride-along needed a decision: refresh-worker had loaded `5c8eec41a` (#780) at 18:11:24Z on the user's yes.
- **Owed:** (a) the served reading on a live NCAAF slate (watcher `C:/tmp/ncaafseg/night.sh`, 01:05Z / 01:50Z / 02:45Z 11-12): NCAAF segment rows with a Live proj. / segment rows, and 0 carrying `model_edge_pct` / `edge_vs_market_pct` / `model_ev_pct` / `live_aware`; join `why{}` moves to `segment_pricing_disabled` with `segment_index_sizes` > 0. (b) Spreads: user "Yes, add spreads" 2026-11-11 ~19:0xZ -> `live_gameline_join._RAW_MARGIN_DISPLAY_SPORTS` += ncaaf (every segment margin graded PASS); the quote-ceiling lane's Files comma repaired to '+' (`58bc0f1b0`) so the two lanes hold different sections.
- **Id note:** `#783` was reserved for this lane by `todo_id_alloc` at 18:07:16Z (`88a140e3f`); the Kalshi fractional-fill item took `#783` in this file 49 s later without a reservation. This item moved to `#785` rather than contest it.

### `#771` — **CLOSED 2026-11-11 (GOAL MET): live game-line rows the join refuses to price get a DISPLAY-ONLY Live proj. in NCAAB / WNCAAB / NCAAF / NFL / NHL (the `#762` NBA pattern). `aa5f50ac5`, loaded 11-09 14:48Z. MET in all five on the served board: WNCAAB 6 -> 19 of 22, NCAAB evening 50 -> 244 of 260, NFL 9 -> 10 of 21, NHL 1 -> 2 of 3, NCAAF 43 -> 44 of 81; 0 added non-moneyline rows with a model edge. The join's display= vs served gap is dead quotes plus selection, traced 11-12 00:46-00:53Z** `[2026-11-09, lane live-display-other-sports, session cb29eaf2]`
- **UPDATE 2026-11-12 00:59Z (6:59 PM CST 11-11): the display= vs served gap is TRACED, item CLOSED.** The join counts every grid line; the board serves only rows observed within 300 s that win selection. NCAAF funnel (3 reads, 00:46-00:53Z 11-12): 42 / 42 / 51 grid display rows -> 5 / 5 / 8 served as display, 11 / 11 / 31 dead, 21 / 17 / 9 not selected. NCAAF segment rows were never this item's scope (`live_gameline_join.py:1307`); they are `#785`. deploys.md 2026-11-11 00:22:48Z ADDENDUM; log 2026-11-11 17:45Z.
- **UPDATE 2026-11-11 00:22Z: NCAAF MET** -- 43 -> 44 of 81 served live NCAAF rows with a Live proj. (join index=2, display=8/12; 0 non-moneyline display rows priced). The gain is one full-game moneyline. NCAAF segment rows stayed blank (no producer segment lane, inferred), and join display=12 vs 1 served is untraced. deploys.md 2026-11-11 00:22:48Z.
- **Why:** served board 2026-11-08 23:35Z, live game rows with a Live proj.: ncaab 15 of 43 (h1/h2 totals 0 of 14, h2h 0 of 2), wncaab 2 of 29, nfl spreads 0 of 7, h2h 0 of 4. refresh-worker `LIVE_GAMELINE_JOIN` 23:23Z: ncaab `quote_older_than_the_score_the_model_saw` 58 + `segment_pricing_disabled` 71, `display=0`; `LIVE_DISPLAY_SPORTS` was `{nba}`.
- **Built:** `live_gameline_join.LIVE_DISPLAY_SPORTS` + the five. College: stale quote, moneyline and half/quarter rows (totals raw; margins only where the producer anchored them). ncaaf/nfl/nhl: stale quote + moneyline. New `_display_lane_fresh`: outside NBA a display number needs a lane as fresh as a price would (college carry is unbounded). `board_enrichment` passes `segment_display_only` from the same table. Nothing prices: the table on vs off changes no row but `live_display`.
- **Decided, not built: NFL spreads stay blank.** The lane's own top-level `margin_dist` was graded a measured FAIL (closed lane `nfl-live-distribution-grade`: worst bucket 0.4290 vs `#499`'s 0.150, ~35-40% too narrow), the over-confidence that keeps college's raw margin off the display. Revisit only on a passing grade.
- **Loaded:** fleet ff `e2558013c -> aa5f50ac5` + claimed refresh-worker TERM 14:48:33Z (deploys.md 2026-11-09 14:48:33Z).
- **Verified on the served board** (live game rows with a Live proj., old code -> now on the same board; `C:/tmp/livedisp/probe.py`):
  - WNCAAB 6 -> 19 of 22 (17:21:39Z).
  - NCAAB 2 -> 16 of 18 on the first game (23:09:54Z); 50 -> 244 of 260 on the evening slate (02:05:57Z 11-10), incl. 83 half rows.
  - NFL 9 -> 10 of 21 and NHL 1 -> 2 of 3 (02:10:49Z 11-10): +1 full-game moneyline each (BUF 0.758, EDM 0.819). NFL spreads and the NHL puck line stay blank by design.
  - 0 added non-moneyline rows carry an edge or `live_aware`. Moneyline rows keep the join's own verdict, priced or refused, now with the live % beside it (the `#762` NBA pattern).
  - Readings in deploys.md 2026-11-09 17:21:39Z, 23:09:54Z and 2026-11-10 02:10:49Z.
- **Owed:** ~~NCAAF~~ DONE: MET 11-11 00:22Z, gap traced 11-12 00:46-00:53Z. Lane CLOSED 11-11 (`7af5c3426`).
- **Seen, not this item:**
  - NFL's live re-sim lane first reached the join 40 min after MNF kickoff (01:54:32Z vs 01:15Z; `sources_seen {'pregame': 15}` before).
  - Look-ahead board-date live rows keep the pregame edge (leads.md 2026-11-09).

### `#749` — **CLOSED 2026-11-11 (READ, MET) — NFL PROP ARTIFACT RELAUNCH ON ODDS (`544cbb4e`): at the week 9 -> 10 rollover the build relaunched on the week's first capture within one cooldown (`odds_newer_than_launch`, 05:36:38Z 11-10), and the missing-artifact run lasted ~1 h, not hours** — 2026-10-30, handed off from closed lane `nfl-prop-missing-odds-relaunch` (owner d81bf86d idle since 10-07) by lane `stale-lane-triage`; read 2026-11-12 00:23Z by lane `one-read-746-747-749`, session 345d60ab
- **Reading** (fleet `refresh-worker.log*`, back to 11-03; deploys.md 2026-11-12 00:28Z):
  - 04:36:21Z 11-10: `reason=artifact_missing_no_prior_launch`. The week's capture did not exist yet (every wk10 `JOIN` 03:00-05:36Z `odds_rows=0`).
  - 04:38-05:31Z: 6 rate-limited `SEASON_PROJECTION_ARTIFACT_MISSING ... artifact_missing_after_launch` lines.
  - The capture landed ~05:20Z (2,643 s after the launch). 05:36:38Z `reason=odds_newer_than_launch odds_lead_seconds=2643 overriding[artifact_missing_after_launch since_launch_seconds=3617 ...]`: the first tick past the 3,600 s cooldown.
  - From 05:36Z the wk10 join reads `sim_source=artifact odds_rows=645`; later relaunches are the normal `odds_newer` (wk10: 42). Before the fix (wk5, 10-06) the same gap was ~10 h, and would have been 24 h without a manual publish.
- Superseded owed line: "at a week rollover, grep the fleet refresh-worker log for `NFL_PROP_PROJECTION_LAUNCHING reason=odds_newer_than_launch` following that week's first odds capture within one cooldown, with no multi-hour `ARTIFACT_MISSING` run."

### `#747` — **CLOSED 2026-11-11 (READ, MET) — NBA LAYER 2 PROP PROJECTIONS: on the regular-season board 3,187 of 3,377 NBA prop rows (94.4%) carry a projection and a probability; games 6,056 / 6,126. 62% of priced prop edges are exactly 0 BY DESIGN (the book blend gives the model weight 0 on 6 of 10 stats)** — 2026-10-30, handed off from closed lane `nba-layer2-projections` (owner ed75e56a idle since 10-05) by lane `stale-lane-triage`; read 2026-11-12 00:24Z by lane `one-read-746-747-749`, session 345d60ab
- **Reading** (fleet `/api/board/layer2-shortlist`, `written_at` 00:22:12Z 11-12, date 2026-11-11, `per_sport_ingest.nba.enrichment.projections`; deploys.md 2026-11-12 00:28Z):
  - Props 3,187 / 3,377 projected, `rows_with_probability` 3,187, `rows_with_edge` 2,069. Unprojected: 177 double / triple-double (the sim publishes per-stat ladders, not joint draws), 13 player not in the sim.
  - Edge sign by side: `favours_over` 315, `favours_under` 473 (60% under among signed edges). Not a one-sided pile.
  - 1,281 of 2,069 edges are exactly 0: `nba_prop_book_blend.json` (fleet, mtime 2026-10-05) w = 0.0 for pts / ast / pa / pr / blk / threes, 0.05 pra / ra / stl, 0.1 reb. Most NBA props are served at the book's no-vig. A 2026-27 refit is a lead (`leads.md` 2026-11-11), not this item.
- The served prop probability is the NBA book blend (`served_prop_probability`, `SYNDICATE_NBA_PROP_BOOK_BLEND=0` restores the ladder).

### `#746` — **CLOSED 2026-11-11 (READ, MET) — DAILY ACCURACY SUITE: the NBA regular-season grading reading (OWED (b)) is recorded: NBA `graded`, 181 games / 24 dates, ungraded 1.63% (28d); 53 games / 7 dates, ungraded 2.00% (7d, regular season only). NCAAB registration (OWED (c)) was struck 10-12** — 2026-10-30, handed off from closed UNOWNED lane `daily-accuracy-suite` (owner 9b88f9a2 archived 09-20) by lane `stale-lane-triage`; read 2026-11-12 00:26Z by lane `one-read-746-747-749`, session 345d60ab
- **Reading** (`.claude/skills/daily-accuracy/driver.py`, rc 0; `/api/model-scorecard` `generated_at` 2026-11-11T11:30:00Z, fresh; deploys.md 2026-11-12 00:28Z):
  - 28d: 810,695 graded of 824,145 considered. Ungraded: `extra_dnp_void` 9,402 (1.14%), `push` 3,716 (0.45%), `final_score_unparseable` 332 (0.04%, all in the last 7 days; a lead).
  - Verdicts: 1 NBA cell `beats_market` (player PRA full pregame, -0.00068, 115 g); 9 `loses_to_market`, 8 of them live player props (+0.016 to +0.026 Brier, all lodo-stable).
- **Loan note:** `syndicate/features/shared/population_outcomes_espn.py` was lent to OPEN lane `cheat-sheets` (2026-10-15) "returns on close". The lender is now closed, so the file simply stays with `cheat-sheets` until that lane closes.

### `#788` — **NBA BLOWOUTS (the #787 college study, done for NBA): play-by-play was already archived (160 of 160 live-re-simmed games, all score-matched); the bench slows scoring; the live re-sim's late-blowout error is ~0, and its late close-game miss is OVERTIME, not endgame fouling. CLOSED 2026-11-11, read-only, no engine change** `[2026-11-11, lane nba-pbp-blowout-bench, session 63276f7e; user "take a look at all the game shape work NCAAB/WNCAAB session (the layer 2 rail session just did) - do this for NBA now"]`
- **CORRECTED 2026-11-11 by `#789`:** the "late close-game miss is OVERTIME" below is mostly the pre-`#763` projection, not a wrong overtime chance. 7 of the 8 overtime games came before `#763` put overtime in the projected total (live-odds-worker 2026-11-05 22:37:35Z), so each erred by its whole overtime by construction. Falsification (2)'s firing is the same omission. The blowout and bench results stand.
- **Saved, verified on the fleet:**
  - The nightly `basketball-rotation-stints` job has always covered `nba`: 2025-26 1,395 of 1,401 games match the official score; 2026-27 225 of 227 through 11-10 (the 2 misses are preseason).
  - All 160 regular-season games the live re-sim saw (10-20..11-10) are archived and score-matched.
  - `live_resim_history/` holds 8,526 fresh re-sim rows over 172 games since 10-16. No capture change was needed.
- **When (2025-26, 1,321 graded games):** the leader's starters on the floor fall to 1.2 at a 25+ lead with 8-6 min left, 1.1 at 20-24 with 4-2 left, and 1.3 at 15-19 in the last 2. That is earlier and at smaller leads than NCAAB.
- **Effect:**
  - Bench lineups score slower than starters at the same lead: 0.85 / 0.88 vs 1.02 / 0.99 x the game's first-36-min rate at 10-14 / 15-19 (CIs apart); 0.95 vs 0.98 at 25+ (overlap).
  - NBA 4th quarters barely speed up: close games with starters 1.06, against NCAAB's 1.34.
- **Our live re-sim (2026-27, 160 games, 4th-quarter ticks):**
  - Under the engine's own blowout flag: -0.4 +- 1.2 to 1.8 (77-78 games).
  - At 25+ with the leader's bench on: -1.7 +- 1.4 (35 games), a lean. The production engine does not rest the leader's starters (`blowout_bench_rest` off). Routed to lane `basketball-scenario-calibration` via leads.md; no engine change here.
  - Close games: +1.6 +- 1.6 (101). That is ALL overtime: the 8 OT games err +21 each, and without them it is -0.1 +- 1.2 (93). The open question is the re-sim's late P(overtime) (lead).
  - No level bias: Q1..Q4 all within +-1.1, every CI covers 0.
- **Pre-registered falsification:**
  - (1), a 20+ bench cell excluding 0 by > 1.5: NOT met.
  - (2), blowout vs no-flag intervals disjoint: MET by the letter in the last 6 min. The cause is the 8 OT games (without them the intervals overlap), so the clause was too loose.
- Findings: `.syndicate/findings_2026-11-11_nba_blowout_bench.md`. Study: `scripts/nba_blowout_bench_study.py --start --end [--evidence]`. Tests: 14, with 6 mutations caught.

### `#776` — **CLOSED 2026-11-11 (GOAL MET): an NBA game still live at midnight Central keeps its live re-sim. Fix `eeb2461c7`, loaded 22:07:26Z 11-10 at live-odds-worker's own recycle (no TERM); the reading across the 11-11 roll is MET.**
- **Was:** `nba/live_resim.run_live_resim_tick` took its date from `central_today_iso()`. At 00:00 CT a late West Coast game was never re-simmed again, and the board priced 0 of its game lines until the end.
  - Measured: 4 of 20 regular-season slates (10-20..11-09) had play after the roll (+56.7, +21.1 OT, +4.9, +2.6 min).
  - Fleet, 11-07 roll: the first post-roll tick read `games=0`, and every join after it read `games_in_snapshot=0`.
- **Fix:** the loop's tick also re-sims the previous Central date's in-progress games, for `SYNDICATE_NBA_LIVE_RESIM_PRIOR_DATE_HOURS` after midnight (absent = 4 h, `0` = off).
  - It uses that date's inputs and writes into the same snapshot, stamping each row `slateDate`.
  - Each date's build gets only its own rows, so the carry, stalest-first order and remembered lines continue across the roll.
  - Tests: 19 in `tests/test_nba_live_resim_midnight.py`, incl. off != on through the env; 8 source mutations, each caught.
- **Evidence (11-11 roll, OKC @ POR):**
  - The first post-roll tick, at 06:00:45Z, read `prior_date=2026-11-10 prior_games=1 prior_resimmed=1 prior_skip=-`.
  - 15 of 15 ticks read the same until ESPN's last play at 06:30:30Z. `prior_skip=slate_final` from 06:31:41Z. `NBA_LIVE_RESIM_PRIOR_ERROR`: 0.
  - Board join: 11 of 11 builds `games_in_snapshot=1`, 4 of 11 `projected>0`. The rest fell to the board-side quote stop, `#782`.
  - I re-read the fleet log at 2026-11-11 18:18Z and got the same counts.
  - The one 11-11 `NBA_LIVE_RESIM_TICK_ERROR` came at 01:21:18Z, before the roll. It was a DNS failure on the same-day scoreboard and is not in the prior-date path.
- **Records:** deploys.md 2026-11-10 18:04:43Z and 2026-11-11 06:33Z; lane `nba-live-resim-midnight` (CLOSED).
- **Follow-ups, each owned elsewhere:**
  - props after the roll: `#777`;
  - quote capture after the roll: `#782`;
  - WNBA's same gap, and the evidence-log filing rule: `leads.md` 2026-11-11.

### `#772` — **CLOSED 2026-11-11 (user "Close #772 now"): the cause is fixed and loaded, and Bobby Portis now reaches the NBA live re-sim. MET on the join log; the pre-registered served-board rule was NOT MEASURED.**
- **Was:** "Bobby Portis Jr." (2026-27 player_logs) never matched the roster's "Bobby Portis" in the NBA pregame roster filter. `_norm_name_key` keeps periods, so it strips " JR" but not " JR.". So he was absent from the engine frames, and his live prop rows had no Live proj./actual (11-07, 11-08). The recency readmit dropped Terrence Shannon Jr. the same way (he played 18 min), and the expected-minutes merge missed both.
- **Fix:** `8fc72076d` (id + canonical-key match; `ROSTER_FILTER_DROPPED` log line), loaded 2026-11-09 15:30:09Z by a fleet ff alone (the pool build runs in a fresh child per props job).
- **Evidence:**
  - 11-10 UTA_MIA engine inputs carry him (20.2 sim min).
  - In-game NBA live joins naming him `player_in_lens: False`: 18 of 20 on 11-08, 1 of 30 on 11-10. That one was 11 min after tip, before the lens went live.
  - He played 17 min on 11-10.
- **Not measured:** the served rule (Live proj. + actual on each served live row). Both one-time tasks stalled on a permission prompt.
- **Records:** deploys.md 2026-11-09 15:30:09Z, 2026-11-10 19:52:19Z and 2026-11-11 17:33:14Z; findings `findings_2026-11-09_nba_roster_filter_name_key.md`; lane `nba-roster-filter-name-key` (CLOSED). The pregame join's "Jr." gap was `#775`, live by 11-10's tip.

### `#779` — **CLOSED 2026-11-11: both halves LOADED and MET, and the goal held across the midnight roll. A live game no longer shows stale pregame edges from tomorrow's board.** Web `0290d505a` (`_drop_lookahead_duplicate_game_cards`, loaded 23:16:32Z 11-10): served live look-ahead rows 2 -> 0, live rows with an edge and no live number 2 -> 0, 0 games lost. Refresh-worker `9fee4160d` (`select_shortlist` drops a row whose game starts before midnight Central of the board's OWN date, user "Yes, fix it too"; loaded 00:30:09Z 11-11 together with `#778`'s `54c43581d`, user "Yes, load both"): the 11-11 shortlist's earlier-date rows 201 -> 0 (`before_board_date=486`), the 11-11 plans' earlier-date positions 1 -> 0 (main plan, an 11-10 WNCAAB game), no own-date game lost; web's de-dup then dropped 0 because the source was clean. Midnight reading 06:05Z 11-11: 0 earlier-date positions in all 18 plans of 11-10 and 11-11, 0 live rows with an edge and no live number, the bound dropped 0 rows at the roll, and the new look-ahead build (11-12) dropped 12 NCAAB rows on 11-11 games. Off switch `SYNDICATE_SHORTLIST_LOWER_DATE_BOUND=off`. Was: the next-day Layer 2 shortlist carried tonight's NCAAB / WNCAAB games at older lines (`_within_horizon` had no lower bound, and the NCAAB quote shard holds commence times across two Central dates). The web restate turned them live once the game tipped, no live join ever saw them, and the next-day venue plan was built from them. Left open: the NCAAB shard keying and football week-board duplicates (leads 2026-11-10). The roll's one live game, NBA OKC @ POR, lost all its rows after midnight for a pre-existing quote-capture reason, not this change (lead 2026-11-11, lane `nba-live-resim-midnight`). — lane `layer2-lookahead-live-dedupe`, session 345d60ab; `.syndicate/deploys.md` 2026-11-10 23:16:32Z, 2026-11-11 00:30:09Z, 00:48:17Z, 06:05:02Z; tests `tests/test_layer2_shortlist_lower_bound.py`

### `#770` — **CLOSED 2026-11-09: live reading MET. `check_deploy_safety`'s live-game note sees college basketball (`6817e2180`).** At 17:05:01Z (11:05 AM CST), with `anyLive` false, the note printed `WARNING: Live games in progress (wncaab: 3 live)`; the old code printed "No live games" in exactly this state. The newest `WNCAAB_LIVE_RESIM_TICK live=3` line (17:03:42Z) was the same before and after the check, and the source ages read wncaab 1m, ncaab 2m. The reading was taken on WNCAAB: men's D1-vs-D1 games tipped only at 23:00Z, and the women's league runs the same reader (`resim_snapshot_reading`, one function parameterized by sport). The verdict stayed NOT CLEAR on an unrelated board build, so the live games stayed a note. Was: "No live games" came from `anyLive`, which covers only the live-refresh loop's 7 checker sports. The note now adds the NCAAB/WNCAAB re-sim snapshot counts, names each source with its age, and prints UNKNOWN for a null, stale or unreadable reading. Caveat: the re-sim counts only D1-vs-D1 board games. At 16:57Z it read "No live games" while 1 men's and 2 women's games against non-D1 opponents were in play (`dropped_non_d1`); the board does not price those games. Follow-up `145523971` (lane `deploy-safety-live-note-d1-label`, user "Yes, relabel") labels the readings `(D1 vs D1)`; a fleet run at 17:17:39Z read `wncaab: 3 live D1-vs-D1`. — lane `deploy-safety-live-note-sports`, session 8e61bcf3; `.syndicate/deploys.md` 2026-11-09 17:05:01Z; `state_worker.md` `[local-production-host]`

### `#732` — **CLOSED 2026-10-27: forward reading MET. 10-24/25/26 passed the old 32 MiB cap with 0 openings missing vs. the price trail, 0 CEILING_HIT, 0 dropped>0; the largest is 10-25 at 54,860,643 B. Was: The CLV openings ledger stopped at 32 MiB per date for ALL sports: full on 6 of 24 fleet dates 09-30..10-23 (10-11 at 19:03Z), >= 36,228 openings lost (10-21 exact: 3,939 of 36,710), dropped from the CLV report, min-ev tuner and sizing reads. FIXED (`22e3a0aa`) AND LIVE ON THE FLEET since the 20:35Z 10-22 refresh-worker restart (first new-format OPENINGS 20:43:10Z, dropped=0); busy-day reading owed 10-26** — FOUND 2026-10-22 (`#729` residual), lane `clv-openings-ceiling`, session 366eb355 (side session of local_25799b04); `.syndicate/findings_2026-10-22_clv_openings_ceiling.md`
- Fix: per-(date, sport) ceiling 64 MiB (a runaway sport loses only its own rows), per-date 128 MiB, `OPENINGS_CEILING_HIT` log + `dropped_at_ceiling`/`dropped_by_sport` on the report, dedup reads only the appended tail (`_LedgerIndex`; was a full `load_openings` per build, 9.9 s / 155 MiB peak on 10-11 at nice 19). Still one file per date: no reader changes.
- Fleet replay of 10-21: origin/main writes 0 of the 3,939 lost openings, the fix 3,939 of 3,939 (file 36.8 MB, no ceiling hit).
- **Loaded 2026-10-22** (user-approved; no ff needed, HEAD ae2cb646; restart by lane min-ev-tuner-shadow 20:35:12Z; deploys.md 20:43:10Z). **Forward reading owed (scheduled task `clv-openings-ceiling-forward-reading`, 10-26 9:00 AM CT):** on the next busy day (Sat 10-24 / Sun 10-25) the openings file passes 33,554,432 B with `dropped=0`, no `OPENINGS_CEILING_HIT`, and trail (mk, line, book) combos == openings keys for that date.
- Past days are not recoverable as openings (first price never written). Sibling: `clv_departure_ledger` 8 MiB cap reached 95% on 10-17 (7,938,374 B), same all-sports shape.
- **Forward reading MET (2026-10-27 16:30Z, deploys.md entry of that time):** 10-24 52,704,926 B / 50,693 records; 10-25 54,860,643 B / 53,380; 10-26 45,764,807 B / 44,358. On each of those three dates, trail combos == openings combos with 0 missing. 0 `OPENINGS_CEILING_HIT` and 0 `dropped>0` lines over the 4 dates. 10-23 (43,676,307 B) is not trail-measurable: the trail was pruned before the late run.

### `#728` — **CLOSED 2026-10-22: no live write path omits `ev_pct`. All 552 unusable settled live orders are `venue_ledger_rebuild` rows (the 2026-10-02 reconstruction of the Render-era book, slates 08-06..09-27), which carry `ev_pct=None` by design; 125 of 125 live orders placed on the fleet (10-19..10-22) carry `ev_pct` and a price** — lane `live-order-ev-pct-gap`, session c75c910c; `.syndicate/findings_2026-10-22_live_order_ev_pct_gap.md`
- Opened by lane `sim-stake-earned-profile` (session bde77672): of 626 settled live orders, 420 had no `ev_pct` and 131 no price, so only 74 were usable by the fitters.
- **Census** (fleet ledger, read-only 17:12:56Z, keyvalue read asserted, `scripts/ledger_live_ev_pct_census.py`): 627 settled live. The `ev_pct` key is absent on 0 rows, so no old builder survives. It is null on 552 rows, all `source=venue_rebuild` (kalshi 420 priced by `fill_price`, polymarket 132 with no price at all). It has a value on 75 rows, all fleet `place_order` rows. The fitter drop order reproduces #728's 132 / 420 / 75.
- **Unrecoverable, and must stay null:** decision-time `ev_pct` lived only in Render's suspended keyvalue. The fleet's openings and plans start 09-30, and git tracks none. The rebuild rows carry no market, line or event id to join on anyway.
- **What #728 measured is a short history:** the measurable live book began 10-19 (settled 1 / 15 / 59 on 10-19 / 10-20 / 10-21).
- **Follow-up (peer lanes' files):** the fitters report the rebuild rows as `no_ev_pct` / `no_price`. Naming that drop `venue_rebuild` would stop it reading as a leak. It changes no fitted number.

### `#720` — **Basketball SmartSims were rebuilt AFTER TIP, rewriting the pregame sim and the live re-sim's engine inputs mid-game: 10 of 145 NBA builds (7 of 74 games, all three 10-20 games), 1 of 60 WNBA. FREEZE AT TIP built (aaa988a8, on by default, user decision)** — lane `freeze-nba-pregame-sims`, session d07b749c; `.syndicate/findings_2026-10-21_post_tip_rebuilds.md` — **CLOSED 2026-10-22: live on the fleet since 2026-10-21 11:56 AM CT; the 10-21 slate had 0 post-tip rebuilds and 47 `frozen=1` lines (deploys.md 2026-10-22)**
- **Measured** (fleet props logs 10-03..10-21, `scripts/basketball_posttip_rebuilds.py`):
  - Triggers: 8 exclusion drift, 2 calibration stamp, 0 odds anchor, 0 roster pool (that check has run on no tipped game yet).
  - The post-tip drift is churn: the 10-20 11:07 PM CT rebuild reversed every change made by the 6:54 PM CT one.
- **Fix:** `smart_sim_tip_freeze.keep_existing` runs before the force-unlink and the reuse checks.
  - It keeps an existing sim when the rebuild would finish at or after tip, projected as now + (queued + 1) x 90 s.
  - Not frozen: `overwrite=True`, a missing sim, an unknown tip.
  - Switch `SYNDICATE_SMART_SIM_TIP_FREEZE` (absent = on, off = kill, shadow = log only).
  - 12 tests, off != on. Production replay: kept 10/10 + 1/1 post-tip builds, froze 0/193 pre-tip.
- **Owed:**
  - the fleet ff past aaa988a8 (user approval; per-run subprocess, no restart);
  - on the first slate after it: `frozen=1` lines, 0 `after_tip` builds from the script, `engine_inputs` mtimes <= tip.
- **Found, not acted on** (findings §5):
  - the NBA sim's market anchor is a ~D-1 line, never refreshed (`game_odds_<D>`/`predictions_<D>` written once) -- TAKEN by session 1cc8e6fb, 6e406101 live on the fleet 2026-10-21 3:48 PM CT;
  - jobs queue alphabetically, not by tip;
  - pregame exclusion churn, with name-key noise.

### `#718` — **NBA `export-game-cards` fails every props run writing into the CODE tree (`syndicate/features/nba/source_cli/repo/data/processed`, nonexistent) and falls back to `Built local game_cards from game_odds fallback`: 6 times on 10-20, 4 by 9 AM CT 10-21** — FOUND 2026-10-21 by session 9e18a0e7 (lane `cheat-sheets` assessment), NOT acted on; owner: the NBA source-CLI ports (last touched `5dba2973`, session 2d413211, messaged)
- Read from `<data>/nba_source/logs/syndicate_refresh_oddsapi_props_<date>.log`: `OSError: Cannot save file into a non-existent directory: '/home/amyn/Syndicate/syndicate/features/nba/source_cli/repo/data/processed'` after `python -m syndicate.features.nba.source_cli.cli export-game-cards --date <d>` (10-19 21:05, 10-20 11:30 and 16:41 CT ...). The run recovers through the game_odds fallback, so game cards are built -- from the fallback, not the CLI export.
- Likely a repo-root default inside the CLI that should be the data root (the props script passes the data root for every other step). Unverified.
- **FIX LANDED 69c1af9d (2026-10-21, lane `basketball-cli-data-root`, user: "fix it robustly"), NOT YET ON THE FLEET.** Cause: the CLI port's
  `config._data_root` reads NBA_BETTING_DATA_ROOT and otherwise uses its own code tree. Every fleet role sets it and the failures are
  intermittent (10-21 05:08 CDT clean, 12:41 failed), so SOME launcher of the props refresh runs without it (not identified). The refresh now
  fills <LEAGUE>_BETTING_DATA_ROOT = <source_root>/data for the CLI child only when it is unset/empty (WNBA twin too). Close when the props
  log shows 0 "Cannot save file into a non-existent directory" across >= 3 runs after the fleet ff past 69c1af9d.
- **CLOSED 2026-10-21** (lane `basketball-cli-data-root`, session 2d413211; fix 69c1af9d, live via a peer ff at 16:51:22Z). NBA props log, fleet: runs split by launcher (`zlines` = Z-stamped output lines). PRE-fix 10-20..10-21: the unstamped launcher failed 4/4 (10-20 11:30Z, 16:41Z, 18:53Z; 10-21 12:41Z), the stamped one 0/16. POST-fix (live 16:51:22Z): 17:49:31Z stamped OK, **18:41:57Z UNSTAMPED OK** (the discriminating run: that launcher's first success in the window), 18:48:21Z stamped OK -- 0 OSError in 3. n=1 for the failing launcher; a recurrence reopens.

### `#702` — **Compounding stakes and caps: BUILT and MERGED DARK; enabling (shadow, then on) is a USER decision** — lane `compounding-bankroll`, session 3927eb2e
- **What exists:** `venue_capital.py` turns the balance stamp into per-venue capital (Kalshi cash + open positions, each order also bounded by its `exchange_index` shard's cash; Polymarket `buyingPower` minus the pending deposit). `SYNDICATE_COMPOUNDING_BANKROLL=off|shadow|on` re-dollars the LIVE venue plan (`pipeline/portfolio_commit._apply_compounding_bankroll`); `SYNDICATE_EXECUTION_BALANCE_CAPS=on` makes `limits()` day/order/all-venues caps 25% / 5% / 25% of capital with today's dollar caps as ceilings. Both absent = today's behaviour; unknown capital refuses by name.
- **Paper-measured 2026-10-19 18:31Z** on fleet data (`scripts/compounding_bankroll_paper.py`, re-sizing the ledger's own orders 10-15..10-21 against the 18:31Z stamp): paper:kalshi 74 orders $1,729.59 fixed -> $227.49 compounded (12 no-ticker unknown, 12 below min stake; 46 on shard 0 @ $170, 16 on shard 3 @ $240.47); 29/74 were over the $25 order cap at fixed sizing vs 0 compounded. paper:polymarket 28 orders $970.00 -> $81.90 (capital $86.05 after part of a $550 deposit cleared), 18/28 over cap -> 0.
- **Owed:** (1) user yes to set `SYNDICATE_COMPOUNDING_BANKROLL=shadow` on refresh-worker (needs the fleet on a SHA carrying it + a restart) and read `COMPOUNDING_BANKROLL` lines for a day; (2) user yes to `on` + `SYNDICATE_EXECUTION_BALANCE_CAPS=on` on live-odds-worker; (3) decide the ceiling (`SYNDICATE_COMPOUNDING_BANKROLL_MAX_DOLLARS`, default = fixed $1,000) -- until raised, compounding can only shrink stakes. Rollback: unset both flags.
- **Found on the way:** the stored all-venues cap ($150) is below Kalshi $200 + Polymarket $100 and is checked first, so it binds (the settings page already warns). Kalshi `portfolio_value` is open positions ONLY, not cash + positions as `venue_balances` said.
- **CLOSED 2026-10-21** (lane `compounding-bankroll`, session 3927eb2e): compounding ON + balance caps live (user yes, 10-20), ceiling follows capital, (b)+floor to one contract with slippage headroom (900c4287), option C small-edge fraction 0.001, live-only 0% EV floor with stop rule, heavy-favourite cap C LIVE 2026-10-21 16:06Z (deploys.md 8c903f56: first build kalshi favourite_capped=5 refused 1, polymarket capped 1). Kalshi V2 cancel fixed (d57476ec, names the order's exchange shard) and VERIFIED LIVE 2026-10-21 01:35Z (deploys.md 281a6baa). Not proven live: the stale-cancel path (same function, has not fired since).

### `#705` — **Live execution runs unattended: email alerts + daily digest + Kalshi unknown-submit self-heal are LIVE ON THE FLEET (`d3878d69`, 2026-10-19 23:56Z); email proven (test + 4 drill emails received by the user)** — lane `execution-alerts`, session c1dad17d — **CLOSED 2026-10-20: every piece live and read on the fleet (e491c260 carries a4aacc8f); 10-19 digest received; deploys.md 2026-10-20 ~13:50Z**
- **What exists:** `scripts/execution_watchdog.py` (called by the 5-min `local_watchdog.py`): exec:heartbeat (> 25 min), exec:kill_switch, exec:unreconciled (live `submitted` unconfirmed > 20 min), exec:balance_stale (> 30 min), exec:balance_status:<venue>, exec:balance_low:<venue> ($50 Kalshi cash / $25 Polymarket buyingPower), exec:pending_deposit (warn), exec:unknown_submits, exec:log_errors:<group> (>= 3 adapter/tick failure lines per check, held 30 min), exec:monitor (store unreadable = loud). Emailed: all exec:* + every fleet FAIL (role gone, crash loop, healthz, supervisor). `scripts/alert_mailer.py`: Gmail SMTP from `<home>/alerts.env` (user-written; never a role env), outbox + 24 h retry, one email per kind per check, 6/hour. Daily digest >= 8 AM CT for yesterday (Central). Drill: `scripts/execution_alert_drill.py` (own redis + temp home; every trigger fired, deduped and cleared in a no-email run 2026-10-19 22:38Z).
- **Owed:** (1) `a4aacc8f` (log scan ignores ALL_PROCESS_MEMORY cmdline quotes) reaches the fleet at the next checkout ff; (2) the 10-19 digest arrives >= 8 AM CT 10-20; (3) self-heal's first real case is the first Kalshi unknown submit (none so far). Self-heal was built on the user's explicit yes after the classifier refusal.
- **Known gaps by design:** nothing here can email about the machine's own death (laptop asleep / WSL down): a missing daily digest is that signal. Polymarket unknown submits cannot be auto-resolved (no order route can show them); reconcile already retries every execution tick, so no extra retry was added.

### `#691` — **`pytest-baseline` on main is still not stable after #112/#113: a flip on one run, 2 NEW on the next** — FOUND 2026-09-28, lane `pytest-baseline-dirfd`, session 2aff0397 — **CLOSED 2026-09-28: fixed in PR #114 (`db5b748b`); main `pytest-baseline` green on 3 consecutive runs (9136-9138). Six causes, each fixed at root: skill_overlay boot-relative 0.0 sentinel (production code), home smoke date pinned, NFL budget test budget 0.0, soccersim golden falls back to HEAD, pymalloc retention measured in a fresh interpreter, stale NHL no-map premise; baseline 43 -> 37**

CI on `982a02d0` (#113 merge): 0 NEW, but 5 baselined `tests/test_soccersim_serialize_cache.py` tests PASSED (the gate fails on flips, by design). CI on `b88d25ad` (next commit, another session's): 2 NEW -- `tests/test_daily_update_smoke.py::DailyUpdateSmokeTests::test_home_dashboard_payload_exposes_live_lens_link` and `tests/test_skill_overlay.py::test_reachability_the_overlay_moves_bucket_factor_and_the_switch_takes_it_away` -- and the soccersim flip absent. A test that changes state between consecutive runs is order- or clock-dependent: every one of the 18 fixed in #112/#113 was (xdist worker sharing, leaked daemon threads, per-process caches/caps, UTC-vs-Central date). Root-cause each (run the file after its xdist neighbours; run at 00:00-05:00Z), never re-baseline a flip-flopping test. Close the lane only when `main` is green on two consecutive runs.

### `#655` — **THE NCAAF BOARD HELD A FINISHED WEEK UNTIL THE NEXT DAILY BUILD — read-time grace SHIPPED (`ab787363`); the Saturday reading is owed** — lane `ncaaf-games-cache-refresh`, 2026-09-10 — **OPEN until the 2026-09-13 reading**

- **What.** week_state is rebuilt once a day inside the NCAAF projection run, and that run drifts ~19 min/day (01:47:45Z -> 02:07:00Z -> 02:26:07Z on 09-08..10). A build that lands mid-slate counts the evening's games as unplayed, and `target_week_from_state` then held the board on a FINISHED week for a day. Measured on 2026-09-08 (SMU @ Florida State, caught 137.8 min after kickoff). Predicted for 2026-09-13 (a ~03:2xZ build against last kickoffs at 03:00-04:00Z).
- **Fix, `ab787363`.** The producer adds `unplayed_kickoffs`: per week, the latest unplayed kickoff and a count of undated games. The reader skips a week once every unplayed game in it kicked off more than 12 h ago (`_COMPLETION_GRACE_SECONDS`, the stale-flag threshold). An absent field or an undated game keeps the old rule, and the highest candidate week is never skipped. Tests 59 passed / 1 skipped; 4 of 4 mutations caught.
- **Deployed.** web: live 2026-09-10T19:38:09Z, no regression (`deploys.md`). refresh-worker: `86c82220` live 2026-09-10T20:13:21Z, deployed by lane `exchange-execution-unblock`; `ab787363` is an ancestor (checked).
- **Owed readings.** `ncaaf-week-state-field-tonight` (23:00 CDT 09-10: the artifact carries the field). `ncaaf-week3-advance-sunday` (11:30 CDT 09-13: PASS = week 3 served). `ncaaf-week3-advance-monday` (08:00 CDT 09-14).
- **Close when** the Sunday reading shows week 3 served on the grace; then move this item to `todo_closed.md`.
- **CLOSED 2026-09-14** (scheduled task `ncaaf-week3-advance-monday`; lane `ncaaf-games-cache-refresh` closed GOAL: MET). Week 3 advanced on the grace at ~15:59Z 2026-09-13. The refresh-worker launched `week=3` at 15:59:53.985Z, 54 s after 03:59:00Z + 12 h and 2.3 s before the week_state rebuild published at 15:59:56.29Z. At 2026-09-14 13:35Z it read `resolved_active_weeks [1, 2, 3]` and `cards?week=3` = `2026 Week 3` (57 of 57 `3_`). Detail: `deploys.md` 2026-09-14 13:35Z.

---

## Closed 2026-08-29 — NCAAF live surfaces, opening Saturday: four defects, lanes `ncaaf-live-lens-state` / `ncaaf-compact-card-state` / `ncaaf-chip-grid-join`

All four found and fixed during the first NCAAF slate of the season, each
verified on production against ESPN in the same script run. Full narrative:
`.syndicate/log/2026-08-29.md`; measurements in `.syndicate/deploys.md`.

### `#605` — **the NCAAF live lens's state branch was UNREACHABLE, not empty** — FIXED 2026-08-29 (`061d5b2b`)

`publication_adapter._shared_game_state` derives `live`/`final`/`period`/`clock`
from `game["live_state"]`, and `ncaaf/cards.py` contained **zero occurrences of
that key**. With UNC @ TCU visibly in progress, production served
`Games 51 | Live 0 | Final 0 | Pregame 51`. `[ncaaf-board-surfaces]` had shipped
the state PATH on 08-27 noting its DATA "cannot be [tested] until a game is in
progress" — **a caveat is a defect with a date on it**. Joined on the ESPN team
ids the cards already carried in `logo_url` (51/51 exact); the obvious
alternative fails, as **0 of 10** CFBD abbreviations match ESPN's. Verified
`Live 0 -> 1`, eyebrow `Q1 - 4:00`, later `Final` + `Score: NC 15 - 10 TCU`.

### `#606` — **the compact strip showed the MODEL'S PROJECTION where a reader expects the score** — FIXED 2026-08-29 (`90c65694`)

On a live, tied game the strip read `NC 20.0 / TCU 30.3` — the projected totals —
with a bare `0:00` as its only state, because the head preferred `clock` over
`status` and ESPN's clock is a truthy `"0:00"` at end of quarter. Now
`11:20 - 2nd` with `NC 10 / TCU 10`; pregame cards unchanged.

### `#607` — **NCAAF game chips were 0 on every service on every date: the date resolver gated on an artifact NOBODY WRITES** — FIXED 2026-08-29 (`8c1aa834` + `fccd923d`)

`ncaaf_week_and_card_keys_for_date` needed `cfbd_lines_{season}_wk{N}.json`,
which has no producer on any service and exists at no git SHA (`#557`'s own
finding). It returned None everywhere, so `_NCAAFDataProvider.games()` returned
`[]` and Layer 2's NCAAF rows carried no game state. **The `#273` fix that
claimed to cure this replaced an unconditional `return []` with a conditional
one that is never true in production.** Rewritten onto the season schedule the
cards are already built from (8/8 and 30/30 key matches).

**AND IT TOOK WEB DOWN FOR ~8 MINUTES ON THE FIRST ATTEMPT.** The broken
resolver had been an accidental circuit breaker in front of two full 51-game
board builds (6.41s) on the home page's request path: `/` went 3.5s -> **37.9s**,
`/ncaaf/cards` 502'd. Reverted, then re-landed behind `build_ncaaf_chip_games`,
a light builder producing **field-for-field identical chips** (0 diffs over 8
games) at **0.23s warm**. Every deploy since runs a pre-deploy latency baseline
with a 2x gate.

### `#609` — **`lanes.md` claims outlive the sessions that made them: 121 of 133 claims were held by nobody** — CLOSED 2026-08-29, lane `lane-claim-phantom-sweep`

`lane-guard.py` enforces a lane's `- Files:` block against every other session
and has **no notion of whether the claiming session still exists**. Nothing ever
released a claim on a session's death, so they accumulated: measured 2026-08-29,
**26 OPEN lanes holding 133 claims while 3 sessions were alive**, plus 56
`.current-lane.<session>` markers for 4 live sessions.

Already paid for once, the same day: `live-venue-order-placement` needed a USER
OVERRIDE to take `venue_quote_adapters.py` off `kalshi-line-aware-rungs`, whose
session was gone and whose header already SAID the files were free — the guard
reads the `Files:` block, never the header's prose.

FIXED by `scripts/release_phantom_lane_claims.py`: releases claims held by lanes
whose session is stale (liveness = transcript mtime), verifying against
`lane-guard._claims()` and refusing the write if a live lane's claim set moves or
a released path goes missing. **Nothing closed, nothing deleted** — paths stay in
their block as a record behind a `released:` token and a dated note.

VERIFIED ON THE HOOK, off != on: `scripts/build_soccer_artifacts.py` exit 2
"BLOCKED" -> exit 0; `syndicate/features/ncaaf/sources.py` (the file
`ncaaf-chip-grid-join` was blocked on) exit 2 -> exit 0; and
`venue_quote_adapters.py`, held by a LIVE lane, **still exit 2**. 52 stale
markers moved to `.syndicate/lane_claims_retired/`. Rule in `learnings.md`
2026-08-29.

### `#608` — **`board_enrichment._side_matches` called `teams_match` with its arguments INVERTED** — FIXED 2026-08-29 (`95c4fb12`)

It passed the grid's LONG name as `token` and the chip's SHORT code as
`row_team`; the heuristic splits `row_team` into words and only answers when
`token` is the short side. **0/8 as called, 8/8 reversed** — not even `USC`
against `USC Trojans`. Invisible for every sport with an alias map, because
those resolve canonically on an order-INDEPENDENT branch; `_alias_map` is EMPTY
only for **ncaaf, nhl and ncaab**. Blast radius measured across every sport
BEFORE shipping: no sport loses a match, none gains ambiguity, soccer **+5**,
ncaaf **+43**. `book-grid` `rows_matched` 0 -> 44; `layer2-shortlist` ncaaf
0/96 -> **49/92** with **all of today's and tomorrow's rows covered**.

**OPEN RESIDUAL, handed off:** one FBS-vs-FBS game still misses because the team
registry has no `UMass` alias (`Massachusetts @ Rutgers`). Populating
`_alias_map("ncaaf")` was built, measured and REVERTED — it cannot invent
vocabulary its source lacks, and it makes `MAS` resolve to `UMass Dartmouth`
authoritatively. The gap is registry DATA, upstream in CFBD. See
`.syndicate/handoff_2026-08-29_ncaaf_umass_alias_gap.md`, lane
`ncaaf-settlement-resolver`. Costs 4 rows on a future date.

## Closed 2026-08-20 — WNBA advanced-data coverage: eleven items, lane `basketball-model-owner`

**Read the ID note first.** These were shipped and deployed over 2026-08-19..20
but were **never filed in `todo.md` while the work was happening** — they lived
only in `.syndicate/lanes.md` and the daily log. They are filed here on lane
release. Consequence: four of the numbers used in COMMIT MESSAGES were taken by
another lane in the meantime, and commit messages cannot be rewritten. So:

| commit message says | filed here as | why |
|---|---|---|
| `#472`, `#474`—`#479` | same numbers | those IDs were still free |
| `#480` | `#489` | `#480` went to a CI-red item |
| `#481` | `#490` | `#481` went to the artifact-backup item |
| `#482` | `#491` | `#482` went to a CI-schedule item |
| `#483` | `#492` | `#483` went to an MLB Layer-2 lines item |

**The collision has a cause worth fixing:** `todo_closed.md`'s header says new
work "takes the next free number (see the counter at the top of `todo.md`)".
**There is no such counter** — grep finds none. With no counter and no entry
filed at claim time, two lanes picking numbers hours apart will collide, which
is exactly what happened. File the entry when you take the number, not when you
ship.

### `#472` — **refresh mutex contention overwrote the epoch, so a lane that lost the race reported itself as having just run** — FIXED 2026-08-20

`_is_refresh_run_contention_error` added to `scripts/run_live_odds_refresh_worker.py`;
both the soccer and WNBA except-blocks now preserve the ORIGINAL epoch when the
failure is contention (`ValueError` containing `already active`) rather than
stamping a fresh one. Before: a contended lane looked freshly-run and was skipped
for a full cycle.

### `#474` — **the basketball sim had NO home/away split at all; `home_adj`/`away_adj` were purely team-quality multipliers** — FIXED 2026-08-19

`scripts/build_basketball_home_court_advantage.py` (new) builds
`home_court_advantage.json` from real schedule+boxscore joins. Measured WNBA
home advantage **+2.07 points, t=1.75**. Wired into
`syndicate/features/shared/basketball_props_smart_sim.py`.

### `#475` — **three defects in the WNBA live cover/total probability path** — FIXED 2026-08-19

`syndicate/features/wnba/cards.py`: time-decaying scale, pregame-anchor blend,
and an anchored total projection. Superseded in part by `#490` below, which
refit the constant this introduced.

### `#476` — **four calibration artifacts were consumed by the sim and never built** — FIXED 2026-08-19/20

`scripts/build_basketball_sim_calibration.py` (new) builds them from paired
production sim-vs-actual history. The interval-calibration half is what surfaced
`#478` and `#489`.

### `#477` — **three opponent/career/venue split mechanisms were dead because `player_logs.csv` had no `MATCHUP` column** — FIXED 2026-08-19

`scripts/build_basketball_player_logs.py` (new) derives `player_logs.csv` from
`boxscores_history.csv` + schedule. `MATCHUP` was the ONLY missing column, and it
is what `_matchup_opponent`/`_matchup_home_flag` parse. **Verified firing in
production: splits went 0 —> 21/21/47 while `#467`'s control held at 54.**

### `#478` — **our own boxscore simulator hardcoded `segment_seconds: 180`, and the vendored engine trusts the caller over its own correct 150s** — FIXED 2026-08-20

`_local_simulate_pbp_game_boxscore` in
`syndicate/features/shared/basketball_props_smart_sim.py` passed a hardcoded 180;
`smart_sim.py:4174-4176` prefers the passed value. Replaced with
`_local_boxscore_geometry(league_code)`, derived from the league's
`quarter_minutes`. `_simulate_pbp_game_boxscore_local` was ALSO dropping
`league_code` on the fallback path — it now threads it through.

**The filed hypothesis was wrong.** I suspected the vendored league config. The
cause was our own hardcoded constant overriding a correct default.

### `#479` — **the two new derived builders had no scheduled caller** — FIXED 2026-08-20

`_refresh_derived_basketball_artifacts` added to
`scripts/refresh_wnba_oddsapi_props.py` + call site. **Production logs prove both
run every cycle:** `player_logs ok rows=3178` /
`home_court_advantage ok delta=+0.0151 games=138`.

### `#489` (commits say `#480`) — **a stale interval time-profile could be loaded against a changed geometry** — FIXED 2026-08-20

Guard in `_load_intervals_time_profile_local(*, processed_root, league_code=None)`
refuses a profile whose `measured.segment_seconds` does not match current
geometry, printing `INTERVALS_TIME_PROFILE_REFUSED`. Companion to `#478`: without
it, `#478`'s fix would silently consume profiles built under the wrong geometry.

### `#490` (commits say `#481`) — **the WNBA live win-prob path was severely UNDERCONFIDENT; the defect was dispersion, not bias, which is why it survived** — FIXED 2026-08-20

212 games / 73,878 live samples of cached ESPN play-by-play replayed through the
REAL shipped function. `scale = 6.0 + 0.35 * min_left` replaced by a single
fitted constant `_WNBA_LIVE_MARGIN_SCALE = 2.1` in both
`_wnba_live_margin_win_prob` and `_wnba_live_cover_prob`.

- Brier **0.1896 —> 0.1644 (—13.3%)**; held-out **0.1922 —> 0.1661** on a
  GAME-LEVEL split (samples within a game are autocorrelated).
- Worst calibration gap **—0.240 —> —0.054**. Samples priced 0.6—0.7 actually won
  **91.3%**.
- The mean was already unbiased (0.573 vs 0.571) — which is precisely why years
  of eyeballing the average never caught it.
- `_wnba_live_total_over_prob` deliberately LEFT at `8.0 + 0.50*min_left`: it is a
  different quantity and was not fitted. Do not assume the same constant applies.

**Not verified on a served payload.** Graded offline against production data. A
scheduled check (`verify-wnba-live-scale-481`) was armed for a live game and had
NOT run at lane release.

### `#491` (commits say `#482`) — **`#479`'s builders were working the whole time; the INSTRUMENT was blind** — FIXED 2026-08-20

Neither `player_logs.csv` nor `home_court_advantage.json` was in
`HOT_ARTIFACT_PATTERNS`, and `/api/ops/artifacts/export` serves WEB's disk — so a
builder running correctly on a worker was invisible. Allowlist entries added to
`syndicate/features/shared/artifact_publisher.py`.

**The near-miss worth keeping:** when the allowlist landed, the export reported
`player_logs.csv count=1` and I nearly called `#479` confirmed. It was a
**pre-existing 85-day-old file** with data ending 2026-05-24 and **no `MATCHUP`
column**. Presence is not proof; the watcher was rebuilt to test CONTENT.

### `#492` (commits say `#483`) — **the home-court builder would publish a NEGATIVE home-court advantage for the sim to consume** — FIXED 2026-08-20

`scripts/build_basketball_home_court_advantage.py` now refuses its own output on
two gates: `non_positive_home_advantage` (sign) and
`estimate_indistinguishable_from_zero` (power, `min_t_stat` default 1.0, CLI
`--min-t-stat`). Triggered by a real `-0.0116` estimate from 46 games, itself
produced by `#488`'s divergence. **This is a symptom guard; `#488` is the cause.**


### `#469` — **CLOSED AND VERIFIED ON REAL DATA 2026-08-20. `#468`'s "no caller of boxscore-capture exists anywhere" was wrong — a real, ENABLED, ESPN-based caller ran every ~2h and silently reported success while adding zero rows.** Deployed to live-odds-worker AND refresh-worker; `boxscores_history.csv` now reaches **2026-08-18 (6,755 rows, 98 dates)** where it had been frozen at 2026-06-30. Longest-running open item in the lane — closed on a measurement, not a code read — lane `basketball-model-owner`

**Correction to `#468`'s bottom section, stated plainly**: that entry said
"no caller of `update-boxscores-history`/`backfill-boxscores` exists
anywhere" — TRUE only for those two specific vendor-CLI function names.
A parallel, Syndicate-owned, ESPN-based mechanism does the same job under
a different name and IS wired in: `run_live_odds_refresh_worker.py`'s
`_launch_autorun_wnba_pregame_refresh` (confirmed live: `SYNDICATE_ENABLE_
WNBA_PREGAME_REFRESH_AUTORUN=true`, interval 7200s, on `live-odds-worker`
right now) launches `refresh_odds_sources.py --sports wnba --phase pregame`
every ~2h, which subprocesses `refresh_wnba_oddsapi_props.py` → `main()` →
`_run_refresh_via_cli` → `_ensure_player_logs_for_props_refresh` →
`_bootstrap_local_boxscores_history_for_props` →
`bootstrap_boxscores_history_local` (ESPN site API). Confirmed reachable
by full call-chain trace, not inference.

**The real bug, found and fixed**: `_bootstrap_local_boxscores_history_
for_props`'s success check tested `result["history_rows"]` — the file's
CUMULATIVE total, which is >0 forever once any history exists — instead
of `result["rows"]`, the CURRENT pull's own contribution. A completely
failed ESPN fetch (zero new rows across the whole lookback window) still
writes `existing_history` back unchanged and reports success, because
"the file has rows" was never false. Live production evidence, pulled
fresh via `/api/ops/artifacts/export?path=wnba_source/data/processed/
boxscores_history.csv` on 2026-08-19: mtime 11h old (bootstrap IS running,
IS "succeeding," on schedule) but content's own max game date frozen at
2026-06-30 (3889 rows, unchanged) — i.e. this has been silently failing on
every ~2h tick for roughly seven weeks while reporting healthy.

**Fix** (`syndicate/features/shared/basketball_boxscores_history.py`,
`_bootstrap_local_boxscores_history_for_props` in `scripts/refresh_wnba_
oddsapi_props.py`): now distinguishes a real fetch failure (`_espn_
scoreboard_local` returning a falsy `{}`, only possible on an actual HTTP/
exception failure — a genuinely gameless day returns a truthy dict with an
empty `events` list) from a legitimate zero-games day, tracked as `days_
checked`/`days_fetch_failed`. When new rows are genuinely zero, the
function still returns success (leniency preserved on purpose —
`_ensure_player_logs_for_props_refresh` treats `False` as fatal for the
WHOLE predict-props phase, so flipping this to a hard failure risked
stopping props/predictions generation entirely, a worse regression than
stale boxscores) but now emits a loud `print(..., flush=True)`
`BOXSCORE_BOOTSTRAP_STALLED` marker (reaches Render's log collector —
`logger.info` does not) plus a proper log-file line, instead of a line
indistinguishable from success.

**Also changed**: ESPN's undocumented site API got a browser-shaped
`User-Agent` (was the literal string `"syndicate/1.0"`) in `_http_get_
json_local` — the standard, low-risk shape of fix for "public media API
soft-blocks a custom bot UA from a datacenter/cloud egress IP, 200 OK with
an empty body, works fine from a residential dev IP" — which is consistent
with (not proven to be the sole cause of) what was measured. **Whether
this alone un-sticks the data is UNVERIFIED** — it cannot be tested from a
dev machine, since a dev machine's IP was never the failure mode being
guarded against. The `days_fetch_failed` counter this same fix adds is
what will make the next read decisive either way, once deployed and
observed on a live tick.

**Verified, not assumed**: live ESPN pull via the real, unmodified
`bootstrap_boxscores_history_local` (before AND after the UA change) —
674 real rows, 2026-08-09..08-18, `days_fetch_failed=0` — proves the
mechanism itself works end-to-end when reachable. Two `_bootstrap_local_
boxscores_history_for_props` behavior cases exercised directly: working
bootstrap still returns `(True, None)` with a normal log line; a
monkeypatched stalled case (`rows=0`, `history_rows=3889`, pre-existing
`wrote` path) still returns `(True, None)` — leniency confirmed intact —
but now prints `BOXSCORE_BOOTSTRAP_STALLED` and logs the STALLED line.
`tests/test_wnba_refresh_runner.py`/`test_nba_refresh_runner.py`: 4
pre-existing failures, confirmed via `git stash` to fail identically on
`a67019cf` with none of these 3 files touched (unrelated `force_refresh`
kwarg mismatch in an NBA test fixture) — not caused by this change, not
fixed by this change, out of scope.

**Still open after this fix**: whether the UA change (or anything else)
actually resolves the zero-new-rows failure requires observing a live
production tick post-deploy — `days_fetch_failed` on the next STALLED-or-
silent tick answers it. If `days_fetch_failed` stays high after deploy,
the UA was not the (or not the only) cause and this needs a further pass
(candidates: Render's outbound IP specifically blocklisted rather than
UA-gated, a proxy/TLS difference, or a different ESPN endpoint behavior
under load). NBA not compared apples-to-apples for the identical defect.

---

## Closed 2026-08-10 — the memory excursion whose stage name was a bystander, and the instrument that could not see it (`#327`)


**Status: measured on production 2026-08-10, re-derived independently from the
raw logs rather than inherited. Not fixed. Filed at the `#285` lane's suggestion
after their verification; the instrument half is sharpened here.**

#### The excursion

refresh-worker `87cdd3e1`, pid 38 (started 15:59:12Z). Three consecutive
`post_mlb_sim_tick` samples:

```
16:32:36   pid38 1050.6   container 1923.9   accounted 1106.0
16:33:14   pid38 1867.4   container 2709.9   accounted 1896.4   <-- +816.7 / +786.0 / +790.5
16:33:48   pid38 1079.9   container 1928.4   accounted 1135.1
```

**All three metrics move together, which is the check that matters.** A `/proc`
artifact moves `rss_mb` alone; `container_memory_mb` comes from a different
source entirely (cgroup), so a lockstep +786MB there makes this real memory
rather than a bad read. Back to baseline within 72 seconds.

#### Why it deserves an ID separate from `#285`

`#285` owns a **ratchet** — ~11 MB/min, sustained, with or without the arena
cap. This is a **spike**: 817MB up and back in ~72s. Different shape, different
place (`post_mlb_sim_tick`, not the overview build everyone has been blaming),
and it does not move `#285`'s rate one way or the other.

**Headroom is the reason to care.** 1867MB process / 2710MB container leaves
~1.4GB. A hydrated overview measured at ~+700MB tonight, landing on the same
cycle, puts the container near **3.4GB against a 4GB cap**. Nobody has been
looking here.

#### The instrument gap, and it is worse than "a stage logs to stderr"

The `#285` lane found their RSS series was blind to this: **172 pid-38 samples
in the logs against 39 in the ring buffer at
`/api/ops/intelligence/memory-diagnostics` — they had been reading 23%.** And
the missing 77% is not a random sample; it carries the highest values:

```
post_mlb_sim_tick                n=34  max=1867.4  median=959.6   <- invisible
live_lens_tick_after_build_mlb   n= 9  max=1118.7  median=985.4   <- invisible
post_pool_assembled                    max=1044.1                 <- all they saw
```

**The sharpened mechanism, verified from the code here:** it is NOT that the sim
tick calls a different, humbler logger. **There are TWO functions with the SAME
NAME and only one of them persists:**

| | writes stderr | writes ring buffer |
|---|---|---|
| `pipeline/intelligence_state.py:2649` `_diag_log_all_process_memory` | yes | **yes** (`_diag_dump_checkpoint_to_disk`) |
| `scripts/run_refresh_worker.py:2086` `_diag_log_all_process_memory` | yes | **no** |

`run_refresh_worker.py:2306` calls `_diag_log_all_process_memory("post_mlb_sim_tick")`
— which reads, at the call site, exactly like the one that persists. **A reader
checking "is this stage instrumented?" sees the right function name and stops.**

This is the same shape as `#317`'s two board-snapshot write sites and `#105`
before it: a near-duplicate helper where only one copy receives the fix. The
repo keeps producing them. **Fix by extracting ONE helper, not by adding the
missing line to the second copy** — that is the lesson `#317` had to learn twice.

#### UPDATE 2026-08-10 — IT RECURS, IT IS EXCLUSIVELY `post_mlb_sim_tick`, AND IT IS NOT A CADENCE

Owned by the soccer-concurrency lane after `#282`/`#311` closed. **The
instrument fix `3e1096fb` is committed and NOT DEPLOYED**, so none of this came
from the ring buffer — it is all from the log channel, which was never blind.

**First attempt was worthless and the reason is reusable.** I compared every
sample against a fixed 1500MB threshold and got **1733 of 2967 samples over it
(58%)**. That measures the baseline, not an excursion, and it spanned four boots
whose baselines differ. **A threshold test cannot find a spike in a series whose
floor moves.**

The entry's own evidence was never a threshold — it was a *three-sample shape*
(1050.6 → 1867.4 → 1079.9). So the right test is local and boot-relative: how
far does a sample sit above the mean of its two immediate neighbours, never
measured across a restart. Over 5 hours, 3,914 samples, 5 boot segments:

```
15:32:27Z  post_mlb_sim_tick    933.2 -> 1586.7  (+653.5)  container 2296.9
16:14:53Z  post_mlb_sim_tick    937.4 -> 1430.9  (+493.6)  container 2347.3   +42.4 min
16:33:14Z  post_mlb_sim_tick   1120.5 -> 1896.4  (+775.9)  container 2709.9   +18.3 min
16:44:18Z  post_mlb_sim_tick   1160.6 -> 2030.8  (+870.2)  container 2792.7   +11.1 min
```

**1. It recurs.** `n=4` in 5 hours, not the `n=1` this entry recorded. The
16:33:14Z event is the one already filed here (1896.4 accounted vs the 1867.4
pid-38 RSS quoted above — different fields, same event).

**2. Exclusively `post_mlb_sim_tick`, and that is threshold-robust.** At a
400MB bar, **4 of 4**. Dropping the bar to 250MB gives 8, of which 5 are this
stage and the three others are all `live_lens_tick_*` at 287–380MB — **every
excursion above ~490MB is `post_mlb_sim_tick` and nothing else is close.**
Checking two thresholds matters because `n` is otherwise an artefact of the bar
I happened to pick.

**3. It is NOT a cadence, and this entry's caution was right.** Gaps are 42.4,
18.3 and 11.1 minutes — scattered, not periodic. Do not build a "spikes every N
minutes" claim; that remains unsupported with the sample size larger, not
smaller.

**4. THE APPARENT GROWTH IS NOT A TREND CLAIM.** Both the excursion size
(+653 → +494 → +776 → +870) and the floor it launches from (933 → 937 → 1121 →
1161) look like they are climbing, and container peak went 2297 → 2793. **That
is four points, and this file records the same error at least three times** —
the "accelerating OOM loop" from three boot gaps, the 5-sample live-lens median,
the n=7 memory peak. **I am explicitly not claiming a trend.** It is worth
re-measuring over a longer window; it is not worth acting on. [[a rate, not a count]]

**Headroom, stated as the reason to care:** peak container 2792.7MB against the
4096MB cap — **68%**, from a stage nobody was watching, with the hydrated
overview (~+700MB) able to land on the same cycle.

#### ATTRIBUTION 2026-08-10: `post_mlb_sim_tick` IS A BYSTANDER. FIVE causes eliminated (the fifth retracted, then RESTORED on a direct test), none confirmed

**The stage in the name did not allocate the memory.** At every one of the four
excursions the tick's own `MLB_SIM_TICK` meta reports **every sub-feature
gated**:

```
lookAhead            launched=false  within_check_interval
lookAheadDay2        launched=false  within_check_interval
mlbDailySim          launched=false  intelligence_pipeline_busy
mlbEveningNextDaySim launched=false  before_evening_window
mlbStatcastRefresh   launched=false  within_check_interval
```

**The tick launched nothing and did a handful of gate checks.** It cannot be
holding 817MB. `post_mlb_sim_tick` is simply the stage whose sample lands where
the memory already is — **the label marks the OBSERVER, not the ALLOCATOR**, and
anyone optimising the sim tick on the strength of this stage name will be
working on the wrong code. That is the single most useful thing in this entry.

#### Eliminated, each with its own evidence

**1. NOT a child process.** `accounted_rss_mb` sums every process in the
container, so a sim subprocess would look identical. It is not one — the growth
is inside the long-lived worker:

```
15:32:27  pid 39  +681.1MB of +655.2 total   (104% in-process)
16:14:53  pid 38  +503.5MB of +503.5 total   (100%)
16:33:14  pid 38  +816.7MB of +790.5 total   (103%)
16:44:18  pid 38  +878.5MB of +878.5 total   (100%)
```

**No new processes at any peak.** (>100% because one other process exited in the
same interval.)

**2. NOT the intelligence overview thread.** refresh-worker is one multithreaded
process, so a background thread could hold it and no per-process metric could
tell. Tested rather than assumed: `build_candidate_pool_start` /
`OVERVIEW_SPORT_BEGIN` follow each peak by **+83s, +88s, +75s, +72s** and read
**949.8 / 957.2 / 1121.4 / 1181.3 MB** — baseline. The overview builds *after*
the excursion has already drained.

**3. NOT a large artifact read.** The whole keyvalue store is **37.04MB**, largest
single key **8.39MB**. No parse of that can reach 800MB.

**4. NOT the `#322` book-grid tick** — the most attractive candidate, since it
reads the 207MB MLB `book_quotes` shard uninstrumented between samples.
**Correlation is suggestive and the mechanism does not survive:** every peak
follows a `BOOK_GRID_TICK` by **2.5 / 4.9 / 3.2 / 3.8 min**, but samples are
~30s apart, so a direct allocation would surface at the *next* sample, not five
minutes later. Decisively, there are **13 book-grid ticks against 4 peaks** in
the same window — if it were the cause it would fire three times as often as it
does. **A correlation that requires the effect to arrive 5 minutes late and skip
two thirds of its causes is not a mechanism.**

#### What that leaves, stated as a search space rather than a suspicion

In-process, in the long-lived worker, 493–878MB, released within ~72s, **not
aligned with any instrumented stage**. Every named stage around the peaks reads
baseline. So the allocator is in an **uninstrumented gap** — and one is already
visible: the live-lens loop's last stage sample (`live_lens_tick_after_nfl`)
precedes its own `TICK_COMPLETE` by ~18s, with the publish sweep inside that
window.

**Not claimed:** that the live-lens publish sweep is the cause. It is the
largest unlit gap adjacent to the peaks, which makes it where to point the next
instrument, not an answer. **That instrument was then built and it eliminated
the candidate — see below.**

**The method note.** Every elimination above came from a field already in the
payload — process tables, tick meta, stage timings. None needed new code.
[[read the field you already have]]

#### REGIME BOUNDARY — EVERY MEASUREMENT IN THIS ENTRY PREDATES 2026-08-10 21:56Z

`SYNDICATE_HYDRATED_OVERVIEW_MIN_REBUILD_SEC=900` was set at **21:56Z** and
verified firing at 22:08:27Z across all 8 sports (board still built,
`count=239`, on cached overviews). **The hydrated MLB pass — measured at +2.9GB
in 73s — now runs at roughly half its previous frequency.**

Everything below was measured **before** that: the `n=4` excursion table
(15:32–16:44Z), the 15-cycle publish-sweep table (20:33–21:07Z), the
`container_peak` climb 1155 → 2230MB, and the 21:16:54Z mid-sweep catch. **They
describe a noisier background than the one that exists now and are not directly
comparable with anything sampled after 21:56Z.**

Two consequences, and the second is easy to get backwards:

- **Excursions should be EASIER to isolate now.** A quieter baseline means a
  493–878MB in-process allocation stands out further from it.
- **The `container_peak` series is regime-split.** A "the baseline climbs
  1155 → 2230MB" claim is about the old regime. Re-derive it before reusing it —
  and note the same trap the entry already records: **a fixed threshold over a
  moving baseline measures the population, not the exception**, and the baseline
  just moved for a new reason.

#### 5. RESTORED, on the test the first version was never held to. The publish sweep is NOT the allocator

**Read this before the retraction below, which it supersedes.** The retraction
was right to make — the instrument really was blind — but the inference drawn
from it was weaker than I presented, and the direct test now says so.

**THE DECIDING OBSERVATION, 2026-08-10 22:40:42Z:**

```
excursion  rss 1389.0MB  container 2546.9MB  +529.5MB above neighbours
           NOT inside any publish sweep window
           nearest sweep 22:42:50-22:42:52, 127s away
```

**+529.5MB is squarely in the 493–878MB `#327` class, and no sweep was
running.** An excursion of the same magnitude occurs without the publish path,
so **the sweep is not necessary for it.** That is a direct exclusion, not a
magnitude argument.

#### THE NUMBER THAT SHOULD HAVE TEMPERED MY RETRACTION: a 20% base rate

Measured over 2,012s: **14 completed sweeps, 403s of total sweep time — a 20.0%
duty cycle.** So a randomly-timed excursion lands inside a sweep **one time in
five.**

**The 21:16:54Z coincidence I overturned an elimination on was a 1-in-5 event.**
I reported it as though it implicated the publish path. It did not: it was the
expected outcome a fifth of the time, and I never computed the prior before
acting on it. Coincidence with a process that is running 20% of the time is
close to no evidence at all.

**This is the same defect as the one it replaced, pointed the other way.** The
first elimination came from an instrument that could not see the event; the
retraction came from a coincidence whose base rate I did not check. Both were
confident, both were about the publish path, and both were wrong for reasons
available at the time. [[a rate, not a count]]

#### Three independent grounds now, which is why this one should hold

1. **Necessity fails.** A +529.5MB excursion with no sweep running (above).
2. **In-sweep sampling finds nothing.** Five sweeps of 47–55 artifacts,
   up to 43.3s and 22 polls, **max lift +14.5MB** above their own endpoints —
   on an instrument that reads the same cgroup counter as the excursion and
   therefore *cannot* miss a real spike in its own window.
3. **The one coincidence was expected.** 20% duty cycle, n=1.

**Still not claimed:** what *does* allocate it. This restores an elimination; it
does not identify a cause. Five eliminations, cause unattributed.

**Method note, and it is the reusable part.** The question that resolved this
was not "how big can the sweep get" — sweep size was always a proxy, and my own
`LARGE_SWEEP=60` threshold turned out to be unreachable (sizes plateaued at 47,
having plateaued at 34 earlier; the 73–103 in the loop's comment may describe a
configuration that no longer exists). **The question that resolved it was
whether the excursion needs the sweep at all.** Necessity is cheaper to test
than magnitude and it does not depend on catching the biggest case.

#### 5-superseded. RETRACTED — the publish sweep is BACK, and my instrument's blind spot is why I got it wrong

**READ THIS BEFORE THE ELIMINATION BELOW. I retract it.** The excursion was
caught happening *inside* a publish sweep, and my `before`/`after` pair is
structurally incapable of seeing it.

```
21:16:18  live_lens_publish_before   rss=1081.5   container=2470.5
21:16:54  post_mlb_sim_tick          rss=2051.7   container=3459.1   <-- +970MB, MID-SWEEP
21:17:11  live_lens_publish_after    rss=1233.9   container=2628.9   published=94 elapsed=53.6
```

**A 94-artifact, 53.6-second sweep. Thirty-six seconds in, RSS was +970MB above
the sweep's own `before` sample — and back down before its `after` sample.** The
endpoints report a +152MB delta across an event whose peak was +970MB.
`container` hit **3459.1MB, 84% of the 4096 cap** — the highest reading recorded
tonight.

**A BEFORE/AFTER PAIR CANNOT MEASURE A TRANSIENT ALLOCATED AND RELEASED BETWEEN
ITS ENDPOINTS.** I designed the instrument, argued an elimination from it, and
the elimination was an artifact of the instrument's blind spot. Same class as
every other failure in this file — an instrument answering rather than erring —
except this one is mine, built *after* writing that lesson down twice.
[[instrument blindness]]

**And the sample that produced the elimination was the wrong population.**
Sweeps of 15–34 artifacts have small deltas because they are small sweeps. The
73–103 range the loop's comment cites **does occur** — 94 and 99 artifacts,
observed 21:15–21:17Z — I simply had not caught one in the first 36 minutes and
generalised from the small ones. The caveat I attached ("max observed 34, a
non-linear blow-up is not formally excluded") was pointing exactly at what then
happened, which is an argument for weighting one's own caveats more heavily
than one's conclusion.

**Correction to a number I published:** `b9b77eaf` says the sweep accounted for
**−8%** of the excursion. That came from my watcher pairing `befores[0]` with
`afters[-1]` across a ±120s window spanning **three** cycles. The correct
within-cycle delta is **+152.4MB**, and the mid-sweep peak is **+970MB**. The
−8% figure is void.

#### What is now claimed, and what still is not

**Claimed:** the excursion is coincident with a large publish sweep, and the
publish path is a live candidate again. One observation.

**NOT claimed:** that the sweep causes it. Coincidence with a 53.6s window that
covers a large share of the cycle is weak on its own, and the four other
eliminations are unaffected. **What would settle it:** sampling *inside* the
sweep — per-artifact or on a timer — rather than at its boundaries. That is the
next instrument, and the reason to build it is that the current one has now
demonstrably failed at exactly the case it was built for.

#### The superseded elimination, kept because the data is real and the reasoning is instructive

`489ddbb5` lit the gap (`live_lens_publish_before` → `after`, plus the pull at
cycle start). Live on refresh-worker from **20:32:47Z**. **15 paired cycles**:

```
published  elapsed_s   d_container    d_rss      container_peak
   15          3.4        +43.3        +9.4         1155.5
   23          7.1       +199.7       +78.0         1570.0   <- outlier, see below
   15          8.2        +18.8        +0.0         1670.6
   15          5.1        -13.7       -26.3         1686.5
   15          1.8         -0.5        +0.0         2039.5
   15         35.3        -41.2       -41.7         2049.2
   15         12.9         -0.5        +0.0         2077.9
   15          7.7         +0.3        +0.0         2099.4
   15          2.3         -7.3        -0.3         2357.3
   15          4.7        +15.8       +16.2         2166.8
   15          4.9         +3.4        +3.2         2208.0
   17          5.6         -8.0        -1.0         2202.6
   30         13.8         +2.6        +0.0         2230.3
   32          3.7         -0.4        +0.0         2240.5
   34         47.3        +12.9       +12.9         2209.9
```

**Two independent reasons this is not the 493–878MB allocator:**

1. **Wrong magnitude by one to two orders.** Excluding the outlier, every cycle
   sits within ±44MB and most within ±20MB. **Many are NEGATIVE**, which is what
   a sweep whose allocations are freed before the after-sample looks like
   against a drifting baseline.
2. **No scaling with sweep size, which is the load-bearing test.** The *largest*
   sweep (34 artifacts) cost **+12.9MB**; a 15-artifact sweep cost **+43.3MB**.
   Marginal cost across the observed range is **−1.60 MB per artifact** —
   negative, i.e. no relationship at all. A linear model predicting ~500MB at
   103 artifacts is not merely unsupported, it is contradicted in sign.

**The `elapsed_seconds` check closes the obvious objection.** The loop's own
comment cites sweeps of "48–74s per cycle at 73–103 artifacts", so the natural
rebuttal is that only small fast sweeps were observed. **A 47.3-second sweep was
observed and cost +12.9MB** — squarely inside the cited duration band. Duration
does not buy memory here either.

#### The caveat that keeps this at "eliminated", not "excluded"

**Max observed sweep is 34 artifacts against the 73–103 the comment cites.** The
flat-to-negative slope from 15→34 makes a *linear* blow-up at 103 untenable, but
a **non-linear** one is not formally excluded. Steady state is ~15/cycle rising
to ~34 as the worker warms, so a 73–103 sweep likely needs a batch write and may
be rare. A watcher is running for one.

**And one point is unexplained: 23 artifacts → +199.7MB**, larger than every
bigger sweep in the table. Whatever produced it, **it was not sweep size** —
which makes it interesting rather than dismissible: it may be the same
uninstrumented something the excursions are, caught in passing.

#### A thing visible only because the deltas are near zero

`container_peak` climbs **1155 → 2230MB across 25 minutes** while the publish
deltas hover around nothing. That is `#285`'s ratchet accumulating underneath,
entirely independent of this path — and a standing reminder that **the baseline
moves on its own while you are measuring deltas against it.** A fixed threshold
over this series would have flagged the tail and called it an excursion.

#### A correction to my own instrumentation claim

I wrote that the sample "carries `published_count`/`failed_count`/
`elapsed_seconds`, so one line beats correlating two log streams". **True of
stderr, FALSE of the web-visible record.** `update_process_memory_high_water`
persists a fixed subset — `stage`, `peak_mb`, `container_memory_mb`,
`accounted_rss_mb`, `pct_of_max`, `observed_at`, `pid`, `processes` — and drops
arbitrary `**extra`. So `high_water` shows `published_count=None`.

**I nearly reported that `None` as evidence the sweep had crashed**, since my
own code sets those fields to `None` only on the exception path. It is the
schema, not a crash. Checking the emitter before interpreting the absence is the
only reason a false finding did not go out. [[absent signal is about the emitter]]

Small gap worth closing when something else deploys: **a peak without its
artifact count is a number without its denominator**, and the peak is exactly
where that denominator is wanted.

#### What is NOT claimed

- **Not accumulation.** It returns in 72s. `#285`'s ratchet is unaffected.
- ~~**Not recurring.** This is **n=1 in a 39-minute window**.~~ **SUPERSEDED —
  it DOES recur: `n=4` in 5 hours (see the 2026-08-10 update above).** The
  original was correct for the window it had; a 39-minute window simply could
  not see a ~75-minute inter-arrival gap. **The half of this bullet that
  SURVIVED is the important one: it is still NOT a cadence** — gaps of 42.4,
  18.3 and 11.1 minutes are scattered, and "spikes every N minutes" remains
  unsupported with the sample four times larger.
- **Not attributed to a cause.** Nothing here says what allocates the 817MB.
- **Not `_keyvalue_backed` (`#324`).** That change only re-routes which transport
  a write takes, the spike is inside the sim tick, and the trim/gc figures on
  this boot match the previous one.

#### Where it came from, because the path matters

I found the 1867.4 reading incidentally while sampling process lists for an
unrelated zombie question (`#324`), and handed it over rather than sitting on it
because it fell outside the range the `#285` lane was reasoning about. They
verified it, and it exposed a blind spot in their own instrument that they could
not have found from inside it. **Both halves needed the handoff** — the number
was useless to me and the instrument gap was invisible to them.

## Closed 2026-08-10 — the board that computed and never landed, and the OOM nobody could diagnose (`#317`, `#318`)

| # | What shipped |
|---|---|
| `#317` | **The intelligence board computed correctly every cycle and reached production never.** The brief this started from said `STATE_PERSIST_BEGIN` never fires and therefore the persist "is not being reached" — false. It fired (`candidate_count=150`, 20:09:16Z), and `write_latest_intelligence_state` ran to completion. The board died one layer lower, on **both** transports at once: keyvalue refused it on size (`27,638,247` bytes against an `8,388,608` ceiling) and the artifact fallback got `HTTP Error 502` because web was OOM-cycling. `board_snapshot*.json` failed one step earlier still, at `SKIP_NOT_ALLOWLISTED` — **deliberately**, and it must stay that way (`artifact_publisher.py`: web's only reader consults keyvalue, never disk, so allowlisting it would push 33.5MB/cycle at a file nothing reads). **Why empty boards wrote and good ones did not: size was the discriminator** — the two snapshots that did land (19:23Z, 19:38Z) both carried `candidate_count: 0`, and a zero-candidate payload fits. Fixed under `#322` by compressing the payload rather than aliasing it (aliasing was played out at ~13MB; what remained was not duplicated): `14,286,066 → 811,656` bytes at 313 candidates. |
| `#318` | **Web OOM-killed every ~14 minutes on a 2GiB limit — 18 `server_failed` between 2026-08-09T02:40Z and 2026-08-10T03:46Z** — and nothing on the service could say why: `CONTAINER_MEMORY` reported `memory_current_mb 1877.1 / 91.7%` next to a `PROCESS_TREE_MEMORY` reading `self_rss_mb 189.1, child_count 0`, with **1.7GB unattributed** and no way to split reclaimable page cache from anonymous. `_read_container_memory_stat()` had read `anon`/`inactive_file` since `#79` and `memory_headroom_snapshot` already used it; it was simply never wired into the line people read. Now it is. |

**Commits.** `7cceb781` (`memory_observability.log_container_memory` emits `memory_anon_mb` / `memory_inactive_file_mb` / `memory_reclaimable_mb` / `memory_unreclaimable_mb` / `memory_unreclaimable_pct_of_max`; absent keys stay **absent**, not `0`, so an unparseable cgroup cannot read as "plenty of room"; +2 tests, `tests/test_memory_observability.py` 10 passed). `04ab001d`, `93fae5a8`, `b975c26b`, `aad29190` (findings and two retractions). The `#317` cure itself is `#322`'s (`ef3f6a2b`, `863ecd59`, `2f6dcece`); the OOM recovery is most likely `cb3946a2` (`#285`, glibc arena cap).

**Verified in production 2026-08-10T15:0xZ**, refresh-worker `cb3946a2` / web `d25b1aaa`:

```
KEYVALUE_WRITE_REJECTED   0   in 13:30-15:30Z      (was: every cycle)
STATE_PERSIST_BEGIN      30   in 13:30-15:30Z, incl. candidate_count=150
snapshot_generated_at         2026-08-10T10:06:31-05:00, advancing (was frozen 42 min)
top_opportunities_count     150  (was 0)
/api/home                   200  (was 000/502)
web server_failed             0  in the ~11h since the 03:46:49Z deploy
```

The `kvrej=0` reading is only meaningful *because* `persist=30` with a populated
`150` accompanies it — `kvrej=0` with `persist=0` would mean nothing was
attempted, not that anything succeeded. That pairing was the stated success test.

**Instrument confirmed live, not merely shipped** — `git merge-base --is-ancestor 7cceb781 d25b1aaa` → true, and it is emitting.

**Three wrong root causes were published on `#318` before the right method was
applied**, all by the same lane, all retracted in the file rather than deleted:
the worker's `artifacts/export` pulls; a small-file publish flood; and page
cache. The publish-flood claim carried byte counts and source IPs, which made it
*read* rigorous — it failed on a missing concurrency denominator
(`WEB_CONCURRENCY=2 × GUNICORN_THREADS=4` is **8** request slots, not 60) and on
coverage (publishes preceded 5 of 6 kills; the 6th had zero traffic and landed
during `bootstrap_data_root`, i.e. was a crash-loop echo, so the six kills were
never six independent data points). `#319` later measured the flood **innocent**
outright. The surviving lessons are promoted to `todo.md`'s Operational notes.

Full writeups in `todo.md`'s git history (this file's entries as of `aad29190`).

## Closed 2026-08-05 — WNBA CI test-order pollution + empty-slate message mismatch (`task_b4637457`)

| # | What shipped |
|---|---|
| `task_b4637457` | `python -m unittest tests.test_archives` (what CI actually runs) was reporting 6 failures. Two distinct root causes, both fixed in one commit: (1) plain `unittest`'s alphabetical-by-method-name test order (not file order) plus a wall-clock-TTL cache in `wnba/cards.py` keyed only on `(date, event_ids, allow_stored_date_fallback)` let one test's mocked payload leak into a same-key later-running test — `tests/conftest.py` already resets this cache class for pytest, but its autouse fixtures never load under plain `unittest`; fixed with real `setUp`/`tearDown` on `DateArchiveHelperTests` (`tests/test_archives.py`), which run under both runners. (2) `has_games_for_date("1900-01-01")` fell through to a live ESPN call that fails offline and returns `None` rather than `False`, so the wrong empty-state message was chosen; fixed with a founding-year (1997) guard in `wnba/sources.py`. |

Commit: `53cf342a` (2 files). Verified: `unittest tests.test_archives` 383/383 (was 6 failures); `pytest tests/test_archives.py` unaffected (381 passed/2 skipped); 145 tests across the other 6 files touching `has_games_for_date` still pass. Deployed to all three Render services (web, refresh-worker, live-odds-worker) after confirming no in-flight MLB sim — `has_games_for_date` runs in the live request path, so this one needed the deploy, unlike a test-only fix. Full writeup in `todo.md`'s git history (was the top "RESOLVED 2026-08-05 (`task_b4637457`)" entry before this archival pass).

## Closed 2026-07-30 — Games-strip/soccer-league session (#162, #164, #165, #166)

| # | What shipped |
|---|---|
| **162** | Soccer candidates show the real league ("MLS", "La Liga") instead of the generic "Soccer" sport label — `home.py`'s `_append_game_bet_candidate` and `intelligence.py`'s `_steam_candidates_for_sport` both prefer `game.get("league_display")` (stamped by `soccer/cards.py`'s game-dict constructors) over the static per-sport config name. |
| **164** | WNBA pregame props were silently dropped for TODAY's slate (real picks existed in `recommendations_slate_<date>.json` but zero reached the board) — root cause: `_prop_item_from_rank_card` (home.py) never set a `game_id`/`gamePk`/`event_id`, so `_build_sport_overview`'s hydration-intersection filter excluded every one of them. New `_backfill_prop_row_game_id` matches each row's team abbreviations against `home_games`, wired into `_WNBADataProvider.pregame_props`. |
| **165** | Duplicate Games-strip mini-cards for the same live game — went through 3 live-broken versions (matchup-only merge hid a real different-date game; exact date-key broke the original same-day merge; date-clustering still missed a candidate whose date field was itself wrong, not missing) before landing on clustering by **live-chip identity** first, date-compatibility only for chip-less groups. See the Operational note in `todo.md` — this one is worth reading, not just the summary here. |
| **166** | Soccer steam candidates' `game_date` was the board's scan date, not the individual match's real kickoff date (e.g. 7 real Saturday MLS matches all showed "Fri Jul 31"). First fix (season-schedule fuzzy team-name cross-reference) shipped with two real bugs of its own (wrong field-access pattern reading a different structure's shape; no disambiguation for team pairs meeting twice in a season) before being replaced entirely — the raw OddsAPI odds row already carries its own `commence_time` column directly, no cross-referencing needed at all. See the Operational note in `todo.md`. |

Commits: `8ea2d8b1` (#162) · `409677df`+`fa7d0426`+`cd5b6714`+`940024f2` (#164/#165 + 3 follow-ups) · `2f926f40`+`99293914`+`969e8a44` (#166 + 2 follow-ups). All verified live in production (not just tests) before this session ended, including a full re-check of the rendered board after each fix. Landed alongside two other concurrently-active sessions in the same shared checkout (`#161` Layer 1 closing-line, `#163` Ask The Syndicate player history) — coordinated via send_message rather than colliding on files.

## Closed 2026-07-30/31 — Ask The Syndicate MLB player history + advanced analytics (#163)

User asked for Ask The Syndicate's MLB answers to show real player history and advanced matchup analytics alongside the existing sim-only tables (motivating example: "Eury Perez outs" returning only SmartSim tables, no real data). Shipped across four commits in one continuous session, each one surfacing the next real gap live in production rather than in a vacuum:

| # | What shipped |
|---|---|
| **163a** | New MLB recent-form index (`syndicate/features/mlb/player_game_log.py`) — MLB had no per-player game-log artifact at all (unlike NBA/WNBA/NHL). Scans mirrored `feed_live` files into `mlb_pitcher_game_log.csv`/`mlb_batter_game_log.csv`, incremental by `(game_pk, player_id)`; `run_mlb_daily_sim_job.py` keeps it current automatically. New `_mlb_player_history_evidence` evidence fetcher adds "Last N starts/games", "History vs {opponent}", an actual-stat bar chart, and an "Advanced Statcast profile" table (the underlying Statcast feature file existed but was stale/unused — regenerated for the full 2026 season). Along the way: fixed `_mlb_bvp_evidence`'s pitcher branch silently returning nothing for a young pitcher with sparse career BvP (now an explanatory note + park/weather), and a real pre-existing bug in `_name_matches`/`_person_matches` — no diacritic folding, so "Perez" never matched a *stored* "Pérez" (MLB Stats API returns some names accented, others not) — this was the actual reason the original "Eury Perez outs" screenshot showed nothing at all. |
| **163b** | Real production bug, found via the user's own live test immediately after 163a deployed: "Eury Perez outs" still returned zero visuals. Root cause — Render gives web and refresh-worker separate, non-shared disks; the new CSV/Statcast-feature paths were never added to `artifact_publisher.HOT_ARTIFACT_PATTERNS`, so they built correctly forever on refresh-worker and never once reached web (the same gap class as three prior incidents documented in that file's own comments — see the new Operational note in `todo.md`). Fixed the allowlist, and reordered `run_mlb_daily_sim_job.py` so the game-log bootstrap runs *before* the publish sweep (which only picks up files with mtime newer than the job's start epoch). |
| **163c** | The weekly Statcast refresh from 163a was wired into `scripts/unified_daily_update.ps1`, which turned out to never run in production at all (not referenced by `render.yaml` or any GHA workflow — confirmed live the feature file stayed stuck on a stale generation date through two full deploys). Properly wired into `live_refresh_loop.py` (the actual persistent refresh-worker loop) as a new staleness-gated gate mirroring the existing MLB daily-sim gate's pattern (deferred while a sim is active or memory headroom is low, launched as a detached subprocess, PID-verified status file). Enabled via `SYNDICATE_ENABLE_MLB_STATCAST_REFRESH_TRIGGER` on refresh-worker only. |
| **163d** | Live user feedback on the shipped feature, addressed same session: chart values were hover-tooltip-only (`renderVisualChart` now shows a visible label above each bar); "Eury Perez outs" charted strikeouts regardless of which stat was asked (new `_mlb_pitcher_chart_stat` picks among outs/K/BB/ER/pitches from the actual question wording); added an "Opposing lineup Statcast approach" table (today's lineup's own xwOBA/Barrel%/HardHit%/K-mult, sorted by biggest matchup threat) — previously only the pitcher's own profile was shown, not the batters he's actually facing. |

**Also found, not fixed** (see `todo.md` #167): `source_roots.py`'s `repo_root_from` has an off-by-one for callers 2 subdirectories deep instead of 3 (masked in production by an always-set env var, real trap for local dev without it).

Commits: `fdb6861a` (163a) · `1ea9b4cf` (163b) · `f77d872c` (163c) · `272b496d` (163d). All four deployed to web + refresh-worker and verified against real production queries (not just tests) before this session ended — including watching a real forced resim complete on refresh-worker's actual disk to confirm the artifact-publish fix worked end-to-end, and a live browser check of the rendered chart values. 293/299 relevant tests passing (6 pre-existing, confirmed-unrelated flaky failures). Landed alongside two other concurrently-active sessions in the same shared checkout (Games-strip/soccer-league #162/#164-166, and a separate #161-part-2/production-outage session) — coordinated via send_message, and one of those sessions' own urgent production hotfix (`c44c02cc`/`ac03e46d`, an unrelated broken import) landed cleanly underneath 163c/163d with no collision.

## Closed in the 2026-07-25/26 session

| # | What shipped |
|---|---|
| **14** | OddsAPI quota instrumentation — all 9 call sites |
| **16** | MLB market audit (findings live on in #53) |
| **17** | Core game lines → slate endpoint, 45 → 3 credits |
| **18** | NCAAF regions `us,us2,eu,uk` → `us` |
| **25 (Phase 0)** | Fail-closed refresh guard + atomic artifact writes |
| **40** | `render.yaml` drift reconciled, `plan: pro` pinned |
| **41** | Scoped-resim regression test |
| **44a** | Soccer market board cache + resim detection — `12742e6c` |
| **44b** | Soccer event-driven resim path — `b9f70d3a`, ships **dark** |
| **46** | `sim_run_status` self-resolution — `f6a013e3` |
| **47** | Soccer added to the worker's sport list |
| **48** | Odds prices removed from the sim fingerprint |
| **49** | `test_ops` triage |
| **50** | Artifact-export ceiling |
| **54** | Quota store made O(1) |
| **55** | Sim ↔ board-build alternation, **both** directions |
| **29** | Cross-type duplicate candidates — every pick rendered twice |
| **73** | Ranking signals computed but never applied to the order |
| **58** | Basketball quarter sim vectorised — 215ms → 2.9ms/game (73×) |
| **57** | Board build stays on refresh-worker, upgraded to pro/4GB |
| **60** | Keyvalue payload ceiling — oversized writes fail loudly |
| **63** | Mutual-deferral starvation invariant test |
| **64** | Candidate pool's last stage made visible — `a1638c39` |
| **67** | Soccer game state derived from the clock, not a frozen `status_state` |
| — | Central-date sweep, 14 call sites + ratchet test (`tests/test_slate_date_timezone_discipline.py`) |

### Detail worth keeping

- **73 — ranking signals computed but never applied.** A "highest confidence"
  query and a "highest upside" query returned **byte-identical** orderings. The
  risk profile parsed correctly and reached `preferences`; nothing consulted it.
  Four separate signals, all fully implemented and all inert:
  - `_risk_profile_score_adjustment` and `_market_specific_score_adjustment`
    were **dead code** — defined, never called from anywhere. So `score` was
    `edge x confidence - tier_penalty` and nothing else. Both are no-ops by
    construction outside their trigger (`balanced` profile / no requested
    markets), so wiring them only moves rankings for queries that actually
    expressed a preference.
  - `advanced_ready` appeared nowhere in the board sort, and in the scorer only
    as a ≤0.05 nudge to confidence — far too small to act as the gate its name
    implies. A candidate with missing model inputs could outrank a ready one on
    raw edge.
  - `source_summary_score` (the qualitative read of a basketball prop's
    recent-form writeup) was computed, surfaced in the analysis table and chart
    series, and never ranked on.
  - **`score` itself was absent from the board sort**, which ordered on raw
    `simulated_edge` — a single component outvoting the composite that contains
    it. Fixing the scorer alone changed nothing a user could see; ordering is
    decided in *two* places (`score_candidate` and
    `build_intelligence_board_contract`) and both had to change.
  - ⚠️ **Where a signal goes matters as much as whether it is used.** Folding
    `source_summary_score` into `score` at its native ±3.0 weight regressed
    `test_intelligence_query_prioritizes_ready_advanced_inputs` — a qualitative
    text signal overrode a data-readiness one. Picking a smaller weight would
    have been fitting a magic number to the tests, so it went last in the sort
    as a pure tiebreaker instead, where it only speaks when the quantitative
    signals are genuinely equal.
  - `tests/test_intelligence_ranking_signals.py`, 16 tests, **8 fail against the
    pre-fix source**. Deliberately split: the adjustment-maths tests pass both
    before and after (that function was always correct), so a separate class
    pins that `score_candidate` actually *calls* it — without which the whole
    fix could be reverted and everything else would still pass.
  - Subset went 9 failed / 11 passed → 7 failed / 13 passed, no regressions.

- **29 — cross-type duplicate candidates.** Every pick reached the board twice:
  once as the full candidate (~100 keys, `recommendation_id`, confidence as a
  `"38%"` string) and once as a reduced blotter/ranked row (~35 keys, no
  `recommendation_id`, no `line`, confidence as `38.0`).
  `_recommendation_sources` concatenates several response keys, so both landed
  in one list. **Two independent defects, and fixing either alone changed
  nothing** — which is why this survived so long:
  - The dedup key joined id/name/market parts with `if part`, dropping empty
    components instead of holding position, so the two shapes produced keys of
    different *arity* (`"<recid>|over 0.5|hitter home runs"` vs
    `"over 0.5|hitter home runs"`) and could never collide.
  - `_recommendation_sources` had two early returns handing back the raw list,
    skipping the dedup entirely whenever an upstream key was already populated
    — the common case.
  - **The generalisable rule: a field only ONE representation carries is
    unusable as a hard key component.** True of `recommendation_id`, and
    equally true of `line` — an intermediate fix that put `line` in the tuple
    failed identically (`'0.5'` vs `''`). `line` is now a wildcard: missing on
    either side still matches, two different lines still stay distinct.
  - The same broken key existed in **two copies** (`intelligence_board.py` and
    `pipeline/intelligence_state.py`); both now call one shared
    `dedupe_recommendation_items`, so they cannot drift apart again.
  - `tests/test_intelligence_board_dedupe.py`, 14 tests. Validated against both
    the original key and the intermediate line-in-tuple attempt: both return 2
    where the fix returns 1, so the guards are not vacuous.

- **58 — basketball quarter sim vectorised.** `_simulate_quarters_local` looped
  over samples in Python and, *inside* that, over the four quarters, rebuilding a
  2×2 covariance and running `np.linalg.cholesky` every iteration — ~20,000
  decompositions per game of a matrix that depends only on the quarter. Hoisted
  the covariance and its factor to once per quarter (4×) and replaced the scalar
  `size=(2,)` draws with one `size=(n_draws, 2)` batch per quarter, using
  `Z @ chol.T` for the batched form of `chol @ z`.
  **Measured 215.0 ms → 2.9 ms per game (73×)** at 5,000 samples / 4 quarters.
  - Hoisting the `try`/`except` from per-sample to per-quarter is equivalent
    *because the covariance is sample-invariant*: cholesky either succeeds for
    every sample of a quarter or fails for every one. That is the load-bearing
    argument for the refactor; if a future change makes the covariance vary
    within a quarter, this stops being safe.
  - **Draw order changed**, so a given global RNG state no longer yields the same
    numbers. Nothing depended on it: the function takes no `cfg` and no `rng`,
    never seeds, and the only test that referenced it patched it out entirely.
    Distributions verified equivalent against the pre-fix loop.
  - The fallback path still draws *independent* normals with **no clamping at
    zero**, unlike the correlated path which clamps. That asymmetry predates #58
    and was deliberately left alone — it is a real inconsistency if anyone ever
    hits it, but changing it would have been a behaviour change smuggled into a
    performance fix.
  - `tests/test_basketball_props_quarter_sim.py`, 9 tests. The four structural
    guards were **validated against the pre-fix source: all four fail there and
    pass on the fix**, so they are not vacuous. A distribution-only test would
    have passed against the slow version, which is why the guards count
    decompositions and draw shapes rather than checking moments.
  - ⚠️ **CPU only.** The accumulators went from two 5,000-float Python lists to
    two float64 arrays. Do not read this as progress on #59's memory question.

- **64 — Make the candidate pool's last stage visible** (`a1638c39`).
  *Recorded retroactively 2026-07-26: this shipped on 2026-07-25 and was never
  filed in either list — the only such gap in 200 commits. See #71.*
  Classification and dedupe were the last stage before the pool and the only one
  with no `INTEL_TRACE`; they reported through `_log_json_event` at
  `logging.INFO`, which never reaches Render's collector (#37). So the pipeline
  could discard every candidate and report `candidate_count=0` with no visible
  reason. Adds candidates-in, how many classification and dedupe each removed,
  and a **count per rejection reason**. Deliberately does **not** guess which
  rule fires — the remaining suspects are `missing_selection` and
  `missing_projection_or_odds`, and which one is a production fact to be read,
  not inferred. **The instrument shipped; the reading has not been taken.** That
  reading is the open work in #68.

- **17 — slate endpoint.** Core and segment payloads merge per bookmaker *before*
  `_best_bookmaker_game_lines` scores them; scoring separately would pick one
  book for core and another for segments and mix two books' prices into one
  game. Falls back to per-event on failure, but a fatal `OUT_OF_USAGE_CREDITS` /
  bad-key response **raises** instead — silently falling back to the
  15×-more-expensive path on running out of credits is the worst possible
  response. First tests this fetcher has ever had.

- **18 — NCAAF regions.** Real trade: NCAAF keeps every bookmaker the API returns
  with no US filter, so eu/uk books drop out of each game's provider list — the
  same set every other sport already lives without. `ODDS_API_REGIONS` still
  overrides, so reverting is an env change, not a deploy.

- **25 (Phase 0)** — *Atomic writes*: `atomic_artifact_write.py`, wired into 11
  call sites across 7 producers. `df.to_csv(path)` truncates then streams, so a
  reader arriving mid-write silently gets fewer rows — one of the candidate-swing
  symptoms. Temp files carry pid+uuid and sit in the destination directory.
  *Fail-closed launch marker*: `_record_odds_refresh_launch` moved to **before**
  `launch_refresh_run`; a raise after the spawn used to leave a sweep running
  with no marker and the next tick started a second one (#20). A missed refresh
  self-corrects; a duplicate burns credits and stacks two heavy pipelines. 16
  tests.

- **41 — scoped-resim regression coverage** (`dcda6243` shipped the fix untested).
  `tests/test_mlb_scoped_resim_summary.py`, 8 tests in two layers: a behavioural
  consumer contract on `_games_from_daily_summary`, plus a structural guard on
  the vendored producer — necessary because the fix lives inside a ~2000-line
  `main()` whose helpers are nested locals that cannot be imported. **Validated
  against `dcda6243^`: all five fail on the pre-fix source**, so they are not
  vacuous. If `daily_update.py` is re-vendored and the guards fail, check the
  merge is still present before loosening assertions.

- **14 — quota instrumentation.** Records observations rather than accumulating,
  because `used`/`remaining` are absolute server-side counters — so burn survives
  the lost writes from three services racing on a non-atomic store. Recorded
  *before* `raise_for_status`, since a failed call may still be billed. Reports
  `None` rather than `0` on a single observation: "not measured" must not look
  like "not burning". NCAAF/NCAAB reach the API through `urlopen` with the apiKey
  in the URL, so those record **only the path** — the endpoint is persisted to
  the shared store and must never carry a key.

- **44b — soccer resim, shipped dark.** Enable via
  `SYNDICATE_ENABLE_SOCCER_RESIM_TRIGGER=true` on live-odds-worker plus
  `SYNDICATE_SOCCER_RESIM_TICK_OWNER=false` on refresh-worker. ⚠️ It forces an
  odds refresh with cache bypass and soccer props are ~2,400 credits/sweep
  (#19) — keep dark until burn fits the 5M target.

## Closed 2026-07-26 / 07-27 — the empty-board session

The board went from serving 7 shell-command placeholders to **27 real MLB props
with prices, lines and edges** (`/api/intelligence/status` 2026-07-27T00:05:49Z,
`candidate_count: 27`, all from the one live game, correctly flagged live).
Five defects, in order of how load-bearing they were.

- **79 — the board build's memory guard counted reclaimable page cache.**
  `MEMORY_GUARD_ABORT` every cycle: `current 3228.3 / max 4096`,
  `headroom 867.7` against a 900 floor. But `anon` was **662.5 MB** and
  `inactive_file` **2476.3 MB** with `shmem 0.0` — real headroom was 3393.7 MB.
  Fixed to `max - (current - inactive_file - slab_reclaimable)` (`7b204998`),
  conservative on purpose (`active_file` and `shmem` still count as used) and
  falling back to the old calculation when `memory.stat` is unreadable.
  ⚠️ **This retired the "2.7 GB plateau" as page cache from the 1.24 GB
  odds-events file, not a leak** — which is why `tracemalloc` was blind to it.
  **#76 still leaves that file unbounded.** The gate is shared with
  `live_refresh_loop`'s odds-refresh gate and the MLB live-lens `estimate_live`
  gate, so both gained headroom too.
- **68a — a projection of exactly zero read as missing.** The presence test was
  `_safe_text(value, "") not in {"", "-"}` and `_safe_text` is truthiness-based.
  A live game-level candidate with no explicit `live_projection` gets the game's
  combined score, which is **0 for every scoreless live game**, and that 0 also
  shadowed the real `model_probability` behind it. Fixed with
  `_candidate_value_is_present`.
- **68b — `shared_top_play_rows` published a display panel as picks.** 56 rows
  per MLS slate reading "Projected score: …", "Margin: 0.80 (home perspective)"
  and literally **"Simulations: 400"**. Gated on the row expressing a side
  (over/under) or carrying a scraped price/edge. ⚠️ Only 68a's bug was keeping
  these off the board — fixing 68a alone would have published all 56.
- **77 — placeholders and false liveness.** (a) `_unsimulated_game` empty states
  reached the board as LIVE picks whose `pick` was a shell command; gated at the
  producer on an explicit marker (`70ad2c9f`). (b) **Reported by the user:**
  yesterday's finished MLS fixtures flagged live. The payload contradicted
  itself — `shared_is_live: true` beside
  `shared_game_state {"live": false, …}` — and soccer's `status` is a display
  string so neither the `status` dict nor `live_state` was populated. Structured
  state now wins (`1b333736`), scoped so `shared_is_live` still decides when
  nothing contradicts it.
- **78 — WITHDRAWN, not a date-selection defect.** Every cycle builds TODAY and
  *then* probes tomorrow; the probe emits its own dated traces, so a tail of the
  logs shows only the tomorrow half. Misread into three investigations
  (#65, #68, #78). `ROLLOVER_PROBE_BEGIN`/`END` and dated
  `CANDIDATE_POOL_READY` now make the two halves unambiguous.
- **65 — MISDIAGNOSED, kept as the worked example.** The rollover probe is
  expected behaviour, not a queued future-dated payload; the two guards shipped
  against the queue path never fired because the queue was never involved.
- **66 — board shows no opportunities.** Superseded: the live-slate reading it
  asked for was taken (100% pruned at classification) and the causes are 68a/68b
  above.
- **75 — refresh-worker OOM at 4 GiB.** `_load_jsonl_rows` slurped a 1.24 GB
  odds file before applying its row cap; streamed into a `deque(maxlen=N)`
  (`5181ed3d`), 734.6 MB → 2.9 MB peak.
- **43 — Layer 2 curated board empty.** ✅ **Closure criterion finally met:**
  `candidate_count: 27` **with** `snapshot_generated_at 2026-07-27T00:05:49Z`.
  The transport work (`e323d61f`, `31ff3438`, `81475c19`) is deployed on web and
  worker. ⚠️ **Still unexercised at size** — no cycle since has produced a pool
  large enough to divert to the artifact transport, so the oversized-payload
  path remains deployed-but-unproven. If a big slate ever fails to publish,
  start there rather than assuming it works.
- **71 — nothing checks that shipped work reaches this list.** Audited across
  200 commits: #64 was the only instance, so it is rare rather than systemic.
  The check now lives in Operational notes and was run for this reconciliation
  (30 IDs across 80 commits, all present).

- **80 — admin-token rotation.** Removed from the list at the user's request
  2026-07-27. ID retired, not reused.

- **72 — the per-query prediction-ledger write, deleted 2026-07-27**
  (`569c4e9f`). `record_prediction` ran for every recommendation of every
  intelligence query and rewrote the whole multi-MB
  `data/prediction_ledger.json` on the request path, while its only automated
  reader reported `prediction_ledger_count: 0`. Removed on the user's decision
  that the ledger is obsolete. **Kept:** the `/api/portfolio/bets` write (user
  bets, genuinely read by `/portfolio`) and portfolio_summary's stake-presence
  check (old ledgers still carry stakeless auto-rows). Also deleted the test
  fixture that existed solely to patch this write out — it was 1.46s of a 2.6s
  test. Verified post-deploy: board rebuilt fresh (`01:49:46Z`, 27 candidates).

- **76 —**🟢 **RESOLVED 2026-07-27T01:11Z — verified by file size, not by log line.** `odds_events/<date>.jsonl` grew unbounded (1.24 GB → 1.71 GB in one day); nothing read past the last 2000 rows (`_load_jsonl_rows` deque cap, sole production reader), so it was pure dead weight filling the page cache #79 measured. **Fix, three commits:** append-path compaction to the last 20k raw lines (`0508f8bd`) with a **growth-based** trigger — an absolute ceiling compacted on *every* append once retained > ceiling, 300 compactions/80k rows measured locally, caught before ship; a stale-file scan for closed days (`ec256961`); and the scan triggered from the **read** path too (`3d2110e3`) — production showed refresh-worker holds the 2.66 GB backlog but never appends (odds refresh appends on live-odds-worker), so an append-only hook would never have run on the box that needed it. **Verified in production:** `2026-07-26.jsonl` **1,712,508,566 → 39,296,335 bytes**; `07-24` (315.7 MB) and `07-25` (512.5 MB) stopped printing `ODDS_JSONL_LARGE` entirely (threshold 8 MB), so both trimmed; the `COMPACTED` prints themselves never surfaced (subprocess stdout / spotty logs API) — **the sizes are the evidence**. Residual by design: `07-21/22/23` (46.7/56.9/16.5 MB) sit **below the 64 MB trigger** and are left alone; ~120 MB total, ages out within a week. Footprint ~2.66 GB → ~175 MB. ⚠️ Read-then-replace race documented in the code: fine for tail-read telemetry, needs a lock if a second writer or system-of-record use ever appears. `SYNDICATE_ODDS_EVENTS_COMPACT_BYTES=0` disables.

- **45 — WNBA All-Star game missing from the market board.** Overtaken by
  events 2026-07-26: the game has been played. Closed without a fix at the
  user's direction; if the same gap matters for a future special-event game,
  file it fresh against that game.

- **70 — render.yaml comments contradicted their values.** Closed 2026-07-27 on
  inspection: the comments were **already corrected** in `5b89aef3` (2026-07-26,
  the same reconciliation commit that filed the item) — both intelligence-loop
  blocks now tell the accurate post-#57 story and match their values. The open
  row outlived its own fix by a day; nobody re-checked the file before carrying
  the item forward. Verified directly against render.yaml lines ~318–330 and
  ~550–562 before closing.

- **81 — execution guard released in a `finally`** (`b9da4979`, 2026-07-27).
  Filed and fixed the same night: the release was a plain statement after the
  persist, so 01:04Z's thread death kept the guard held and the MLB sim
  deferred forever against a dead pipeline. The whole acquisition-to-wait
  stretch now runs under a finally; a thread-level test injects a failure into
  exactly the stretch that killed the production thread and asserts the guard
  unlocks even though the thread dies. Verified live: first post-deploy cycle
  built and persisted clean.
- **#29 follow-on — cross-source market synonyms** (`23fcf8fc`, 2026-07-27).
  User-reported: "Tyler Phillips outs is listed twice from two sources." The
  "Pitcher top props" rail (`outs recorded` / `Over 15+`) and the props
  artifacts (`pitcher outs` / `OVER Tyler Phillips`) spell the same bet
  differently, and #29's raw-string core could never collide them. Dedupe key
  now canonicalizes market (role prefix stripped + synonyms) and collapses
  selection to its side token — only when a player subject exists, so game
  markets are untouched. Verified against the live board pre-deploy (38→35,
  exactly the three reported twins) and post-deploy (`board_cards: 35`).
  ⚠️ Lesson: **an automated "no duplicates" check that shares the dedupe's key
  is blind to exactly what the dedupe misses** — a user looking at the actual
  board caught what instrumentation could not. Residual: the candidate POOL
  still carries both shapes (`candidate_count: 38` vs 35 cards); folding the
  canonical key into the pool merge is a small cleanup.

- **87 — event-sim rerun decision always forced a rerun** (2026-07-27). The call
  site at [unified_daily_update.ps1:4619](../../scripts/unified_daily_update.ps1)
  passed `-ArtifactPath [string]$eventPlan.artifactPath` — in PowerShell argument
  mode an un-parenthesized `[type]` before a value is not a cast, it is literal
  text, so the argument was actually `"[string]" + $eventPlan.ToString() +
  ".artifactPath"`, a path that can never exist. `Test-Path` inside
  `Get-EventSimExecutionDecision` (line 2040) therefore always returned false and
  forced `$true`, permanently defeating the fingerprint-equality skip four lines
  below it (line 2052) — the event sim reran every tick regardless of whether its
  inputs had changed. User caught this by reasoning through the parser, not from
  observed behavior. Fixed by parenthesizing: `-ArtifactPath
  ([string]$eventPlan.artifactPath)`. Repro'd the parse bug directly
  (`Test-Arg -ArtifactPath [string]$eventPlan.artifactPath` prints the literal
  `[string]@{...}.artifactPath` text) before and after the fix. Added
  `UnifiedDailyUpdateEventSimDecisionBehaviorTests` to
  `tests/test_unified_daily_update_event_sim_freshness_window.py`, which actually
  invokes the extracted PowerShell function via `powershell.exe -ExecutionPolicy
  Bypass` rather than only pinning source text. ⚠️ **Verified by reverting the
  fix that only the string-pin test catches this exact regression** — the
  behavioral tests construct their own arguments and exercise the function
  correctly regardless of what the buggy call site does, so they pass either way.
  A call-site argument-parsing bug like this one needs a source-text assertion,
  not (only) a functional test of the callee.

- **88 — two production bugs in `refresh_ncaaf_oddsapi.py` from `ce48b4de`
  ("Allow local NCAAF artifact refresh", 2026-05-22)** (2026-07-27). Both were
  in code that had apparently never run end to end since that commit.
  - **(a) `_base_norm` was mangled.** Its body was a copy-pasted fragment of
    `_copy_tree_if_exists` (referencing undefined `source`/`destination`) that
    fell through to `return ""` for every team name; the real normalization
    tail had been left as dead code *after* `_resolve_data_root`'s
    `raise FileNotFoundError`. Every team name normalized to the empty string,
    so `_norm_team`/`_best_schedule_norm` could never match an odds row to a
    schedule row on a real refresh. Fixed by restoring `_base_norm`'s body and
    deleting the dead fragment; also dropped a redundant literal-filename
    `.exists()` check in `_resolve_data_root` that duplicated the glob check
    beneath it and could never match a real (timestamped) filename anyway.
  - **(b) artifact-root-only mode crashed.** `_prediction_files` always looked
    under `<root>/data`, but `scripts/refresh_odds_sources.py`'s NCAAF step
    (the actual production caller) invokes the runner with `--artifact-root`
    only, and that bundle stores
    `college_football_schedule_*_predicted_totals_enhanced*.csv` at the bundle
    **top level**, not under a `data/` subdirectory — so every orchestrator run
    raised `FileNotFoundError` before reaching the OddsAPI call. Verified
    against the real bundle
    (`data/ncaaf_source/source_artifacts/college_football_schedule_2025_predicted_totals_enhanced_*.csv`
    sits at top level, confirmed with `ls`). Fixed `_prediction_files` to try
    `<root>/data` then fall back to `<root>` directly, so both the
    `--source-root` (nested) and `--artifact-root`-only (flat) layouts resolve.
    Reproduced the exact orchestrator invocation
    (`--artifact-root data/ncaaf_source/source_artifacts --week 7`) before and
    after: before, `FileNotFoundError`; after, it reaches the live OddsAPI
    request (fails only on an invalid dummy key, as expected).
  - The existing test (`test_main_uses_artifact_root_as_data_root_when_source_root_omitted`)
    was silently papering over (b) by creating the CSV in **both** locations;
    simplified to only the flat layout now that the runner handles it. Added
    two direct regression tests for `_prediction_files`/`_prediction_context`
    (flat and nested layouts) and one for `_base_norm`/`_norm_team`. All 192
    NCAAF-tagged tests pass (`python -m pytest tests/ -k ncaaf`).
  - ⚠️ **Not yet observed fixed against a live OddsAPI key in production** —
    verification here was local (real bundle files, dummy key, and unit
    tests). Confirm the orchestrator's `ncaaf_lines_snapshot` step actually
    writes updated lines on its next real run before considering NCAAF fully
    healthy again.
  - Both #87 and #88 were marked closed here while their fixes still sat
    uncommitted. Neither reached `main` until a later session (2026-07-27)
    ran `git commit`/`git push` on request, landing in commit `0250ac82`
    alongside #74's fix and the undocumented #91 batch. See the Operational
    note in `todo.md` about the inverse of #71: a closed doc entry does not
    mean the code shipped to git.

- **89 — `migration_gate.py`'s `evaluate_protected_local_resolvers()` was
  stale against `757952e1`** ("Refactor WNBA odds path resolution",
  2026-06-28) (2026-07-27). That commit routed NBA's `processed_path` and
  NHL's `processed_path`/`scoreboard_snapshot_path`/`slate_summaries` through
  the new `odds_control_plane.current_odds_root_for_sport`, which imports
  `preferred_source_roots` in `odds_control_plane.py` itself — not the
  binding in `nba.sources` or `nhl.sources` that the gate was patching. So the
  gate's mocks silently stopped taking effect and it **unconditionally
  reported 3 violations** (`runtime_dependency_ok` permanently `False`,
  failing `tests/test_migration_gate.py::MigrationGateRuntimeDependencyTests::test_evaluate_protected_local_resolvers_passes_current_contracts`).
  - **NHL fix was mechanical.** `_data_roots()` always resolved to a single
    root even before the refactor (`_source_roots()[0] / "data"`), so the
    gate's expected values (local mirror, never the sibling bundle) were
    already right — only the patch target moved, to
    `syndicate.features.nhl.sources._data_roots` directly (matching the
    already-public wrapper the module exposes, rather than reaching into
    `odds_control_plane`'s internals).
  - **NBA is a real contract change, confirmed against the diff, not just a
    stale mock.** `757952e1` deleted the `_first_existing_path` fallback scan
    from `processed_path`/`live_snapshot_path`; NBA no longer picks whichever
    preferred root actually has the file — it always resolves to the primary
    root now, matching NFL/NCAAF's existing "stays on local mirror, no
    sibling-app fallback" pattern and the codebase's stated direction away
    from source-app fallback dependencies. Updated the gate's expectation to
    match (`local_root`, not the external bundle) and patched
    `nba.sources.artifact_processed_root` directly, alongside the existing
    `nba.sources.preferred_source_roots` patch (the latter still governs
    `available_dates()`, which is unaffected by this refactor). This mirrors
    the patch convention other pending test fixes in the same working tree
    (`tests/test_nba_live_snapshots_local.py`, `tests/test_nba_refresh_runner.py`)
    had already converged on for the same `757952e1` gap — same root cause,
    caught independently in two places.
  - Verified: `python -m pytest tests/test_migration_gate.py -q` → 16 passed;
    `evaluate_protected_local_resolvers()` also returns `[]` against the real
    (unpatched) environment.
  - ⚠️ **Surfaced a real, separate latent inconsistency, filed open as #90**:
    NBA's `available_dates()` was left scanning all preferred artifact roots
    while `processed_path()` now only resolves the primary one — dormant
    today because production has one NBA root, but a foot-gun the moment a
    second one exists.

---

## Closed earlier

- **1** sim fast-path runtime ceiling · **2** memoize `build_reliability_profile` ·
  **3** deploy+restart for stuck 7-25 sim · **4** last-known-good board while stale ·
  **5** mini card live scoreboard · **6** last odds refresh + sim run on cards ·
  **7** Layer 2 blotter fixes · **9–11** odds-history Phases 1–3 · **13**
  per-candidate live-state cache defeat
- **8** Empty production board (the `NameError`). ⚠️ *The fix was correct, but the
  same symptom recurred 2026-07-25 via an unrelated cause (#43). "Empty board" is
  a symptom with at least two distinct root causes — do not treat it as a solved
  class.* (This warning is also carried in `todo.md`'s Operational notes, because
  it is still live.)

---

## Recovered 2026-08-09 by the list audit — shipped 08-05/08-06, never recorded anywhere

These six IDs appeared in commit subjects and in **neither** `todo.md` nor this
file, found by running the `#71` check across every commit since 2026-08-05.
They are one coherent workstream — retiring "infer a wager from display text" —
and it finished. Recorded here for the record; nothing outstanding.

The lesson that *is* still live was promoted to `todo.md`: **a counter built
before the fixes is what located them.** Three changes that day passed their
tests and did nothing in production, and a later three-line change moved
`top_props` from 0-of-14 priced to 12-of-14 — an effect invisible for as long as
it existed because nothing counted it.

- **#222/#223** (`1f6c27b9`) — `opportunity_contract_metrics`: count, per sport
  and per lane, how many rows arrive without a canonical `market_key`, an
  `entity_name` for props, or an event identity. Instrumented at three points,
  deliberately including the prop source *going in* to `_finalize_home_prop_rows`
  so the numbers describe what producers emit rather than what that function
  patched up. Served at `/api/ops/opportunity-contract/status`. **Sequenced
  before the fixes on purpose.**
- **#225** (`5dd3632d`) — closed the four gaps the counter named, each located
  rather than guessed: four more prop builders carry a canonical key
  (`_prop_rows_from_nhl_cards`, `_prop_rows_from_mlb_live_games`,
  `_prop_rows_from_nba_live_lens`, `_prop_rows_from_props_recommendations_csv`).
  **The counter also lied about itself** — `prop_dashboard_row` was recorded
  *before* `enrich_prop_rows` ran, so `quoted` read 0 while the same build served
  priced rows.
- **#227** (`fc63965a`) — MLB HR targets carried **no `market` key at all** and
  set only `name`, never `player_name`: every HR-target row was both keyless and
  entity-less to the contract. Market fixed rather than derived
  (`batter_home_runs`), because deriving it from a label would introduce a guess
  where a certainty exists. `line` deliberately stays `"-"` — "support" is a
  model confidence score, not a betting line.
- **#228** (`b8c93bc7`) — the last 2 of 18 WNBA keyless prop rows: blocks,
  steals, turnovers, double-double were missing from the basketball map. ⚠️
  **Filled from the feed's vocabulary, NOT confirmed against those two rows** —
  web began 502-ing under the repeated dashboard rebuilds being used to force
  fresh counters, and a two-row lookup was not worth destabilising it. Inferred,
  and said so.
- **#229** (`ed10dc9b`) — rails stop being a data source. `home_rails` is a
  *presentation* shape, and three consumers were reading
  `home_rails["pregame"]["items"]` as the opportunity feed. The overview now
  publishes `prop_opportunities` under its own name. Covers all four read sites
  including the `live` lane at `intelligence.py:7201` that a first pass missed.
- **#230** (`3bfba211`) — deleted the prose scraper, the last place the codebase
  inferred a wager from display text. `_game_bet_candidates_from_game`
  regex-scraped candidates out of a human-readable panel, producing 32 MLS
  "candidates" reading *"Projected score: New England Revolution 1.4 - CF
  Montreal 2.1"* and literally *"Simulations: 400"* — surviving only because a
  truthiness bug happened to prune them.


## Archived 2026-08-10 — soccer sim concurrency lane

`#282` and `#311` below are closed and verified in production. **`#312` was
deliberately NOT archived** — its protection is on `main` and live on no
service, and the blueprint-sync mechanism remains untested.

Per this file's own rule, the lessons that should still change behaviour were
left in `todo.md`: the residual (the fault is bounded, not removed, and the
bound is a cap of 1 that is unset in config) and the four-times-repeated
null-anchoring error. Read the lane summary at the top of `todo.md`, not this.

## #282 — CLOSED 2026-08-10, deployed and VERIFIED in production across a full rotation. Soccer sim split into per-league-date jobs. And the premise the brief was written on was false: soccer sims were never off

**VERIFIED 2026-08-10 on refresh-worker. The round-robin completes a full
rotation and then repeats — every unit ran, none starved:**

```
2026-08-09 23:12:18Z  eredivisie          08-09   unit=1/4  due=4   spacing 3600
2026-08-10 00:12:33Z  primeira_liga       08-09   unit=1/4  due=3   spacing 3600
2026-08-10 01:27:01Z  primeira_liga       08-10   unit=1/4  due=2   spacing 3600
2026-08-10 02:27:21Z  belgian_pro_league  08-09   unit=1/4  due=1   spacing 3600  <- rotation complete
2026-08-10 03:28:00Z  eredivisie          08-09   unit=1/4  due=1   spacing 3600  <- second cycle
2026-08-10 04:28:06Z  primeira_liga       08-09   unit=1/4  due=1   spacing 3600
2026-08-10 08:28:17Z  primeira_liga       08-10   unit=1/1  due=1   spacing 14400 <- date rolled, 1 unit
2026-08-10 12:28:30Z  primeira_liga       08-10   unit=1/1  due=1   spacing 14400
```

`due` counts **4 → 3 → 2 → 1** as each unit is stamped, then units age past the
4h interval and the cycle repeats. All four units the resolver predicted locally
ran in production, and the observed spacing (~1h with 4 units, 4h with 1) is
`interval // unit_count` exactly. **One league, one date, per job — eight times.**
Under the old code those eight would have been eight whole-sport jobs of 10–20
minutes each.

#### THREE separate people read this wrong, all by choosing a start time

This is the reusable part, and it cost more than the feature did.

- **Me, first:** watched 15 minutes from the 03:46:11Z boot, saw nothing,
  and began building instrumentation for a silent-gate hypothesis.
- **Me, second:** anchored a probe on that same 03:46 boot — but `fd119e17` was
  already live on `ef3f6a2b` (03:32Z) and had been *running since 23:12Z the
  previous evening*. The probe could not see five of the eight launches.
- **The `#319` lane:** searched from the deploy and concluded "all three
  launches are `primeira_liga`", reasonably suspecting the scheduler only ever
  picked one league. Their window opened *after* the first rotation had already
  covered all four.

Every one of those readings was internally consistent and wrong, for the same
reason: **a log window that starts after the interesting part renders "it only
does X" and "it does nothing" identically to "it already did everything".** The
fix is not a better instrument, it is anchoring the window on **when the code
could first have run** — `git log -1 --format=%cI <commit>` — not on the deploy
you happen to be watching. `fd119e17` was committed 21:20Z; every window that
started later was guessing.

**Corollary, since I nearly shipped a fix for a non-bug:** `due=1` on an
early launch looked anomalous against a 4-unit list and was the tail of a
countdown. Had I not widened the window, I would have "fixed" a working
scheduler.

#### The instrumentation gap is real, but it was NOT this

Three of the autorun's return paths (spacing, active job, nothing due) emitted
nothing, so from outside I could not distinguish them. That is a genuine hole
and it is closed —
`SOCCER_AUTORUN_SKIPPED reason=<spacing_gate|active_job|no_unit_due>`, printed
**on reason CHANGE, not per tick** (the detail carries counters that move every
cycle, so keying dedup on reason+detail would print every 30s forever; written
and caught before shipping).

But it is closed **on its own merits, not as a fix for this**, because this was
never a silent-gate failure. `"the window was too short" is also what an inert
deploy looks like` remains a sound rule — what it needed was not more logging
but the discriminator already in the payload: **`spacing_seconds=14400` names
the cadence, so the required window was knowable in advance.**
[[read the field you already have]]

> **ATTRIBUTION CORRECTION + AN ORPHANED FINDING, added by the coordinator
> 2026-08-09 ~21:3xZ.** I credited `de1a6906` and `50afe2ae` to the `#282` lane.
> **They are not its commits.** Every lane commits as `github-actions[bot]`, so
> the author field distinguishes nothing — an assumption worth retiring
> permanently, because it will mislead again.
>
> Those two belong to a different, unidentified soccer lane, and their content is
> **not** folded into `#282` and is not recorded anywhere else. Placing it here
> so it survives:
>
> - **All 10 soccer leagues ARE active**, so the chip gap is **per-league
>   artifact availability**, not league coverage (`50afe2ae`, 13:11Z).
> - **Soccer week resolution is refuted** as the cause; narrowed to per-league
>   card artifacts (`de1a6906`, 13:23Z).
>
> Two hypotheses killed, which is what makes the next attempt cheap. **Unowned.**
> Do not re-derive them, and do not attribute them to `#282`'s lane.

**The deliverable, in one line:** one soccer job used to be all ten leagues
(~10–20 minutes of real work); it is now one league on one date. `--soccer-leagues`
and `--soccer-date` on `refresh_odds_sources.py`, plumbed through
`launch_refresh_run`, with `_launch_autorun_soccer_weekly_refresh` picking one
unit per launch, stalest-first, spread across the same 4h interval.

**THIS BOUNDS THE DAMAGE. IT DOES NOT REMOVE THE DEFECT.** There is still no
concurrency guard in the claim path. An unterminated claim loop still grows
without limit — just more slowly, from a lower base, with more headroom to
notice. See `#279`'s "a real concurrency bound in the claim path", still
unowned, and the two findings below that make it worse than it reads.

#### FIRST: "soccer sims are OFF by standing instruction" was not true

I was briefed that soccer was running degraded with sims disabled until this
landed. Three independent reads say otherwise, and the lead has since confirmed
the instruction was never applied:

- **Live env on refresh-worker:** `SYNDICATE_ENABLE_SOCCER_WEEKLY_REFRESH_AUTORUN
  = 'true'`, `..._INTERVAL_SECONDS = '14400'` (queried the env-vars API, 94 keys).
- **The live deploy contains all three soccer sim fixes.** refresh-worker was on
  `27a7e9df`; `git merge-base --is-ancestor` puts `c9fbb736`, `a03c2cfb` and
  `16c26e5f` all inside it. So the pre-incident "sims die in 2s, retries are
  harmless no-ops" state did not apply.
- **A sim actually ran**, 17:56:36Z → 18:16:49Z on 2026-08-09.

**Nothing was mitigating this all evening.** The configuration that produced nine
OOM kills was the configuration running. It did not recur — max concurrent
soccer sims was **1 across 1200 samples** — so the amplification is latent, not
live, but nobody was holding it back. [[instrument blindness]]

#### The measurement, and the correction to the arithmetic that justified this item

`STEP_END` never reaches Render's log collector — `run_refresh_odds_job.py:619`
runs the orchestrator with `stdout=PIPE, stderr=PIPE` and writes both to files.
That absence is legitimate, not a lost signal, and it is why this was measured
off `ALL_PROCESS_MEMORY`'s per-process `cmdline` lists instead. Eight
consecutive whole-sport jobs on refresh-worker:

```
job start   eredivisie  primeira_liga  belgian_pro_league   whole job
01:55Z         596s          315s            340s            1391s
04:45Z         332s          322s            363s            1154s
05:55Z         179s          251s            187s             660s
08:04Z         182s          168s            209s             603s
09:03Z         146s          211s            216s             616s
09:56Z         155s          203s            234s             628s
13:56Z         147s          191s            228s             606s
17:56Z         311s          431s            390s            1213s
```

The other seven in-season leagues exit in ~0s — `16c26e5f`'s horizon bound
leaves them nothing inside today+1 to simulate.

**THE BRIEF'S ~6x IS WRONG. THE REAL FIGURE IS ~2.8–2.9x, and the reason is the
part worth keeping:** concurrency after the split is set by the **longest single
unit**, not the average one. Three leagues do essentially all the work, so
splitting ten ways buys `616/216 ≈ 2.9x` on the median job and `1213/431 ≈ 2.8x`
on the worst observed one. An equal-league-dates model predicts 6x and a
count-the-leagues model predicts 10x; both are wrong for the same reason, which
is that they average over a distribution whose maximum is what matters.

At the live 30s poll interval, a wedged claim goes from ~20 concurrent jobs
(median) / ~40 (worst) to ~7 / ~20, each holding one league instead of ten.

#### Write volume — the thing this could have quietly made worse

More, smaller jobs means more launches on a path already implicated in write
pressure, so this was measured rather than argued:

- **Launches per 4h interval go from 1 to 4.** Not 10 — the unit resolver returns
  **4 units** for 2026-08-09 (`belgian_pro_league` ×1, `eredivisie` ×1,
  `primeira_liga` ×2 dates). Those are exactly the three leagues that did real
  sim work in production, which is an independent check that the resolver
  matches reality rather than the local mirror.
- **5 state writes per launch, in-process, measured:** 3 in the
  `launch_refresh_run` enqueue (`refresh_status_manifest`,
  `refresh_status_latest`, `refresh_and_gate_run`) + 2 in the launcher
  (autorun status, worker status). The claim/execute writes downstream are
  unchanged per job — this adds none — they just happen 4× instead of 1×.
- **Denominator:** refresh-worker already emits **794 `PUBLISH_OK`/hour**
  (measured, 2h window). The added state writes are ~13/hour. Different write
  paths, so that is a scale reference and not a like-for-like ratio — but the
  cost is not close to the benefit's order of magnitude.
- Idle ticks write nothing: the loop's only unconditional `_write_worker_status`
  is behind `elif args.run_once`, which never fires in the long-running worker.

#### Composition with `16c26e5f`, which was the stated risk

`--soccer-date` short-circuits `_soccer_artifact_scope_args` before it resolves
the matchweek, so a pinned unit emits `--date` and **not** `--week`/`--horizon-days`.
Test `test_pinned_date_scopes_the_sim_to_one_date_and_drops_week_scope` asserts
the absence, because reintroducing week scope per league is the exact
regression that would undo `16c26e5f` while looking like a working split.

#### Design decisions that are not obvious from the diff

- **Spacing gate, separate from the per-unit interval.** The interval decides
  whether a unit is *due*; spacing decides whether it is *this tick's turn*
  (default `interval // unit_count`). Without it, the first tick after a deploy
  finds every unit stale and fires them on consecutive 30s ticks — rebuilding
  the overlap this exists to prevent, by design rather than by accident.
- **A failed launch still stamps its unit epoch.** Otherwise a permanently
  failing unit stays the stalest forever, stalest-first returns it every window,
  and nothing else ever runs. A starvation bug that only appears once something
  is already broken.
- **Unresolvable schedule degrades to league-only scope, never to whole-sport.**
  Worst case keeps the bound.
- **Unknown league slug raises `SystemExit`** rather than building zero steps,
  and out-of-season leagues emit `SOCCER_LEAGUE_SCOPE ... skipped_out_of_season=`.
  Three different zeros — unknown slug, out of season, nothing in horizon — that
  previously all rendered as an empty step list. [[unknown must not default permissive]]

#### Two findings handed off, both unowned, NEITHER FIXED HERE

**A. The active-jobs cap cannot fire, for two independent reasons.**
`run_refresh_worker.py:1879` computes `active_jobs >= max_active_jobs`, writes a
`throttled` status, and then `return`s **only if `--run-once`**. The
long-running loop has no `continue`, so it falls through and spawns anyway.
And even with a `continue` it could not help: `_current_active_job_count`
returns 0 when the manifest is `running` with no live pid, which is *exactly*
the condition `_has_pending_external_contract` requires to re-claim. The two
predicates are mutually exclusive by construction — the cap reads zero
precisely when the runaway is running.
`SYNDICATE_REFRESH_WORKER_MAX_ACTIVE_JOBS` is unset on both workers, so it
defaults to 1: a limit of 1 that cannot be reached and would not be honoured.

**B. `render.yaml:532` hardcodes `SYNDICATE_ENABLE_SOCCER_WEEKLY_REFRESH_AUTORUN:
"true"`.** Turning soccer off through the single-key env API is therefore
undone by the next blueprint sync from any lane. Same class as `#284`/`#278`.

#### Deploy readiness

Committed, **not deployed**, no production change made — every Render call in
this lane was a GET. Code-only, so a push does not ship it; it needs an explicit
deploy of refresh-worker. **Deploying kills an in-flight sim**, and a soccer job
is up to ~20 minutes, so check before triggering one.

Tests: `tests/test_refresh_worker.py` + `tests/test_refresh_odds_sources.py` +
`tests/test_refresh_queue_runner.py`, **91 passed**. Seven of those are new and
named for the failure they prevent, not the feature they cover.



## #311 — CLOSED 2026-08-10, deployed and VERIFIED in production: the cap fired for the first time in this system's history at 16:06:31Z. It had been inert for two independent reasons, and the second one is the interesting one

**STATUS 2026-08-09, owned and fixed by the `#282` lane.** Both halves are
addressed in `235a868b`.

**Tests now RUN — gate met.** `pytest tests/test_refresh_worker.py -k "311"` →
**5 passed, 44 deselected**; the whole file → **49 passed**. Run by the
oversight lane after this entry first went in saying they had not been.

**How that gate was met is the part worth keeping.** The oversight lane had
already run the full file before committing and reported "49 worker tests pass"
*without checking whether these five were among them*. They were, and they
pass — **but the gate was met by accident**, and a passing aggregate that
happens to contain your tests is not evidence that your tests ran. Stating it as
blocking is what turned an accident into a check. [[a rate, not a count]]

**THE REMAINING CAUTION IS NOT A TEST CAUTION, AND PASSING TESTS DO NOT
DISCHARGE IT.** This cap has never once fired in production. **The pre-fix cap
passed tests too** — it was inert for reasons no unit test was looking at.
Judge it on real `JOB_CAP_THROTTLED` / `JOB_COUNT_DISAGREEMENT` lines after a
deploy, not on a green suite.

- **Half one — the cap was computed and then ignored.** It was a bare `if`
  followed by a separate `if _has_pending_external_contract(...)`, and the
  throttle branch `return`ed only under `--run-once`. Fixed by making the cap
  the **leading branch of the existing `if/elif` chain**, so at cap nothing else
  in the cycle runs and control reaches the poll sleep. **Note for anyone
  reading the diff: this is NOT a `+continue`.** The five `+continue` lines in
  that diff are loop control inside the new process enumerator. Judging the
  behaviour change by grepping for `continue` will find the wrong lines.
- **Half two — the cap could not have fired anyway.** New
  `_running_job_process_count()` counts live `run_queued_refresh_job.py`
  processes (one per claim, so counting processes counts running claims), and
  `_resolve_active_job_count()` returns `(count, source)` taking the **maximum**
  of the process and manifest counts. Max, not replacement, because the two
  fail in opposite directions: the manifest misses a job whose pid it never
  recorded, enumeration misses a job claimed but not yet spawned. Either alone
  reads low, and low is the direction that spawns.
- **Unknown is not zero.** Enumeration failure returns `None`, and the resolver
  reports `source="manifest_only_process_enum_unavailable"` rather than
  presenting the manifest's zero as verified. [[unknown must not default permissive]]
- A persistent manifest/process disagreement now emits `JOB_COUNT_DISAGREEMENT`,
  which was previously invisible. **See the correction below before trusting
  that marker — as first shipped it was mostly noise.**

#### CORRECTION 2026-08-10, found by watching the deploy rather than by review

**Both halves of `#311` work, and the cap fired for the first time in this
system's history** — `JOB_CAP_THROTTLED active=1 max=1 source=process_and_manifest`,
14:03:42Z, correctly, with a real job running. But the process counter was
**counting the wrong process**, and that had one benign consequence and one
that would have cost an incident.

It counted `run_queued_refresh_job.py`. Only the **queued-contract** path uses
that; the **autorun** path (`launch_refresh_run(launch_mode="web_process")`)
spawns `run_refresh_odds_job.py` directly. Measured on refresh-worker over 1.5h:

```
run_queued_refresh_job.py     0 samples with >=1
run_refresh_odds_job.py      33 samples with >=1   (max concurrent 1)
14:03:46Z peak sample: queued=0  odds_job=1  refresh_odds_sources=2
```

- **Benign:** the cap was still *correct*, because `max(process, manifest)` fell
  back to the manifest and the manifest happened to be right. The design
  survived the bug — which is the argument for `max()` rather than replacement,
  now demonstrated rather than asserted.
- **NOT benign:** `JOB_COUNT_DISAGREEMENT manifest=1 processes=0` fired on
  **every ordinary autorun job.** A marker this entry documented as "the
  wedged-manifest signature" was firing constantly during healthy operation.
  **A signal that cries wolf in normal operation is worse than no signal**,
  because at the moment you need it, it is indistinguishable from the noise it
  has been making all day. I introduced that.
- **Also not benign:** for the autorun path — the *common* path on this worker —
  the cap was still manifest-only, so the hole `#311` exists to close was open
  for the majority of jobs. It was closed only for the queued path, which is
  the one `#279`'s runaway actually used.

Fixed by counting `run_refresh_odds_job.py`, the one process both launch paths
have in common, **exactly once per job**. Not `refresh_odds_sources.py`:
`run_refresh_odds_job.py` carries it as a trailing argument, so that string
matches twice per job.

**The method note.** This was not findable by re-reading the diff — the code
does exactly what it says. It took watching production and asking why a marker
was firing when nothing was wrong. [[test the fix's predicate]]

**THE CAVEAT, AND IT IS THE REASON THIS SAYS "NOT RUN".** The five pytest tests
added alongside this have **not been executed** — the user declined the test
runs and I did not force them. What *was* run is a direct four-call functional
check of the new functions, and it passed:

```
_running_job_process_count() -> 0 (int)
wedged manifest: _current_active_job_count=0  _has_pending_external_contract=True
JOB_COUNT_DISAGREEMENT manifest=0 processes=3 using=3
_resolve_active_job_count -> count=3 source='process_and_manifest'
enumeration unavailable -> count=0 source='manifest_only_process_enum_unavailable'
```

That confirms the resolver behaves correctly on the exact wedged-manifest state
that caused the incident. It does **not** cover the `main()` loop restructure,
which is the half that changes worker behaviour on the next deploy. **Run
`pytest tests/test_refresh_worker.py -k "311"` before deploying refresh-worker.**

**This cap changes behaviour on the next worker deploy**, and
`SYNDICATE_REFRESH_WORKER_MAX_ACTIVE_JOBS` is unset on both workers, so it
defaults to **1**. A cap of 1 that now actually fires means a second concurrent
job is refused where previously it was spawned. That is the intent, but it
should be judged on a real cycle rather than on tests.

**Coordinator's failure first, because it is the reusable part.** I told the
`#282` lane that `#311` and `#312` were "written up and unowned". They were not.
They existed only in a session-local task tracker, which **no other lane can
read**. The lane checked `origin/main`, found nothing, and said so. That is the
same shape as `SYNDICATE_BOARD_L2A_ENABLED` being set on the service that never
runs the code: **a record kept somewhere with no causal path to its reader is
not a record.** If it is not in `todo.md` on `origin/main`, it does not exist.

Measured by the `#282` lane in `scripts/run_refresh_worker.py`:

1. **The cap is never enforced.** `:1879` computes `active_jobs >= max_active_jobs`,
   writes a `throttled` status, and then `return`s **only under `--run-once`**.
   The long-running loop has no `continue`, so it falls straight through to
   `:1890` and spawns anyway.
2. **Even with a `continue`, it could not fire.** `_current_active_job_count`
   (`:1269-1280`) returns **0** when the manifest is `running` with no live pid —
   which is *exactly* the condition `_has_pending_external_contract`
   (`:1365-1372`) requires in order to re-claim. **The two predicates are
   mutually exclusive by construction, so the cap reads zero precisely when the
   thing it bounds is running.**

`SYNDICATE_REFRESH_WORKER_MAX_ACTIVE_JOBS` is unset on both workers → defaults
to 1. A limit of 1 that cannot be reached and would not be honoured if it were.

This is the root defect behind `#279`'s nine OOM kills. `#282` **bounds the
damage and does not remove it**. Possibly also behind `#318`'s five concurrent
publishers — unverified, and worth checking before assuming the publish endpoint
is the right place to fix that.

### #327 — ARCHIVED (recovered). An 817MB memory excursion at `post_mlb_sim_tick`, and the ring buffer that could not see the stage it happens in

> **Recovered from `eed74665` after I destroyed it.** My `#338` commit `c193c498` was
> built on a STALE working copy and reverted this entry out of `todo.md` (428 deletions).
> The archive commit `7ca3adab` then ran against the already-truncated file, so it
> archived the residual rather than this. Nothing was lost from git, but both working
> files had lost it. Body below is verbatim from `eed74665`.

**Status: measured on production 2026-08-10, re-derived independently from the
raw logs rather than inherited. Not fixed. Filed at the `#285` lane's suggestion
after their verification; the instrument half is sharpened here.**

#### The excursion

refresh-worker `87cdd3e1`, pid 38 (started 15:59:12Z). Three consecutive
`post_mlb_sim_tick` samples:

```
16:32:36   pid38 1050.6   container 1923.9   accounted 1106.0
16:33:14   pid38 1867.4   container 2709.9   accounted 1896.4   <-- +816.7 / +786.0 / +790.5
16:33:48   pid38 1079.9   container 1928.4   accounted 1135.1
```

**All three metrics move together, which is the check that matters.** A `/proc`
artifact moves `rss_mb` alone; `container_memory_mb` comes from a different
source entirely (cgroup), so a lockstep +786MB there makes this real memory
rather than a bad read. Back to baseline within 72 seconds.

#### Why it deserves an ID separate from `#285`

`#285` owns a **ratchet** — ~11 MB/min, sustained, with or without the arena
cap. This is a **spike**: 817MB up and back in ~72s. Different shape, different
place (`post_mlb_sim_tick`, not the overview build everyone has been blaming),
and it does not move `#285`'s rate one way or the other.

**Headroom is the reason to care.** 1867MB process / 2710MB container leaves
~1.4GB. A hydrated overview measured at ~+700MB tonight, landing on the same
cycle, puts the container near **3.4GB against a 4GB cap**. Nobody has been
looking here.

#### The instrument gap, and it is worse than "a stage logs to stderr"

The `#285` lane found their RSS series was blind to this: **172 pid-38 samples
in the logs against 39 in the ring buffer at
`/api/ops/intelligence/memory-diagnostics` — they had been reading 23%.** And
the missing 77% is not a random sample; it carries the highest values:

```
post_mlb_sim_tick                n=34  max=1867.4  median=959.6   <- invisible
live_lens_tick_after_build_mlb   n= 9  max=1118.7  median=985.4   <- invisible
post_pool_assembled                    max=1044.1                 <- all they saw
```

**The sharpened mechanism, verified from the code here:** it is NOT that the sim
tick calls a different, humbler logger. **There are TWO functions with the SAME
NAME and only one of them persists:**

| | writes stderr | writes ring buffer |
|---|---|---|
| `pipeline/intelligence_state.py:2649` `_diag_log_all_process_memory` | yes | **yes** (`_diag_dump_checkpoint_to_disk`) |
| `scripts/run_refresh_worker.py:2086` `_diag_log_all_process_memory` | yes | **no** |

`run_refresh_worker.py:2306` calls `_diag_log_all_process_memory("post_mlb_sim_tick")`
— which reads, at the call site, exactly like the one that persists. **A reader
checking "is this stage instrumented?" sees the right function name and stops.**

This is the same shape as `#317`'s two board-snapshot write sites and `#105`
before it: a near-duplicate helper where only one copy receives the fix. The
repo keeps producing them. **Fix by extracting ONE helper, not by adding the
missing line to the second copy** — that is the lesson `#317` had to learn twice.

#### UPDATE 2026-08-10 — IT RECURS, IT IS EXCLUSIVELY `post_mlb_sim_tick`, AND IT IS NOT A CADENCE

Owned by the soccer-concurrency lane after `#282`/`#311` closed. **The
instrument fix `3e1096fb` is committed and NOT DEPLOYED**, so none of this came
from the ring buffer — it is all from the log channel, which was never blind.

**First attempt was worthless and the reason is reusable.** I compared every
sample against a fixed 1500MB threshold and got **1733 of 2967 samples over it
(58%)**. That measures the baseline, not an excursion, and it spanned four boots
whose baselines differ. **A threshold test cannot find a spike in a series whose
floor moves.**

The entry's own evidence was never a threshold — it was a *three-sample shape*
(1050.6 → 1867.4 → 1079.9). So the right test is local and boot-relative: how
far does a sample sit above the mean of its two immediate neighbours, never
measured across a restart. Over 5 hours, 3,914 samples, 5 boot segments:

```
15:32:27Z  post_mlb_sim_tick    933.2 -> 1586.7  (+653.5)  container 2296.9
16:14:53Z  post_mlb_sim_tick    937.4 -> 1430.9  (+493.6)  container 2347.3   +42.4 min
16:33:14Z  post_mlb_sim_tick   1120.5 -> 1896.4  (+775.9)  container 2709.9   +18.3 min
16:44:18Z  post_mlb_sim_tick   1160.6 -> 2030.8  (+870.2)  container 2792.7   +11.1 min
```

**1. It recurs.** `n=4` in 5 hours, not the `n=1` this entry recorded. The
16:33:14Z event is the one already filed here (1896.4 accounted vs the 1867.4
pid-38 RSS quoted above — different fields, same event).

**2. Exclusively `post_mlb_sim_tick`, and that is threshold-robust.** At a
400MB bar, **4 of 4**. Dropping the bar to 250MB gives 8, of which 5 are this
stage and the three others are all `live_lens_tick_*` at 287–380MB — **every
excursion above ~490MB is `post_mlb_sim_tick` and nothing else is close.**
Checking two thresholds matters because `n` is otherwise an artefact of the bar
I happened to pick.

**3. It is NOT a cadence, and this entry's caution was right.** Gaps are 42.4,
18.3 and 11.1 minutes — scattered, not periodic. Do not build a "spikes every N
minutes" claim; that remains unsupported with the sample size larger, not
smaller.

**4. THE APPARENT GROWTH IS NOT A TREND CLAIM.** Both the excursion size
(+653 → +494 → +776 → +870) and the floor it launches from (933 → 937 → 1121 →
1161) look like they are climbing, and container peak went 2297 → 2793. **That
is four points, and this file records the same error at least three times** —
the "accelerating OOM loop" from three boot gaps, the 5-sample live-lens median,
the n=7 memory peak. **I am explicitly not claiming a trend.** It is worth
re-measuring over a longer window; it is not worth acting on. [[a rate, not a count]]

**Headroom, stated as the reason to care:** peak container 2792.7MB against the
4096MB cap — **68%**, from a stage nobody was watching, with the hydrated
overview (~+700MB) able to land on the same cycle.

#### ATTRIBUTION 2026-08-10: `post_mlb_sim_tick` IS A BYSTANDER. FIVE causes eliminated (the fifth retracted, then RESTORED on a direct test), none confirmed

**The stage in the name did not allocate the memory.** At every one of the four
excursions the tick's own `MLB_SIM_TICK` meta reports **every sub-feature
gated**:

```
lookAhead            launched=false  within_check_interval
lookAheadDay2        launched=false  within_check_interval
mlbDailySim          launched=false  intelligence_pipeline_busy
mlbEveningNextDaySim launched=false  before_evening_window
mlbStatcastRefresh   launched=false  within_check_interval
```

**The tick launched nothing and did a handful of gate checks.** It cannot be
holding 817MB. `post_mlb_sim_tick` is simply the stage whose sample lands where
the memory already is — **the label marks the OBSERVER, not the ALLOCATOR**, and
anyone optimising the sim tick on the strength of this stage name will be
working on the wrong code. That is the single most useful thing in this entry.

#### Eliminated, each with its own evidence

**1. NOT a child process.** `accounted_rss_mb` sums every process in the
container, so a sim subprocess would look identical. It is not one — the growth
is inside the long-lived worker:

```
15:32:27  pid 39  +681.1MB of +655.2 total   (104% in-process)
16:14:53  pid 38  +503.5MB of +503.5 total   (100%)
16:33:14  pid 38  +816.7MB of +790.5 total   (103%)
16:44:18  pid 38  +878.5MB of +878.5 total   (100%)
```

**No new processes at any peak.** (>100% because one other process exited in the
same interval.)

**2. NOT the intelligence overview thread.** refresh-worker is one multithreaded
process, so a background thread could hold it and no per-process metric could
tell. Tested rather than assumed: `build_candidate_pool_start` /
`OVERVIEW_SPORT_BEGIN` follow each peak by **+83s, +88s, +75s, +72s** and read
**949.8 / 957.2 / 1121.4 / 1181.3 MB** — baseline. The overview builds *after*
the excursion has already drained.

**3. NOT a large artifact read.** The whole keyvalue store is **37.04MB**, largest
single key **8.39MB**. No parse of that can reach 800MB.

**4. NOT the `#322` book-grid tick** — the most attractive candidate, since it
reads the 207MB MLB `book_quotes` shard uninstrumented between samples.
**Correlation is suggestive and the mechanism does not survive:** every peak
follows a `BOOK_GRID_TICK` by **2.5 / 4.9 / 3.2 / 3.8 min**, but samples are
~30s apart, so a direct allocation would surface at the *next* sample, not five
minutes later. Decisively, there are **13 book-grid ticks against 4 peaks** in
the same window — if it were the cause it would fire three times as often as it
does. **A correlation that requires the effect to arrive 5 minutes late and skip
two thirds of its causes is not a mechanism.**

#### What that leaves, stated as a search space rather than a suspicion

In-process, in the long-lived worker, 493–878MB, released within ~72s, **not
aligned with any instrumented stage**. Every named stage around the peaks reads
baseline. So the allocator is in an **uninstrumented gap** — and one is already
visible: the live-lens loop's last stage sample (`live_lens_tick_after_nfl`)
precedes its own `TICK_COMPLETE` by ~18s, with the publish sweep inside that
window.

**Not claimed:** that the live-lens publish sweep is the cause. It is the
largest unlit gap adjacent to the peaks, which makes it where to point the next
instrument, not an answer. **That instrument was then built and it eliminated
the candidate — see below.**

**The method note.** Every elimination above came from a field already in the
payload — process tables, tick meta, stage timings. None needed new code.
[[read the field you already have]]

#### REGIME BOUNDARY — EVERY MEASUREMENT IN THIS ENTRY PREDATES 2026-08-10 21:56Z

`SYNDICATE_HYDRATED_OVERVIEW_MIN_REBUILD_SEC=900` was set at **21:56Z** and
verified firing at 22:08:27Z across all 8 sports (board still built,
`count=239`, on cached overviews). **The hydrated MLB pass — measured at +2.9GB
in 73s — now runs at roughly half its previous frequency.**

Everything below was measured **before** that: the `n=4` excursion table
(15:32–16:44Z), the 15-cycle publish-sweep table (20:33–21:07Z), the
`container_peak` climb 1155 → 2230MB, and the 21:16:54Z mid-sweep catch. **They
describe a noisier background than the one that exists now and are not directly
comparable with anything sampled after 21:56Z.**

Two consequences, and the second is easy to get backwards:

- **Excursions should be EASIER to isolate now.** A quieter baseline means a
  493–878MB in-process allocation stands out further from it.
- **The `container_peak` series is regime-split.** A "the baseline climbs
  1155 → 2230MB" claim is about the old regime. Re-derive it before reusing it —
  and note the same trap the entry already records: **a fixed threshold over a
  moving baseline measures the population, not the exception**, and the baseline
  just moved for a new reason.

#### 5. RESTORED, on the test the first version was never held to. The publish sweep is NOT the allocator

**Read this before the retraction below, which it supersedes.** The retraction
was right to make — the instrument really was blind — but the inference drawn
from it was weaker than I presented, and the direct test now says so.

**THE DECIDING OBSERVATION, 2026-08-10 22:40:42Z:**

```
excursion  rss 1389.0MB  container 2546.9MB  +529.5MB above neighbours
           NOT inside any publish sweep window
           nearest sweep 22:42:50-22:42:52, 127s away
```

**+529.5MB is squarely in the 493–878MB `#327` class, and no sweep was
running.** An excursion of the same magnitude occurs without the publish path,
so **the sweep is not necessary for it.** That is a direct exclusion, not a
magnitude argument.

#### THE NUMBER THAT SHOULD HAVE TEMPERED MY RETRACTION: a 20% base rate

Measured over 2,012s: **14 completed sweeps, 403s of total sweep time — a 20.0%
duty cycle.** So a randomly-timed excursion lands inside a sweep **one time in
five.**

**The 21:16:54Z coincidence I overturned an elimination on was a 1-in-5 event.**
I reported it as though it implicated the publish path. It did not: it was the
expected outcome a fifth of the time, and I never computed the prior before
acting on it. Coincidence with a process that is running 20% of the time is
close to no evidence at all.

**This is the same defect as the one it replaced, pointed the other way.** The
first elimination came from an instrument that could not see the event; the
retraction came from a coincidence whose base rate I did not check. Both were
confident, both were about the publish path, and both were wrong for reasons
available at the time. [[a rate, not a count]]

#### Three independent grounds now, which is why this one should hold

1. **Necessity fails.** A +529.5MB excursion with no sweep running (above).
2. **In-sweep sampling finds nothing.** Five sweeps of 47–55 artifacts,
   up to 43.3s and 22 polls, **max lift +14.5MB** above their own endpoints —
   on an instrument that reads the same cgroup counter as the excursion and
   therefore *cannot* miss a real spike in its own window.
3. **The one coincidence was expected.** 20% duty cycle, n=1.

**Still not claimed:** what *does* allocate it. This restores an elimination; it
does not identify a cause. Five eliminations, cause unattributed.

**Method note, and it is the reusable part.** The question that resolved this
was not "how big can the sweep get" — sweep size was always a proxy, and my own
`LARGE_SWEEP=60` threshold turned out to be unreachable (sizes plateaued at 47,
having plateaued at 34 earlier; the 73–103 in the loop's comment may describe a
configuration that no longer exists). **The question that resolved it was
whether the excursion needs the sweep at all.** Necessity is cheaper to test
than magnitude and it does not depend on catching the biggest case.

#### 5-superseded. RETRACTED — the publish sweep is BACK, and my instrument's blind spot is why I got it wrong

**READ THIS BEFORE THE ELIMINATION BELOW. I retract it.** The excursion was
caught happening *inside* a publish sweep, and my `before`/`after` pair is
structurally incapable of seeing it.

```
21:16:18  live_lens_publish_before   rss=1081.5   container=2470.5
21:16:54  post_mlb_sim_tick          rss=2051.7   container=3459.1   <-- +970MB, MID-SWEEP
21:17:11  live_lens_publish_after    rss=1233.9   container=2628.9   published=94 elapsed=53.6
```

**A 94-artifact, 53.6-second sweep. Thirty-six seconds in, RSS was +970MB above
the sweep's own `before` sample — and back down before its `after` sample.** The
endpoints report a +152MB delta across an event whose peak was +970MB.
`container` hit **3459.1MB, 84% of the 4096 cap** — the highest reading recorded
tonight.

**A BEFORE/AFTER PAIR CANNOT MEASURE A TRANSIENT ALLOCATED AND RELEASED BETWEEN
ITS ENDPOINTS.** I designed the instrument, argued an elimination from it, and
the elimination was an artifact of the instrument's blind spot. Same class as
every other failure in this file — an instrument answering rather than erring —
except this one is mine, built *after* writing that lesson down twice.
[[instrument blindness]]

**And the sample that produced the elimination was the wrong population.**
Sweeps of 15–34 artifacts have small deltas because they are small sweeps. The
73–103 range the loop's comment cites **does occur** — 94 and 99 artifacts,
observed 21:15–21:17Z — I simply had not caught one in the first 36 minutes and
generalised from the small ones. The caveat I attached ("max observed 34, a
non-linear blow-up is not formally excluded") was pointing exactly at what then
happened, which is an argument for weighting one's own caveats more heavily
than one's conclusion.

**Correction to a number I published:** `b9b77eaf` says the sweep accounted for
**−8%** of the excursion. That came from my watcher pairing `befores[0]` with
`afters[-1]` across a ±120s window spanning **three** cycles. The correct
within-cycle delta is **+152.4MB**, and the mid-sweep peak is **+970MB**. The
−8% figure is void.

#### What is now claimed, and what still is not

**Claimed:** the excursion is coincident with a large publish sweep, and the
publish path is a live candidate again. One observation.

**NOT claimed:** that the sweep causes it. Coincidence with a 53.6s window that
covers a large share of the cycle is weak on its own, and the four other
eliminations are unaffected. **What would settle it:** sampling *inside* the
sweep — per-artifact or on a timer — rather than at its boundaries. That is the
next instrument, and the reason to build it is that the current one has now
demonstrably failed at exactly the case it was built for.

#### The superseded elimination, kept because the data is real and the reasoning is instructive

`489ddbb5` lit the gap (`live_lens_publish_before` → `after`, plus the pull at
cycle start). Live on refresh-worker from **20:32:47Z**. **15 paired cycles**:

```
published  elapsed_s   d_container    d_rss      container_peak
   15          3.4        +43.3        +9.4         1155.5
   23          7.1       +199.7       +78.0         1570.0   <- outlier, see below
   15          8.2        +18.8        +0.0         1670.6
   15          5.1        -13.7       -26.3         1686.5
   15          1.8         -0.5        +0.0         2039.5
   15         35.3        -41.2       -41.7         2049.2
   15         12.9         -0.5        +0.0         2077.9
   15          7.7         +0.3        +0.0         2099.4
   15          2.3         -7.3        -0.3         2357.3
   15          4.7        +15.8       +16.2         2166.8
   15          4.9         +3.4        +3.2         2208.0
   17          5.6         -8.0        -1.0         2202.6
   30         13.8         +2.6        +0.0         2230.3
   32          3.7         -0.4        +0.0         2240.5
   34         47.3        +12.9       +12.9         2209.9
```

**Two independent reasons this is not the 493–878MB allocator:**

1. **Wrong magnitude by one to two orders.** Excluding the outlier, every cycle
   sits within ±44MB and most within ±20MB. **Many are NEGATIVE**, which is what
   a sweep whose allocations are freed before the after-sample looks like
   against a drifting baseline.
2. **No scaling with sweep size, which is the load-bearing test.** The *largest*
   sweep (34 artifacts) cost **+12.9MB**; a 15-artifact sweep cost **+43.3MB**.
   Marginal cost across the observed range is **−1.60 MB per artifact** —
   negative, i.e. no relationship at all. A linear model predicting ~500MB at
   103 artifacts is not merely unsupported, it is contradicted in sign.

**The `elapsed_seconds` check closes the obvious objection.** The loop's own
comment cites sweeps of "48–74s per cycle at 73–103 artifacts", so the natural
rebuttal is that only small fast sweeps were observed. **A 47.3-second sweep was
observed and cost +12.9MB** — squarely inside the cited duration band. Duration
does not buy memory here either.

#### The caveat that keeps this at "eliminated", not "excluded"

**Max observed sweep is 34 artifacts against the 73–103 the comment cites.** The
flat-to-negative slope from 15→34 makes a *linear* blow-up at 103 untenable, but
a **non-linear** one is not formally excluded. Steady state is ~15/cycle rising
to ~34 as the worker warms, so a 73–103 sweep likely needs a batch write and may
be rare. A watcher is running for one.

**And one point is unexplained: 23 artifacts → +199.7MB**, larger than every
bigger sweep in the table. Whatever produced it, **it was not sweep size** —
which makes it interesting rather than dismissible: it may be the same
uninstrumented something the excursions are, caught in passing.

#### A thing visible only because the deltas are near zero

`container_peak` climbs **1155 → 2230MB across 25 minutes** while the publish
deltas hover around nothing. That is `#285`'s ratchet accumulating underneath,
entirely independent of this path — and a standing reminder that **the baseline
moves on its own while you are measuring deltas against it.** A fixed threshold
over this series would have flagged the tail and called it an excursion.

#### A correction to my own instrumentation claim

I wrote that the sample "carries `published_count`/`failed_count`/
`elapsed_seconds`, so one line beats correlating two log streams". **True of
stderr, FALSE of the web-visible record.** `update_process_memory_high_water`
persists a fixed subset — `stage`, `peak_mb`, `container_memory_mb`,
`accounted_rss_mb`, `pct_of_max`, `observed_at`, `pid`, `processes` — and drops
arbitrary `**extra`. So `high_water` shows `published_count=None`.

**I nearly reported that `None` as evidence the sweep had crashed**, since my
own code sets those fields to `None` only on the exception path. It is the
schema, not a crash. Checking the emitter before interpreting the absence is the
only reason a false finding did not go out. [[absent signal is about the emitter]]

Small gap worth closing when something else deploys: **a peak without its
artifact count is a number without its denominator**, and the peak is exactly
where that denominator is wanted.

#### What is NOT claimed

- **Not accumulation.** It returns in 72s. `#285`'s ratchet is unaffected.
- ~~**Not recurring.** This is **n=1 in a 39-minute window**.~~ **SUPERSEDED —
  it DOES recur: `n=4` in 5 hours (see the 2026-08-10 update above).** The
  original was correct for the window it had; a 39-minute window simply could
  not see a ~75-minute inter-arrival gap. **The half of this bullet that
  SURVIVED is the important one: it is still NOT a cadence** — gaps of 42.4,
  18.3 and 11.1 minutes are scattered, and "spikes every N minutes" remains
  unsupported with the sample four times larger.
- **Not attributed to a cause.** Nothing here says what allocates the 817MB.
- **Not `_keyvalue_backed` (`#324`).** That change only re-routes which transport
  a write takes, the spike is inside the sim tick, and the trim/gc figures on
  this boot match the previous one.

#### Where it came from, because the path matters

I found the 1867.4 reading incidentally while sampling process lists for an
unrelated zombie question (`#324`), and handed it over rather than sitting on it
because it fell outside the range the `#285` lane was reasoning about. They
verified it, and it exposed a blind spot in their own instrument that they could
not have found from inside it. **Both halves needed the handoff** — the number
was useless to me and the instrument gap was invisible to them.


---

## Closed 2026-08-13 — `#288`: a stale test suite, and the second copy of the defect that closed its first half

**Status: CLOSED, both halves, measured.** The manifest half was resolved
earlier (see the first entry below). The test-suite half was fixed 2026-08-13 in
`bd227fa3`: `tests/test_intelligence_state.py` goes from a standing
`4 failed, 220 passed` on a clean checkout to **`224 passed, 10 subtests passed,
0 failed`** (901.58s). All four were defects in the TEST — **zero source files
changed** — and the per-test diagnosis is recorded in the entry's own
"2026-08-13 UPDATE" block below.

**Why it mattered enough to fix rather than tolerate:** `pipeline/intelligence_state.py`
is the module behind `#417` and `#338`, both open and both being worked in
parallel. A red baseline in its test file means the next session cannot tell its
own regression from standing noise, which is how a real break gets waved
through.

**The finding worth carrying forward** (promoted to `todo.md`'s operational
notes, deliberately not left here): the fourth failure was a *second instance of
this very ticket's headline finding*. `#288` removed
`test_build_candidate_pool_skips_sports_without_manifests` for patching
`collect_all_recommendations`, a symbol `pipeline/intelligence_state.py` never
references — and the sibling test three screens away patched the same dead
symbol and survived that pass. One instance of a defect class was fixed; the
class was not swept for.

**Explicitly NOT closed by this** — the last paragraph of the entry below notes,
in passing, two `test_intelligence.py` query failures and a blotter failure.
Those are different files, were never in `#288`'s scope, and were **not
re-measured** on 2026-08-13. Do not read "the file is green" as covering them.

### #288 — RESOLVED for the manifest half: the gate is now tested for what it does, and a silent skip is now a greppable line

`tests/test_candidate_pool_manifest_gate.py`, 9 tests, plus one production log
line. The rest of #288 (the four unrelated mock/API-drift failures below) is
still open.

**The gate, stated once so nobody has to re-derive it:** a sport reaches the
candidate pool **if and only if** it has a readable manifest at
`reports_root()/manifests/<slug>.json`. `_available_sport_manifests` silently
`continue`s a sport whose manifest is missing, and the loop consuming it
(`intelligence_state.py:3201`) is the **only** place candidates are matched to a
sport — so a candidate for an unmanifested sport is discarded with no iteration
ever touching it.

**The property the old test lacked, verified by mutation rather than asserted:**

```
real gate      -> keys ['mlb']         MANIFEST_GATE_SKIPPED_SPORTS logged: True
gate removed   -> keys ['mlb','nba']   logged: False
=> test_a_sport_without_a_manifest_is_dropped FAILS under the mutation
```

The old test **passed with the gate deleted.** This one cannot. And nothing in
the new file reads `data/`, so the machine-dependent `18` is gone by
construction rather than by being updated to a different constant.

The test worth knowing about is
`test_the_drop_is_attributable_to_the_manifest_and_nothing_else`: both sports are
identical in the overview and the only difference is which manifest file exists;
deleting mlb's and adding nba's flips which survives. **That is exactly the flaw
that made the old NBA arm prove nothing** — it returned 0 for want of data, not
for want of a manifest, and no assertion could tell the two apart.

**`MANIFEST_GATE_SKIPPED_SPORTS date=… skipped=nba,nhl kept=mlb`** — one line per
build, only when something is skipped, nothing at all on a fully-manifested
slate, one line rather than one per sport. All three pinned as tests: a
diagnostic that fires on a healthy slate is noise, and this worker already
prints hundreds of lines a cycle. It converts the archetype from unobservable to
greppable **for this one gate**: absent-legitimately and absent-silently stop
producing the identical output. Establishing why each of the five missing sports
was missing cost a cross-provider audit today; this covers the manifest half of
that question for free, forever.

**Scope, honestly:** this does not make every silent absence visible. It makes
*this* gate's silent absence visible. NFL's was a garbage `context_label` reaching
ESPN (`1de982be`), NCAAF's is something else again — each gate needs its own
line, and that is the shape of the work rather than a reason to skip it.

### #288 — `tests/test_intelligence_state.py` failures: stale fixtures, NOT a reproduction of #286. **FIXED 2026-08-13 — file is green**

> **2026-08-13 UPDATE — the remaining four are fixed; this file now runs
> `224 passed, 10 subtests passed, 0 failed` (901.58s).** Baseline immediately
> before, same machine, clean checkout: `4 failed, 220 passed, 10 subtests
> passed` (891.33s). Lane `intelligence-state-red-baseline` in
> `.syndicate/lanes.md` carries the full record.
>
> **All four were defects in the TEST. Zero source files changed** — the diff is
> `tests/test_intelligence_state.py` only. That matters more than the green:
> every one of the four was production code being *right* and the test having
> rotted around it, so "fix the failure" and "change the code" pointed in
> opposite directions in all four cases.
>
> - `test_read_latest_response_syncs_shared_backend_state` — stale fake. Its
>   inline `FakeClient.set` never grew the `ex` kwarg that `50a093b9`
>   (2026-07-31, keyvalue TTL) started passing. `TypeError` is not a
>   `ConnectionError`/`TimeoutError`, so `_execute_keyvalue_operation` does not
>   retry it — it re-raises. The fake in `tests/test_refresh_state_store.py:26`
>   took `ex` at the time; this inline one was missed.
> - `test_background_loop_survives_board_window_watch_exception` — premise
>   overturned, rewritten with the reason in-line rather than deleted. It
>   asserted `_latest_key == queued_key` for a `sport="mlb"` payload, which
>   `LATEST_KEY_PROMOTION_SKIPPED_SPORT_SCOPED` now deliberately refuses. The
>   assertion is inverted to `assertIsNone`, so it still fails if sport-scoped
>   keys ever leak back into `_latest_key`.
> - `test_query_endpoint_default_unchanged_when_combined_flag_disabled` — date
>   rot. Fixture pinned to `2026-07-27` against a dateless default question
>   stamped with real today; `_stale_within_threshold(max_age_days=2)` correctly
>   refused it from 2026-07-30 onward. Fixed by patching `central_today_iso`
>   rather than by re-dating the fixture, so it cannot rot a third time.
> - `test_build_candidate_pool_does_not_embed_full_odds_history_payload` —
>   **the second instance of this ticket's own headline finding.** It patched
>   `syndicate.features.intelligence.collect_all_recommendations`, the same
>   dead symbol that got `test_build_candidate_pool_skips_sports_without_manifests`
>   removed under this ticket, so it too ran against real
>   `data/mlb_source/.../2026-06-10/` mirror data. Two months on, all 32 real
>   candidates now trip `_candidate_is_final` (`candidate_scoring input_count=32
>   output_count=0 final_filtered=32`), MLB is skipped by `if not
>   sport_candidates: continue`, and the pool lookup `KeyError`s. Repaired by
>   injecting at `pipeline.intelligence_state.collect_candidates_with_fallback_merge`
>   — the collector this module actually calls — and stubbing the slate join,
>   which was the last reader of `data/` on this path. **Not** repaired by
>   moving the fixture date, per this ticket's own "DO NOT restore it by
>   updating the expected constant".
>
> **Verified by mutation, not by green.** `mocked_loader.call_count == 2` passes
> against a completely empty pool, which is how the pre-repair test read green
> on its headline assertion while the pool it meant to inspect did not exist.
> So the repaired tests were run against two deliberately broken copies of
> `pipeline/intelligence_state.py` in a throwaway worktree: re-embedding
> `odds_history` on the pool entry turned the pool test red
> (`'odds_history' unexpectedly found`), and removing the sport-scoped
> promotion skip turned the loop test red. Both failed for the right reason,
> and the mutation output showed `candidate_count: 1` with a populated
> `candidates` list — so the repaired test inspects a real pool. Three
> liveness assertions were added for the same reason.



The thesis that these were the cheap local instrument for the production zero is
**refuted**. Measured on `main` in this worktree:

- **5 failures now, not 8** (`8 failed, 214 passed` was the earlier reading;
  today `5 failed, 210 passed, 10 subtests passed` running the file alone).
- `test_build_candidate_pool_skips_sports_without_manifests` asserts
  `candidate_count == 1` and gets **18**, not 0. The trace is a *healthy*
  pipeline: 60 MLB candidates generated → 32 survive dedup → 18 survive
  exposure budgets. This matches the earlier reconciliation entry in this file
  and **contradicts the later "gets 0, with `candidate_scoring output_count: 0`
  upstream" note** — that reading is not reproducible here and should not be
  built on.
- The other four are mock/API drift, none related: `IndexError` at
  `:2556`; `0 not greater than or equal to 1`; a `refresh_state_store` lambda
  that "got an unexpected keyword argument 'ex'"; and one asserting a
  `latest_key` promotion that **#124 deliberately refuses for sport-scoped
  payloads** (`LATEST_KEY_PROMOTION_SKIPPED_SPORT_SCOPED` in its own captured
  stdout). That last one is a test encoding behaviour the code intentionally
  changed.

Genuine fixture drift from several sessions' legitimate feature work, worth
fixing, but it was never going to produce the production zero. **Cost of the
guess:** the earlier note reasoned from `candidate_count 0` appearing in two
places and assumed one cause; the two zeros have nothing to do with each other.



#### What `test_build_candidate_pool_skips_sports_without_manifests` is ACTUALLY telling us

Worth its own paragraph, because it is plausibly the only automated check in the
repo aimed at per-sport manifest divergence, and **it stopped checking that some
time ago without going green-for-the-wrong-reason — it went red for the wrong
reason, which hid it just as well.**

The test patches `syndicate.features.intelligence.collect_all_recommendations`
to return exactly two rows (one MLB, one NBA) and expects the manifest gate to
drop NBA, leaving 1. **That patch is a total no-op:** `pipeline/intelligence_state.py`
does not reference `collect_all_recommendations` anywhere. Generation now runs a
per-sport path that reads real artifacts, so the trace shows `generated=60` for
mlb off `data/mlb_source/data/daily/sims/2026-06-10/` — **git-tracked**, so the
number is a function of what that mirror holds on the machine running it.
60 → 32 after dedup → 18 after exposure budgets, against an expected 1.

So it is **both** stale *and* local-mirror dependent, and worse: **its NBA arm
proves nothing.** NBA returned `generated=0` because there is no NBA data for
2026-06-10, not because the manifest was missing — so deleting the manifest gate
entirely would not change this test's NBA half at all. The one check we have for
this class of defect has not been exercising it.

This is the lead's network-dependent-test shape in a second costume: not "passes
because the network is absent" but "the assertion's subject was replaced and
nobody noticed, because the test kept producing *a* number". **Rebuilding it
should start from what it is meant to assert, not from updating `1` to `18`** —
an updated constant would re-freeze a test that is measuring the wrong thing.

**Checked for the network-dependent shape in the other failures, per the lead:**
the two `test_intelligence.py` query failures both run under
`_patch_build_intelligence_overview(...)` with a fully synthetic fixture and no
network or mirror reads — one fails `4.5 != '4.5'` (a float/str coercion drift),
the other `False is not true`. Neither is data-dependent and neither is network-
dependent. The blotter failure asserts a literal `<th>Odds</th><th>Projected</th><th>Live</th>`
against a template that is now JS-rendered from `initial-intelligence-response`.

## Closed 2026-08-15 — `UniversalCandidate.to_dict` flattened `line` to a float for nine days (`#436`)

**Status: fixed and committed `1322d0a8`, local only. NOT DEPLOYED.** Opened and
closed the same day from two red tests in `tests/test_intelligence.py` reported
by the user, not from a planned item.

**The real one.** `to_dict` writes the contract's normalised values back onto the
candidate payload. `1f47b2d6` (2026-07-28, "Fix candidate field corruption")
caught `odds` flattening the display text `"+124"` to `124.0` on every candidate
and gave it a condition, with eleven lines explaining the rule. `1f6c27b9`
(2026-08-06) then added `line` to the `for field_name in (...)` loop **twelve
lines below that comment** — the loop writes unconditionally, so `"4.5"` became
`4.5` platform-wide. Before `1f6c27b9`, `to_dict` never wrote `line` at all.

**The user-visible cost, which the failing test did not name.** The intelligence
board's `displayLine()` does a bare `String(line)`, so a JSON `2.0` renders as
`2`. Every whole-numbered line lost its decimal for nine days.

**Fix:** `line` leaves the loop and is written only when the slot holds no
parseable number (`_parse_float(payload.get("line")) is None`). `self.line` and
`sport_context["line"]` stay floats, so the CLV join `1f6c27b9` built is intact.

**The other red test was stale, and was verified so before being touched.**
`#240`/`#243` moved the blotter headers into the sortable `BLOTTER_COLUMNS`
array; all three columns and cells are present. The assertion now pins each
column's definition and its rendered cell, mutation-checked.

**Left open, NOT mine:** `test_intelligence.py::...resolves_typo_subject_and_
three_point_market` fails on `market_key != "threes"`. Exonerated by re-running
it with HEAD's unconditional line-write monkeypatched back on top — fails
identically, patched branch confirmed taken 875/875 times. **A third
pre-existing red, unowned.**

**Operational note promoted to `learnings.md` (`948e91ef`):** a field added to an
unconditional write-back loop silently loses the condition its neighbours were
given, and the comment explaining the rule is attached to the field that
escaped the loop, not to the loop.

## Closed 2026-08-15 — a blank `market_key` read as an answer, and `_safe_text` cannot return `None` (`#438`)

**Status: fixed and committed `d348e040`, local only. NOT DEPLOYED.** The third
of three reds in `tests/test_intelligence.py`; `#436` closed the other two and
recorded this one as unowned. `tests/test_intelligence.py` is now **218 passed**.

**Both sides of one field were wrong.**

- Producer: `_build_prop_dashboard_row` (home.py) wrote
  `_safe_text(... or item.get("stat"), None)`. **`_safe_text`'s last statement
  is `return ""`,** so neither the `None` fallback nor the comment above it
  ("the canonical key WHERE THE SOURCE HAS ONE") could be honoured. A source
  with no canonical key emitted `market_key: ""`.
- Consumer: `_attach_intelligence_response_aliases` guarded its repair with
  `if payload.get("market_key") is None`. `""` is not `None`, so
  `_candidate_market_key` never ran — and it would have returned `"threes"` from
  the `market_focuses` already on that row. The adjacent `subject_key` line had
  the identical test and is fixed with it.

**`#438a` — LEFT OPEN, deliberately, and worth someone's lane.** **43 other
`_safe_text(..., None)` call sites** carry the same impossible fallback,
`player_name` among them on this very dict. Not swept: consumer semantics differ
per field, and `player_name: null` cards are a defect `_build_prop_dashboard_row`
was fixed for once already, so a blanket change could resurrect it. Each site
needs its consumer checked. **The count is the finding — 43, not "a few".**

**Not a measurement failure.** The `missing_market_key` metric `1f6c27b9` built
counts with `bool(_text(...))`, so it read `""` as missing and reported this
correctly the whole time. Nothing was listening to it.

**Operational note promoted to `learnings.md`:** a fallback argument is a
*request*, not a guarantee — a helper whose every return path is a `str` cannot
honour a `None` default, and the call site reads as though it does.

## Closed 2026-08-15 — `#438a` player_name, and a preflight that held its own deploy

**Status: fixed and committed `4ae71c4a`, local only. NOT DEPLOYED — held on the
user's explicit call after preflight measured production.** `#438a` was filed as
"43 `_safe_text(..., None)` sites"; the two **identity** fields are now done
(`market_key` in `d348e040`, `player_name` here) and the remaining 41 are
**deliberately not recommended** — display fields where `""` and `None` are
identical to every reader.

**The held-back reason was wrong, and reading the commit is what overturned it.**
The call site's comment records `player_name: null` cards as an already-fixed
defect. `42902ee6` (`#221`) shows only `+` lines for the key: the field was
ABSENT from the reconstructed dict, so rows that DID carry a name serialized
without one. `null` was the symptom of omission, never a chosen value.

### The preflight is the durable part

Asked to "commit and deploy", the gate measured production BEFORE deciding, and
the measurement inverted the plan. Live `/api/intelligence/query`, 101 rows:

    market_key blank    0/101     these fixes change nothing on prod today
    player_name blank   0/101
    line as a number   84/101, 7 whole-numbered   <- the only live defect

**A web-only deploy would have been INERT for the only number that moves.** The
`line` flattening lives in `UniversalCandidate.to_dict` inside
`collect_candidates` (worker-owned); the serve-time half is the `market_key`
fix, which measures 0 rows. The deploy that WOULD work is refresh-worker, which
resets every session's measurement window — for 7 rows regaining a decimal
point, with 5 deploys already owing measurements and a peer having deployed that
service ~1 minute earlier.

**Reusable:** "which service runs the code" and "what does this change on
production TODAY" are preflight questions, not post-deploy ones. Both were
answerable by reading, in minutes, before touching anything.

---

## Closed 2026-08-26 — one Polymarket evening: a false partition premise, a fill price read off the wrong side, and a counter that printed the wrong branch's numbers (`#559`, `#560`, `#561`)

Three items raised and closed inside about six hours, all from the same source —
a read-only coverage audit that kept finding execution defects it was not
looking for. They are filed together because the shape repeats: in each one, a
piece of code was **reporting confidently about something it had not actually
established**.

- `#559` — `find_first_game_offset` assumed the collection was partitioned, so
  it stopped at the first game market and declared the rest futures. It was
  landing above ~8,400 real game markets, and `monotonic` could not detect it
  because a false partition still scans monotonically.
- `#560` — `avgPx` is quoted on the YES side. The reader stored it verbatim, so
  every NO-side fill was booked at its complement. The recorded number looked
  exactly as precise as a correct one.
- `#561` — `RECONCILE_COUNT_IMPLAUSIBLE` halted trading and printed
  `venue_count`/`requested` for both bounds, but on the dollar branch neither of
  those is what the comparison used. A counter that names a problem while
  withholding its data cost most of the diagnosis time.

The durable lessons are in `todo.md` under *Operational notes worth not
rediscovering*, per this file's own rule — the settled-row boundary from `#560`
in particular.

### `#559` — **`find_first_game_offset` lands ABOVE ~8,400 rows of real game markets. Its partition premise is false and `monotonic` cannot detect it.** — **FIXED AND VERIFIED 2026-08-26T00:06:57Z: `7,936 -> 17,413` game markets, `truncated=False`, `kept_through` 09-07 -> 09-20 (PR #80, deploy `a021cd4dc`).** Downstream confirmed 00:16:12Z: `no_candidates|mlb|spreads` 51 -> gone, `indexed` 3,581 -> 7,635, `matched` 22 -> 45. Raised by lane `polymarket-oddsapi-coverage-audit`; handed to `portfolio-decision-and-execution` and then fixed at the user's explicit direction. **CLOSED 2026-08-26.**

Deploy + full working: `deploys.md` 2026-08-25T22:54:25Z. Audit: `polymarket_oddsapi_coverage_audit.md` §2.0.

Probed directly on live-odds-worker, 22:54:25Z, one signed read per rung:

```
OFFSET_BOUNDARY_PROBE boundary=20964 probes=17 monotonic=True
  games_below_boundary={'12578': 5, '16771': 5, '18867': 5} at_boundary_games=1
  verdict='BOUNDARY TOO HIGH -- 3 offset(s) below 20964 carry game rows, so part
           of the slate is invisible to us. NOT a venue absence.'
```

**The `closed=false` ordering is not `[futures][games][empty]`.** Verbatim per offset:

```
  4,192   futures  culture/science   dccc-measles-us-2026-12-31-gt4500
  8,385   futures  politics          ushrewc-ushr-tx-09-2026-11-03-rep
 12,578   GAMES 5/5  SPREAD  sports  asc-nfl-ne-cle-2026-08-27-pos-1pt5   <-- NFL FULL-GAME SPREAD
 16,771   GAMES 5/5  TOTAL   sports  tsc-nfl-pit-buf-2026-08-27-1q-5pt5
 18,867   GAMES 5/5  TOTAL   sports  tsc-nfl-cin-phi-2026-08-28-4q-17pt5
 19,915   futures  sports (golf)     tec-dpwt-britmast-2026-08-27-r1l-jorlof
 20,754   futures  sports (LPGA)     tec-lpga-fmcham-2026-08-27-r3l-hyecho
 20,964   1/5 games, FUTURE+MONEYLINE tec-f1-pigp-2026-09-06-cons-alpine  <-- THE BOUNDARY
 22,964   GAMES 5/5  PROP            astatc-mlb-lad-atl-2026-08-25-xi
```

A band of golf/F1 futures sits ABOVE a large block of game markets and the binary
search converges into it. Everything below 20,964 is never fetched.

**Why nothing caught it.** `monotonic=True` passed while being wrong: it only
checks offsets the search itself probed, so a boundary inside a futures band
above the block satisfies it. It is the sole check on the premise the function
rests on, and its true value carries no information. `truncated=False` is
technically true and materially misleading -- the scan paged to the end, from
the wrong start.

**What it explains.** `games` 13,255 -> 7,936 on a scan reporting completeness;
MLB full-game spreads leaving the join's index between 20:16Z and 22:01Z
(`offered: ['chc-az@-2.5', ...]` -> `no_candidates|mlb|spreads: 51`); and
`SPREAD_SIGN_AUDIT fixtures=0` -- the spread team/sign question was never
answerable on 2026-08-25 because the markets it needs are below the boundary.

**What it is NOT.** `_slate_within_budget` was the first hypothesis and is fully
exonerated: `dropped_for_size=0 dropped_by_date={}` every cycle, 5.99MB
headroom, `fetched == count`. It has never fired. And it is not a venue
absence -- the probe reads those markets directly.

**Money impact.** Every market below the boundary is unresolvable at order time
and surfaces as `OrderBuildError: market_unresolved_for_position` -- the same
symptom that prompted `f08930f32`. **NFL wk1 is 2026-08-27 and its full-game
spreads are in the invisible band.**

**Why this is not a constant to nudge.** The partition premise is false, so a
search assuming contiguity cannot be made correct by moving its bounds. Options
for the owning lane: a multi-band scan, a linear sweep of the sports category,
or a `monotonic` that samples the whole range rather than the search path --
the last is the cheapest and would at least make the failure loud.

**Reproduce for free:** `SYNDICATE_POLYMARKET_OFFSET_PROBE_ON_BOOT=1` on
live-odds-worker (`scripts/audit_polymarket_coverage.py::run_offset_probe_if_enabled`,
merged in PR #74). Currently set to `0`. It derives its rungs from the live
boundary, so it stays valid as ids grow.

---

**`#560` in one paragraph.** Raised the same day it closed. The fix for NEW fills shipped as `d92ab27b1`
(PR #83); this item was the HISTORY, deliberately left alone, and it listed
three ways to correct it while taking none — because nobody knew how many rows
were affected. The instruction it gave itself was right: **count first.** The
count answered the question and dissolved it — 3 rows and $3.22, not the ~$123
feared, and all three already correct, because the reconciler re-stamps
`fill_price` from the venue every cycle and the first pass after the fix
overwrote the two bad values. **The lesson is the condition, not the outcome:**
that self-heal only reaches rows where `outcome is None`
(`execution_ledger.py:794`). A row settled before the fix would be frozen wrong
forever. None had settled — the book was one day old and nothing had graded.

### `#560` — **Every NO-side Polymarket fill on the books carried the OPPOSITE side's price. Counted: 3 rows, $3.22, and the reconciler had already restamped all three.** — lane `portfolio-decision-and-execution`, raised by `polymarket-oddsapi-coverage-audit` — **CLOSED 2026-08-26, counted and verified; no history rewrite was needed.**

Fix for NEW fills is live (PR #83, deploy `d92ab27b1`). This item is the HISTORY,
which was deliberately not rewritten. Working: `deploys.md` 2026-08-26T00:42Z.

`avgPx` is quoted on the YES side. Until `d92ab27b1` the reader stored it
verbatim, so every `under` (submitted `OUTCOME_SIDE_NO`) was recorded at its
complement. Confirmed from venue data at 00:42:15Z:

```
outcome_side='OUTCOME_SIDE_NO'  avgPx='0.5650' recorded=0.435
outcome_side='OUTCOME_SIDE_NO'  avgPx='0.5450' recorded=0.455
outcome_side='OUTCOME_SIDE_NO'  avgPx='0.5100' recorded=0.49
outcome_side='OUTCOME_SIDE_YES' avgPx='0.3950' recorded=0.395
outcome_side='OUTCOME_SIDE_YES' avgPx='0.5200' recorded=0.52
```

**The exposure.** `EXECUTED` at 00:42:15Z reports `filled_stake_dollars: 123.62`
across 82 filled orders. The share of that which is NO-side is UNCOUNTED -- no
log line separates them historically -- so the size of the error is unknown, not
small. Visible examples from the live page: `under 9.5 MIN@ATH` shows `$1.41`
against a `$1.18` stake; `under 7.5 CIN@SF` shows `$1.04` against `$1.00`. Those
are `qty x wrong-side price`.

**Why it matters beyond bookkeeping.** Any `paper:polymarket` result including
those rows is not a Polymarket result -- the same class as the aggregator-priced
Kalshi book found at 21:47Z the same evening, and the same class as `#502`'s
`settled_count: 0`. A P&L that looks precise and is systematically wrong on one
side is worse than a missing one.

**Three options were listed:** (a) restamp from `1 - stored`; (b) re-read from
the venue with the corrected reader; (c) exclude pre-`d92ab27b1` NO-side rows
from P&L claims. **The count made the choice moot -- (b) had already happened by
itself.**

## THE COUNT, 2026-08-26T01:01Z

`reconcile_open_orders` gates on `mode == LIVE` (`execution_ledger.py:792`), so
paper rows never had a venue price to get wrong. The live book is small:
`LIVE_LEDGER n=27` at 00:59:26Z, and the Polymarket slice of it is **5 filled
orders, all `date=2026-08-25`, all `outcome=None`.** The whole live-mode
Polymarket history is one day old -- the first order ever placed on this venue
was 2026-08-25T16:08:10Z -- so the 30-day log retention limit does not truncate
this count. It is a total, not a lower bound.

| ticker | side | `outcomeSide` | stake | venue `avgPx` | stored now |
|---|---|---|---|---|---|
| `tsc-mlb-tb-det-2026-08-25-7pt5`  | over  | YES | $1.38 | 0.5200 | 0.52 |
| `tsc-mlb-tb-det-2026-08-25-6pt5`  | over  | YES | $2.30 | 0.3950 | 0.395 |
| `tsc-mlb-cin-sf-2026-08-25-7pt5`  | under | **NO** | $1.00 | 0.5100 | **0.49** |
| `tsc-mlb-min-ath-2026-08-25-9pt5` | under | **NO** | $1.18 | 0.5450 | **0.455** |
| `tsc-mlb-cle-laa-2026-08-25-6pt5` | under | **NO** | $1.04 | 0.5650 | **0.435** |

**NO-side rows: 3 of 5. Stake at risk: $3.22 of the live book.** Not the
`filled_stake_dollars: 123.62 / 82 orders` the item feared -- that figure is
`modes: ['live','paper']` summed, and 77 of those 82 are paper or Kalshi.

**All three are already correct.** Compare the 23:57:45Z dump (pre-fix) against
the 00:59:26Z dump (post-`d92ab27b1`):

```
cin-sf-7pt5  under   fill_price 0.51  -> 0.49     (1 - 0.51  = 0.49)
min-ath-9pt5 under   fill_price 0.545 -> 0.455    (1 - 0.545 = 0.455)
cle-laa-6pt5 under   filled after the fix; 0.435 from birth
tb-det-7pt5  over    0.52  -> 0.52    (YES, correctly untouched)
tb-det-6pt5  over    submitted -> filled 0.395 (YES)
```

**Why it self-healed, and the condition that would have stopped it.** The
reconciler re-reads every candidate each cycle and re-stamps `fill_price` from
the venue, so the first pass after `d92ab27b1` overwrote the two bad values with
complemented ones. That only works because the candidate filter also requires
`outcome is None` (`execution_ledger.py:794`) -- **a NO-side row that had settled
before the fix would be frozen at the wrong price forever, and no pass would
revisit it.** None had settled. That is luck of timing, not design: the venue's
Polymarket book was one day old and nothing had graded yet.

**Remaining exposure: none for these 5.** The generalisable risk is the
`outcome is None` boundary -- if a reader defect is found after rows settle,
self-healing is unavailable and (a) or (c) come back. Worth remembering before
the next venue-reader change.

**Not covered by this count:** `side=home`/`away` orders resolve their
`outcomeSide` from the outcomes-array index rather than from the word, so a team
side can be NO too. It does not matter here -- every Polymarket team-side order
in the live book is `rejected` with `market_unresolved_for_position`, so none
carries a fill price at all.

---

### `#561` — **`RECONCILE_COUNT_IMPLAUSIBLE` printed one branch's numbers while a different branch decided, and the count bound had no tolerance.** — **CLOSED 2026-08-26, FIXED BY `portfolio-decision-and-execution` INDEPENDENTLY; verified by `polymarket-oddsapi-coverage-audit`.**

The guard is CORRECT and has now caught two real defects in one evening. Its
MESSAGE is the weak part, and it cost most of the diagnosis time for `#560`.

```
RECONCILE_COUNT_IMPLAUSIBLE key=939fb90b24300f32c760b7bb
  venue_count=2.39 requested=2.3920000000000003 -- left untouched; check the `_fp` unit
```

That reads as a float-rounding quarrel. **`2.39 > 2.392` is FALSE**, so the
contract branch never fired -- the DOLLAR branch did, and none of its inputs
(`filled_dollars`, `fill_price`, `stake_ceiling`) are printed. A reader who
trusts the line goes looking at quantities and finds nothing wrong with them.

Also: the hint "check the `_fp` unit" is now a red herring. It was written for
the fixed-point scale hazard; twice in a row the real cause was something else
(a price-improved fill, then a mis-sided price).

**Fix:** print which branch refused and its own operands. One line, no logic
change. A guard whose message names the wrong quantity is a guard that costs
more than it saves.

---

**CLOSED. Both halves were already on `main` before this item was filed** --
landed independently by `portfolio-decision-and-execution` while it was being
written. Verified against the live module rather than taken on trust:

```
_FILL_COUNT_TOLERANCE = 0.01  (additive)
implausible = float(contracts) > float(requested_contracts) + _FILL_COUNT_TOLERANCE

  venue=2.66  vs requested=2.6577777778  -> plausible   (the hazard reported here)
  venue=2.39  vs requested=2.3920000000  -> plausible   (the order that halted trading)
  venue=23.92 / 239.2 / 2392             -> IMPLAUSIBLE (the guard stays reachable)
```

The message half is done too: it now prints `bound=`, `fill_price`,
`raw_fill_price`, `filled_dollars`, `stake_ceiling` and the requested pair, so
a reader gets the operands of whichever branch actually decided.

**THEIR FIX IS BETTER THAN THE ONE THIS ITEM WAS ABOUT TO SHIP, and the reason
is worth keeping.** The plan here was to unify BOTH bounds under one
multiplicative constant, on the argument that two constants drift
(`learnings.md` 2026-08-23). That argument does not apply: the two bounds guard
different error SHAPES. The dollar bound guards a PROPORTIONAL hazard -- a
fixed-point scale error, 100x -- so a multiplicative 1.25 is right. The count
mismatch is a FIXED artifact of the venue rounding to two decimals, bounded by
0.005 absolute whatever the size, so an additive 0.01 is right. A 25%
multiplicative slack on a 100-contract fill would have handed away 25
contracts of headroom; `+0.01` hands away a hundredth, always.

**Two constants because they bound two different things is correct**, and the
"one authority" rule was pattern-matched onto a case it does not cover. Nothing
was shipped from this lane.

**Leftover, deliberately not chased:** the message still ends `check the `_fp`
unit`. That hint was written for the fixed-point hazard and has now been wrong
twice running -- a price-improved fill, then a mis-sided price. Comment-level,
not worth a deploy on a money path.

---

### `#642` — **CLOSED 2026-09-03 — NOT A DEFECT IN THE DATA OR THE READER. The reader sees all 1,457 rows; the documented stake filter excludes all 1,457, so `total_tracked: 0` is CORRECT. The real defect was that the payload could not SAY that, and is fixed.** — was: a ~2 MiB prediction ledger and a reader that sees nothing in it — lane `m642-ledger-read-silence`

**The contradiction was not one.** `/api/portfolio/summary` on web `b7c2b220`,
2026-09-03T15:39:13Z: `ledger_rows_total=1457`, `excluded_auto_tracked=1457`,
`total_tracked=0`. The shared keyvalue read succeeds and returns 1,457
predictions. `_is_user_placed_bet` (`portfolio_summary.py:26`) keeps only rows
with a `stake`, and every one of the 1,457 is a legacy stakeless auto-tracked
row — written by the `run_intelligence_query` recorder that `#72` DELETED on
2026-07-27, which removed the writer and left the rows. No bet has ever been
placed through the bet slip, so zero is the true answer.

Cross-check the item told the reader to skip: 1,457 rows against a ~2 MiB key is
~1.4 KB/row, exactly a prediction row with `recommendation`/`query`/`response`.
The item was right that ~2 MiB is allocator-rounded and wrong to conclude the
two numbers therefore disagreed — at 1,457 rows they AGREE, and one division
would have shown it before any deploy.

**WHAT WAS ACTUALLY BROKEN, and is now fixed.** The payload rendered two states
identically: "the ledger read returned nothing" (an incident) and "it returned
rows and none are user-placed" (a normal empty portfolio). `ledger_rows_total`
and `excluded_auto_tracked` now separate them, so this question costs one HTTP
read forever. `_read_payload`'s five returns also now carry five distinct log
tokens — it had zero, which is why three deploys of instrumentation each landed
on a branch the live path never took.

**COST: four web deploys, three wasted.** The rule is in `learnings.md` 09-03
(instrument the JOIN, not the component you suspect): the contradiction was
between a byte count and a payload count, and neither number lives in the
reader. Full record in `.syndicate/deploys.md`.

**Residual, NOT worth a lane.** 1,457 orphaned stakeless rows are carried and
re-read on every `/api/portfolio/summary` request. They are correctly excluded
and cost ~2 MiB of a 256 MB `volatile-lru` Redis. Deleting them is a destructive
write to a shared key for no measured benefit; naming it here is the right
disposition. If portfolio reads ever need to be cheap, that is the cleanup.

---

---

### `#643` — **CLOSED 2026-09-03 — THE CEILING IS NOT REACHABLE, AND MY OWN FRAMING OF THIS ITEM WAS THE DEFECT.** The record cap bounds the payload at 65% of the refusal; the warning now reports that instead of inviting the alarm I raised. — was: the execution ledger is 20% into a hard refusal ceiling — lane `m643-execution-ledger-ceiling`

**MEASURED FIRST** (live-odds-worker's own log stream, three readings spanning
1.92h): `bytes=2,508,823 / 2,509,822 / 2,512,819` against
`orders=2,294 / 2,294 / 2,297` — **1093.6, 1094.1, 1094.0 bytes per order,
flat**. Growth +2,081 B/h, +1.6 orders/h. `TRIMMED`: **0 lines in 72h.**

**Why the ceiling cannot be reached by growth.** `_MAX_RECORDS = 5000` trims
oldest-out BEFORE the payload is serialized, so size is bounded by
(bytes-per-order x cap), not by uptime: 5,000 x 1,094 = **5,470,000 bytes, 65%
of the 8,388,608 ceiling**. Count growth plateaus there. At +1.6 orders/h the
cap is ~70 days away, and reaching it starts trimming — it does not start
failing.

**The actual risk surface is per-order SIZE, not time or count.** Break-even is
8,388,608 / 5,000 = **1,677 bytes/order**, a **53% increase** over the measured
1,094. That number is invisible in a total, which is the whole reason the item
looked alarming.

**What the failure mode would be, traced rather than assumed.** The store raises
`KeyValuePayloadTooLarge` (its own type, deliberately, so callers can tell it
from a transient `ConnectionError`). There is **no broad `except` anywhere on
`run_execution` → `place_order` → `record_order` → `_persist` → `write_json_file`**
— checked at every call site. So a refusal fails the tick **loudly**; it is not
silent order loss. The item's worst case does not exist.

**FIXED, because the log line caused this.** It ended `-- the store refuses at
8MB`: true, and it reads as an approaching outage. It now reports the join that
decides the question — `bytes_per_order`, `cap`, `projected_at_cap`, `ceiling` —
and states **BOUNDED** or **UNBOUNDED** explicitly. It also no longer hardcodes
8MB, which was independently wrong: the ceiling is `SYNDICATE_KEYVALUE_MAX_BYTES`
and a copy would go stale against the very threshold it warns about.

Tests: `tests/test_execution_ledger_size_warning.py`, 8 tests. The load-bearing
one builds two payloads of the SAME total size (~2.4MB) with different shapes and
asserts one reads BOUNDED and the other UNBOUNDED — a total cannot tell them
apart, which is exactly what went wrong here.

**THE LESSON, and it is the same one as `#642` one day earlier.** I read a
number off a log line and filed an item on it without dividing it by the number
next to it. `2,509,900 / 2,294 = 1,094`, then `x 5000` — two operations, both
available in the line I was already looking at, and they turn "20% into a hard
ceiling" into "structurally bounded at 65%". `learnings.md` 09-03 already said
*two numbers in tension are worth DIVIDING before they are worth investigating*;
I wrote that rule and then filed this item the same session without applying it.

Residual, genuinely open: nothing bounds per-order size. If order records grow
53% the cap stops protecting the write. The new UNBOUNDED verdict is the guard
for that, and it fires on the persist path before the ceiling is reached.

---

### `#680` — **CLOSED 2026-09-21 — the NFL weekly projection file dropped every game not yet played; tonight's NYG @ LA was missing from /nfl/cards** — FOUND and FIXED 2026-09-21, lane `nfl-projection-partial-week`, session dae18452
- **Cause:** `scripts/generate_smartsim2_nfl_projections.py` took the week's game list from the current season's pbp (games already played) and read `schedule_<season>.csv` only when that list was EMPTY. Measured on production: 2026 week 2 published 16 games (09-18) -> 1 (09-19, 09-20: Thursday's only) -> 8 (09-21 01:26Z, 7:26 PM CT Sunday); week 1 lost its Monday game on 09-14.
- **Fix:** `e7f216bf` — `week_game_list()` unions the real schedule with the pbp by game_id. Test fails on old code (1 game) and passes on the fix.
- **Verified in production:** refresh-worker `e7f216bf` live 23:41:44Z; `/nfl/api/cards` 8 -> 16 games incl. `2026_02_NYG_LA` at 23:48:16Z. Measurement: `.syndicate/deploys.md` 23:36:26Z entry. Follow-ups filed as leads (`leads.md` 2026-09-21 23:5xZ): the board reads a 2026-08-01 projection file; week-2 projections are 10-27 pts off the market.

---

### `#681` — **CLOSED 2026-09-22 — MLB prop rows lost `commence_time` whenever Polymarket's undated quote was the newest, and Polymarket refused them `commence_unknown`** — FOUND and FIXED 2026-09-22, lane `layer2-score-outcome-calibration`, session 236bd219

- **What.** 457 of 1,823 MLB prop rows on the 09-22 15:11Z board had `commence_time: null`, across seven markets, each with a dated sibling row on the same event. `_capture_polymarket_quotes` (`pipeline/portfolio_commit.py`) wrote Polymarket's own quotes with no start time or teams (5,995 of 5,995 on web's 09-22 shard), and `build_book_grid` took a row's start time from the NEWEST quote. The Polymarket submitter then refused those rows `commence_unknown`, and the recorder could not grade them (`no_kickoff`).
- **Fix, `0b5518ab`.** Grid: the freshest DATED quote (`#435`'s newest-report rule kept); teams and league from the first row that has them. Capture: stamps home/away/commence from the board rows per event and logs `identity_stamped=`. Replay over production's 09-22 shard predicted 403 -> 0 undated prop grid rows, 0 existing values changed.
- **Verified.** refresh-worker `48376cc1` live 15:48:56Z: served board 383 -> 0 undated of 1,822; `identity_stamped=584`; 23 of 23 new Polymarket quotes dated on disk; Polymarket pass `commence_unknown` 0 (15:57:50Z). Layer 1 book grid 0 of 1,877. `deploys.md` 15:45:58Z entry.

---

### `#683` — **The order-path VERIFIER refuses every Kalshi spread it would actually place: it builds with the dead v1 body, which drops the line** — FOUND 2026-09-22 by `scripts/venue_order_family_census.py`, DIAGNOSED same day, lane `kalshi-spread-line-missing`, session 236bd219 — **CLOSED 2026-09-22**
- **What the census saw.** kalshi `spreads` 117 position-passes over 55 passes on 09-22 00:00Z..16:30:04Z, **0 built**, all `spread_line_missing`; `spreads_alt` 4/3. Still 2 per pass after 16:30Z.
- **Diagnosed: the DATA IS FINE.** Today's plan spreads carry signed float lines (`2.5`, `-14.5`); `portfolio_commit.py:1264` carries `line`, `execute_portfolio.py:157` reads it into `OrderRequest`. The refusal comes from `pipeline/execute_portfolio.py:1997` using v1 `order_body`, whose `_side_to_kalshi(side, market)` call (`kalshi_orders.py:239`) passes NO line -- so it is `None` for every spread. The LIVE submitter uses `build_order_body` -> `order_body_v2`, which passes it (`kalshi_orders.py:471`) and builds. A/B on one real row: v1 REFUSED, v2 built `side='bid'`. `KALSHI_ORDER_CONTRACT` is ABSENT in production, so v2 is what runs.
- **Severity.** Not a live-order defect today. It is a LYING INSTRUMENT: `verify_order_paths` exists to answer "would this build?" and answers no for a path that would -- the exact failure its own Polymarket comment forbids ("THE DRY RUN MUST BUILD THE SAME BODY THE LIVE PATH DOES"). It also hides a real spread defect if one ever appears, and a rollback to `KALSHI_ORDER_CONTRACT=v1` would break live spreads for real.
- **Proposed fix (2 lines + tests).** (1) `verify_order_paths` imports `build_order_body` instead of `order_body`, so the dry run and the live path cannot diverge again. (2) v1 `order_body` passes `getattr(request, 'line', None)` as the third argument, since it is the retained rollback path. Test: one spread request through the verifier's builder and the live builder must agree; a test that fails if the verifier ever imports a builder the submitter does not use.
- **Also true and SEPARATE:** kalshi cash is $0.22, and every kalshi position today is refused `insufficient_venue_balance` (11/11, 13/13), so no kalshi order places at all right now. Filed as a lead; it is not caused by this item and this item does not fix it.
- **Close when** the verifier and the live builder agree on a spread (test + the daily census showing kalshi `spreads` `would_build` > 0 once the account can fund an order).
- **CLOSED 2026-09-22** by `ace8fce6` (live-odds-worker live 19:45:21Z): `verify_order_paths` builds through `build_order_body` and v1 `order_body` passes the line. Reading, first kalshi pass after the deploy (19:49:46Z): `'spreads': {'would_build': 2}`, was `{'spread_line_missing': 2}`; all 9 positions in that pass build. `deploys.md` 19:42:03Z entry. **The remaining half of the original close condition -- a placed kalshi spread -- is blocked by FUNDING, not by code: kalshi cash $0.22, every position refused `insufficient_venue_balance`. That is the open lead, and this item is not held open for it.**

---

### `#682` — **Polymarket player props: the order resolver had no `gte<N>` prop branch, so every one refused at build — FIXED and placing; the settlement proof of the side is owed** — FOUND and FIXED 2026-09-22, lane `layer2-score-outcome-calibration`, session 236bd219 — **CLOSED 2026-09-23**
- **What.** `astatc-mlb-az-col-2026-09-22-k-micsor-gte5` (Soroka over 4.5) refused `market_unresolved_for_position`. The preceding `POLYMARKET_SIDE_REFUSED reason=yes_no_market_subject_is_not_our_side outcomes=['Yes','No']` showed the market WAS in the slate: a prop fell into the team matcher, then the soccer 3-way subject rule.
- **Fix, `69db91e8`.** A slug the board join's `_parse_player_prop` admits resolves over -> `Yes`, under -> `No` by name, after refusing any market/line/player disagreement; the venue's `yesLegIndex` can only refuse (`prop_yes_leg_disagrees_with_venue`).
- **Verified so far.** live-odds-worker `f15ffb80` live 16:30:04Z: first pass placed it YES (`CNAV8SPX4WPA`), `venue_yes_leg_index=0 agree=True`, `refused={}`; FILLED 2/2 @ 0.45 at 16:51:13Z (`deploys.md`).
- **Close when** scheduled task `soroka-prop-settlement-reading-0923` shows the grade matches Soroka's box-score strikeouts (WIN iff >= 5); then move this item to `todo_closed.md`. A grade that contradicts the count means the prop side mapping is INVERTED -- stop Polymarket props first.
- **CLOSED 2026-09-23** by scheduled task `soroka-prop-settlement-reading-0923`: GRADED CORRECTLY, Soroka 9 K (7.0 IP, StatsAPI 824302), pnl +$1.07; and 4 of 4 other settled `astatc-` props on 09-22 also match their box scores (5/5, both sides of the mapping); deploys.md 14:55Z entry.


### `#698` — **Published/staked profitability: the FORWARD ROI reading under the new sizing is OWED (baseline -7.8% realised vs +3.6% admitted, 2026-10-07)** — lane `published-negative-ev`, session 4ab694ed (REASSIGNED 2026-10-14; the original owner 5942cf5f has been archived since 2026-10-07 17:08Z)
- **SCHEDULED:** local scheduled task `published-negative-ev-698-reading` fires **2026-10-21 10:00 CDT (15:00Z)**, one-time, then auto-disables; it gates on the post-10-07 graded count, takes the reading, writes the ledger, and closes the lane ONLY if both owed items are discharged. Saved in Auto mode. Runs only while the desktop app is open (if it is closed at the due moment it runs at next launch). **The measurement itself already runs daily anyway:** scheduled task `daily-optimizer-review` (cron `30 7 * * *` local) executes `C:/Users/tempadmin/.claude/scheduled-tasks/daily-optimizer-review/review.py`, and its report's `## Staked` section IS this reading — so if the one-time task never fires, the number is still there to read; what the task adds is the COMPARISON against the baseline below.
- **State:** all five of the lane's 2026-10-06 OWED readings were TAKEN and MET on 2026-10-07 14:35Z (`deploys.md`): fair-noise sizing (`below_min_ev_pct_after_fair_noise` 84, 14 positions against 22 on 10-06), book coverage (nfl grid 1-2-book sides 10/100), exchange fees AT THE FILL (386 fills; prophetx 157, novig 104, kalshi 81, polymarket 31 carrying fees > 0), closing marks (1,626 orders carry `closing_mark`), and the optimizer's `## Staked`. Four fixes shipped (`2f10c2db`, `097f5d04`, `37ffea22`, `53fd1923`) and loaded by a natural restart (refresh-worker `a185e337`).
- **BASELINE to beat** (2026-10-07 11:30:02Z report, `## Staked`, 695 graded / 0 unjoined): ROI **-7.8%** vs **+3.6%** admitted EV; by book count **1-2 books -11.4% (n=439)**, 3-4 -7.9%, 5-7 +2.4%, 8+ +4.6% (n=71); 0 stake-scale entries (sample floor).
- **The reading:** on or after **2026-10-21** (14 days post-fix), once `## Staked`'s graded count ACCUMULATED SINCE 2026-10-07 exceeds the baseline's own 695, compare ROI against admitted EV and report the **1-2-book band SEPARATELY** — that is the band the four fixes target, and pooling it away would hide whether they worked. Second item still owed from the same 10-07 reading: the **prophetx settlement charge**.
- **Do NOT close the lane on the 10-07 reading alone.** It is the only tracker for an unresolved profitability finding: Syndicate's staked recommendations ran at **-7.8% realised ROI against +3.6% admitted EV**, and the forward test has not elapsed. Also noted: the lane's Verification promises per-sport realised ROI and CLV "written to the findings file", but `findings_2026-10-06_published_negative_ev.md` carries 0 occurrences of `realised`, `per sport` or `denominator` — those numbers are in `deploys.md`.
- **CLOSED 2026-10-29 by scheduled task `published-negative-ev-698-reading` (deploys.md 2026-10-29 15:09Z).** Forward reading over `selected_date` 2026-10-08..10-29, from the cron's own `staked_games` grader: 5,614 graded (gate > 695 PASSED), 310 unjoined. **ROI +2.70% (SE 1.59) vs admitted EV +3.75%, gap -1.05pp, against the baseline's -11.4pp.** The 1-2-book band, reported separately: **+2.37% (n=1,084, SE 3.39), against -11.4% (n=439)**. 3-4 +1.84%, 5-7 +5.84%, 8+ +0.36%. Stake-scale entries: still 0. ProphetX settlement charge MET: 1,346/1,346 settled wins carry pnl = 0.98 x gross. Window also spans #704; it measures the forward book, not one fix.

### `#756` — **UEFA (UCL/UEL/UECL) corners and BTTS missing from the board until the day before kickoff** — FOUND and FIXED 2026-11-04 (user report: "not seeing corners for UCL or Europa on layer 2 board"), lane `uefa-corners-window`, session 8000dc38 — **CLOSED 2026-11-04**
- Cause: UEFA btts/corners rode the player-props call, which the UEFA props step gates at `--max-hours-ahead 24`; domestic leagues have no window (EPL corners land 7-14 days out).
- Fix `bd20ef2bf`: `--game-markets-max-hours-ahead 72` on the UEFA step (game-markets-only call past 24h, <= 2 credits/event); player props stay 24h. Fleet ff 15:41:16Z, no restart.
- Measured: 11-05 shard UEL corners 0 -> 767 rows / 17 matches at 16:21:40Z; served 11-05 shortlist 0 -> 17 of 30 matches with corners (build 17:09:37Z). deploys.md 2026-11-04 17:12Z.
- Not fixable by the window: UECL corners -- our 10-book list never returns them (btts only, even inside 24h). Widening to uk/eu regions costs credits; not done.

### `#757` — **Soccer forward-grade pull aborted ("freeze export truncated"), freezing W1r/W2/W3 at their 10-19 numbers before the 11-15 grade date** — FOUND 2026-10-26 (scheduled task soccer-forward-grades-weekly), FIXED 2026-11-04, lane `soccer-forward-grade-pull-paging`, session 8000dc38 — **CLOSED 2026-11-04**
- Cause: one no-`since` export of 291 freeze files / 94.4 MB against the 48 MB response budget (183 delivered, no resume point).
- Fix `754e0b07c` + `84903bb5c`: the freeze, game_markets and props exports page through the `since`/`next_since` cursor (a stall raises); a `--with-book-quotes` 404 is counted, not fatal (the fleet holds book_quotes only from 11-03).
- Measured: pull rc 0, 2 pages, 291 = inventory; merged 329 -> 574; W1r 42 bets -7.0%, W2 64 -12.8%, W3 67 -8.4%, all WATCHING. The weekly task's worktree ff's to this code on 11-09. log/2026-11-04.md 17:31Z.

### `#758` — **Soccer Suggested "loses at the close" (-4.86%): the grading script, not the board, on corners** — FOUND 2026-11-02 (Suggested grade), DIAGNOSED + FIXED 2026-11-04, lane `soccer-corners-fair-inflation`, session 8000dc38 — **CLOSED 2026-11-04**
- Cause: `fair_price_eval.evaluate` ages a book by its last price CHANGE (12 h sighting / 6 h close) on a change-only tape, so motionless live books (corners ladders) were dropped and the fair rested on the bet book.
- Fix `7b205d9d3`: `shin_live` beside `shin` (`--live-tol-min`): a book counts if its key was last OBSERVED within the tolerance. Off by default; existing outputs unchanged. Loaned from `fair-price-v2` (user-approved), returned.
- Measured (findings_2026-11-04_soccer_corners_fair_gap.md section 6): reproduction -4.86% exact; 14 games with intact state: corners sighting EV +3.16% live vs +3.20% board (old rule -4.40%), close -2.62% [-5.53, +0.39] (old -5.21%). Board unchanged.

### `#760` — **NaN LINES NEVER DEDUPE: NBA/NHL moneyline `book_quotes` rows carried `line: NaN`, so every fetch re-appended every one** — FOUND 2026-11-04 (lane `book-quotes-state-reset`, reading #759's fix), FIXED + VERIFIED 2026-11-05 00:57-01:07Z, session 8000dc38 — **CLOSED 2026-11-05**
- Cause: NaN never equals itself, so `list(previous[:2]) == current` was False on every fetch (NHL 11-04: 16,206 of 39,289 rows; NBA 11-04: 20,337 before the fix).
- Fix `02797d89f`: `_unchanged` compares like `==` except that NaN equals NaN. Keys and rows are unchanged. Loan of `odds_book_quotes.py` from `book-quotes-splice-repair` widened for it (user-approved).
- Board consequence, user-approved ("Yes, ship it"): live moneylines now meet the 900 s live gate. Replayed 6.4-10.5% of live readings; measured 4-32 of ~100 live NBA cells per game right after.
- Verified: 0 NaN repeats after the 00:57:01Z fleet ff over 390 NBA + 72 NHL observed keys, with 817 + 43 real changes still written. `deploys.md` 2026-11-05 00:57:01Z.

### `#759` — **QUOTE STATE RESETS: soccer `book_quotes/<date>.state.json` was reset on 10-31 and 11-01 (kept 1,783 of 58,622 / 4,071 of 35,252 keys), re-appending unchanged prices and losing last-seen** — FOUND 2026-11-04 (lane `soccer-corners-fair-inflation`, session 8000dc38), FIXED 2026-11-04 22:53-23:27Z, VERIFIED 2026-11-09 — **CLOSED 2026-11-09**
- Cause: `append_book_quotes` did the state load-compare-write outside `shard_append_lock` through one shared `<date>.state.json.tmp`; a concurrent writer's partial file parsed as empty and the state restarted (10-31: 37,563 unchanged re-appends of 819,431 rows).
- Fix `7b30517b1`: the load-compare-write holds the shard lock, each writer has its own temp file, and an unreadable state logs `BOOK_QUOTES_STATE_UNREADABLE` and is kept as `.unreadable`. Every writer ran it from 2026-11-04T23:27:20Z. Loan of `odds_book_quotes.py` from `book-quotes-splice-repair` (user-approved), returned.
- Verified 2026-11-09 (scheduled task, pre-registered rule): 11-07 47,729 of 47,729 keys, 0 of 533,689 post-cutoff rows repeated; 11-08 53,161 of 53,161 keys, 0 of 619,746 repeated; 0 UNREADABLE / FAILED lines; no `.unreadable` file. `deploys.md` 2026-11-09 15:09Z.
- Original entry, verbatim:
  ### `#759` — **QUOTE STATE RESETS: soccer `book_quotes/<date>.state.json` was reset on 10-31 and 11-01 (kept 1,783 of 58,622 / 4,071 of 35,252 keys), re-appending unchanged prices and losing last-seen. FIX SHIPPED `7b30517b1` (fleet 22:53Z, odds children); VERIFY OWED on the 11-08 soccer shard** — 2026-11-04, found by lane `soccer-corners-fair-inflation` (session 8000dc38); `odds_book_quotes.py` is claimed by lane `book-quotes-splice-repair`
  - **Evidence:** 10-31 soccer shard 37,563 unchanged re-appends of 819,431 rows, bursts 16:24-16:25Z (15,114), 17:14Z, 08:06Z; 11-01 burst 21:28Z = the start of its surviving state. Weekday states complete. Findings `findings_2026-11-04_soccer_corners_fair_gap.md` section 7.
  - **Likely mechanism (unproven):** `append_book_quotes` does the state read-modify-write OUTSIDE `shard_append_lock`, every writer shares `<date>.state.json.tmp`, and `_load_state` returns `{}` on a parse error.
  - **Goal:** the state read-modify-write holds the shard's lock and writes a per-process tmp; a parse failure is logged, not silently treated as empty. Verify: a two-writer test (off != on), then a busy soccer Saturday with state keys == shard keys and unchanged re-appends near 0.
  - **STATUS 2026-11-04 23:35Z (lane `book-quotes-state-reset`, on loan from `book-quotes-splice-repair`):** `7b30517b1` puts the state's load-compare-write under `shard_append_lock`, gives each writer its own temp file, and logs and keeps an unreadable state. 4 new tests fail on the old module. The fleet ff at 22:53:06Z covers the OddsAPI children; lane `kalshi-state-cap`'s worker restart loaded it into the Kalshi and Polymarket captures, so every writer runs it from 23:27:20Z. Reading 1 (23:32Z): soccer states complete and 0 genuine re-appends before or after, which is no signal on a weekday. The NBA/NHL repeats are NaN lines (`#760`), not this. Verify on 11-08: state keys == shard keys. `deploys.md` 2026-11-04 22:53:06Z.
  - **SCHEDULED 2026-11-05 01:45Z (user: "Yes, schedule it"):** one-time task `syndicate-quote-state-weekend-check` fires 2026-11-09 09:00 CST. It reads the soccer shards for **11-07 (Saturday) and 11-08 (Sunday)**; earlier entries called 11-08 "Saturday", which was wrong. Pass rule pre-registered in the task: 0 shard keys missing from the state, genuine repeats after 2026-11-04T23:27:20Z <= 0.1% of rows, no UNREADABLE / FAILED line, no `.unreadable` file. It records the result in deploys.md and, on PASS, closes this lane, returns the loan and moves #759 to todo_closed. Baseline at 01:44Z 11-05: 11-07 26,593 of 26,593 keys, 11-08 29,313 of 29,313, 0 repeats. A missed run (app closed) runs at next launch; check `list_task_runs` if #759 is still open on 11-10.
  - **Why it matters:** duplicate rows (4.6% of 10-31 soccer), and every last-seen reader (`read_quote_last_seen`, `fair_price_eval --live-tol-min`) goes blind for matches that kicked off before a reset.

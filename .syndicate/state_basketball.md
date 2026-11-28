# state — basketball

Split out of `state.md` by `scripts/split_state.py`. Bodies are verbatim.
The INDEX of every subject, across every part, is in `state.md`; the
one-subject-one-section rule is global and spans these files.
Same rules as state.md: when a fact changes, EDIT THE LINE.

## [nba-betting-card-assets-404] THE NBA BETTING-CARD CSS AND JS WERE 404 IN PRODUCTION -- FIXED, DEPLOYED AND VERIFIED ON THE SERVED PAYLOAD `[2026-09-05, lane ci-archives-nba-card-js, commit ba84b331, web 337facdc live 20:35:00Z]`

**Measured on production, `syndicate-an21.onrender.com`, 2026-09-05:**

    404      0 bytes  /nba/assets/betting-card-v2.js
    404     30 bytes  /nba/assets/betting-card-v2.css
    200 57,864 bytes  /wnba/assets/betting-card-v2.js
    200 17,881 bytes  /wnba/assets/betting-card-v2.css

and `/nba/season/2026/betting-card?profile=retuned&date=2026-06-05` serves
**HTTP 200** while referencing both of the 404s. The NBA season betting-card
page has been shipping with no stylesheet and no script.

**MECHANISM.** `nba/betting_card.py::_artifact_root()` returned exactly ONE
root and preferred `SYNDICATE_NBA_ARTIFACT_ROOT`, which `render.yaml` points
at the DISK -- `/opt/render/project/data/nba_source/source_artifacts` -- on
all three services. But `betting-card-v2.{css,js}` are git-tracked under
`data/nba_source/web/` and are in NO publish allowlist, so nothing ever copies
them onto a Render disk. **On Render the only copy is inside the ephemeral
checkout.** The lookup asked the one location the files can never be in, and
had no second candidate to fall through to.

**WHY WNBA IS FINE AND IS NOT A COUNTEREXAMPLE:** its copy is VENDORED into
the code tree at `syndicate/static/wnba/` and never depended on a root at all.
Two sports serving the same-named asset by two different mechanisms is what
made the difference legible -- read them together or NBA's 404 looks like the
route being wrong.

**THE PAGE HAD BEEN ANNOUNCING THIS ALL ALONG AND NOBODY READ IT.** Its asset
URLs carried `?v=1`. `1` is `source_betting_card_asset_version`'s literal
both-files-missing fallback -- every healthy stamp is a 19-digit mtime in ns.
A version string is a liveness signal here, not decoration.

**FIX (`ba84b331`).** `_artifact_roots()` returns candidates in preference
order and `source_web_text` resolves PER REQUESTED FILE across them, which is
what `source_roots.py` prescribes in its own comment.
`SYNDICATE_NBA_ARTIFACT_ROOT` stays FIRST, so anything that resolves today
resolves to the same file; the added candidates are `preferred_source_roots`
-- already used by `nba/sources.py` in the SAME package, which made
`betting_card.py` the package's lone hand-rolled resolver -- plus the checkout
as an unconditional last resort.

**VERIFIED LOCALLY UNDER PRODUCTION'S ENV SHAPE** (disk root with no `web/`,
assets in the checkout), same process, only the resolver varying:

    pre-fix   404      0 / 404     30 bytes   ?v=1
    post-fix  200 63,549 / 200 17,881 bytes   ?v=1781897524631551600

The pre-fix column reproduces production's numbers EXACTLY, including the
30-byte CSS body and the `?v=1`. Post-fix the served JS carries the rewritten
`/nba/api/season/` and `/nba/cards?date=` routes and none of the stale
`/betting-card?date=` form. Mutation-checked, 3 mutations, each red exactly
where predicted.

**DEPLOYED AND VERIFIED -- NOTHING OWED `[web `337facdc`, live 2026-09-05
20:35:00Z, `dep-dae7napt0dsc739580c0`]`.** Same probe before and after:

    before   404      0 bytes  .js      404     30 bytes  .css   ?v=1
    after    200 63,536 bytes  .js      200 17,881 bytes  .css   ?v=1788640200000000000

**Checked that it is the REWRITTEN asset, not merely some file** -- a root fix
could plausibly serve the un-rewritten source and a byte count would not tell:
`/nba/api/season/` and `/nba/cards?date=` present; bare `/api/season/`,
`/betting-card?date=` and `/live-player-props-audit?date=` all absent.

The failure branch was pre-registered here BEFORE the deploy -- *if it stays
404 the assets are on no candidate root on Render and the move is to vendor
them the way WNBA does, not to add a fourth root* -- and did NOT fire. Kept
because it is still the right next move if this ever regresses.

**SIDE EFFECT WORTH NAMING.** These assets now honour `SYNDICATE_DATA_ROOT`,
which they never did -- removing
`test_nba_betting_card_js_rewrites_source_routes_to_syndicate_paths` from the
nine tests `session_worktree.py` documents as ignoring that variable. See
`[ci-suite-red-test]` in `state_ledger.md` for why that mattered.
## [wnba-live-lens-directory] THE WNBA LIVE-LENS READERS OPENED THE WRONG DIRECTORY — fixed and verified locally, NOT DEPLOYED `[verified 2026-08-31, lane wnba-accuracy-assessment, commit 9dbb870d]`

**Root cause, confirmed against LIVE Render config rather than inferred.**
`WNBA_LIVE_LENS_DIR=/opt/render/project/data/wnba_source/source_artifacts/data/live_lens`
is set on **both refresh-worker and web** (read via the Render env-vars API this
session). The vendored writer honours it
(`vendor/wnba_betting_repo/app.py::_live_lens_artifacts_dir`). Every
Syndicate-side reader built `.../data/**processed**/<file>`. Both halves were
internally consistent and never pointed at the same directory — and
`data/processed` is the writer's DEFAULT when the env is unset, which is exactly
why this reads correctly on a laptop and returns nothing in production.

`live_lens_local::_artifact_path`'s single-`Path` branch returned
`root / filename` **with no candidate search at all**, which is where it bit
hardest: four WNBA accuracy modules pass a bare `processed_root()`. They now
pass every candidate root (`#309`).

**FIXED:** NEW `syndicate/features/shared/live_lens_paths.py` resolves live-lens
filenames against the `live_lens` sibling of `data/processed`, and against
`<SPORT>_LIVE_LENS_DIR` when set — matched on the sport in the ROOT PATH, so a
WNBA read can never resolve against MLB's env (a filename carries a date but not
a sport, and a cross-sport hit would be silent). Additive: it can only turn a
miss into a hit, and CSV resolution is byte-identical.

**VERIFIED END-TO-END on REAL production files** (signals pulled off Render,
recon built from ESPN), in a temp tree with the production layout:

    old rule path exists  False   ->   new rule path exists  True
    one date   signals.exists true, recon all true,  n_settled  54   (was: payload None)
    14 days                                          n_settled 631
    by_period  Q1 55.1% (n=456) -> Q2 78.8% -> Q3 78.1% -> Q4 98.0%
    self_priced_excluded                                        701

**The last two reproduce `[wnba-live-edge-is-leakage]`'s independently-measured
numbers EXACTLY, from a different code path.** Two graders agreeing is the
evidence here, not either one alone.

**NOT DEPLOYED.** Production still reads the old paths and still returns zero on
every WNBA accuracy surface. The recon files exist only in a session scratchpad.

## [wnba-recon-producer] `recon_games` WAS WRITTEN PREGAME AND NEVER REWRITTEN; the producer now exists `[2026-08-31, lane wnba-accuracy-assessment, commit 9dbb870d]`

Settlement for every graded WNBA row joins against `recon_games_*.csv`,
`recon_quarters_*.csv` and `recon_props_*.csv`. Measured on production: **4
`recon_games` files in all of production**, and **in every one the outcome
columns (`home_pts`, `visitor_pts`, `actual_margin`, `total_actual`,
`margin_error`) are EMPTY STRINGS** — the file carries `pred_margin` and nothing
ever comes back to fill in what happened. `recon_quarters` has **never existed**.

`scripts/build_wnba_recon.py` is the missing half: outcome-only (it deliberately
does NOT write `pred_margin`, because a producer that writes both is how the
pregame version came to overwrite the outcome one), native ESPN, completed games
only. **DNPs are omitted rather than written as zeros** — a zero would settle
every UNDER on a player who never took the floor. OT periods are not folded into
Q4.

`recon_quarters_*` was **absent from `HOT_ARTIFACT_PATTERNS` while both its
siblings were present**, so once produced it would have sat on the worker disk
and never reached web. Allowlisted with the producer, not after the first
period-total reads zero.

**BOTH ARE SCHEDULED NOW, and until `#675` NEITHER REACHED WEB** `[verified
2026-09-19, refresh-worker Render logs + web export listing; overwrites "neither
is scheduled anywhere"]`. refresh-worker's hourly WNBA post-game producer
(`_run_wnba_postgame_producer_tick`, one date per tick) built every slate
(`[wnba_boxscores] WROTE date=2026-09-18 games=3 rows=59`, 04:10:45Z and
05:44:59Z). Its own result read `keyvalue_backed_not_a_file` for the box score
AND all three recon files, so it published nothing. At 15:33:40Z web's newest
dated WNBA box score was `boxscores_2026-08-25.csv`, and web listed 0 September
recon files. There were two causes. The publish block asked `_keyvalue_backed`
before `is_file`, which refused real recon files. And dated box scores went
through `write_text_file` into keyvalue (10-day TTL), never onto disk.

The fix is `0465103e` (lane `wnba-postgame-to-disk`). It publishes files on disk,
excludes the dated box scores from keyvalue, and backfills slates never published
from here. **Deployed to refresh-worker `7301fe67`, live 15:39:17Z, and VERIFIED
2026-09-19/20 (`deploys.md` readings 15:55:52Z, 17:59:14Z, 03:12Z): the first tick
published `boxscores_2026-09-18.csv` and its three recon files; web then listed every
WNBA date with games 08-26..09-18 (115 dated files, baseline 108 ending 08-25), and the
board-prop Asks stopped printing their STALE recent-form row. 2026-08-31..09-16 had no
games. Four of eleven ticks published `false` because a web deploy was restarting web;
each recovered on the next hourly attempt (a failed publish still costs one of the 3
rebuild attempts -- `leads.md` 2026-09-20).**

Two things any reader of this family must know:

- The settlement pass (`intelligence_state._refresh_wnba_boxscores`, refresh-worker
  only) writes the same box-score file and does NOT publish it. On the new code it
  wrote 09-18 and 09-17 at 15:49:30Z / 15:49:36Z.
- Headroom for periodic work here: `[refresh-worker-headroom-2026-09-02]`.

## [wnba-consensus-price] BOOK PRICES WERE AVERAGED ON THE AMERICAN SCALE; 43% OF CARD PRICES WERE IMPOSSIBLE `[2026-08-31, lane wnba-accuracy-assessment, commit 697c41f0]`

`_aggregate_game_odds_from_market_rows` took an **arithmetic mean of American
odds** across books for `home_ml`, `away_ml`, `home/away_spread_price` and
`total_over/under_price`. The American scale is discontinuous at ±100: `-110` and
`+110` are adjacent prices about 9 points of probability apart and their
arithmetic mean is `0`, which is not a price.

MEASURED on production WNBA cards: **55 of 128 priced fields (43.0%) were
strictly between -100 and +100** — `-89.125`, `-94.375`, `-62.25`, `-59.14`.
**Every EV computed off those fields was wrong.**

`_consensus_price_or_none` converts each book to implied probability, averages
there, converts back, and **rounds to 2dp** (the round-trip leaves float noise:
`-140` returns `-140.00000000000003`). Vig is deliberately KEPT — this is a
consensus PRICE, not a fair line. Values inside the ±100 hole are **rejected, not
coerced**; coercing one invents a probability. `+100` is the canonical spelling
of even money, because `-100` reads as a favourite at a glance. Lines (spreads,
totals) are linear and keep the arithmetic mean.

**Unit-verified only — no production card has been rebuilt through it, and it is
not deployed.**

## [wnba-two-artifact-roots] THE WNBA ARCHIVE HAS TWO ROOTS AND ONE OF THEM IS UNUSABLE — split on `source_path` before drawing ANY conclusion from a WNBA card `[verified 2026-08-31, lane wnba-accuracy-assessment]`

`/wnba/api/cards` serves from `wnba_source/data/processed/` (Syndicate-owned) or
`wnba_source/source_artifacts/…` (vendor bundle), resolved per requested file by
`#309`. **They are not two qualities of the same data; one of them is not data.**

Graded against ESPN ground truth over 2026-05-17..08-30:

| root | n | Brier skill | AUC | corr(**market line**, actual margin) |
|---|---|---|---|---|
| Syndicate | 106 | **+16.53%** | **0.7631** | **+0.6785** |
| vendor | 79 | **-72.36%** | **0.4018** | **-0.0396** |

**The decisive column is the last one, not the model's.** A real market spread
correlates ~+0.68 with the result. On the vendor root the LINE ITSELF carries no
information about the game it is attached to — those rows are mis-joined at
source. Corroborated by impossible lines concentrated there: |spread| > 20.5 on
9.2% of rows (max **55.0**), totals outside 145–200 on 11.9% (max **253.0**).

Two alternatives were tested and BOTH FAIL: it is **not a side flip** (flipping
`p_home` only reaches AUC 0.598, skill -30.6%) and **not a bad join** (all 74
fallback matches are the same team pair on the same day with minutes of tip
drift, and the fallback rate is equal across roots — SYND 48/107, VENDOR 26/85).
Controlled on the month, July carries both: Syndicate AUC **0.905** (n=26) vs
vendor **0.292** (n=23).

**WHY THIS IS STATED AT THIS LENGTH.** Pooled across both roots the WNBA sim
measures Brier skill **-21.5%**, AUC 0.595 — "worse than climatology, delete it".
Split on the root the same sim is **+16.5%**, AUC 0.763 — the best pregame asset
on the platform. **The first pass of the assessment that produced this line
reported the pooled number.** Any WNBA backtest, calibration fit or promotion
decision that reads `available_dates` and pulls cards without recording
`source_path` will silently mix the two and reach the wrong verdict. August 2026
is 100% Syndicate root; May–July is mixed.

## [wnba-winprob-inversion] THE WIN-PROBABILITY INVERSION ADDED A RETURN FRACTION TO A PROBABILITY `[fixed + deployed 2026-09-01, lane wnba-accuracy-assessment, commit bef61c33]`

`refresh_wnba_oddsapi_props` computed

    win_prob = _clamp_probability(implied_prob + (ev or 0.0))

`ev` is EV per unit staked; `implied_prob` is a probability. **Adding them is a
category error, not a wrong constant.** For a bet at implied probability p with
true probability q, `ev = q*(1/p - 1) - (1 - q) = q/p - 1`, so the inversion is
**`q = p * (1 + ev)`**.

Corroborated by the board's own published aggregates (105 graded rows): mean
implied 0.5265, mean claimed EV +22.7%, mean claimed `p_win` **0.7320** —
`p + ev` gives 0.7535, `p * (1 + ev)` gives 0.6460. Those means are over slightly
different subsets so that is corroboration; the dimensions settle it alone.

**It does not make the number right, only sound.** Realized was 0.4762, so the
edge is still overstated ~17pp after the fix — that residual is the measured
`corr(claimed EV, win) = +0.0466` problem (`todo #615`), which no formula fixes.

**Why it survived:** the expression is exactly correct at `ev = 0`, which is the
case anyone eyeballing it would check. **Worth checking the other sports'
producers for the same shape** — `refresh_nba_oddsapi_props` has the parallel
`_clamp_probability` chokepoint and was NOT measured, so its formula is unread,
not cleared.

## [wnba-settlement-live] WNBA SETTLES AGAIN — all three causes fixed, deployed and verified on the served payload `[verified 2026-09-01, lane wnba-accuracy-assessment]`

**SUPERSEDES the 2026-08-31 "every instrument reads zero" reading.** Measured on
production 2026-09-01:

    /wnba/api/live-player-props-lens-accuracy
      2026-08-29  n_settled 38    2026-08-30  n_settled 54
      win_rate 0.6415094339622641   recon {games, props, quarters} all true
    /api/ops/wnba/artifact-counts   games.gradeable & props.gradeable  false -> TRUE
    scripts/verify_wnba_settlement_gate.py  exit 0 (PASS) on both dates

`0.6415094339622641` is **byte-identical** to the local end-to-end run built
before any of it deployed. Live-lens signals went `exists: false -> true` on
**14 of 14 days**, **1,814 raw records** — the same count read independently off
the raw JSONL from a different code path.

**THE 0.6889 POOLED WIN RATE IS NOT A PERFORMANCE FIGURE.** It is the clock
leakage documented in `[wnba-live-edge-is-leakage]`, now measured by the
platform's own instrument. The payload says so itself; see that section.

Deployed: web `ad33df21`, refresh-worker + live-odds-worker `1c078f46`. All three
services carry it; both workers run `refresh_wnba_oddsapi_props`, so leaving one
behind would have had one writing slate rows with the corrected probability
inversion and the other with the broken one.

**What is NOT yet in force:** the producer-side fixes (totals withheld, EV
refusal, certainty clamp, the inversion) govern what is WRITTEN.
`p_win`/`ev_pct`/`market` are baked into `recommendations_slate_*.json`, and WNBA
does not rebuild until **2026-09-17**. A read-time clamp covers the display gap
(verified: max `p_win` 0.99, zero certainty claims) but the withholding does not
take effect until a rebuild.

**RE-CHECKED 2026-09-10** `[session 8c631ba2, substrate render]`:
- **The fixes are in the running code.** All four are present BY CONTENT at refresh-worker `a9bafa9d` and live-odds-worker `332e596d`.
- **The rebuild trigger is live.** The live-odds-worker WNBA pregame autorun is `true`, interval `7200`, mode `full`, and launches every ~2h. It writes a slate even on a no-game day, so the 09-17 slate goes through the same writer.
- **The EV refusal now covers PROP picks on the slate too. FIXED `5bb0158a`, live on live-odds-worker 2026-09-10 19:47:07Z.** Until then the slate builder's prop loop read `ev_pct` raw, and because `ev_pct` is the within-game sort key, an implausible prop EV ranked first. By content, 3 of 3 prop EV reads are now refused. It is in force from the first 09-17 slate and unverified in production until then.
- **The in-force reading** is `scripts/verify_wnba_slate_hygiene.py --date 2026-09-17`. It is proven to read FAIL on the pre-fix 08-30 slate (`p_win` 1.0, 1 TOTAL pick). It is scheduled as `wnba-0917-slate-rebuild-reading` (09-17 17:15 CT) and listed in `todo #623`.

### The three original causes, and what each turned out to be

## [wnba-instruments-all-zero] THE THREE CAUSES, AS FOUND `[historical, 2026-08-31; all three now fixed — see above]`

All six production surfaces return empty over the last 30 days:
`/wnba/api/market-accuracy` (`available: false`, 30/30), `live-lens-accuracy`,
`live-game-lens-accuracy`, `live-player-props-lens-accuracy`,
`live-player-props-audit`, and `/api/ops/clv/report?sport=wnba` (`resolved: 0`,
`openings: 0` — **WNBA CLV has never been measured**).
`/api/ops/wnba/artifact-counts` reports `games.gradeable: false` and
`props.gradeable: false` on 30 of 30 days.

**This is mostly a READER problem, not a missing-producer problem:**

1. **The live-lens readers open the wrong directory.** They report reading
   `…/data/`**`processed`**`/live_lens_signals_<date>.jsonl`. The files are in
   `…/data/`**`live_lens`**`/`. Verified by `artifacts/export?names_only=1`:
   **34 consecutive dates 2026-07-28..08-30 carry 106KB–1.23MB each**, and 14 of
   them parse to 1,814 real signal records. The live sim has been emitting a
   quarter-megabyte a day for five weeks and nothing reads it. **Fixing the path
   backfills five weeks of measurement retroactively — it does not need a game.**
2. **`recon_games_*.csv` is written pregame and never rewritten.** Only **4
   exist in all of production** (05-27, 05-28, 06-21, 06-23), and in every one
   `home_pts` / `visitor_pts` / `actual_margin` / `total_actual` /
   `margin_error` / `total_error` are **empty strings**. The file carries a
   prediction and nothing to compare it to. `recon_props_*.csv`: 33 dates, all
   05-20..06-26.
3. **The boxscore producer died 2026-08-26.** `boxscores_*.csv` runs
   2023-05-05..**2026-08-25** and stops. `scripts/build_wnba_boxscores.py` is the
   Syndicate-owned replacement and already exists.

Also: `/wnba/api/cards` **never marks a past WNBA game final** — all 213 cards
across 93 dates read `status: "Scheduled"`, `final: false`, including May. MLB's
equivalent endpoint does carry finals.

## [wnba-model-vs-board-mismatch] THE WNBA SIM'S ONE EDGE IS THE MONEYLINE, AND THE BOARD BET IT TWICE ALL SEASON `[verified 2026-08-31, lane wnba-accuracy-assessment]`

**SUPERSEDED IN PART 2026-10-03 (lane `wnba-lines-props-backtest`, measured; text below kept for why it was believed):**
the "moneyline asset" was measured against CLIMATOLOGY. Against the de-vigged BOOK on the same rows it is no asset:
served sim AUC **0.790 vs book 0.825**, dBrier +0.0118 [-0.0106, +0.0371] (n=119); today's code (as-of re-run, 331 games)
dBrier **+0.0011 [-0.0043, +0.0061]**, because SmartSim anchors margin 0.95 to the market; the raw ridge alone is WORSE than
the book (+0.0293 [+0.0134, +0.0441], AUC 0.676 vs 0.763). No WNBA pregame market beats the book; every prop market is worse
than the player's own as-of average and the book. Board spreads/totals -9.68% has CI [-29.2%, +8.8%] (not significant).
Detail and ranked model fixes: `findings_2026-10-02_wnba_lines_props_backtest.md`. Per user decision 2026-10-02 this is a
model-accuracy diagnosis, never a market gate.


**RE-MEASURED 2026-09-19 against the MARKET, not climatology** (lane
`wnba-sim-distributions`; Render substrate, 25 dates 08-06..08-30,
pregame `tracking/book_quotes` median-of-books no-vig, results from
`recon_props`/`boxscores`):
- **Props:** the served ladder P(over) (`wnba_projections._hit_prob_over`, 4,297
  rows) has log-loss **0.858 vs market 0.682**, and the fitted weight on the model
  is ~0. corr(sim-line, actual-line) is +0.03..+0.07 (threes +0.18). The sim's SD
  is 1.27-1.41x too narrow.
- **Game lines** (71 games): totals are worse than the market (+0.089 log-loss,
  2.5 SE; the sim total sits +3.6 above the market total), spreads are worse, and
  the moneyline is slightly better (-0.036, 1.1 SE).
- So the moneyline asset below still reads, and every other WNBA sim probability
  is noise against the market. Money no longer follows it
  (`[portfolio-sim-sizing-gate]`).

Measured on the **Syndicate root only** (see `[wnba-two-artifact-roots]`), graded
against ESPN.

**The asset.** Moneyline, n=106: Brier 0.20599 vs climatology 0.24680 (**skill
+16.53%**), **AUC 0.7631**, favourite accuracy 66.98%. Last 14 days (n=39):
skill **+34.50%**, **AUC 0.8413**, 76.92%. Top confidence band **89.7% straight
up** (n=29).

**What the board bets instead.** Of 466 recommendations: PROPS 277, ATS 85,
TOTAL 85, PROP 17, **ML 2**. Graded game lines (n=105): 50-55, hit 47.62% vs
implied 52.65%, **ROI -9.68%** (ATS -10.61% n=51, TOTAL -8.80% n=54). Totals are
not a tuning problem — the sim is a **strictly worse total estimator than the
line it bets into** (MAE 14.23 vs 11.87, corr 0.419 vs 0.581).

**Every stated confidence field is anti-informative and is used to rank and
size.** `corr(prop edge, win) = +0.0002` (n=656); `corr(prop ev_pct, win) =
-0.0157`; `corr(prop p_win, win) = -0.0552`; `corr(board EV, win) = +0.0466`.
Board `p_win` claims 73.20% and delivers **47.62% — overstated 25.58pp**. Prop
tier `High` (n=382) returns **-1.61%** while `Medium` (n=85) returns +15.72%; the
only calibrated band is `p_win` 0.4–0.6 (claimed 0.558, realized 0.563, +12.68%,
n=119). All 466 board rows are `card_bucket: "playable"` (no tiering),
`stake_units` is null on all 466 (no sizing), 36 claim `p_win = 1.000`, max
claimed EV **2264.8%**.

Props themselves are **break-even, not an edge**: n=656, hit 53.96% vs implied
52.17%, gap +1.80pp = **+0.92 SE**; ROI +3.32% ± 3.75pp. Neither significant.

**DO NOT BLANKET-RESCALE THE WIN PROBABILITY.** The implied margin SD in the
mapping is 10.87 against a pooled residual SD of 12.81, and refitting sigma to
18.25 lifts in-sample skill +16.53% → +21.51%. **It fails out of sample:** fit on
the first two-thirds by date (sigma 24.00), test on the last third → **+35.43%
vs the shipped +39.56%**. The overconfidence ratio decays **1.61 (May–Jun) → 1.15
(Jul) → 1.03 (Aug) → 1.02 (last 14d)**; the pooled figure is an early-season
legacy and current calibration is already near-exact. An **adaptive** (trailing
residual) sigma is justified; a constant rescale is not.

## [wnba-live-native-cutover] WNBA LIVE PATH: 14 VENDORED CALLS INVENTORIED; THE PLAN'S END-STATE GREP CANNOT SEE TWO; 2026 CHECKPOINT CORPUS + LINEAR-LENS BAR BUILT `[verified 2026-10-09, lane wnba-native-live-cutover, commit c1681c82]`

- The WNBA live lens still runs the VENDORED tick (`wnba/live_lens.py:65`, return value discarded; its effect is writing
  `live_lens_signals/projections_<d>.jsonl`) and the vendored app as a module from
  `scripts/refresh_wnba_oddsapi_props.py:5774` (`_load_source_app`, producer of `live_snapshots/live_lines_*` /
  `live_player_lens_*`). The WNBA sim IS the vendored `simulate_smart_game` / `sim.events` when importable
  (`basketball_props_smart_sim.py:885/3292`). Full table: `.syndicate/findings_2026-10-09_wnba_live_vendored_inventory.md`.
- **The plan's end-state grep (`vendor\.` over `syndicate/features/...`) returns clean while two of those remain:**
  the sim loads go through `importlib.import_module(f"{package_name}.sim.events")`, and the snapshot producer is under
  `scripts/`. Widen the grep before calling P5 (or P1) done.
- Corpus v2 (2026-10-09 ~21Z): 346 of 347 2026 games (regular 332, playoffs 14), state = P2's `LiveGameState` on as-of
  summaries, anchors = production's `_smart_sim_projection_index` on the as-of sims (340 games); fleet
  `~/wnba_bt/live_checkpoints/`. The current linear lens's ML Brier is LEVEL with ESPN's live WP at end Q1 and worse at
  end Q2 / Q3 (+0.011 / +0.009, CI excludes 0, regular, n=331); total MAE 12.46 / 11.00 / 7.96 / 5.99.
- ESPN's per-play running `homeScore`/`awayScore` LAGS the sum of scoring plays on 36 of 347 2026 WNBA games (1-132
  consecutive plays); the play sum reaches the official final on every kept game. Score a cut from the play sum.
- As-of WNBA engine inputs recorded for all 340 anchored 2026 games (fleet `~/wnba_live_bt/engine_inputs_asof/`,
  2026-10-12, code `d74f1387` + `record_wnba_engine_inputs_asof.py`), for the P5 native re-sim backtest.
- WNBA pregame engine frames omit on-court players: at 5:00 Q4 over the 340 recorded 2026 games, 261 of 3,400
  on-floor players (7.7%) are absent from the frame, so 203/680 sides resume `live_resim` with a SAMPLED five;
  median frame 10 players all season. Cause measured 2026-10-14: 217 of the 261 sat out the team's previous game (the
  K=1 recency availability rule's trigger); the WNBA-only 11-player prune cap accounts for 12. findings_2026-10-09_wnba_live_vendored_inventory.md.
- ESPN pbp `sequenceNumber` is NOT chronological; the `plays` list order is.

## [wnba-live-edge-is-leakage] THE WNBA LIVE ENGINE'S +41% ROI IS AN ARTEFACT — no live line has ever been captured `[verified 2026-08-31, lane wnba-accuracy-assessment]`

1,689 live player-prop signals over 2026-08-17..08-30, graded against FINAL ESPN
box scores (not the in-progress `actual` the record carries). Taken at face value
the engine reads **1249-440, hit 73.95%, ROI +41.18% at -110**. Three independent
proofs that it is not real:

1. **There is no live line.** `line_live_age_sec`, `line_live_span` and
   `line_live_n` are **null on 1,777 of 1,777** player-prop signals.
2. **39.4% of signals are priced against the model's own line.** `line_source` =
   oddsapi 944 / **model 701** / pregame 132. The `model` rows hit **91.21%**,
   and **99.17% in Q4**. It is grading itself.
3. **The hit rate tracks the clock.** On real `oddsapi` lines:
   **Q1 55.87% (n=537) → Q2 60.00% → Q3 75.73% → Q4 88.00%.** A full-game prop
   line from before tip is not purchasable in Q4.

**The only honest cell is Q1 + a real market line: n=537, 55.87%, +6.65% ROI —
+1.62 SE above the 52.38% breakeven. Suggestive, NOT significant.** `win_prob`
claims 0.6693 and realizes 0.5684 (overstated 10.09pp). All 1,814 signals are
`klass: BET` — no tiering, no abstention. Projections run low (Q1 `sim_mu` bias
**-2.240**, `pace_proj` **-1.098**), producing a structural UNDER lean (1,058
UNDER vs 744 OVER).

**A better estimator sits unused in the same record:** `corr(pace_proj, final) =
+0.7493` vs `corr(sim_mu, final) = +0.5611`, and on the honest cell `pace_proj`
picks the side at 56.84% vs `sim_mu`'s 54.72%. But in Q1 `sim_mu` is the better
POINT estimate (MAE 6.636 vs 7.453) and a naive 50/50 blend beat **neither**
(54.72%). Fit the combination; do not assume it.

## [wnba-execution-disconnect] THE WNBA BOARD NEVER SEES THE VENUE IT TRADES ON, AND LAYER 2 NEVER SEES WNBA `[verified 2026-08-31, lane wnba-accuracy-assessment]`

- **Zero Kalshi and zero Polymarket quotes across a full day's 1,115 WNBA Layer 1
  board rows.** The best-price set is draftkings, fanduel, betrivers, fanatics,
  betmgm, betonlineag, williamhill_us, bovada, mybookieag, betus — while **29
  Kalshi and 3 Polymarket WNBA orders have filled**. The surface that picks the
  bet cannot see the price the bet is filled at.
- **Layer 2 does NOT exclude WNBA upstream. CORRECTED 2026-09-10** `[session 8c631ba2]`. The correction has sat in `todo #614` since 09-01 and had never reached this line.
  - There is no sport allowlist and no WNBA-specific code on the Layer 2 path. `active_sports` is `sorted(per_sport_report.keys())` (`layer2_board.py:4511`), so it is derived from the rows that arrive.
  - WNBA IS iterated on every build. At 2026-09-10 18:38:45Z `per_sport_ingest.wnba` read `quote_rows 0, grid_rows 0, opportunities 0, sweep_state pending, scheduled_games 4`, while `active_sports` read `mlb, ncaaf, nfl, soccer`. The "ncaaf and soccer" reading was 08-30's.
  - The gates, in order (code, 2026-09-10): manifest; the date's quote shard; per-sport exception; the lane gate (a row with no game state after kickoff is demoted — `wnba cand=1225 … opps=0` on 08-25 was this); horizon / stale kickoff / quote age ≤ 14h; value floor / per-game cap.
  - `scripts/verify_wnba_slate_hygiene.py --check layer2` names the gate that stopped WNBA.
  - **THE STALE 08-30 WNBA SLATE (ESPN `401857186..189`, all FINAL) HAD THREE SEEDS; ALL THREE ARE FIXED AND LIVE ON refresh-worker `[verified 2026-09-16, lanes wnba-schedule-guard-fix / wnba-future-date-cache-carry]`.** Each one made `build_live_state_payload(<date>, allow_stored_date_fallback=True)` substitute an older slate, and a worker persisted the result under that date's `live_state` key. The chips, Layer 2 and `/wnba/api/live_state` all read that key.
    - (1) `has_games_for_date(today)` returned None on Render (ESPN host/UA refusal), and the guard blocked only on False. Fixed `6ebec70e` (live `c29a7d4e` 2026-09-10): today substitutes only on a CONFIRMED slate, at both substitution sites.
    - (2) A True verdict for TOMORROW, earned from an empty slate FILE, was cached and survived CT midnight into today. Fixed `9b214a33` (live 2026-09-15 14:37Z). Only an ESPN-confirmed True is cached.
    - (3) The look-ahead warmer (refresh-worker, `SYNDICATE_LOOK_AHEAD_ENABLED=true`; `last_look_ahead_check` read `date 2026-09-17 launched true` 09-16 08:32 CDT) runs `refresh_wnba_oddsapi_props.py --date <tomorrow>`, whose `_export_live_snapshot_artifacts` saves tomorrow's `live_state`. `_stored_date_substitution_allowed` said True for every non-today date, so on a no-game eve it saved the old slate under tomorrow (refresh-worker `selected_date=2026-09-16 game_count=4` at 04:31:02Z = 23:31 CDT 09-15). After midnight the key reads itself back (`_games_from_live_state_fallback`). Fixed `02684624`: a future date never substitutes. Live by content in refresh-worker `e6b4bb94`, 2026-09-16 15:32:57Z.
    - **Measured 2026-09-16 after (2), before (3):** chips 0 WNBA of 218, Layer 2 `sweep_state no_slate`, 0 `WNBA overview source missing` lines. But `/wnba/api/live_state?date=2026-09-16` = the 4 FINALs, and it stays so until CT midnight (self-feed). The chips reader does not surface them.
    - **(3) is NOT yet verified in production.** 09-17 and 09-18 have games, so they cannot discriminate. The reading is owed on 09-25 (first no-game day; scheduled task `wnba-0925-no-game-eve-seed-reading`, 09-25 09:00 CDT).
    - The self-feed at `_games_from_live_state_fallback` is deliberately left: guarding it on an ESPN False would reopen the 2026-07-22 false-negative.
  - `_LIVE_GAME_STATE_SPORTS` is `{mlb, soccer, ncaaf}` (ncaaf added 2026-09-10 in `42d49364`, live on refresh-worker `5767e3ac`), so the chips are still WNBA's only game state. If they are still frozen at tip-off on 09-17, every WNBA row is demoted after kickoff.
  - Layer 2 is the only surface that persists what it recommended. WNBA profitability stays unmeasurable there until WNBA rows reach it.
- **Layer 1 model coverage is 4–6%** — `rows_modelled_fair` is 20–56 of
  522–1,276 rows/day over 13 playing days. For the other ~95% it is a pure
  price-shopping board.
- **Real money, all-time:** wnba **31 settled, $124.96 staked, +$4.09 / +3.31%**,
  14-17 (45.16%). Kalshi 29 orders **-$3.48**; Polymarket 3 orders **+$7.57**.
  The only sport in the black (mlb -13.39%, nfl -4.06%, soccer -46.87%) — and
  **n=31 on $125 is noise; do not scale stakes on it.** Settlement now records
  losses as well as wins, so the wins-only defect in
  `[wnba-game-lines-gradeable]` is closed.
- **43.0% of priced card fields (55 of 128) are arithmetically impossible** —
  strictly between -100 and +100 (`-89.125`, `-94.375`). Averaging American odds
  across books is invalid across the ±100 discontinuity; average implied
  probabilities instead. Any EV off that field is wrong.
- **Schedule (ESPN, verified):** FIBA World Cup break — **no WNBA games
  2026-08-31..2026-09-16**, then **30 games 09-17..09-25**, then playoffs to
  10-20. The absent WNBA quote shard right now (`status: unknown`, "no quote
  shard for this sport and date") is the schedule, not a defect.
- Slate coverage season-to-date: 192 of 277 completed games carded (69.3%); the
  gap is 11 zero-coverage days + 32 partial days, all June/July. **Last 14 days
  is 39/39 = 100% — that gap has already closed.**

Full assessment and the 5-tier plan:
`.syndicate/findings_2026-08-31_wnba_accuracy_assessment.md`.

## [wnba-game-lines-gradeable] WNBA GAME LINES CAN BE GRADED — a player box gives the team score, and always could `[verified 2026-08-28, lane portfolio-venue-and-side-integrity]`

`bet_status_wnba` refused every WNBA spread, moneyline and total since the module
was written, on a REASONED premise in its own source: "this capture is a PLAYER box
and has none [no team scores], so the fix is upstream in the capture". The clause is
true; the conclusion does not follow. **In basketball a team's score IS the sum of
its players' points** — no team-level scoring exists — and `boxscores_<date>.csv`
carries `TEAM_ABBREVIATION` and `PTS`. Nothing upstream had to change.

Derived (sum of player `PTS`) vs ESPN official, 2026-08-25: CHI 81/CON 87, DAL
96/POR 78, PHX 84/WSH 94 — **six of six exact, both sides of all three games**.
Repeated 08-26: `401857176` GS 89 / CON 64.

**WHAT IT COST, and the honest size of it.** WNBA game lines in the live book:
**FIVE, all-time.** One settled — `settled_by=venue`. Two (`GSV @ CON` 2026-08-26,
over and under 151.5) sat ungraded two days because Kalshi did not settle them and
nothing else could. Two are today's and correctly pending. So the value is NOT the
two rows: it is that **1 of 5 got an outcome because the venue chose to settle it
and 1 of 5 did not**, and that coin flip is what goes away. 15 of 20 WNBA orders are
player props, which already worked.

Refuses by cause — `no_final_box_for_date` (wait), `game_not_in_final_box`,
`final_box_roster_too_thin_to_total` (<5 a side is a TRUNCATED capture, and a total
summed off half a roster settles the UNDER on a score that never happened),
`final_box_is_full_game_not_<seg>`, `no_matchup_on_order`. Keyed on the tri-code
matchup because the order carries an OddsAPI hash and the CSV an ESPN id;
home/away re-checked explicitly since `_matchup_key` is a frozenset.

**LANDED (`56426d9a`) AND DEPLOYED** — refresh-worker `73a7e358`, live
2026-08-28T17:26:40Z. **THE PRODUCTION READING IS OWED:** no settlement pass has
run since that boot, so the two rows have NOT yet graded in production (they grade
offline against production's own boxscore rows: over WON, under LOST, total 153).
The STRONGER test is forward — tonight's two 08-28 totals grading
`matched_by: final_boxscore_team_totals` rather than `settled_by: venue`. Repairing
old rows proves the backfill; only the forward reading proves the dependency broke.

**NOT a producer failure.** "The boxscore capture died after 08-25" was my own
wrong reading of `/api/ops/artifacts/export`, which is a DISK read while the
producer and consumer both use `read_text_file` (keyvalue).
`final_player_boxscore?date=2026-08-26&count_only=1` returns `games: 2`.

## [espn-egress-and-wnba-boxscores] ESPN SERVES RENDER FROM ONE OF TWO HOSTS, and the WNBA boxscore had no producer `[verified 2026-08-26, lane kalshi-spread-join-sign]`

**`site.api.espn.com` returns HTTP 403 to Render -- from WEB AND FROM BOTH
WORKERS. `site.web.api.espn.com` does not.** Both serve the same paths. The
403 is the HOST, not egress in general, and the two must never be conflated:
`WNBA_LIVE_BOX_CAPTURED games=3 players=66` proves only the SUMMARY host.
Measured both ways 2026-08-26; the swap produced `{"ok":true,"games":3}` on the
first attempt where the other host had 403'd minutes earlier. Overridable via
`SYNDICATE_WNBA_SCOREBOARD_URL`.

**CORRECTED 2026-09-10 (lane `wnba-public-scoreboard-host`): the refusal depends on the REQUEST HEADERS, not only the host.**
- `_public_scoreboard_live_state_payload` asks `site.api.espn.com/.../wnba/scoreboard` with urllib's DEFAULT User-Agent.
- It ran 5 times on web from 22:12:23Z with ZERO `SCOREBOARD_FETCH_FAILED`. That line prints on any exception, and the run is shown by the request-path warning `operation=wnba_public_scoreboard_live_state_fetch`.
- There were no failure lines on either worker that day.
- In the same hour, the same host with `User-Agent: Syndicate-WNBA/1.0` (the old schedule check, still live on web) returned a non-False verdict.
- This matches the 2026-08-05 probe noted in `wnba/cards.py`: a custom UA draws a 403 from Render, and the default answers.
- **When an ESPN call fails from Render, vary the HEADERS before blaming the host, and record the refusal as the (host, User-Agent) pair measured.**

**`wnba_source/data/processed/boxscores_<date>.csv` HAD NO PRODUCER IN
SYNDICATE.** Every caller of the vendor fetcher lives in
`vendor/*_betting_repo/`; `artifact_freshness.py:67` monitored the family with
nothing behind it. Coverage 2026-05 **18**, 06 **0**, 07 **0**, 08 **1**.
`scripts/build_wnba_boxscores.py` is the Syndicate-owned replacement (native
ESPN, `--via-web` for Render), wired beside `settle_orders`.

**WNBA SETTLEMENT WAS WINS-ONLY BY CONSTRUCTION.** `bet_status_wnba` hardcodes
`is_final=False` (the LIVE box carries no game status) and `resolve_bet_status`
decides only on `is_final` OR the value CROSSING -- so an over that fell short
never decided. Production read `wnba 2 settled, roi 115.21, win 100%`: that is
selection bias, not performance. The resolver now reads the final boxscore and
returns `is_final=True`. **NOT YET VERIFIED IN PRODUCTION** -- refresh-worker
was not deployed; `not_decided_yet: 6` is unchanged.

**PUBLISHING IS NOT THE SAME STORE AS THE CONSUMER READS.**
`/api/ops/artifacts/publish` writes `data_root()/path` on WEB'S FILESYSTEM;
`bet_status_wnba` reads via `read_text_file`, i.e. KEYVALUE, on refresh-worker.
84 backfilled files went to production and are invisible to settlement.

## [wnba] WNBA

- **`#499` WNBA live TOTALS pricing is DEPLOYED but NOT PROVEN `[2026-08-21T17:4xZ]`.**
  Live on BOTH workers at `8d5d6edf` (refresh-worker 16:43:05Z, live-odds-worker
  16:48:04Z, Render deploys API). Three parts: `_WNBA_LIVE_TOTAL_SCALE` refit
  `8.0+0.50*min_left` -> `3.2` (held-out Brier 0.1744 -> 0.1477, n=249 games /
  23,712 samples); `ANALYTIC_LIVE_STD_ERR_BY_MARKET {("wnba","totals"): 0.150}`;
  and the fix for the second shipping INERT. **sigma=0.150 is the worst gap BY
  PREDICTED BUCKET** — the by-minutes-left aggregate reads 0.023 and is an
  averaging artifact (+0.109 at p=0.35 and -0.150 at p=0.65 cancel). At 2 sigma
  the bar is ~30pp, so **near-zero priceable is the CORRECT outcome and priceable
  volume is a bug signal.** WHAT IS NOT KNOWN: whether the pricing is REACHED.
  Board at 16:49Z read `index_size: 0` / `considered: 0` / `withheld_by_reason: {}`
  with all 3 games ESPN `state=pre` — **a zero is indistinguishable from an inert
  feature.** The proof is the refusal reason moving from
  `analytic_estimator_never_backtested_for_this_market` (category-wide) to
  `prob_interval_swamps_edge` (per-row).

- **Live in-game odds capture was silently dead for the full duration of any
  live game — fixed 2026-08-20, lane `wnba-live-odds-capture-gap`.** Root
  cause: the general combined `phase=live` sweep (`sports=mlb,wnba,soccer`,
  one launch per ~60-70s tick) genuinely takes several minutes to run, so
  almost every tick's `launch_refresh_run` collided with its OWN
  still-running prior launch (`ValueError: A refresh run is already
  active`) — confirmed live, repeating every ~65-70s for 16+ minutes
  straight against `live-odds-worker`'s own lane. NOT `#343`-shaped
  (ruled out directly against production OddsAPI). Fixed with an
  independent, WNBA-only live-phase autorun
  (`_launch_autorun_wnba_live_refresh`,
  `scripts/run_live_odds_refresh_worker.py`), own 240s cadence, own
  explicit refresh lane, `mode="fast"` to avoid the SmartSim OOM risk of
  running the full pipeline every few minutes. Deployed and env-verified
  live 2026-08-20 13:31:11Z (`SYNDICATE_ENABLE_WNBA_LIVE_REFRESH_AUTORUN=1`
  on `live-odds-worker`). **NOT YET behaviorally verified** — no WNBA game
  was live at deploy time, so `WNBA_LIVE_AUTORUN_LAUNCHED` has never fired
  for real. Next reader: check for that log line on the next live WNBA
  game and re-pull its `book_quotes` shard for a post-kickoff
  `captured_at`.
- **Layer-2 shortlist per-game cap removed 2026-08-20** —
  `SYNDICATE_SHORTLIST_ROWS_PER_GAME` was 6 (a global default, not
  WNBA-specific, but WNBA's edges concentrated heavily on one game a
  night, so it was the sport most visibly capped). Set to `0` on
  `refresh-worker` + redeployed. VERIFIED: WNBA's shortlist selection went
  from 6 rows (one game, at the cap) to 100 rows (70 game + 30 prop,
  spread across many games), confirmed stable hours later.

---

## [wnba-game-state] WNBA GAME-STATE AND FIXTURE COVERAGE — 2026-08-17 (lane `wnba-live-tier`) — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [wnba-fixture-identity] WNBA fixture identity + the sweep ownership gap - VERIFIED 2026-08-17 — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [wnba-sweep-ownership-gate] WNBA SWEEP OWNERSHIP GATE + PHASE 2 AUTORUN `[collapsed 2026-08-18 from three 2026-08-17/18 snapshots; newest reading wins]` — **ARCHIVED 2026-08-19 to `state_archive_2026-08-19.md`, verbatim.**

## [basketball-smart-sim-engine] NBA/WNBA smart-sim: allowlist, dead-gate fix, and an open staleness question — 2026-08-18 (lane `basketball-model-owner`)

**Code facts, verified by reading + reachability test, true regardless of
current deploy state — do not restate as a live-SHA claim, ASK THE SERVICE
per `[live-sha-authority]` above for what's actually running:**

- `syndicate/features/shared/artifact_publisher.py`'s `HOT_ARTIFACT_PATTERNS`
  includes `team_advanced_stats_*.csv` and the four optional per-game
  calibration JSONs (`smart_sim_total_calibration.json`,
  `intervals_band_calibration.json`, `intervals_time_profile.json`,
  `player_stat_calibration.json`), both directory-nesting variants. Was
  previously unallowlisted (only the final `smart_sim_*.json` OUTPUT was).
- `_apply_player_priors_local` (`basketball_props_smart_sim.py:~3277-3306`)
  used to nest FOUR split mechanisms — opponent-specific, career-vs-opponent,
  venue, and opponent-position-matchup — behind one `player_logs is not
  None` gate. Three genuinely need `player_logs.csv`, absent from BOTH
  leagues' production data roots (platform-wide, not WNBA-specific) and
  correctly still dead. The FOURTH (position-matchup) is sourced from a
  DIFFERENT, successfully-populated table (`pos_lookup`, 47 WNBA / 64 NBA
  real rows measured) and was wrongly coupled to the same gate — fixed,
  reachability-measured 0->111 calls off/on.
- `vendor/{wnba,nba}_betting_repo/src/*/cli.py`'s `_ensure_team_advanced_stats_asof`
  had a cache-freshness bug: a non-zero-size check alone treated a
  stale-schema file as fresh forever, blocking rebuild. Fixed.
- Team-advanced-stats and player-priors are CONFIRMED to genuinely drive the
  WNBA smart-sim's output (not just populate a field) — real ablation, 3
  seeds, neutralizing team-advanced-stats moved simulated win probability
  ~45-50 points every time.

**Staleness gap RESOLVED 2026-08-19 — and the answer is worse than the
question: `#461`'s deployed fix has ZERO reach into production right now,
even though the code fix itself is correct.** A real WNBA schedule gap was
RULED OUT with data (`schedule_2026.csv`: games run daily 07-15..08-19, only
routine single-day breaks). The original staleness check had also queried
the WRONG tree — `WNBA_BETTING_DATA_ROOT` resolves to the FLAT
`wnba_source/data/processed/` on all three services (`render.yaml:176,551,1000`),
not the nested `source_artifacts/` copy the check used
(`artifact_publisher.py:158-161` already documents this exact split for
WNBA). Querying the right tree: newest as-of file is `asof_20260723` (still
~27 days stale), and the season file is 3,243 bytes — NOT 0 — but still the
OLD 12-column schema (no `games`/`source`), live right now.

**Root cause: `_ensure_team_advanced_stats_asof` (the function `#461`
fixed) is UNREACHABLE from production's real pipeline.** Production's
actual path is `refresh_wnba_oddsapi_props.py` ->
`basketball_props_smart_sim.py`, which `importlib.import_module`s
`wnba_betting.sim.smart_sim` DIRECTLY, in-process — never subprocessing
into `wnba_betting.cli`, where `_ensure_team_advanced_stats_asof` lives.
The CLI code path that WOULD call it (`predict-props`) is built by
`_predict_props_cli_args()` (`refresh_wnba_oddsapi_props.py:4144`), which is
**never called anywhere in the file** — dead code. `smart_sim.py`'s own
reader (`_load_team_advanced_stats_asof`, `:546-570`) does an exact-date
filename match and, on a miss, falls straight to the stale season file —
it never rebuilds, never calls the fixed function at all. **"Presence is
not reachability" — same shape this repo has hit before.** `db573857`
being live changes nothing observable until either the vendor CLI is
invoked directly against Render, or `basketball_props_smart_sim.py` is
wired to call an equivalent builder itself.

**`#468` reachability fix IS NOW LIVE AND DEPLOYED, updated 2026-08-19**:
wiring shipped and deployed to BOTH refresh-worker (`f13ea05e`) and
live-odds-worker (`e1d1bcf4`/`0c7962a7` lineage) — confirmed working
end-to-end on a REAL production sim call (not just isolated test): a
genuine `smart_sim_2026-08-19_WSH_TOR.json` run rebuilt 3 fresh
`team_advanced_stats_2026_asof_*` files where one stale file existed
before, mtime jumped clean off the pre-fix frozen baseline. Measurement:
`.syndicate/deploys.md`, "`#468` + `#469` — EFFECT CONFIRMED" entry.

**Boxscore capture (was: "no caller exists anywhere" — that specific claim
was WRONG, corrected 2026-08-19).** A parallel, Syndicate-owned, ESPN-based
mechanism (`_ensure_player_logs_for_props_refresh` ->
`_bootstrap_local_boxscores_history_for_props` ->
`bootstrap_boxscores_history_local`) IS reachable from `main()` and runs on
every refresh tick — the "no caller" finding was true only of the vendor
CLI's own functions. Real root cause (`#469`, filed and fixed): the
bootstrap checked cumulative `history_rows` instead of the pull's own new
`rows`, so a fetch adding zero rows still reported success — silently, for
weeks. Root-caused further: ESPN's site API likely soft-blocks a
datacenter-shaped User-Agent from Render's egress IP. Fixed (silent-success
detection + browser UA) and deployed to both services (`0c7962a7`
live-odds-worker, `23e70a80` cherry-picked onto refresh-worker's live SHA
`6631748c` since that SHA is off-`main`, on `deploy/469-pt3-refresh-worker`).

**A SECOND, deeper bug (`#469` pt3) then masked the first fix**:
`_player_logs_ready` treated the bootstrap's OWN mtime-refreshing stalled
write as "ready" for a full 12h window, so the diagnostic code (and the
retry) almost never actually ran. Fixed: mtime-freshness now only governs
the genuine `player_logs.parquet`/`.csv` artifacts; the boxscore fallback
path is gated purely on content-date staleness plus a dedicated 30-minute
attempt-backoff marker (mirrors this file's own `_predict_date_*` pattern).

**A THIRD bug (`#472`) explained why even THAT fix's effect stayed
unobserved for 5+ hours, and IS NOW DEPLOYED AND CONFIRMED WORKING**:
`_launch_autorun_wnba_pregame_refresh` (and its identical twin,
`_launch_autorun_soccer_pregame_refresh`) wrote a fresh, full-interval-
resetting epoch on EVERY launch failure, including plain mutex contention
from `launch_refresh_run`'s "already active" check — so one lost race
against another job (confirmed: a legitimately in-flight MLB resim chain)
cost the FULL 4h cadence instead of a short retry. Fixed (`97e85b66`), live
on live-odds-worker `2026-08-19T19:37:20Z`. Confirmed working: WNBA's
pregame autorun launched successfully `20:00:46Z`, ~23 minutes post-deploy
— versus the 5+ hour drought measured pre-fix.

**`#469`'s ESPN fix is CONFIRMED WORKING END-TO-END, updated 2026-08-19**
— the datacenter-IP soft-block hypothesis was correct and the browser-UA
fix resolves it. A manually-triggered real refresh (fired via
`/api/ops/odds-refresh/run` rather than wait ~4h for the next natural
`#472`-gated cycle) produced `boxscores_2026-08-18.csv` — a genuinely new
per-slate file, 101 real ESPN rows, verified content (real player names,
real stats, `source=espn`). `boxscores_history.csv`'s own max game date
advanced **2026-06-30 → 2026-08-18** in that same run, measured by direct
CSV content pull. Full chain (`#461`/`#462`/`#464`/`#467`/`#468`/`#469`/
`#472`) is closed with real production confirmation, not just code-
correct-in-isolation. Measurement: `.syndicate/deploys.md` "CONFIRMED
WORKING end-to-end" entry.

Two ops-tooling visibility gaps found and fixed while chasing this:
`launch_refresh_run`'s autorun-launched children run with `stdout=DEVNULL`
by design, so `print()` diagnostics (including `#469`'s own
`BOXSCORE_BOOTSTRAP_STALLED` marker) never reach Render's log collector for
those specific runs — the script's own `_append_log` file
(`<source_root>/logs/syndicate_refresh_oddsapi_props_<date>.log`) was the
only surviving signal and was never in `HOT_ARTIFACT_PATTERNS` either
(fixed, `b35dcfa0`/`450e0d6e`). Separately confirmed (a structural fact,
not a bug): `reports/migration_runs/**` stdout/stderr wrapper files are NOT
cross-service visible at all — they live on whichever service ran the job,
web's disk is genuinely separate.

**`#473`, checked 2026-08-19: NBA does NOT have this defect — it has a
different, deeper one.** Structural reachability is symmetric with WNBA,
confirmed by trace (`refresh_nba_oddsapi_props.py` reaches the same
monkeypatched `_load_team_advanced_stats_asof_local`, no NBA-specific
divergence, no env-var override). But a real reachability test (same
methodology that verified `#468` for WNBA — real historical NBA data in a
scratch copy, not just code-reading) found NBA's rebuild returns nothing:
both fallback data sources are structurally absent — `compute_team_
advanced_stats_from_boxscores` expects a `processed/boxscores/`
subdirectory + `raw/games_nba_api.csv` that don't exist anywhere in NBA's
actual data layout (Syndicate maintains flat `boxscores_2026-*.csv` files
instead, the WNBA convention, which this vendor function never reads);
the fallback needs `player_logs.csv`, also absent. NOT FIXED — genuinely
separate, scoped work, zero current production impact since NBA is
offseason (Oct–June window) with no dedicated autorun even attempting
this path. Full writeup: `.syndicate/deploys.md` `#473` entry.

**`#478`, root-caused 2026-08-20 — the WNBA sim published NBA segment
geometry, and the cause was OURS.** The engine computes `seg_seconds` from
`LEAGUE.regulation_period_seconds` CORRECTLY (600/4 = 150 for WNBA; verified
the live SHA's `league.py` sets 600 and `LEAGUE` is a module constant). Then
`smart_sim.py:4174-4176` OVERRIDES its own correct value with whatever
`segment_seconds` the per-sim box dict reports — and Syndicate's own fallback
(`_local_simulate_pbp_game_boxscore`) hardcoded 180 with 12 minute-buckets for
either league. A WNBA sim therefore published 4x180s = 720s of segments over a
600s quarter. Measured against 89 paired production games: predicted segment-4
share 0.183 vs actual 0.120 (52% over-prediction) while the whole-game total
stayed correct — a pure SHAPE error. Fixed by deriving geometry from the
league (`_local_boxscore_geometry`) and threading `league_code` into the
fallback, which was being dropped. **My filed hypothesis (a missing/zero
vendored league value) was WRONG** — checked, not assumed.

**`#481`, measured 2026-08-20 — the WNBA live win-probability path was
severely underconfident, and had never been backtested.** Graded by replaying
cached ESPN play-by-play through the REAL shipped function over 212 games /
73,878 live samples: Brier **0.1896 -> 0.1644 (-13.3%)**, worst calibration gap
**-0.240 -> -0.054**, held-out test 0.1922 -> 0.1661 on a GAME-LEVEL split.
The failure was DISPERSION, not bias — aggregate means were already unbiased
(0.573 pred vs 0.571 actual), which is why it survived; samples priced 0.6-0.7
actually won 91.3%. Scale `6.0 + 0.35*min_left` replaced by a single
`_WNBA_LIVE_MARGIN_SCALE = 2.1` (the fitted time coefficient is 0.00 because
the pregame blend already carries time dependence). Applied to cover too, NOT
to totals (different quantity, unfitted). LIVE on web `ba1d3368`.

**SERVED-PAYLOAD CONFIRMATION DISCHARGED `[2026-08-20 19:2x CT / 00:2xZ]`.**
Checked on IND@DAL while in progress: both the moneyline and cover paths
reproduce the served value EXACTLY (gap `0.00e+00`) from a single fetch, at
P1 4:55, margin -4, elapsed 5.083min — served `modelHomeWinProb` 0.4092787472,
served `p_cover` 0.5273877166. Three samples over ~8 min, all exact;
`markets.moneyline.p_win` agrees with the lane's own `modelHomeWinProb` to
1e-6, so the verified number is the number the board shows. **This proves the
deployed formula is what serves — it does NOT re-measure the -13.3% Brier,
which still rests on the offline replay above.**
**Read any live delta with its blend weight.** `blend_w = elapsed/40`, so
5 minutes in the live term carries 0.13 of its eventual weight and the -0.04
vs the old constant is the SMALLEST the change ever gets (observed growing:
-0.0396 at w=0.114 -> -0.0581 at w=0.185). Late-game magnitude — margin +10,
1:00 left, 0.9780 new vs 0.8190 old, +0.159 — is COMPUTED from the deployed
function, not served.

**WNBA does not re-sim live; MLB does `[2026-08-20]`.** 0 basketball matches
for `resim` in `live_refresh_loop.py`; MLB has `mlb_needs_resim_game_pks()` +
`fingerprint_change`. WNBA applies analytic transforms to a PREGAME sim, so
the transform's quality IS the live model quality. Live re-sim cost measured
on the real engine at production settings: **4.90s / 5.9 MB per game** —
compute is not the blocker. The refresh mutex is **per-service and already
enabled** (`SYNDICATE_REFRESH_RUN_PER_SERVICE_LANES: "true"`, distinct lanes),
so soccer/WNBA contention is a PLACEMENT problem, not architecture. The real
constraint is DATA: WNBA `live_state` carries only score/clock/period — no
live player state — so a re-sim would re-run pregame projections from a new
score and add little for game lines and nothing for props.

**CORRECTION `[2026-08-21, measured]`: "nothing for props" IS WRONG, and the
sentence above misled a later session into saying live WNBA props were
impossible three times.** It describes `live_state`, which does carry only
score/clock/period. It does NOT describe what the platform can see.
`/wnba/api/live_player_boxscore?date=...` serves LIVE PER-PLAYER LINES today —
minutes, points, rebounds, assists, threes; 17 and 18 players across two live
games, read from production 2026-08-21 02:40Z.
`cards.py::_public_live_player_boxscore_payload` has been fetching ESPN's
summary endpoint all along. The gap is not ingestion, it is PERSISTENCE: that
fetch runs in the REQUEST PATH on web (`warn_if_compute_in_request_path`) while
the prop join runs in the board build on a worker, so there is no artifact to
read. Live props need: persist -> project (current stat + remainder off
minutes/pace) -> carry `liveModelProbOver` per `(player, market, line)` on the
lens -> open the `sport != "mlb"` gate in `attach_live_projections_for_sport`.
Pricing an edge off it still needs a MEASURED interval, which does not exist yet.

**ALL 4 PHASES BUILT, WIRED AND DEPLOYED `[2026-08-21]` — `a41f88f8` on
live-odds-worker (capture tick) and refresh-worker (board build + prop gate).
THE WIRING IS REACHABLE AND THE REFUSAL FIRES: first lens tick after landing,
`WNBA_LIVE_BOX_EMPTY date=2026-08-21 games=3 players=0 -- nothing written`.
**PRICING IS UNPROVEN — `players=0` means props have never seen a real player;
`livePropsCoverage` never populated, `rows_live_projected` never non-zero. DO
NOT report live WNBA props as working.** The projection's error IS measured
(n=796, 5 slates, replay reconciling 100%): residual sd 6.03 -> 2.70 as the
clock runs down, `p90/sd` 1.56-1.71 vs 1.6449 normal.
**WHICH SERVICE RUNS THE WNBA LENS: live-odds-worker**, not refresh-worker —
`TICK_COMPLETE skipped=['mlb','nba','wnba','soccer']` there. The docstring in
`wnba/live_lens.py` says otherwise and is WRONG; ownership is env-driven.
Superseded note follows.

**PHASES 1-3(a) ARE BUILT AND ON `main`, NONE WIRED, NONE DEPLOYED
`[2026-08-21, superseded same day]`.** `capture_wnba_live_player_box.py` (persist),
`wnba_live_prop_projection.py` (project), `wnba_live_prop_rows.py` (join to
anchor). 33 tests + 20 subtests. **The chain has NEVER run end to end in
production** — nothing calls the capture on a tick, so the artifact has never
existed on a worker.

**THE PREGAME ANCHOR IS `cards_sim_detail_<date>.json`, and it carries more than
a mean.** `games[].sim.players.{home,away}[]` →  `min_mean` (expected minutes),
`{pts,reb,ast,threes,pra}_mean/_sd/_q`, and `prop_ladders[stat]` with
`simCount: 100`, a full distribution histogram and a `{total, hitProb}` ladder.
Measured: Paige Bueckers `min_mean 38.37, pts_mean 23.39, pts_sd 7.33`.
**`props_predictions_*.csv` and `props_edges_*.csv` return 403 from WEB — that is
a ROUTE restriction, not absence.** The lens builder runs on a worker and reads
them directly; do not conclude a file is unreachable from an export 403.

**THE LIVE PROP PROBABILITY IS THE ONE THING STILL MISSING, deliberately.**
`build_live_prop_index` keys on `liveModelProbOver`; nothing built so far emits
one, so the `sport != "mlb"` gate stays shut BY DESIGN. The ladder above is the
PREGAME distribution (`P(final >= line)` from tip-off); a live prop needs
`P(final >= line | current, minutes played)` — the REMAINDER's distribution over
the minutes left. Scaling the full-game shape (mean by `m/min_mean`, sd by
`sqrt(m/min_mean)`) is standard and UNMEASURED HERE. Grade it and
`prob_std_err(p, simCount)` applies honestly at n=100.

**NO GAME-LEVEL TOTAL DISTRIBUTION EXISTS in the sim `[2026-08-21, checked]`** —
`sim.quarters` is `[]`, `sim.players_summary` is bare counts. So the per-player
ladders do NOT unblock live totals; that still needs the OddsAPI historical
backfill and a grade.

**WNBA LIVE GAME-LINE PRICING, state as of `[2026-08-21 03:2xZ]`.** Every gate
is individually cleared and the end-to-end reading is STILL OWED:
- capture cadence 3,676s -> **261s** (live-tick reuse bound, `d68f343a`)
- analytic interval applied: rows carry `prob_std_err 0.054`,
  `std_err_basis analytic_calibration`; `sim_count_unusable` gone board-wide
- spreads price at their own line; totals refuse as
  `analytic_estimator_never_backtested_for_this_market`
- h2h now stamps `market_fair_prob_over` (`a5e0b462`)
- **`rows_live_gameline_priceable` has NEVER been observed above 0.** Do not
  report this chain as working until that reading exists.

**READ THE LENS WITH THE INSTRUMENT, NOT BY INFERENCE `[2026-08-21]`.**
`GET /api/ops/live-lens/snapshot-index?sport=wnba` reads the snapshot through
the same keyvalue-aware reader the join uses and reports the join's verdict per
game. Nothing else can: `/api/ops/artifacts/export` is a DISK read and the
snapshot is keyvalue-routed (returns empty), and `/wnba/api/live-lens` may
rebuild from a published artifact rather than return stored bytes. **The
file is per sport** `[verified 2026-09-28, web 4b5ebc0a]`: `path` is the
GAME-LINE join's file, resolved through
`board_enrichment._LIVE_GAMELINE_SNAPSHOT_PATHS` (`nfl` ->
`nfl_live_resim.json`). `prop_path` is the PROP join's file
(`<sport>_live_lens.json`), and `prop_index` is built from it. The two paths
are equal for every sport but NFL. Before this it read the lens for both, so
for NFL it measured a file the game-line join never reads. Four
hypotheses about that pipeline were eliminated by measuring adjacent things and
ALL FOUR WERE WRONG. `PULL_LIVE_LENS_SNAPSHOT ok=True written=0` is EXPECTED
output for a keyvalue path, not a failure.

**Historical WNBA market totals: retained data has none, OddsAPI does
`[2026-08-21, measured]`.** `book_quotes` for `2026-08-19/17/14/10` are ABSENT
via export while today's returns 14.8MB (date-tokened keyvalue paths carry a
TTL); the local mirror has 0 files. So `#481` was right that refitting totals
needs historical lines — but its "unavailable here" is WRONG.
`scripts/backfill_mlb_historical_odds.py` already pulls OddsAPI's historical
endpoints (`/v4/historical/.../events` 1 credit, `/odds` 10 credits per
market-region) and the same exist for `basketball_wnba`. Totals is therefore
"refused until graded", not "refused forever".

**Unmeasured**: whether the ESPN fetch keeps succeeding on future natural
cycles (one verified data point exists, the pattern isn't established
yet).
Full write-up: `docs/ai_context/basketball_sim_engine_reference.md`,
`.syndicate/log/2026-08-19.md`, `.syndicate/log/2026-08-20.md`.

## [wnba-cards-fallback-recursion] `_artifact_bundle` RE-ENTERED ITSELF 247 FRAMES DEEP AND REPORTED NOTHING — FIXED `[2026-09-03, lane wnba-cards-fallback-recursion, no deploy needed]`

`_artifact_bundle` called `_games_from_live_state_fallback`, which called it
straight back; neither is memoised. **Trigger is an EMPTY artifact, not a date:**
no `game_cards_<today>.csv` -> 247 calls / depth 247 / 2 RecursionErrors; ONE row
-> depth 1 and the fallback never runs (back-control confirmed). Disabled on
Render WEB by `_render_web_dyno()` -- but NOT on the workers, where it runs on every no-game day and reads today's frozen `live_state` key (corrected 2026-09-10, lane `wnba-chip-frozen-trace`).

Fixed with `_artifact_bundle(..., allow_fallback: bool = True)`; the fallback's
call back in passes `False`. Depth **247 -> 1**, and the failure is now NAMED
(`LIVE_STATE_FALLBACK_FAILED`) instead of swallowed by `except Exception`.
**The cost was never the point (~5.7s); the SILENCE was** — "no cards today" and
"the stack blew" were the same observable, which is how it survived unnoticed.

## [nba-model-skill-2025-26] THE NBA MODEL IS LESS ACCURATE THAN THE PLAYER'S OWN AVERAGE, AND THE REASONS ARE MEASURED — as-of 2025-26 backtest + diagnosis `[verified 2026-10-03, lane nba-lines-props-backtest, NO BOARD/ENGINE CHANGE]`

**Directive:** every line is its own decision; no NBA market is withheld (user 2026-10-02). The earlier
"MEAN_ONLY on every NBA market" gate in this section was WITHDRAWN on 2026-10-03.

- **What is served (code, traced).**
  - The Layer-2 board has no NBA projection source (`board_enrichment._attach_projections_by_sport` :1871).
  - The NBA cards / market board show: game margin/total = the sum of q1..q4 smart-sim means through fixed
    logistics (`cards._margin_win_prob` 6.5 / 7.5 / 10.5); prop picks = `props_edges.model_prob` (no
    calibration file exists, so pts/pra are shrunk and ast/reb/pr/pa/ra are book-blended); market board =
    raw Normal(`mean_*`, `sd_*`).
- **Accuracy readings** (`scripts/backtest_nba_lines_props.py`; pre-tip COMMITTED artifacts from upstream
  NBA-Betting + Syndicate origin/main; stats.nba/ESPN actuals):
  - Smart-sim props are worse than the player's own as-of average in 9/11 markets (8,434 regular-season
    player-games / 428 games, e.g. pts dMAE +0.636 [+0.535, +0.739]).
  - Raw game margin/total are worse than the line (+1.90 / +3.27 MAE, 524 games). The shipped market anchor
    ties the line.
- **Why** (`--diagnose`; fit before 2026-03-01, scored on 403 later games incl. playoffs):
  - **Minutes:** sim minutes bias −3.67, MAE 6.64 vs 5.27 for last-5.
  - **Per-minute rates:** the sim's rates are worse than the player's own; WNBA rate-shrink weights transfer
    as-is.
  - **Distribution width:** the served sd is too narrow; IQR(z)/1.349 is pts 1.52, reb 1.44, ast 1.39,
    pra 1.85.
  - The served probability's loss is almost all reliability (pts REL 0.037), which is fixable.
  - Game lines: the fitted model weight vs the line is 0.00 (margin) / 0.05 (total), so the raw sim carries
    no out-of-sample information beyond the line.
- **Out-of-sample fix:** mean rate-shrink / blend toward the player's own average, plus an NBA-fit sd scale.
  - At a book-like line it beats the player's own-average distribution in every prop market (pts −0.0080
    [−0.0098, −0.0062]).
  - Versus the de-vigged book it is **UNMEASURED**: 8 smart-sim games have two-sided prop prices; the OddsAPI
    backfill is owed.
- **Data facts:**
  - The upstream 2026 playoff `props_predictions` carry ESPN player ids.
  - The upstream consensus `game_odds` spread/total prices are unreliable: 502 of 1,281 rows are unpriced, and
    some pair alt-line prices with a main point.
  - The repo `.env` `ODDS_API_KEY` is DEACTIVATED (401, 2026-10-03).
- Full tables: `.syndicate/findings_2026-10-02_nba_lines_props_backtest.md`.
- **Live reading 2 `[verified 2026-10-05 01:35Z, lane nba-prop-calibration; deploys.md 2026-10-05 01:16:23Z]`:** re-simulated 10-04/10-05 sims carry the calibration (factor_sha 82ba04dd2dbd41f5, sim_is_stale False). props_predictions_2026-10-05 serves Embiid mean_pts 24.87 / sd 8.86 (was 21.08 / 6.91).
- **LADDER DEFECT -- FIXED `[verified in production 2026-10-05 16:12Z, lane nba-prop-calibration, 3493715f; deploys.md 14:23:15Z + 16:12Z]`:** Layer 2 (`nba_projections.py`) serves the sim LADDER. The old round_half_up shift was a no-op below half a unit (threes lagged on 125/169 rows). The mean-preserving scale + shift, with TRANSFORM_VERSION 2 in the stamp (old sims re-simulate), gives ladder mean == calibrated mean on 1,477/1,477 rows of 6 production sims. NOT done: scoring the ladder path out of sample (historical sims have no ladders).**
- **VS THE DE-VIGGED BOOK `[measured 2026-10-05, a032251a; 249,884 test lines / 400 games, OddsAPI backfill]`:** the calibrated NBA prop probability LOSES to the book in all 10 markets (pooled dBrier +0.0234 [+0.0204, +0.0268]; +EV ROI −6.5% [−8.4, −4.7]). The OOS book-blend weight is ~0.05 and still ties the book: the model carries no measurable information beyond the line. Per line, the honest probability is ~the book's.
- **BOOK BLEND SERVING `[verified 2026-10-05 ~19:55Z, e0a3e383]`:** NBA-only blend toward the de-vigged book is on main (8ba08f59, 4c62f7e0) and loaded by fleet web + refresh-worker (both started after the 19:16:35Z ff to 22a68f03), and ON since 2026-10-05 20:03:24Z: the user placed `nba_prop_book_blend.json` in the fleet NBA processed root (fleet-code probe 20:03:43Z: weights 'ok', pts -> 0.5 applied, reb w 0.10 applied). Served reading OWED (0 NBA prop rows served at 19:05Z). Delete the file or set enabled false to turn it off without a restart; SYNDICATE_NBA_PROP_BOOK_BLEND=0 is the kill switch.
- **NBA GAME LINES `[verified 2026-10-05 ~23:30Z, e0a3e383]`:** Layer 2 prices NBA game lines from the raw smart-sim histogram; served preseason edges +10-15 pts are model error (sim ML 7-14 pts off fair on 10-05/06; raw sim OOS weight vs the line 0.00 margin / 0.05 total in 2025-26). Per-line book blend with phase keying (9d60ef66, f16991cb) is SERVING since 23:46:45Z: at 23:57:51Z every priced NBA game row served the de-vigged fair (w 0, season_phase preseason), raw sim p stamped. Games with no sim (MIN@MIL 10-05) carry no projection at all.
- **NBA 2026-27 HISTORY `[verified 2026-10-06, e0a3e383]`:** nothing on the fleet wrote any 2026-27 NBA history (player_logs ended 2026-04-12 and the props gate trusted it once it existed; boxscores_history = 2026 playoffs; no rotation history; no recon after 2026-06-13). Lane nba-season-phase (faa5f804, 46daccca) adds a throttled 2026-27 regular-season player_logs refresh in the props refresh plus season-phase guards; live on the next fleet ff, effective from the 2026-10-20 opener. NBA recon is still not written.
- **NBA RECON `[verified 2026-10-06, e0a3e383]`:** no NBA recon was written after 2026-06-13 (no producer; WNBA's runs in the refresh-worker), and the props bias join keyed on player_id, which matches nothing in the current id space (predictions stats.nba ids, recon ESPN ids; fleet 10-04: 0 pairs old reader, 34 new). Fixed on main 1213254f (league-parameterised recon builder + throttled refresh from the NBA props gate + id-overlap-aware join); ON THE FLEET since the 19:06:52Z ff to 2de13feb (deploys.md 50c0a9c7); first write 19:40:24Z: recon for 10-03/04/05 (1/2/5 games, 31/69/163 rows), real finals (deploys.md 737ec8fb). Bias pairs on a regular-season date owed after 2026-10-20.
- **Fix built, wired AND ENABLED ON THE FLEET `[verified 2026-10-04 17:40Z, lane nba-prop-calibration, fbbaba76/00876a04, deploys.md]`:** ON by FILE SWITCH (`"enabled": true` in `nba_prop_calibration.json`; env 0/off = kill switch). Before a player's 3rd current-season game it uses his PREVIOUS season (`player_logs.csv`) with `prior_season` constants. Reading 1 MET; the next production sim is owed. `nba_prop_calibration.py` (rate shrink -> season-average blend -> sd/ladder scale; flag `SYNDICATE_NBA_PROP_CALIBRATION`, OFF). Out of sample it beats the served sim AND the player's own average in all 11 prop markets (MAE and Brier, CIs < 0). Called from basketball_props_smart_sim.py's vendor-call wrapper (7f920a60); the factor file is in the fleet's NBA processed root. Production constants: w (rate shrink): pts 0.10, reb 0.15, ast 0.15, threes 0.0, stl 0.0, blk 0.35, tov 0.0; blend (weight on the shrunk mean): pts 0.45, reb 0.40, ast 0.50, threes 0.65, stl 1.0, blk 1.0, tov 0.55; sd_scale: pts 1.25, reb 1.25, ast 1.25, threes 1.00, stl 1.05, blk 1.25, tov 1.05, pra 1.50.
- **THE PROJECTION DOES NOT OVER-FOLLOW RECENT FORM; ITS GAP TO THE LINE IS ~60% NOISE** `[verified 2026-11-28, fleet cheat sheets 10-15..11-27 (2,636 fit / 2,181 holdout rows), lane sim-form-regression, todo #868]`
  - Model: the actual against the sheet projection `p`, the line `l` and the player's L10 mean, all relative to the line.
  - Holding `p` and `l`, form's coefficient is +0.15 [-0.02, +0.31] in the fit window and -0.07 [-0.43, +0.32] in the holdout.
  - The line's coefficient is +0.54 / +0.59, so the actual lands about 60% of the way back to the line.
  - Per market it is about 1 for points (0.97 / 1.13), P+R and rebounds: no information beyond the line.
  - Holdout mean error is +8.1% [+5.0, +11.2] of the line, and the lines show the same offset.
  - Do not build a form shrink. Findings: `.syndicate/findings_2026-11-28_sim_form_regression.md`.
  - **A line anchor on the mean FAILED its pre-registered bar** `[verified 2026-11-28 afternoon, same rows]`. The fit
    gave g 0.49 [0.40, 0.61] (the median, LAD).
    - It flattens section 8's table: 0.7-1.0 goes -16.1% -> -7.9%.
    - It worsens the form-ranked table beyond noise: +3.5 pts [+0.6, +5.7].
    - It is not on main; the code is kept at `refs/keep/prop-line-anchor-868`.

## [nba-layer2-projections] NBA LINES CARRY THE MODEL ON LAYER 2 -- game lines LIVE and VERIFIED; props wired but no NBA prop quote exists yet `[2026-10-04, lane nba-layer2-projections, 92f86f64, fleet restart 05:38:39Z]`

- **Game lines, served 05:45:56Z:** `per_sport_ingest.nba.enrichment.projections` supported:true, 13/13 game rows projected, 13 with probability, 13 with edge. Before (05:07:32Z): supported:false, "no projection source wired for nba".
- **Sources (fleet, measured):**
  - Game lines come from `smart_sim_<d>_<H>_<A>.json` `score.dist`: 500 draws, `margin_frame: home_minus_away`, segments full/regulation/h1/h2/q1-q4. NBA `cards_sim_detail` has NO `score_dist` and `game_cards` has no p_* columns.
  - Props come from `cards_sim_detail` `prop_ladders`. `props_predictions.mean_*` == `<stat>_mean` == ladder mean (72/72, 10-04), so `props_recommendations` is only a copy of those means, and it is not written on a no-prop day.
- **Policy:** every NBA line is priced, including the moneyline edge (WNBA withholds it). Refusals are per line only, and counted under `unprojected_by_reason`. `prop_coverage.edge_sign_by_side` is the one-sided-pile check.
- **NBA player props are now REQUESTED** (`refresh_odds_sources._NBA_DEFAULT_MARKETS`; the 06:02:17Z run passed all 13 player_* markets). Before, `_effective_markets` sent game + half lines only, so no NBA prop quote could ever reach the board.
- **Books posted 0 NBA props** for the 10-04/10-05 preseason dates, so served prop rows are 0. That held even ON GAME DAY: the 10-04 fetch at 19:32Z, 8 books, 428 game rows. Owed: the first slate with NBA prop quotes (opening night ~10-20).
- **NBA is swept on its own day `[2026-10-04 19:24Z, lane nba-day-of-sweep-ownership]`.** live-odds-worker's `SYNDICATE_ACTIVE_SPORTS` now includes nba, with `SYNDICATE_PREGAME_SWEEP_INTERVAL_SECONDS_NBA=1800`. Set in `~/syndicate-prod/render_env/live-odds-worker.json` AND, since 2026-10-05 14:26Z, pinned for live-odds-worker only in `local_production.env` via `LIVE_ODDS_WORKER__` role-scoped keys (a2c15254), so an `import-render-env` no longer undoes it. Before this, only refresh-worker's overnight next-day run fetched NBA.
- **Live cost, measured 10-04 (2 games):** ~14 NBA fetches/h live, ~300 credits/h (~10 credits per event per fetch, no props). Pregame was 20 credits over ~3.7 h; the post-game tail was free. Projected (unmeasured), 10-game regular-season night: ~9-10k credits game lines only, up to ~20k with live props.
- **Prop calibration reaches the sims.** The fleet has the stale-sim rule (468b8620, via ff 4345ba0d). The 10-05 sims were re-simulated with `nba_prop_calibration.factor_sha` 82ba04dd2dbd41f5 (prior-season fallback); Embiid pts 21.08 -> 24.87, sd 6.91 -> 8.86. Switch: env flag unset on both workers, the factor file decides.
- **Edge shape to watch:** totals 5/5 favoured the OVER on 10-04 (2 games). The sim's prop means run low (minutes bias; Markkanen 9.8 pts on 10-04), which predicts an UNDER pile on props.
- **Quarter/half rows are served at the market's price (w = 0), and that is now MEASURED** `[2026-11-16 7:06 PM CST, todo #818, lane nba-segment-grade, grader blob d43e9de2d4d7]`.
  - The fleet's `nba_game_book_blend.json` has no period keys, so every period row takes `default` 0.
  - Pre-registered grade, 192 regular-season games, tips 10-21 .. 11-15: the RAW sim LOSES to the de-vigged consensus in totals (+0.0127 Brier), spreads (+0.0044) and h2h (+0.0054), every CI above 0.
  - No family earns a weight (G2 TEST).
  - The file's provenance line still says "unmeasured"; rewriting it is a fleet data edit and the user's call.
  - Re-grade: Mon 12-07 1:00 PM CST (task `nba-segment-regrade-818`).
  - Evidence: `findings_2026-11-16_nba_segment_skill.md` RESULTS.
- **The pregame `score.dist` `h2` carries NO overtime (todo #820, measured 2026-11-16 7:4x PM CST).**
  - Measured on 197 fleet NBA sims (10-20 .. 11-15): mean(h2) == mean(q3) + mean(q4) to 1e-14; OT dropped in 176.
  - Books, `segment_actuals` and `bet_status_wnba` all settle h2 WITH OT. The WNBA shares the producer.
  - Fix on main 123c0aee2, DEFAULT OFF, NOT on the fleet: `SYNDICATE_NBA_SIM_H2_INCLUDES_OT` / `SYNDICATE_WNBA_SIM_H2_INCLUDES_OT`.
    A file stamped `score.dist.h2_includes_ot: true` has OT in h2; an unstamped file does not.
  - A flip reaches only sims built after it. Existing sims are reused as they are, and tipped games are frozen.
  - The sims tie after regulation in 2.0% of draws (411 of 20,100); real games went to OT 5.7% of the time (11 of 192).
  - Evidence: `findings_2026-11-16_nba_pregame_h2_ot.md`.

## [wnba-props-model-skill] WNBA PROPS: NO MARKET BEATS THE BOOK; ALL FOUR ESTIMATORS (AVAILABILITY, RATE SHRINK, SHAPE, DISPERSION) + INJURY EXCLUSIONS ARE LIVE ON THE FLEET `[verified 2026-10-05, lanes wnba-lines-props-backtest / basketball-injury-exclusion-reinclusion / wnba-book-information / wnba-sim-availability / wnba-sim-rate-shrink / wnba-minutes-redistribution]`

- **INJURY FEED = DAILY SNAPSHOTS; BASELINE PROPS NEVER READ IT** `[verified 2026-10-06 on the fleet, lane wnba-props-out-player-leak]`: `<sport>_source/data/raw/injuries.csv` holds one full injury-report snapshot per date (WNBA 49-51 rows/day, NBA 59-89); a returned player DROPS OFF the next snapshot (Jewell Loyd, Stephanie Talbot: on 10-05, absent 10-06), so a "latest row per player" rule keeps calling her OUT. Until 0de8a9d5 the baseline props path (predictions -> edges -> recommendations -> board) had no injury check: the 10-07 edges carried 39 lines for Allisha Gray (OUT), with a top play. 0de8a9d5 (refusal at export_props_edges_local, latest-snapshot rule) is LIVE on the fleet (a98c4557) and VERIFIED on the 10-07 WNBA build: 24/1770 lines refused, all Gray; Gray 0 in every props artifact; Loyd/Talbot priced (deploys.md 20:21:53Z). Layer 2 (book-quote rows) gates OUT players too since the 12:09 CDT 10-07 refresh-worker restart (f9adcdd8 + a4281cc8, lane layer2-out-gate-reach): first post-restart build 13:51 CDT counted rows_player_out_on_feed 4 (wnba) and served no Allisha Gray row (deploys.md 18:51:32Z). WNBA `league_status_<D>.csv` is WNBA-only since fc6ecc96 (fleet 2026-10-06 19:58 CDT): roster from the season's player_logs, WNBA slate (league_id 10), latest-snapshot injuries; verified on the fleet: league_status_2026-10-09 (pipeline-built) and the regenerated 10-07/10-08 have 0 non-WNBA tricodes (the 09-30..10-08 NBA-roster originals are in ~/syndicate-quarantine). Every vendored WNBA ScoreboardV2 call passes league_id (feb4258a). All of it is upstream in mostgood1/WNBA-Betting (#10, #11, #12, #13 merged 2026-10-07), so a vendor re-pull keeps it.
- **SNAPSHOT RULE NOW ON ALL FOUR SURFACES; NBA-AS-WNBA SLATE CLOSED** `[verified 2026-10-07 on the fleet, lane wnba-slate-and-out-props]`: SmartSim's raw-feed block reads the latest snapshot on or before the date (e3f2c3c0, fleet ff 2026-10-06 21:18:20Z; partial-snapshot guard: <50% of previous rows -> previous snapshot, prints INJURY_SNAPSHOT_PARTIAL); the 10-07 re-sim put Loyd (32.1 min) and Talbot (19.6) back in the LVA pool. Board: `board_enrichment._flag_out_player_props` (e0bf8abe) stamps `player_availability` on NBA/WNBA prop rows whose player is confirmed OUT (basketball_props_availability rule), Layer 1 keeps the row; `layer2_board.select_shortlist` has a gate (f9adcdd8) serving `rows_player_out_on_feed`, but it was UNREACHABLE in production: build_layer2_rows copies a fixed field list and dropped `player_availability` (measured 2026-10-07: Layer 1 flagged 9 Allisha Gray rows per WNBA build from 14:55Z, served counter 0 on a post-flag build; she was unseated only by earlier rules). Fix a4281cc8 (carry the field) LIVE since the 17:09:41Z 10-07 restart: the first Layer 2 build after it served rows_player_out_on_feed=4 (wnba), Allisha Gray seated 0 (lane layer2-out-gate-reach, closed). Vendor WNBA predict-date asks ScoreboardV2 for league_id '10' and gates the slate to WNBA-vs-WNBA (dfb193bb, live): NBA preseason games had filled predictions_2026-10-05/06/08 with a constant output (inert downstream, 0 picks); post-fix, a no-WNBA date writes nothing (10-08: 6 runs 05:04Z-14:11Z 10-07 log `No games found`, no file) and 10-09 is 2 WNBA rows. Upstream mostgood1/WNBA-Betting carries it (#9, bdbe7dca), so a vendor re-pull keeps it. Boot: bootstrap_data_root's boot WNBA refresh uses <data_root>/wnba_source, and refresh_odds_sources + refresh_wnba_oddsapi_props refuse a vendor/ source root when SYNDICATE_DATA_ROOT is set (d5f8acca; boot 2026-10-04 19:24Z fired the refresh, vendor/ gained 0 files).

- **Production, verified:** SmartSim injury exclusions reach the pool. Fixes `ff4ca730` (re-admit only on a truthy
  `playing_today`) + `500a5643` (re-key each excluded name to the single team props_df places it on). Fleet reading 2,
  2026-10-04 16:51Z: 0/44 OUT-listed players in the 10-04 pools (deploys.md). Per-game sim files are skip-if-exists,
  so a fix to sim inputs reaches an already-simmed date only through a scoped re-sim (`--wnba-only-matchups`).
- **Skill, measured as-of over 2026:** no WNBA pregame market beats the de-vigged book; the 08-31 ML "edge" is
  overturned (`findings_2026-10-02_wnba_lines_props_backtest.md`). When book and model disagree on props the book is
  right (points slope 0.94 full season).
- **Ceilings measured 2026-10-04:** perfect injury information barely moves props at the book line (points Brier
  -0.0020 [-0.0059,+0.0020]; only threes significant). The book's minutes edge is rotation/role, not availability.
  The full minutes re-share fixes the sim's top-heavy minutes but makes props worse (PRA +0.0073/+0.0088); the
  bench-only variant is inert. Lane closed, module OFF and never hooked.
- **Live on the fleet since 2026-10-05 01:54:22Z (FILE SWITCH, no restart):** availability (`wnba_sim_availability.json`,
  K=1) and rate shrink (`wnba_sim_rate_shrink.json`, fitted w; ladder shift fixed bfa92d5f). Env unset -> the JSON's
  `"enabled": true` decides; env `0` is a kill switch. Verified on the 10-07 production sims (switch=file).
- **Name-key leak fixed 2026-10-05 (1111942f, fleet ff 14:15:34Z):** excluded players whose names carry an apostrophe or
  period were never removed from the pool (the vendored filter strips punctuation; the exclusion keys keep it) --
  injury and availability exclusions, WNBA and NBA. After the fix + a scoped re-sim: 0 same-team excluded players in the
  10-07 pools (was 2: Ny'Ceara Pryor 22.9 min, Ta'Niya Latson 6.7).
- **Injury feed read as DAILY SNAPSHOTS since e3f2c3c0 (2026-10-06, lane wnba-slate-and-out-props):** a player who
  drops off the report is no longer excluded (was: latest row within 30 days). 10-07: Loyd, Talbot back in LVA's pool.
  NBA (read 2026-10-05): filter stage verified on production data (ATL 10-05 roster: old handoff drops none, new
  drops N'Faly Dante); no NBA sim yet has had a punctuated exclusion that would otherwise make the pool.
- **Live since 2026-10-05 19:08:40Z (FILE SWITCH):** prop shape (`wnba_prop_shape.json`, reb/ast/threes NB at league
  dispersion) and dispersion (`wnba_prop_dispersion.json`, k on pts + 4 combos ONLY -- reb/ast/threes deliberately left
  out so the NB is not widened twice). Verified on the rebuilt 10-07 sims: shape 3 ladders/player, dispersion 5.
  `SYNDICATE_WNBA_SIM_MINUTES_REDISTRIBUTION` is refuted (lane closed), never hooked.
- **First real games with all four on:** 2026-10-07 (ATL-NYL 23:30Z, GSV-LVA 01:30Z 10-08). Not yet graded.
- **Availability rule fixed 2026-10-08 (7c69cb85, fleet ff 13:37:54Z):** (1) playoff box rows are written under ESPN
  codes (GS/LV/NY) -- the rule now folds them (0a3946ef); before, a team's "last game" stayed its regular-season
  finale; (2) a player whose missed games the injury report explains and who has left it is re-admitted. Graded
  10-07: the rule as served excluded 3 players who played (Fauthoux 31 min, Evans 18, Gueye 13); with both fixes,
  0 rule-attributable (Evans stays out only because the FEED listed her OUT through 10-07).
- **First graded slate (10-07, all four estimators, pre-registered b3f825a3):** 162 rows, served-book Brier +0.0161,
  player-clustered 95% CI [-0.0142, +0.0466] -- indistinguishable from the book on 2 games; rebounds and RA beat it.
- **Grading needs a pre-tip snapshot:** production overwrites `oddsapi_player_props_<D>.csv` after the slate (10-04's is
  header-only by 10-05), so served-vs-book grading must copy the capture before tip. Done for 10-07 by
  `C:/tmp/wnba_bt/watch_grade_1007.py`; grader `scripts/grade_wnba_served_props.py` (pre-registered b3f825a3).

## [basketball-native-live-state] SYNDICATE OWNS BASKETBALL PLAY-BY-PLAY: typed LiveGameState + the rotation-stints producer (P2) -- built, backfilled on the fleet, the vendored stints step removed `[2026-10-09, lane basketball-native-live-state, d3e4e9ad / 2bf917ce, fleet ff NO restart]`

- **Code:** `syndicate/features/shared/basketball_pbp.py` (ESPN fetch, typed events, league rules, period-start lineup inference, stints) and `basketball_live_state.py` (typed `LiveGameState`, plain-file capture under `<league>_source/data/processed/live_state/<date>/`). `scripts/build_basketball_rotation_stints.py` is the producer, `verify_basketball_rotation_stints.py` grades it, `capture_basketball_live_state.py` captures live games. **No `vendor.` import** (a test asserts it).
- **Source:** ESPN summary only, for all three leagues. The NBA CDN is not needed. ESPN never logs a substitution made BETWEEN periods: period-start fives are INFERRED from who acts first in each period.
- **The "no producer" claim was stale:** the vendored CLI step `update-rotations-espn-history` fed `rotation_stints_history` once a day (17 KB NBA / 1,592 WNBA rows on 10-09). It was removed from both props refreshes (live on the fleet since the 18:56Z ff). Its two sibling outputs, `pair_minutes_history` and `play_context_history` (read by the still-vendored `build-lineup-teammate-effects`), are now produced natively in the same schemas.
- **Measured on the fleet** (deploys.md 2026-10-09 18:56:24Z): WNBA 2026 scores 364/364, minutes within 1 of box 99.93%. NBA 2025-26 + 2026-27 preseason scores 1,412/1,420 (the misses are ESPN-log gaps plus the All-Star exhibition), minutes 99.85%. Reachability: the sim's history path applies with the table and refuses without it.
- **Score:** `LiveGameState` takes ESPN's header score and keeps the play sum as `pbp_score`. Stint points always come from the log.
- **Phases:** every row carries `season_type` (preseason / regular / play-in / playoffs), with one table per (season, phase). The sim's NBA reader filters by phase; **the WNBA reader does not**, so its 28-day window mixes the regular season and playoffs at the turn. That is a consumer gap for P3/P5, not a producer one.
- **NCAAB 2025-26** (deploys.md 2026-10-09 20:34:28Z): scores 6,258/6,275 exact; minutes 97.94% overall, 98.43% D-I v D-I, 94.46% when a side is non-D-I (ESPN logs those players thinly). 43 games without pbp. Conference tournaments are ESPN type 2, so they sit in `regular`.
- **Scheduled job LOADED** (fleet VM restart + up, 2026-10-09 ~20:21Z) and ran incrementally.
- **Pregame name map (45e03ae2, fleet 2026-10-10 14:25Z):** before it, a PREGAME sim's ESPN name->id map was EMPTY, so the history path could never apply pregame. The 10-09 postgame-only reachability reading was retracted. It now falls back to the native player checks. Pregame reachability is MET on WNBA (NYL: 13 mapped, 152 lineups, applied). NBA preseason slates admit no history BY DESIGN (nba-season-phase).
- **Live capture MET** (2026-10-09): MEM@CHI 215 in-play ticks, final = official; two WNBA playoff games, one through OT. Live caveats: 3/604 ticks had a transient 4-man five (ESPN posts half a substitution first; the next tick heals), and one 1 s clock correction.
- **NBA PREGAME LINEUP POOLS `[verified 2026-10-12 by as-of replay, lane nba-pregame-lineup-pools, 63e802bb]`:** production 0% now is the nba-season-phase guard BY DESIGN (24/24 sides 10-09..10-12 die at `no_recent_history`/`team_not_in_history` before any name map; pregame always takes the history path, `fallback_reason=missing_game_id`). The REGULAR-season path works today: `scripts/replay_nba_pregame_lineup_pools.py` (production export, roster_mode pregame = production's, ESPN box stripped, history < D) over 2025-26, 9 dates / 84 games: 119/168 sides applied, 119/119 reached the engine, 68/84 games with a pool; from the 3rd regular slate 118/140. Refusals are named guards only (no_recent_history 26 at season start, rotation_mapping_too_sparse 14, signal-guard conflict 9). Checklist on its corpus (25 games, 3 dates): `call.lineup_pools` 96%. Ramp: 2nd regular slate 0/24, 3rd 15/24. The name map is native-only since 63e802bb (vendored pbp_espn_history reader removed: 0 keys added for players who played, WNBA 0/7,399, NBA 0/31,936; 24/24 sides identical before/after). Pregame passes asof D-1 and the window keeps date < D-1, so D-1's games never enter a pregame pool (applied flips 1/168; nba-lineup-pools' decision).
- **OWED:** the PRODUCTION reading of NBA regular-season lineup pools is owned by todo #696 (lane nba-lineup-pools; scheduled task `nba-lineup-pools-696-reading`, 2026-10-25 15:00Z). Expected from the as-of replay: ~84% of sides applied from the 3rd regular slate, refusals only named guards.

## [nba-live-native-p3] NBA LIVE: native resumed re-sim PRICES the board's live game lines AND props (user decision 2026-10-20 "Display + money on everything"; `SYNDICATE_NBA_LIVE_PRICED=0` turns it off); props cover combos per draw, stl/blk/tov, every posted line +-3; in-play pulls fetch only games in play (3 h window); Kalshi in-play ENTRIES refused by `cd0901bf` regardless; totals-level regular-season gate still NOT PASSED -- the live model is unvalidated `[verified 2026-10-22 on the fleet, lanes nba-live-board / nba-live-prop-coverage / nba-inplay-only-pulls, session 9e18a0e7]`

- **Verified 2026-10-20/22 (deploys.md 2026-10-21 00:02Z, 01:20Z, 2026-10-22 05:0xZ, 14:47Z):** served NBA board live_gamelines + live_projections supported=True; live prop rows with a live projection 106 of 137 (was 45-48; lens prop rows 37 -> 488); in-play pulls 104/104 ok on the 11-game 10-21 slate, 27% fewer game fetches than full pulls; window 4 h -> 3 h live 10-22 9:47 AM CT. Left: players missing from the sim roster get no live projection; double/triple-double (yes/no) unjoined.
- **NBA LIVE PROJ./ACTUAL ON LAYER 2: EVERY LIVE GAME SERVED `[verified 2026-11-10 03:31Z on the fleet, lane nba-live-proj-actuals CLOSED, todos #761/#762]`:** All of the following is loaded:
  - the web read-time refresh from `live/nba_live_lens.json` (`84bb34d26`);
  - the re-sim's stalest-first order with carry <= 900 s, and the totals-only `live_total` (`d6a691168`);
  - `#762` display-only numbers for quarter/half, DD/TD and pulled-market rows;
  - the accent fold (`7d72f8e9d`);
  - name splits (`e2558013c`): the re-sim key is the engine's `normalize_player_name_key`, and the join falls back to a unique canonical key via `live_projection_join._resolve_player`, counted as `player_alias=`.
  - **11-09 slate, served board:** 95.3-100% of live NBA prop rows carried both numbers per 6-min poll. Misses are players who have not entered: the lens carries only players who have played, and they clear within 1-3 polls. Alias-only rows: 203 of 204.
  - **Open, NOT this subject's fix:** name-split players (Herb Jones, Paul Reed Jr, Carlton Carrington) are display-only. They have no `sim_projection` / `model_edge_pct` / side / headshot / history, because the board's other name joins are exact or casefold (`basketball_market_board._canonical_player_key`).
    - **FIXED ON MAIN `c468657e5`, NOT LOADED `[2026-11-10, lane nba-prop-engine-name-join, todo #775]`:** the NBA prop join resolves the book name to the engine's once (`engine_player_name`, exact first, unique engine key, ambiguity refuses). Fleet replay: +57..+239 edged rows per slate, 0 other rows changed. It also gives those players' live rows the pregame `market_fair_prob_over` the live edge needs.
  - Findings `findings_2026-11-04_nba_live_proj_actuals.md`; deploys.md 2026-11-10 03:31:01Z.

- **Built** (on main, off by default):
  - `syndicate/features/nba/live_resim.py`: resumes P1's engine (production's `_engine_for_league_local("nba")`, #473 no-stack) from P2's LiveGameState on the persisted pregame inputs;
  - named refusals, including `on_floor_incomplete` and `pbp_score_mismatch` (a header up to 3 ahead of the log resumes from the log);
  - histograms and live props;
  - a loop writing `live/nba_live_resim.json`, run only if `SYNDICATE_NBA_LIVE_RESIM` is set. **ON on the fleet since 2026-10-13 14:08Z** (`local_production.env`, + `_SIMS=100`); it survived another lane's 02:30Z down/up. First slate (5 preseason games): 309/311 game-ticks resimmed (2 `regulation_over`), max 66.3 s / 13,335 B, 0 TICK_ERROR, 0 anchored KEYVALUE_WRITE_REJECTED; page `native_resim.merged` = live games (deploys.md 2026-10-14 05:05Z).
- **Persist in production:** `_call_native_engine_local` writes `engine_inputs/<date>/<H>_<A>.pkl` (~65 KB) per newly simulated NBA game. 8/8 games since the 10-10 15:39Z load (deploys.md 2026-10-12 13:35Z). A reused sim has none (`no_pregame_inputs`).
- **Engine-neutral:** parity 5,400/5,400; same-seed e2e A/B 22/22 (deploys.md 2026-10-10 01:13Z). The column memo roughly halves ms/draw.
- **NOT enabled:**
  - nba is not in `_LIVE_GAMELINE_SPORTS` (shadow: nothing priced);
  - the vendored tick import is gone from `syndicate/features/nba` (the ported `nba/live_tick` runs, lane nba-live-tick-native);
  - `endgame_foul_*`, `foul_out_in_sim`, `foul_trouble_*`, `fouler_per_minute` and the EXACT-solver terms `solver_bonus_trip_share` / `solver_endgame_pts_per_team` (6f092c74) are default off; all parity 5,400/5,400. Joint Phase 2 re-fit with basketball-scenario-calibration: #3k bias +0.11, #3l PF/FTA CONFIRMED, PK2 at re-measured s'/Δ' bias +0.08 (provisional Phase 2 #3 config); full FIT pending.
- **Native vs pregame_rate on totals, preseason with #473 (n=16-18):** WORSE (+2.6 / +2.5 / +1.7 MAE at end Q1 / Q2 / Q3).
- **Regular-season gate:** production config (§9) NOT PASSED. Phase 2 FIT re-gate (§12) NOT PASSED by rule (level fixed). **THE VALID READ (§13, 2026-10-16) FAILED:** G3 FINAL−PROD pooled Q1-Q3 total −0.10 [−0.32, +0.13] n.s.; margin −0.20 and ML −0.017 better; VALID native vs pregame_rate total worse at end Q1/Q2. Nothing enabled. Postseason (informational): total −0.63 better. `[verified 2026-10-16 00:2xZ]`
- **Baseline:** the vendored replay is worse than `pregame_rate` on margin at end Q1/Q2 and on ML at end Q2 / 5:00 Q4 (n~780). `pregame_rate` ML ties ESPN.
- **Targets:**
  - Regular-season reversion -0.24 / -0.17 / -0.13 / -0.09; postseason not detectable.
  - Pace persistence ~0.
  - Trailer end-game fouling 3-4x in every population.
  - The engine OFF has a flat ~1.0 FTA/min in the last 2:00 vs real 2.4-3.5.
- Detail: `.syndicate/findings_2026-10-09_nba_live_situation_targets.md` §1-§6e.

## [basketball-native-engine] THE BASKETBALL POSSESSION ENGINE IS SYNDICATE'S -- live on the fleet, parity-proven on 5,400 real production calls `[2026-10-09, lane basketball-native-engine, plan P1, fleet 63a58748]`

- **What runs.** Every per-draw call of the NBA/WNBA smart sim goes to `syndicate/features/basketball_engine/` (`engine.py`, `league.py`, `league_engine.py`, `resume.py`). It no longer goes to `vendor/*/sim/events.py`. `basketball_props_smart_sim._engine_for_league_local(code)` returns a `LeagueEngine`:
  - the vendored module switches are attributes under their vendored names, and assigning one swaps in `dataclasses.replace(LeagueParams)`;
  - the lineup sampler (`_sample_lineup_local`) is a parameter.
  The vendored import route, the patched `_sample_lineup` global and the flat fallback are DELETED. A broken engine now fails the game by name.
- **Parity (substrate: a copy of the fleet's production data root, 2026-10-09).**
  - 5,400 real engine calls across 27 games (NBA 4 dates, WNBA 7 dates): 0 mismatches on every output leaf and on the RNG state after each call. 5,400/5,400 vendored replays reproduced production's recorded output.
  - End to end, same seed: 8 full sims, 303,204 leaves, 0 differences, re-confirmed on the DEPLOYED checkout. `deploys.md` 2026-10-09 21:29:34Z.
- **Resume API (`GameState`).**
  - Consumed: period, clock, per-period score, possession (first possession only), on-floor five (first possession only), fouled-out players (zero lineup weight).
  - CARRIED, not consumed: team fouls, bonus, player fouls below the limit. Adding those is a P3 mechanism plus a re-fit.
  - Proven: the opening tip is seed-identical to the pregame run. Win probability is monotone in the margin and grows as the clock runs down; 10 up with 2:00 left gives >= 0.97.
  - No production caller until P3.
- **Gate.** `scripts/basketball_engine_input_checklist.py` enumerates `dataclasses.fields()` of EventSimConfig, LeagueParams and GameState, derives consumption by AST, measures population over the recorded corpus, checks the per-draw wiring, and exits 1 on an alarm. Reachability: `tests/test_basketball_engine_parity.py` flips every consumed LeagueParams switch and asserts the output moves.
- **Facts found on the way:**
  - The vendored `simulate_event_level_boxscore` raised NameError on every call in both leagues, so it was never usable. It is not ported; the native one refuses by name.
  - `regulation_team_minutes` is inert in the vendored engines too: assigned, never read. It is pinned by a test.
  - The rebuilt `engine.py` is the source of truth. Do NOT re-run `scripts/port_basketball_engine.py` (it regenerates from vendor and discards native edits).
- **Edits to the engine** go to `syndicate/features/basketball_engine/`. Vendor `events.py` edits are INERT at runtime. After the switch, three native edits landed (18e5eba5 `score_effect_k`, c9971e75 memo + endgame foul + NBA persist, f618efee per-deficit endgame foul). All are default-off, and at close the 5,400-call corpus replay on origin/main c2ce211e was still 0 mismatched, 5,400/5,400 reproducing production `[verified 2026-10-12]`. Lane basketball-native-engine is CLOSED. The engine.py live-mechanism section belongs to nba-native-live-resim; the rest of the package is unclaimed. GATE FOR ANY ENGINE EDIT: `scripts/basketball_engine_parity.py --corpus ~/bn_corpus/corpus` on the fleet (keep ~/bn_corpus).
- **The orchestrator is native too `[verified 2026-10-10 14:4xZ]`.** Lane basketball-native-orchestrator (P6) landed `syndicate/features/basketball_engine/orchestrator/` (984312a8 + 38deec5c). Importing `basketball_props_smart_sim` now loads ZERO `nba_betting`/`wnba_betting` modules (checked in-process), and fleet HEAD 24d7b19c contains both commits. The orchestrator reaches the engine through the MODULE attribute `basketball_props_smart_sim._simulate_pbp_game_boxscore_local` (`orchestrator/hooks.py:173`), so `scripts/record_basketball_engine_corpus.py` can still re-record the parity corpus.
- **The engine checklist over the corpus EXITS 1 (2026-10-09, substrate: copy of the fleet data root, 27 games).** Three PRE-EXISTING unfed inputs, none caused by P1:
  - **NBA team adjustments absent on 0/30 NBA team-sides** (WNBA 24/24). The NBA sim runs with NEUTRAL team quality. This is `#473`, live NOW in preseason: its "zero production impact" note is out of date.
    - **FIXED 2026-10-10 (lane `nba-sim-team-adj-473`, code a31ba2bf, live on the fleet 15:06:05Z, deploys.md 0974846c).** Cause: the NBA season key is the END year (Oct 2026 -> 2027) and the builders needed >= 10 REGULAR-season games of 2027, so the table was empty preseason..~week 3 (WNBA: start year, min_games=1). Starter flags had no NBA producer at all. Now `nba_team_inputs.py`: ratings = prior 2025-26 REGULAR season shrunk toward the mean (beta 0.573, 270 team-seasons) blended with current regular-season games (K=15; no-prior K=10), preseason games never enter; starters = ESPN box starters (P2 player_checks), same phase >= 3 games, else whole prior regular season. Flag `SYNDICATE_NBA_TEAM_INPUTS`, ABSENT = ON.
    - **Feeding it switched on two latent NBA double counts**, so it shipped as ONE config (user option A): no-stack of the team prior on the market-anchored target (coupled to the flag, `_engine_for_league_local`) and data file `nba_sim_total_inputs.json` skip_def_subtraction=true (quarter model subtracted the opponent def with the wrong sign on points-derived ratings). 22 same-seed preseason games OFF / as-built / option A: pub margin MAE 12.09 / 14.63 / 11.95, Brier .273 / .331 / .276, pub total - market +4.82 / +5.20 / +6.77 (skip_def). Regular-season totals reading OWED: todo `#695`.
    - **Post-deploy checklist (deployed code 3691bcd1, live data root copy, NBA 10-09/10-10):** team_adj non-neutral 8/8 team-sides, starter flags 100%, skip_def 4/4. Lineup pools still 0/4 (`no_espn_id_map` 3/4; DAL_HOU maps 10 players then `no_team_rows`) [CORRECTED 2026-10-12, nba-pregame-lineup-pools: those reasons are the TEAMMATE-EFFECTS diag (`lineup_effects`, connected_game.py), not the pools; the pool diag `rotation_minutes` read the preseason guard / team_not_in_history] -- P2's, P2 session archived; open. First production-written sims after 15:06Z: MET 2026-10-12 -- 8/8 NBA games (10-11, 10-12) team_adj applied, starters 16/16 sides, skip_def 8/8, failures 0. #473 CLOSED.
  - Lineup pools: NBA 0/15 games, WNBA 3/12 (no `rotation_stints_history` producer yet; P2) [SUPERSEDED: producer exists (P2); NBA regular-season pools measured 2026-10-12, see the basketball-native-live-state section].
  - Starter flags: NBA 0/517 player rows, WNBA 55/219. The engine falls back to a minutes ranking.
- **First native production sims `[verified 2026-10-12 13:35Z]`:** 8 NBA production sims written after the 2026-10-09 21:29:34Z ff: 10-11 CHA_MIL/CLE_ORL/DEN_CHI/HOU_DAL (05:43Z, 100 draws) and 10-12 ATL_OKC/NYK_MIN/UTA_SAS/WAS_BKN (03:48-03:50Z, 500 draws). Each has 32-36 players, `score.dist.n` == draws, and `market_anchor` + `game_id`. 0 Traceback across the NBA props logs 10-09..10-13, 0 `smart_sim_failures_*.csv` since the ff, `NBA_ENGINE_INPUTS_PERSISTED` 4+4 (P3 persist firing). Fleet HEAD 64909dba contains 63a58748, 984312a8 and b71232fb. WNBA: 0 new sims since the ff (no slate), so no WNBA reading exists. Read 2026-10-12T13:35Z.

## [basketball-native-orchestrator] THE BASKETBALL SMART-SIM ORCHESTRATOR IS SYNDICATE'S; the sim path imports no vendored module -- live on the fleet, parity-proven on 35 real production games `[verified 2026-10-10 15:05Z, lane basketball-native-orchestrator, plan P6, fleet ff 24d7b19c]`

- **What runs.** `basketball_props_smart_sim._call_source_simulate_smart_game_local` calls `syndicate/features/basketball_engine/orchestrator/smart_sim.py:simulate_smart_game(..., orch=OrchestratorEnv)`. That replaces `vendor/*/sim/smart_sim.py`.
  - The 29 helpers Syndicate had replaced are direct calls in `orchestrator/hooks.py`. The bridge's ports read a read-only `view.module_view(orch)`. Nothing is patched.
  - The team-advanced-stats builders are native (`orchestrator/advanced_stats_{boxscores,player_logs}.py`). They are kept verbatim per fork, because the forks differ in algorithm.
  - Deleted: `_import_real_smart_sim_module_local`, `_vendor_smart_sim_code_root_local`, the flat #440 stub (`_simulate_smart_game_local`) and its two helpers.
- **What was vendored and actually executing (beyond the orchestrator loop).**
  - `connected_game` lineup teammate effects APPLIED in production WNBA (e.g. 10-09 LVA, 20 nudges).
  - `boxscores` fetched from ESPN (scoreboard and summary, cached under `<processed>/_espn_cache`).
  - `prob_calibration` read data.
  - Each of these read the VENDORED `config.paths`, which the bridge never pinned. On the fleet it resolved to the same `<league>_source/data` root through `NBA/WNBA_BETTING_DATA_ROOT` (measured on the refresh-worker env, booleans only).
- **Parity (substrate: the fleet's production data root copied to `~/p6/data` 2026-10-09 23:30Z; seed 20261009).**
  - NBA: 22 games over 8 dates. 862,659 leaves.
  - WNBA: 13 games over 8 dates, one of them the leaked NBA SAS@OKC. 265,118 leaves.
  - 0 differences in both. The vendored replay reproduced every recorded digest, and all 34 end-to-end `smart_sim_*.json` were byte-identical.
  - Builders: 24 DataFrame comparisons, 0 differences. NBA `boxscores` and WNBA `player_logs` were empty in both arms, so those paths are unexercised.
  - Re-verified on the DEPLOYED checkout with both arms compared to each other (`deploys.md` 2026-10-10 14:39:11Z).
- **Gate.** `scripts/basketball_orchestrator_input_checklist.py`:
  - enumerates `dataclasses.fields()` of SmartSimConfigLocal, SmartSimConfig, OrchestratorLeague and SmartSimPaths, plus the parameters and the `pregame_context` keys;
  - runs a wiring check (no vendored sim import, no setattr) that is proven to fire on the pre-P6 bridge;
  - PASS on both leagues' corpora.
  Reachability: `tests/test_basketball_orchestrator_reachability.py`, which includes a fresh interpreter that must load 0 vendored modules.
- **The smart-sim DATA checklist (`scripts/basketball_sim_input_checklist.py`) publishes again, Level 0 on the native orchestrator `[verified 2026-10-20 07:09Z, lane basketball-checklist-level0]`.** P6 had broken it (Level 0 called the deleted `_import_real_smart_sim_module_local` -> AttributeError before `--publish`; no basketball report 10-11..10-19). Fix `b8b9f831` (Level 0 = bridge game call imports+calls `orchestrator.simulate_smart_game` by AST, 0 vendored modules loaded, `orchestrator_league(<league>).code == league`, in-run positive control) is on the fleet via d3878d69. Fleet `sim_input_report_2026-10-20.json` (nba+wnba, resolved_root = fleet data root): Level 0 NATIVE ORCHESTRATOR both leagues. Status still `fail` on ONE pre-existing alarm, `UNFED wnba team_advanced_stats.games 0.0%` (as_of pinned 2026-07-08), which is a PRODUCTION reading despite its 'FROM THIS CHECKOUT' text.
- **Editing.** The generated modules match `scripts/port_basketball_orchestrator.py --check` (pinned by a test). A deliberate native edit means deleting that test and saying so in the module header. Do not re-run the port after such an edit.
- **Still vendored on basketball paths, OUTSIDE the sim** (table in the plan's P6 section):
  - ~~the ONNX props models~~ MOVED 2026-10-12: the props path reads `syndicate/features/basketball_engine/props_models/<league>` (byte-identical copies; lane basketball-props-models-native, deploys.md 14:57:13Z / 15:22:12Z). The vendor copies stay only for the vendored WNBA daily-update fallback and `playoff_transition`;
  - the live-lens ticks (P3/P5);
  - the refresh scripts' `python -m <pkg>.cli` steps;
  - the vendored WNBA app's live period totals, not flag-gated;
  - `bootstrap_data_root.py`, which copies the vendored WNBA src onto the data disk.
- **First newly simulated production games: HEALTHY `[verified 2026-10-12 13:35Z]`.** NBA 2026-10-11: 4 games written 05:43Z on fleet 64909dba (which contains 24d7b19c). Players 33-36 each, score block present, no stub key, no failures file. This is a HEALTH reading: #473 (NBA team inputs, default ON) rides through P6's hooks, so NBA outputs differ from vendored by design. No WNBA game has been simulated since the switch (season over).

- **PREGAME TEAMMATE EFFECTS ARE OFF IN PRODUCTION `[verified 2026-10-12, lane basketball-pregame-teammate-effects, e79c6ece]`:** `connected_game._apply_lineup_teammate_effects_to_priors` applied on 0/60 NBA sides (all fleet sims 10-03..10-12: missing_tables 24, no_espn_id_map 36). connected_game.py:54 has its own name map, whose only pregame fallback is pbp_espn_history.csv (absent for NBA): map 0 vs native 34-41. The tables come from the still-VENDORED `build-lineup-teammate-effects` (refresh_nba_oddsapi_props.py:2510 / refresh_wnba_oddsapi_props.py:3803): window Oct 1..yesterday, no phase filter; the NBA table has 10 rows / 3 teams (preseason only); the WNBA default window is empty 07-01..09-30. RETIRED 2026-10-13 on main (bf5718d3) after an off-vs-on A/B showed no value (90 games: pts/pra slightly worse ON, |ON-OFF| 0.014 pts); outputs unchanged (seeded, hash seed fixed). ON THE FLEET since 2026-10-13 14:27Z (carried by ff aa8a2d98): 9/9 NBA production sims since then read lineup_effects.reason=retired; players and pool reasons unchanged (deploys.md 2026-10-14 12:58Z). Producer steps removed by 2708dbe3 (fleet 15:16Z): NBA tables untouched since; WNBA half verified 2026-10-19.
## [nba-sim-totals-and-strength] NBA SMART-SIM TOTALS + TEAM STRENGTH: measured defects, fixes built DEFAULT-OFF, nothing enabled `[2026-10-10, lane basketball-scenario-calibration]`

- **Raw total −17 vs actual** (780 2025-26 FIT games): `_simulate_quarters_local` subtracts the opponent def from
  points-derived ratings (−5.1) and applies injury-count pace/points penalties (−8.5). The rest (−3.3) is the game
  model's own.
  - Switch file `nba_sim_total_inputs.json` (skip_def_subtraction, skip_outs_penalties), NBA only (51d08f7a). ON THE
    FLEET since 2026-10-10 15:06:05Z as {"skip_def_subtraction": true} (the #473 deploy). Verified 2026-10-12 on
    8/8 NBA sims (10-11, 10-12) via market_anchor.nba_total_inputs. skip_outs_penalties is NOT set. Rollback = delete
    the file. The regular-season totals reading is owed (todo #695).
- **No NBA `calibration_totals_*.json` exists on the fleet** (0 files, 2026-10-09).
  - The builder `scripts/build_nba_totals_calibration.py` (a1545bf4) is NOT wired into the NBA refresh. Its opening
    seed (+2.50, switched raw) is not set in code.
- **Team strength double count:** `team_prior_stacks_on_target` (cfg, default True = today). False brings the sim
  mean margin from 1.45× to 0.87× the market (d731172f). Not enabled.
- **Six ported WNBA engine fixes:** in the native engine at NBA defaults = off; each confirmed on its box row
  (3d1fd556). Not enabled.
- **blowout_bench_rest** (native engine, default False, 1e85bbc5): b = 3 ACCEPTED by the user 2026-10-13 as a PROPOSAL, with
  P3's foul_out_in_sim + foul_trouble_bench_mult 0.05 on. 12 FIT dates: starters' blowout drop −3.03 vs real −4.38 (was
  −1.19); foul-outs ~0.15 vs real 0.193. Full FIT of the combined config (791 games, 2026-10-13): starter minutes
  30.89/30.08/27.63 vs real 31.32/29.98/26.87 by final margin, foul-outs 0.206 (real 0.193), no guard row moved
  beyond noise. NOT enabled.
- **Foul mechanisms (Phase 2 #3, with P3), all default-off on main, NOT enabled. Measured on 12 FIT dates
  (87 games) 2026-10-14:**
  - bonus FTs (bonus_free_throws, rate 0.04) + P3's end-game fouling + foul_out_in_sim / bench_mult 0.05;
  - **fouler_per_minute** (f9a2617b): top-5 PF share 0.658 → 0.597, real 0.585;
  - **foul_trouble_foul_mult = 0.5** (917b40a8): foul-outs 0.194 (real 0.193), P(6th | 5th in Q4) 0.2145 (real 0.2125),
    closers-on 0.400 (real 0.455). PROVISIONAL pick.
  - The +1.2 total overshoot was STRUCTURAL: bonus / end-game points that the EXACT solver did not model. P3's
    solver terms (6f092c74: `solver_bonus_trip_share`, `solver_endgame_pts_per_team`, default 0) fix it: bias
    +0.99 → +0.11 (#3k).
  - Joint fit (#3l): base_nonshooting 0.065 + bonus 0.03 → FTA 22.76 (real 22.69), PF 19.68 (19.67).
  - Solver constants re-measured at that point on disjoint FIT dates: s 0.00802, Δ 0.138.
  - Final config (fit_f5 = #3 + fg2_from_two_point_split + end-game p (0.2, 0.2, 0.3) + s 0.00791 / Δ 0.262) passed
    the full FIT 2026-10-15.
- **THE VALID READ 2026-10-15 (regular 2026-03-01..04-12, 334 games): FAIL.** Period-line Brier and full-game
  total/Brier did not beat production; only margin did, plus G3 margin/ML (P3). **NOTHING ENABLED** (user rule: enable
  only on a pass).
  - Postseason: FINAL clearly better on totals (bias +10.45 → +3.89), but not gated.
  - Production wiring `nba_engine_config.json` (9beb1677) is on main and INERT without the file. So is the gated
    11:05Z calibration job.
  - The totals calibration CANNOT absorb engine overshoot: it fits `model_total_raw`, upstream of the engine.
- **score_effect_k** (late-game catch-up, native engine, default 0): k = 0.002 ACCEPTED by the user 2026-10-10 as a
  PROPOSAL (fine grid 48cb10ff; Q4 tolerance overridden, Q4 remainder to P3). NOT enabled: nothing sets it in
  production. Confirmed on the full 2025-26 FIT window WITH lineup pools + #473 inputs 2026-10-12 (791 games):
  H2 -0.172 vs real -0.174, S8 margin SD 14.91 (real 14.00, was 18.89), blowouts 0.228 (real 0.230). Not enabled;
  adoption after the end-of-Phase-2 VALIDATION read.
- **Production today is right on totals only because errors cancel:** target −4.5 plus engine overshoot +6.
  Enabling EXACT_TARGET_CALIBRATION alone would lower NBA totals ~5.

- **ROUND 2b (2026-10-17..22): the full FIT PASSES every gate; NOTHING ENABLED** `[verified 2026-10-23 14:55Z, d04aaa25]`. fit_r2b (791 games):
  - bias −0.03; FTA 23.15 (real 23.13, non-OT); PF 19.66 (19.67); foul-outs 0.2227 (0.193 ± 0.04);
  - quarter and H1 shares inside the real CI (fit_f5 had 3 of 4 outside); 3P% .3625 (.3588, was .3758);
  - AST 24.24 vs 26.66 still open.
  - The mechanisms (on main, default off): `quarter_targets_mode=mean` (85d0bca3; production quarter targets never
    ran before), `shooting_foul_model=coherent` (abd8967e + 45f9272b), and `skip_outs_penalties` also dropping the
    pace injury drag (78f73023). New rates: bonus 0.0695, base 0.0175; s 0.01837; one structural solver term
    X 0.771 (OT + end-game).
  - The config JSON is in the findings. Production waits on the forward test (3020b556, 2026-27 from 11-01) via
    nba_engine_config.json only.
- **ASSISTS (#5b), engine field on main, default off** `[verified 2026-10-26 12:55Z, 3152b1e2]`:
  - The engine hard-coded P(assisted | make) = 0.58; the real FIT AST/FGM is 0.6368, and FGM matches. That constant
    is the whole −2.4 AST/team.
  - `assisted_make_rate` (default 0.58 = byte-identical; parity 5,400/5,400 `--reference recorded`) +
    `assist_team_prior` / `assist_team_ref`.
  - Results on 12 dates:
    - league 0.6368 lands at 0.6378, AST 26.80, team-game AST MAE 4.98 → 4.47;
    - the team prior (priors' team ratio r = 0.515 vs real; the priors over-disperse, slope 0.31) gives MAE 4.35
      (−0.126 vs league, SE 0.192, not proven).
  - Full FITs fit_5bA / fit_5bB COMPLETE 2026-10-23 (109/109 each, 0 errors), NOT YET GRADED (gates pre-registered
    ce11b4e8). NOT enabled.
- **IN 2026-27 PRODUCTION THE GAME MODEL NEVER REACHES THE RAW, so the "points-derived ratings" premise above does
  not hold** `[verified 2026-11-16 7:40 PM CST, lane nba-margin-raw-zero, todo #821]`:
  - The job build reads WNBA's names `totals`/`spread_margin` (`basketball_props_smart_sim.py:5795-5796`). NBA
    `predictions_<D>.csv` carries `pred_total`/`pred_margin` (41/41 fleet files).
  - Both teams therefore get `baseline_off_rating` 110.6, and the raw is 110.6 × pace plus the outs/b2b adjustments.
    That holds on 261/261 fleet NBA sims 10-03..11-16; the WNBA control is 15/15 fed.
  - `model_margin_raw` is 0.0 whenever outs and b2b are equal (72 of 192 graded; 61% of sims in the week of 11-09,
    as outs hit the cap of 5).
  - Served anchored total runs +3.42 low (actual − anchored, 192 games). Feeding the game model with the outs
    penalties still on is the worst arm.
  - Nothing changed in served numbers. F0 (behaviour-neutral: `market_anchor.game_model_fed` + `game_model_columns`,
    a `SMART_SIM_GAME_MODEL_UNFED` print, checklist Level 4) is LOADED: fleet ff to `8aea4fe7e` 2026-11-17 16:26:58Z,
    no restart; the first 2 post-load NBA sims read `game_model_fed: false` `[verified 2026-11-17 16:51Z]`.
  - F1 (`"feed_game_model": true` in `nba_sim_total_inputs.json` makes the job build read `pred_total`/`pred_margin`)
    is ON on the fleet WITH THE OUTS PENALTIES OFF since 2026-11-17 17:35:08Z (user "On, with outs off"; switch file
    `{skip_def_subtraction, skip_outs_penalties, feed_game_model}` all true; code `92ae7490a`). The first 2 post-flip NBA
    sims read `game_model_fed: true` with raw margins off the outs/b2b rule `[verified 2026-11-17 17:45Z]`. Replay prior
    for this arm: anchored total MAE 14.387 vs 14.504 (−0.118 [−0.568, +0.324]). The keep/revert grade is pre-registered
    (first 150 graded post-flip games, ~12-06): `.syndicate/findings_2026-11-16_nba_margin_raw_zero.md`. It reaches only
    sims built after the flip; props move too (outs-off removes the player-sim pace drag).
  - What it moves in what is SERVED pregame is ~nil `[measured 2026-11-17, 8 graded games, real engine]`: NBA prop
    probabilities for pts/ast/threes/P+A/P+R are the de-vigged book (book-blend w 0), rebounds move 0.06 pp mean, the
    full-game total ~0.5 pp (w 0.05), h2h/spreads 0. The live re-sim inherits the moved targets (+1.89 pts mean) and is
    the material, ungraded pathway.
## [basketball-props-refresh-off-vendor] BASKETBALL PROPS REFRESHES: vendored uses retired path by path; WNBA history now tracks the schedule `[verified 2026-10-14, lanes nba-source-cli-native + basketball-games-history-freshness]`

- **Off vendor and on the fleet** (each A/B'd on production data, 0 differences unless noted):
  - NBA + WNBA game-input bootstrap: `python -m syndicate.features.<league>.source_cli.cli`.
  - Recon / lens-tuning tools: `syndicate/features/<league>/recon_tools/`.
  - History seed + predictions copy: `seed_data/games_nba_api.csv`.
  - WNBA totals calibration: imports from the `source_cli` port.
  - Source-app fallbacks and playoff transitions: deleted.
  - The current row-by-row table is `docs/ai_context/basketball_live_native_plan.md` P6 "Vendored uses that REMAIN".
- **Verified 2026-10-14 05:31Z:** the NBA once-per-date bootstrap for a new slate ran every step through the native CLI and wrote `predictions_2026-10-14.csv` (7 rows).
- **The history builders read the data-root schedule** (`build_basketball_{player_logs,home_court_advantage}.py`):
  - The vendored copy was frozen at 09-25, so `player_logs.csv` stopped at 09-24 for the whole WNBA postseason.
  - player_logs now keeps post-season games. HCA stays regular-season only (user decision 2026-10-13); its value is unchanged.
- **Games history is re-fetched when the schedule shows newer finals,** not only when the newest game is more than 30 days old (`basketball_games_history_freshness.py`, 360-min cooldown).
  - WNBA in production 02:56-02:59Z 10-14: history 10-02 -> 10-09 (2,490 games); `features.csv` rebuilt.
  - **NBA half inert:** NBA `fetch-schedule` only writes `schedule_2025_26.csv` (fleet file ends 04-12). The 2026-27 season starts 10-20. Unfixed.
- **The NBA games history WAS duplicated, and its fetch outlived the live lane's step. The bounded fetch fixed both on 2026-11-19 (below)** `[pre-fix reading verified 2026-11-18 ~1:30 PM CST, fleet read-only, lane nba-midnight-bootstrap-hold, todo #843]`:
  - `raw/games_nba_api.csv` holds 1,563 rows for 196 current-season games (up to 16 copies of a game); the newest game is 11-15.
  - The cause is a game-id mismatch: the CSV round-trips `0022600001` as `22600001`. So:
    - every completed `cli fetch` appends one more copy of the season;
    - its quarter walk asks BoxScoreSummaryV2 for every game of the season.
  - Pre-game Elo at each team's latest game, duplicated minus de-duplicated: mean |d| 119, max 293 (30 teams). `predict-date` builds `elo_diff` from this history.
  - The bootstrap fetch timeout is 2,700 s against a 1,800 s step. 4 of 10 live-lane midnights (11-09..11-18) were killed inside it.
  - **Fix LOADED on the fleet 2026-11-18 21:02:51Z (3:02 PM CST)** `[verified 21:03:06Z]`:
    - `SYNDICATE_NBA_HISTORY_FETCH_BOUNDED`, absent = ON, from `a3104a5b6`; `=0` turns it off.
    - Fleet ff `db6a395ed` -> `a3104a5b6` with no restart: the child scripts load it at their next launch.
    - BC-052 yes, outside a window, user "Load it now".
    - A fleet child reads the switch as on.
  - The history above is the pre-fix reading.
  - **First night on the fix, 2026-11-19** `[verified 06:45:42Z, fleet read-only; findings §10]`:
    - The bootstrap fetch (00:01 CST live-lane run) took 630 s, against the 900 s cap: `to_fetch=56`, 33 walked, and 23
      left at the 600 s deadline.
    - `raw/games_nba_api.csv` holds **221 season rows for 221 ids** (0 duplicates), newest 2026-11-18; written 06:12:05Z.
    - The midnight `nba,ncaab,wncaab` run took **760 s** (NBA step 755 s, no timeout), against 1,765-1,801 s on fetch
      nights before.
    - Nights 11-20..11-25 are still owed (todo #843).
- **Readings owed at WNBA Finals G1 (10-17) lines:**
  - `player_logs.csv` rewritten through 10-09+.
  - A new `calibration_totals_*.json`.
  - `recon_players_2026-10-17.csv` written.

- **NBA schedule source** `[verified 2026-10-14]`: cdn.nba.com answers HTTP 403 to this host (fleet + Windows), so the NBA `fetch-schedule` (vendored and port alike) always rewrote last season's `schedule_2025_26.*` from itself (2024-10-22..2026-04-12, empty statuses). stats.nba.com `ScheduleLeagueV2` serves 2026-27 (1,274 games). The port now uses it (fleet 63631afb, 14:35:18Z) and filters a day on `date_est` (vendored date_utc-first returned day D+1). **Not yet exercised in production at 18:00Z.** `schedule_adapter`'s fallback still runs the VENDORED CLI on the fleet and rewrites the old file; its fix (a78aab9c) is on main, not on the fleet, and needs a live-odds-worker restart.

- **NBA PRODUCTION RUNS NO VENDORED CODE; the NBA ports are FROZEN source** `[verified 2026-10-19, lanes nba-vendor-deletion-scope + nba-vendor-deletion-prep]`:
  - Fleet (HEAD 94c97011): 15 production modules import 0 vendored NBA modules (fresh interpreter); 0 files written under vendor/nba_betting_repo since 10-10; no role env or PYTHONPATH points at it.
  - Frozen at 27ef92f8 (5dba2973): basketball_engine/engine.py, basketball_engine/orchestrator/, nba/live_tick/, nba/source_cli/ -- edit directly (`syndicate/features/basketball_engine/FROZEN_FROM_VENDOR.md`). WNBA's live_tick and source_cli are still generated from vendor/wnba_betting_repo.
  - **vendor/nba_betting_repo DELETED from git 2026-10-20 (e5dabb1c)**; verified with it gone (146 test files, 16 modules), and gone from the fleet since the ff to a5f34166 (10:38 CDT): 0 tracked, 0 writes while the props refresh ran. The engine gate is `basketball_engine_parity.py --corpus` against production's recorded output (6b6e4b5d).
- **WNBA PRODUCTION RUNS AND READS NO VENDORED CODE; the WNBA ports are FROZEN source** `[verified 2026-10-20, lanes wnba-vendor-deletion-scope + wnba-vendor-deletion-prep]`:
  - Fleet (HEAD e491c260): 14 production modules import 0 vendored WNBA modules; 0 writes under vendor/wnba_betting_repo since 10-10 while the WNBA refresh wrote 207 files; no env/PYTHONPATH points at it.
  - Frozen (dd510faa): wnba/live_tick/ (carries the registry FIX) and wnba/source_cli/. No generator is left for any basketball port.
  - **vendor/wnba_betting_repo DELETED from git 2026-10-20 (e633f12c)**; verified with it gone (172 test files, 20 modules), and gone from the fleet since the ff to 8e0ca456 (15:01 CDT): 0 tracked, 0 writes while the WNBA refresh ran. **vendor/ is EMPTY since 212de24a** (NHL tree + vendor-sync tooling retired); the basketball calibration builders now read production's schedules.
- **The props refreshes give the source-CLI child its data root** `[verified 2026-10-22, lane basketball-cli-data-root, 69c1af9d]`:
  `refresh_{nba,wnba}_oddsapi_props.py` set <LEAGUE>_BETTING_DATA_ROOT = <source_root>/data for the CLI subprocess only when unset/empty
  (todo #718 closed). Without it `export-game-cards` resolved `source_cli/repo/data` and raised OSError: 4/4 runs from the unstamped
  launcher pre-fix, 0/16 stamped; the first post-fix unstamped run (10-21 18:41:57Z) succeeded.
- **That launcher was the Windows tasks SyndicateNbaGamedayProps / SyndicateNbaPreviewProps** (`scripts/nba_gameday_props_pull.py`,
  run from a bare `bash -lc`). Since 9503c042 the pull runs with the RUNNING live-odds-worker's env (read from /proc, never printed) and
  REFUSES with no role running `[verified 2026-10-22 12:40Z pull, lane gameday-pull-role-env]`: memory_max_mb 3072, n_sims=100,
  Z-stamped lines, 0 OSError (pre-fix task pulls: null / 500 / unstamped).
- **No vendored WNBA package on the data disk** `[verified 2026-10-22, lane vendor-final-leftovers]`: `<data>/wnba_source/src` (135 files)
  archived to `<data>/_archive/vendor_wnba_src_fleet_20261022T142838Z.tar.gz` and removed 14:28:39Z; no script on main adds a
  `wnba_source/src` path any more (09d5795c, 7a3cf4cf, 49468c99).

## [nba-current-rosters] THE NBA SMARTSIM RAN 2025-26 ROSTERS ON OPENING NIGHT; THE FIX (ESPN CURRENT ROSTERS) IS LIVE ON THE FLEET: STALE 0 ON 10-21 (285) AND 10-22 (56) `[verified 2026-10-21 1:43 PM CT, lane nba-current-rosters CLOSED, d9b1f5ae + 085fe1e8]`

- **Measured on production sims as built (10-20 + 10-21, 28 sides, ESPN current rosters as truth, `scripts/nba_sim_roster_audit.py`):** 179 of 460 simulated players were not on the team simulated for, 28/28 sides, every one on his rosters_2025-26 AND last player_logs team; 39 current-roster players with a posted prop line missing (PHI: LeBron James, Jaylen Brown, Anfernee Simons, Kentavious Caldwell-Pope).
- **Cause:** `basketball_props_features.build_features_for_date_local` takes the team of the player's LAST `player_logs.csv` row (file = 2025-26 only, ends 2026-04-12); the slate filter and the sim pool follow it; the sim's roster filter reads the newest `rosters_*.csv` = `rosters_2025-26.csv` (2026-09-30). Nothing on the fleet wrote a 2026-27 roster. `NBA_SIM_AVAILABILITY teams=0` is the designed opening-night no-op (EXONERATED).
- **Fix (not on main/fleet until the approved deploy):** `nba_current_rosters.py` writes ESPN's 30 rosters to `rosters_<season>.csv` from the props refresh (90-min throttle, complete-or-nothing, kill switch `SYNDICATE_NBA_CURRENT_ROSTERS=0`); features re-key to the current team and drop players on no roster; `PlayerPriors.latest_team` keeps a moved player's own rates; sims stamp `context.props_pool` and an unstamped NBA sim is rebuilt while the re-key is active. One read-only export pattern `nba_source/data/processed/rosters_*.csv`.
- **Scratch reading (10-21, copy of fleet data, worktree code):** stale 146 -> 0 of 292, priced-missing 34 -> 13 (11 no-history + 2 injury-excluded); priors hit 86/86 moved players (1/86 without the fallback); minutes MAE vs own 2025-26 avg 6.37 -> 5.69, under-by-8+ 111 -> 70, over-by-8+ 1 -> 5 (thin pools: DAL 9 players, P.J. Washington 39.1 min). Findings: `findings_2026-10-20_nba_current_rosters.md`.
- **Production (fleet ff 7:43 AM CT 10-21; first run 10:44 AM CT):** rosters_2026-27.csv written (517 players, 30 teams); re-key moved 101 / departed 147; 11/11 10-21 sims rebuilt; audit stale 0/285, priced-missing 12 (all no-history, 0 with history); a second run reused on matching pool stamps (no churn). 10-22 sims rebuild at the next 10-22 refresh. deploys.md 2026-10-21 16:55Z.
- **10-22 (1:41 PM CT rebuild):** stale 0/56, priced-missing 0; PHI_CLE simulates LeBron James, Jaylen Brown, Anfernee Simons, Kentavious Caldwell-Pope for PHI. Export `nba_source/data/processed/rosters_*.csv` served (200) without a reload.
- **Open:** players with NO NBA history (rookies; Lillard, Haliburton, Irving, VanVleet) cannot be admitted by a re-key -> thin pools (follow-up card). Rollback = switch off AND delete `rosters_2026-27.csv` (readers use it by file presence).
- **Name-key residual `[verified 2026-11-09 14:26Z, lane nba-roster-filter-name-key, todo #772]`:** `_norm_name_key` keeps periods, so the sim's roster filter dropped "Bobby Portis Jr." (2026-27 player_logs) against the roster's "Bobby Portis". The id, 1626171, matched on both sides. On the 11-08 slate he was the only drop, and he played 20 min. The recency readmit missed Terrence Shannon Jr. the same way, and he played 18 min. Fixed on main `8fc72076d` (id + canonical-key match; `ROSTER_FILTER_DROPPED` log). **NOT LOADED** on the fleet (`e2558013c`).

## [nba-no-history-standins] NBA PRICED PLAYERS WITH NO player_logs HISTORY: A MARKET-IMPLIED STAND-IN IS ON MAIN, DEFAULT OFF, NOT ON THE FLEET `[verified 2026-10-21 ~7:45 AM CT, lane nba-no-history-admit, main 73082de2]`
- **Code:** `nba_no_history_standins.py` + 3 hooks in `basketball_props_smart_sim.py` + a `live_resim.resim_live_game` filter. Switch `SYNDICATE_NBA_NO_HISTORY_STANDINS` (off|shadow|on). The fleet has the code since ac248f07 (contains 73082de2, checked 2026-10-21 ~5 PM CT) and the switch is absent from local_production.env, so it is OFF. User decisions: INCONCLUSIVE truth reading -> shadow; full PASS -> on; FAIL -> stays off.
- **When on:** a current-roster player with a posted pre-tip line and no props row joins the sim pool.
  - Minutes come from preseason box minutes and start share (fit on 2025-26, MAE 5.26).
  - Rates are the posted line divided by those minutes.
  - He is removed from `players[]` and recorded in `context.no_history_standins`.
  - The live re-sim hides him too, so **his own props are never priced**.
- **Scratch cost (10-21 slate, copy of fleet data):** 10 stand-ins simulated.
  - Per teammate: -1.74 min / -0.65 pts median.
  - 91 of 158 priced teammate main lines move >= 3 pp (noise floor: 11).
  - Game lines barely move (market anchor).
- **A 2024-25 `player_logs.csv` append is NO-GO for the veterans.** It admits them with pre-injury numbers (Lillard 23.0 pts vs posted 18.5) and changes other inputs. Nothing was written to the fleet's file.
- **Engine fact measured on the way:** the sim's summed player `pts_mean` runs **+8.5 pts over the anchored team score** on the 12 unaffected 10-21 sides. The player layer is not constrained to the team score.
- **Truth reading 10-21 (pre-registered rule): INCONCLUSIVE.** Minutes +0.080 [-0.455, +0.601] (97 teammates, 10 sides). Points NOT FAIL: -0.127 [-0.256, -0.009]. Minutes-prior MAE 3.93. `on` is NOT supported. By user decision `shadow` is STAGED unprefixed (`SYNDICATE_NBA_NO_HISTORY_STANDINS=shadow`, 2026-10-22 3:03 PM CT) and loads at the next full fleet down/up. The pregame NBA sims are built under the LIVE-ODDS-WORKER (the NBA props refresh is its child, by ppid chain), not the refresh-worker. A first, refresh-worker-prefixed staging was inert. The rule continues with fresh off/on arm pairs per slate until >= 250 teammate rows. The binding constraint per the reading is the sim's minutes layer: it gives minutes to bench players who did not play and squeezes starters by about 5.6 min.
- **Truth reading `[verified 2026-10-22 6:56 AM CT, session 89514daa, 2ab3aaf5]`: INCONCLUSIVE -- minutes inconclusive, points not FAIL.**
  - Paired |on - actual| - |off - actual| teammate minutes: +0.080, 95% CI [-0.455, +0.601], n=97 over 10 sides.
  - Stand-ins: minutes-prior MAE 3.93; all 10 played.
  - Points (7:49 AM CT): -0.127 [-0.256, -0.009], noise arm +0.012; fragile (5 of 10 single-side drops cross 0).
  - The sim's minutes layer gives the stand-in's minutes back pro rata, including from players who DNP.
  - `on` is not supported. `shadow` is the user's call.

## [basketball-smart-sim-tip-freeze] A BASKETBALL SMARTSIM IS FROZEN AT TIP -- LIVE ON THE FLEET since 2026-10-21 11:56 AM CT (aaa988a8, switch absent = on) AND VERIFIED on the 10-21 slate: 0 post-tip rebuilds `[2026-10-22, lane freeze-nba-pregame-sims, CLOSED]`
- **Measured (fleet props logs 10-03..10-21):** 10 of 145 NBA SmartSim builds ran after the scheduled tip, on 7 of 74 games. That includes all three 10-20 games, two of them twice. WNBA: 1 of 60.
  - Each rebuild rewrote the pregame `smart_sim_<D>_<H>_<A>.json` AND `engine_inputs/<D>/<H>_<A>.pkl`. The NBA live re-sim reloads that pkl every tick.
  - Triggers: 8 exclusion drift, 2 calibration stamp, 0 odds anchor, 0 roster pool.
  - The post-tip drift is churn: the 10-20 11:07 PM CT rebuild reversed every change made at 6:54 PM CT.
- **Code:** `smart_sim_tip_freeze.keep_existing`, called in `_smart_sim_run_date_local`'s per-game loop before the force-unlink and the reuse checks.
  - An existing sim with players is kept when the rebuild would finish at or after tip: now + (queued + 1) x 90 s.
  - Tip: the predictions row, then `game_odds_<D>`, then `schedule_*.csv`.
  - Not frozen: `overwrite=True` (research/backfill), a missing sim (`built_after_tip=1`), an unknown tip.
  - Switch `SYNDICATE_SMART_SIM_TIP_FREEZE`: absent = ON (user decision), `off` = kill, `shadow` = log only.
- **Verified:** 12 tests (off != on on the real loop). A replay over every logged production build kept 10/10 + 1/1 post-tip builds and froze 0 of 193 pre-tip.
- **Fleet:** ff d1a7ffbe -> aaa988a8 at 16:56:40Z (11:56 AM CT), no restart (per-run subprocess). Smoke on fleet code: mode on (key absent from env file and every role), 11/11 NBA + 1/1 WNBA 10-21 tips resolve (deploys.md 2026-10-21 16:56:40Z).
- **Production reading (10-21 slate):** READING 2026-10-22 ~14:30Z (9:30 AM CT), fleet aaa988a8 in HEAD, substrate = production data root, read-only: `scripts/basketball_posttip_rebuilds.py --since 2026-10-21` -> 0 after_tip of 89 NBA + 17 WNBA builds (baseline 10-20: 5 after_tip on 3 games); 11/11 NBA + 1/1 WNBA 10-21 sims AND engine_inputs pkls last written before tip (latest margin LAL_GSW 31 min); 47 `SMART_SIM_TIP_FREEZE ... frozen=1` lines (45 NBA on all 11 games, 2 WNBA), every one logged after its game's tip; 0 tip=unknown, 0 built_after_tip, 0 CHECK_FAILED.
- Findings: `findings_2026-10-21_post_tip_rebuilds.md`. Found on the way, not acted on: the sim's market anchor is a ~D-1 line, never refreshed (§5.1).

## [nba-sim-anchor-refresh] THE NBA SMARTSIM'S MARKET ANCHOR WAS A D-2 LINE, NEVER REFRESHED; THE REFRESH IS LIVE ON THE FLEET (6e406101, ff 3:48 PM CT, switch absent = on) AND READ: 11/11 10-21 SIMS RE-ANCHORED BEFORE TIP `[2026-10-21, lane nba-sim-anchor-staleness, todo #721]`
- **Cause (code):** the job's line is `predictions_<D>.csv`'s (fallback `game_odds_<D>.csv`).
  - `predict-date` writes both with `consensus_lines_at_close`: the modal point across books.
  - The props refresh's D+2 lookahead makes that line ~D-2: 10-21's was written 10-19 3:04 AM CT, ~63 h before tip.
  - `_ensure_game_predictions_for_props_refresh` reuses any predictions file that has rows, the game_odds seeder only appends, and no reuse check compared odds.
- **Measured (fleet, `scripts/nba_anchor_staleness.py`, read 12:47 PM CT):**
  - Method check: the book_quotes modal consensus at write time equals the anchor on 66/74 (8 misses, 7 of them 0.5 pt). The anchor arithmetic reproduces 74/74.
  - Staleness, preseason (56 games): spread median 1.0, p90 5.0; 25 games moved 2 pts or more.
  - Staleness, regular season: DET_BOS -1.5 -> +1.5, SAS_OKC -2.5 -> +1.5.
- **Accuracy, 59 graded games (56 preseason + 3 regular):** the near-close anchor cuts
  - served margin MAE -0.97 ± 0.36;
  - served total MAE -0.39 ± 0.18;
  - with the close taken 30 min before tip: -0.86 ± 0.34 / -0.37 ± 0.16.
  - Pass-through, anchored -> served mean: slope 1.03 ± 0.08 (total), 0.94 ± 0.07 (margin).
- **Reach:** Layer 2 weights the sim 0 (spreads, h2h) / 0.05 (totals) on regular-season game lines (`nba_game_book_blend.json`), so the gain lands mostly in the sim's own outputs: cards, the live re-sim's starting state, and props (unmeasured, small).
- **Code (6e406101):** `smart_sim_anchor_refresh.py` + 4 hooks in `basketball_props_smart_sim.py`.
  - `fresh_lines`: this run's props snapshot through `consensus_lines_at_close`. In-play rows are dropped; a snapshot no newer than the predictions file is ignored.
  - `anchor_current`: the last reuse condition. A pregame sim 1.0 pt or more off is rebuilt; the tip freeze runs first.
  - `override`: the job takes the fresh line.
  - The sim stamps `market_anchor.market_line_source` / `market_line_as_of`.
  - Switch `SYNDICATE_NBA_SIM_ANCHOR_REFRESH`: absent = on, `shadow`, `off`. `..._MIN_PTS` default 1.0. NBA only.
- **Verified:** 14 tests (off != on on the real loop). 193 pass across 17 neighbouring suites. Shadow dry run on the fleet's 10-21 snapshot (11:14 AM CT): 9 of 11 sims 1 pt or more off.
- **Deploy:** user approved "ff when green". Then, on the ride-along question: "Wait for its deploy".
  - The ff waits until venue-native-selection lands d0f05d9f (live net floor scope, `pipeline/portfolio_commit.py`) on the fleet; then aaa988a8.. -> 6e406101 with no foreign code.
  - Cutoff for tonight's slate: ~5:30 PM CT.
  - The key is absent from `local_production.env` and from all 7 running python processes (boolean check), i.e. on.
- **LIVE 2026-10-21 20:48:05Z (3:48 PM CT)**, ff d0f05d9f -> 6e406101 after venue-native-selection's own deploy, no ride-alongs. **READ 21:35Z:** the first refresh after the ff (21:26Z) logged 10 `SMART_SIM_REUSE_ANCHOR_DRIFT` rebuilds; all 11 10-21 sims carry `market_line_source=props_snapshot_consensus` @ 21:25:59Z and were written 21:27-21:31Z, before the 23:00Z first tip; 0 errors (deploys.md 21:35Z).
- **Owed:** the pre-registered regular-season accuracy reading at ~100 graded games (`scripts/nba_anchor_staleness.py --stale-from game_odds`, todo #721).
- Findings: `findings_2026-10-21_nba_anchor_staleness.md`.

## [nba-sim-minutes-allocation] THE NBA SMARTSIM GIVES ~38 MIN/SIDE TO POOL PLAYERS WHO DNP AND RUNS STARTERS -4.2 MIN; A PRICED-FIRST SHRINK IS ON THE FLEET IN SHADOW SINCE 2026-10-22 19:03Z (logs only, minutes unchanged) `[measured 2026-10-22, lane nba-sim-minutes-allocation, todo #723, main 8301efcd + 4b12deca]`
- **Measured (production 10-21 sims vs the `player_checks` box, 22 pre-tip sides; `scripts/nba_sim_minutes_audit.py`):**
  - DNP pool players hold 37.7 sim min/side [26.4, 49.4].
  - Box starters -4.21 [-6.41, -1.87], bench +1.86, played-player MAE 6.87.
  - Against the points line: starters -1.27 pts, bench +1.37.
  - No DNP pool player had a pre-tip prop line, and all 137 priced pool players played.
  - 10-20 is unusable: its 3 sims are post-tip rebuilds whose `lag1_min` equals the 10-20 box.
- **Cause (file:line in the findings):**
  - On the no-history derive path, every props_predictions row is in the pool (NBA is never pruned).
  - Each player's base is last season's roll minutes.
  - `_water_fill_minutes_local` takes the excess equally off ~13 players.
  - Of the DNP minutes: 68% go to unlisted deep bench, 20% to players OUT on the final report but not at build, and
    12% to players excluded under broken names.
- **Injury feed:**
  - The NBA official-PDF parser splices reason words into names (ISAIAH WAY STEWART, BEN SUBLUXATION SIMMONS), so those
    exclusions never match the pool.
  - It gives a player marked Available the next player's OUT and drops that player's row. Reproduced through the
    real `_parse_pdf_rows` on a synthetic token stream. The 10-21 Curry/Moody swap came this way: CONFIRMED on
    the real 11:30 PM ET report (`Curry, Stephen Available - Moody, Moses Out`).
  - FIXED (36eb357b) and LIVE ON THE FLEET since the 16:29:00Z ff; first rewrite 16:30:45Z had 0 off-roster names. See `[nba-injury-pdf-parser]` (todo #725).
- **Reach:** the derive path set 22/22 sides on 10-21. The rotation-HISTORY path takes over from a team's 2nd game:
  OKC on 10-22; BOS, NYK and SAS on 10-23.
  - **History-path mechanics** `[10-22, lane nba-sim-minutes-history-path, truth-free]`: a replay of the real function
    reproduces production `_sim_min` to 0.0000 on those 4 sides.
  - LEFTOVER is 0.0 on all 4 (mapped_frac 1.00), so the split there is mapped 216 + 10% blend 24.
  - Zero-stint pool players hold only the blend share, 0.5-2.0 min each.
  - Its outcome against the box is unmeasured until the 10-22..10-27 boxes land.
- **Built:** `SYNDICATE_NBA_SIM_MINUTES_PRICED_FIRST` (absent = off | shadow | on).
  - NBA only, derive path only, engages with >= 5 priced pool players. The excess comes off unpriced players first.
  - 13 tests (+5 audit), including off != on through the real worker.
  - On the fleet checkout since the 16:29Z ff. **SHADOW LIVE since the 19:03:27Z full down/up** (user: "turn on the priced-first switch in shadow").
    All three roles read `SYNDICATE_NBA_SIM_MINUTES_PRICED_FIRST=shadow` (global key; `_SET` absent = `priced`).
    Each derive-path build logs `NBA_SIM_MINUTES_PRICED_FIRST mode=shadow ...` and returns the water-fill.
    Undo: delete the line, then a full down/up (deploys.md 19:03:27Z).
    **READ 2026-10-23 05:10Z: MET.** 12 shadow lines on 4 post-up 10-22 builds, 0 `mode=on`, 0 errors. Production `_sim_min` == the off replay (0.0000, DEN/PHI/CLE), and published `min_mean` == engine (0.0). The logged moved/priced_gain equal the replay's ON exactly (DEN 48.2/+24.1, PHI 68.6/+34.3, CLE 37.0/+18.5) (deploys.md 05:10Z).
- **Variant V-S also on main, default off (`907e9c9c`):** `SYNDICATE_NBA_SIM_MINUTES_PRICED_FIRST_SET=priced_starters`
  protects only priced players with `_starter_signal >= 0.55`.
  - Read only when the main switch is shadow or on.
  - Pre-registered `cdfe3e59` before any post-10-21 box, and read only on slates after 10-21.
  - Off != on through the real worker. On the fleet checkout since the 16:29Z ff, and inert: `_SET` is absent.
- **Development reading on 10-21** (`--replay` on production engine_inputs; the off replay reproduces production to
  0.000):
  - Paired minutes -0.895 [-1.552, -0.278], 173 rows over 17 sides.
  - Starters -5.53 -> -1.11; unpriced players +0.06 [-0.87, +1.05].
  - It does not count toward enabling.
  - Points on scratch worker arms: NOT FAIL, -0.076 [-0.321, +0.140].
  - Priced starters reach the points line (-1.94 -> -0.09 pts).
  - But priced BENCH players are over-protected: +4.7 min / +3.6 pts. Their last-season base is left whole.
  - Served width is unchanged (IQR(z)/1.349 1.03 -> 1.02), so no k re-fit is triggered.
- **Read `[verified 2026-10-28 8:03-8:05 AM CT, fleet production files 10-22..10-27 (all six boxes), code 821d276a, lane nba-sim-minutes-history-path CLOSED]`:**
  - **#723 CONFIRMATORY minutes: PASS**, -0.936 [-1.315, -0.567], n=153 played rows over 14 engaged of 22 derive sides
    (62 history sides dropped by rule). Starters -4.49 -> -0.85; unpriced +0.84 [-0.10, +1.93]. The replay's priced-set
    rebuild joined 0% (10-25) / 13% (10-26) of pre-tip prop rows to a game, so 6 derive sides there could not engage.
  - **V-S: PRIMARY-V PASS** -0.458 [-0.801, -0.116], but **HEAD-TO-HEAD +0.478 [+0.273, +0.707]**: the registered design
    keeps precedence; V-S is not proposed.
  - **History path vs derive:** DNP sim min/side 7.82 [5.71, 10.14] (62 sides) vs 33.97 [23.98, 44.14] (22); starter bias
    -0.12 [-1.18, +0.98] vs -4.51 [-5.94, -3.00]. **§2 gate NO-GO**: no history-path fix. Its DNP mass is mapped 4.26 +
    blend 2.26 + leftover 0.56 per side. Returning (zero-stint) players who played: 31, bias -6.60 [-8.89, -4.44].
- **Owed before any `on`:** the points SECONDARY on a confirmatory slate's scratch arms; the k / book-blend re-fit
  check; a reuse stamp for the priced set. Enabling is the user's decision.
- Findings: `findings_2026-10-22_nba_sim_minutes_allocation.md`, `findings_2026-10-22_nba_sim_minutes_history_path.md`.

## [nba-injury-pdf-parser] THE NBA OFFICIAL INJURY-PDF PARSER WROTE 17% OF ITS ROWS UNDER NAMES NO POOL MATCHES AND GAVE AVAILABLE PLAYERS THE NEXT PLAYER'S OUT; THE FIX IS LIVE ON THE FLEET since 2026-10-22 16:29:00Z (ff 5e734fb6 -> 36eb357b, no restart) AND READ: 0 off-roster names `[measured 2026-10-22, lane nba-injury-pdf-parser, todo #725, main 36eb357b; ff lane nba-injury-parser-fleet-ff]`
- **On the fleet `[verified 2026-10-22 16:30:45Z]`:** the first `raw/injuries.csv` rewrite after the ff (production's own fetch, 16:30:45Z) holds 12 rows for 10-22, 0 off-roster; `Khalifa Diop` OUT and `Dean Wade` QUESTIONABLE under their own names (15:59Z, old parser: `Khalifa Tendinopathy Diop`, `Dean Tear Wade`). Undo: `git checkout 5e734fb6 -- syndicate/features/nba/source_cli/scrapers/injuries.py` in `~/Syndicate`, no restart (deploys.md 16:29:00Z).
- **Feeds:** `raw/injuries.csv`, the SmartSim exclusion map, the props OUT refusal, and the Layer 2 OUT gate. Written by `fetch-injuries` -> `NBAInjuryDatabase.update_injuries` -> `NBAOfficialInjuryReportScraper._parse_pdf_rows` -> `_clean_injury_player_names` (`syndicate/features/nba/source_cli/scrapers/injuries.py`).
- **Defects (real 10-21 reports):**
  - A reason's last word went into the next player's surname: `Jalen Tear Wilson`, `Mouhamed Way Gueye`. `<word> Last,` was accepted as a two-token surname, which in practice is only ever `Lively II,` / `Butler III,`.
  - `Available` was not a status, so `Curry ... Available - Moody, Moses Out` became one OUT row, mapped to Curry, and Moody's row was lost.
- **Fix `36eb357b`:**
  - Available ends its row and is dropped.
  - The status scan stops at the next `Last,`.
  - Unknown names are repaired against the current roster: drop interior words until exactly one player on that team matches, and never guess. The cleaner does the same and refuses comma-merged names.
  - 9 tests; 6 fail on the old parser.
- **Re-parse, 167 real reports 10-19..10-22 (local run, fleet roster):**
  - Off-roster rows 971 -> 0 (of 5,658).
  - 29 players gain a missing exclusion; 12 lose a wrong one, all listed Available.
- **NOT ON THE FLEET** (`5e734fb6` runs the old parser). An ff needs the user's yes, and any later ff to a newer SHA carries it along.
  - Verify by the next `raw/injuries.csv` snapshot (0 off-roster names) and `SMART_SIM_REUSE_STALE_EXCLUSIONS`.
  - The defect is live today: the 10-22 snapshot holds `Khalifa Tendinopathy Diop` OUT and `Dean Tear Wade`.
- **WNBA copy:** same parser, NOT edited. Its "official" source was the NBA's report: now deleted, see `[wnba-injury-nba-report]`.
- **Past dates keep no official snapshot; light slates skip their own report** `[measured 2026-10-22 on the fleet, lane nba-injury-snapshot-overwrite, todo #730]`:
  - The final rows of 10-19/10-20/10-21 are Rotowire/ESPN. From 11 PM to midnight CT the live loop's fetch finds no PDF (the page lists only today's ET reports), and the fallback replaces the day.
  - The SmartSim's partial guard rejected the day's own report on 10-20 (6 of 10 builds) and 10-22 (2 of 2), and read last night's fallback. On 10-20 DET's 4 OUT players stayed in the pool.
  - FIX `21b4bdb0`, ON THE FLEET since 17:55:33Z 10-22 (ff, no restart): `source` column; fallback never replaces an official date; a past date's last report fetched by URL; the SmartSim trusts the game date's own official report.
  - `[verified 2026-10-22 18:06-18:07Z]`: 10-22 rows are `nba_official`, and the 10-22 build printed `INJURY_SNAPSHOT_OFFICIAL`. The overnight reading (10-22 still official after midnight CT) is owed.
  - Findings: `findings_2026-10-22_nba_injury_snapshot_overwrite.md`.
- Findings: `findings_2026-10-22_nba_injury_pdf_parser.md`.

## [wnba-injury-nba-report] THE WNBA INJURY FETCH TOOK THE NBA'S OFFICIAL REPORT; ON 10-20 AND 10-21 THE DAY'S WNBA SNAPSHOT WAS THE NBA'S ROWS. FIXED (ESPN WNBA ONLY), ON THE FLEET SINCE 2026-10-22 19:59:11Z (ff to ae2cb646) `[measured 2026-10-22, lane wnba-injury-nba-report, todo #731, main 066c2158; ff lane wnba-injury-fleet-ff]`
- **Writer:** `NBAInjuryDatabase.update_injuries` (`syndicate/features/wnba/source_cli/scrapers/injuries.py`) is the only writer of `wnba_source/data/raw/injuries.csv`. It is called by:
  - the WNBA props refresh (`refresh_wnba_oddsapi_props.py:3989`, logged);
  - `live_refresh_loop._fetch_injuries` (output captured, never logged).
- **Defect:** the WNBA fetch preferred `official.nba.com/nba-injury-report-<season>`, the NBA's report.
  - A non-empty result skipped the ESPN WNBA fallback.
  - The fleet has **no WNBA `rosters_*.csv`**, so the name cleaner, the team correction and the roster filter are all no-ops there. The NBA rows were written under the shared-city tricodes: ATL CHI DAL IND MIN PHX POR TOR WAS.
- **Measured on the fleet:** 102 logged official writes:
  - date 10-20, from 1:07 PM to 11:10 PM CT;
  - date 10-21, from 12:05 AM to 11:05 PM CT.
  - The fallback re-wrote each day after midnight ET, so today's file looks clean.
  - 10-21 was a WNBA game (ATL v GSV). The final sim's ATL exclusions held 9 NBA names. `readmitted_injury_return` went 0 -> 13, and 13 re-sims were caused by flapping.
  - **No minutes moved.** The readmitted five had no pool slot.
- **Overlap (April–June 2026): no damage.** No Syndicate WNBA injury writer existed until 07-14 / 07-17, and no injury file existed in May–June.
- **Fix:** `update_injuries` reads ESPN's WNBA page only. The WNBA copies of the NBA official-PDF scraper and Rotowire's `/basketball/` scraper are deleted. 6 tests, 5 red on the old file.
- **ON THE FLEET since 2026-10-22 19:59:11Z (2:59 PM CT):** ff 21b4bdb0 -> ae2cb646, no restart (lane wnba-injury-fleet-ff, deploys.md). **READ 20:04:03Z:** the first write after the ff made 10-22 48 ESPN rows, all OUT, with 0 TOR rows, and printed `INJURY_SNAPSHOT ... replaced=2026-10-22`. **READ 23:04:02Z:** the first post-ff 10-24 build printed `readmitted_injury_return=0` and `out_on_feed=48` (snapshot 10-22). **READ 05:06Z 10-23:** 10-22 kept its 48 rows across midnight. The first post-midnight write logged `replaced=2026-10-23`. Nothing owed.
  - **Next WNBA game: 10-24 ATL v GSV**, exposed from 10-23 ~11 PM CT.
  - Verify: the next NBA-game-day WNBA fetch summary has 0 QUESTIONABLE/PROBABLE/DOUBTFUL/TOR rows, and `readmitted_injury_return=0`.
  - **Fleet reading 2026-10-22 2:37 PM CT (lane wnba-injury-snapshot-overwrite, read-only):** the exposure is ALREADY open. The fleet (`21b4bdb0`, no `066c2158`) wrote the NBA's 10-22 report as the WNBA 10-22 snapshot: 2 TOR rows with spliced names, 46 ESPN rows deleted (1,027 -> 981). Every 10-24 build reads 10-22 as its latest snapshot. The props OUT refusal has no partial guard; the SmartSim, `wnba_sim_availability` and `league_status` fall back to 10-21. The last 10-24 build (4:08 AM CT) still read the ESPN rows (48 OUT, 0 lines refused).
- **Lead FIXED by `#733` (`ae2cb646`), ON THE FLEET since 19:59:11Z 10-22:** a fetch for D run after midnight deleted D's snapshot (no 10-12), and a prefetch merged its scrape into today's. A fetch now replaces only the dates its rows carry, and ESPN rows carry the scrape's Central day, stamped once per scrape. An ff to `ae2cb646` or later carries `#731` too. `findings_2026-10-22_wnba_injury_snapshot_overwrite.md`.
- Findings: `findings_2026-10-22_wnba_injury_nba_report.md`.

## [nba-player-minutes-distribution] THE RAW NBA ENGINE'S BENCH-MINUTES BANDS ARE HALF AS WIDE AS REALITY; A FROZEN MINUTES-SHAPE FIX (β 0.85 + σ) AWAITS THE 2026-27 FORWARD READ. NOTHING ENABLED `[verified offline 2026-10-31, lane basketball-player-distribution, findings_2026-10-26_basketball_player_distribution.md, prereg 218c26dd]`
- Research harness only (2025-26 FIT, ESPN boxes, 200 draws); no engine, switch-file or fleet change.
- **Baseline `fit_inj`** (as-of roster + historical injury feed `scripts/nba_injury_history_build.py`, d674e150):
  minutes miss of the central 80% (nominal .20): bench .547, starter .312; width ratio (real residual sd / sim sd)
  bench 1.98, starter 1.21 — **>1 = bands too NARROW**. ABSENT sim min/team-game 15.70 → 1.19 with the feed.
- **Coach DNP (8.87 sim min/team-game) is not predictable from box history** (stage A FAIL, 9084de78): 68.5% played
  the team's last game. It needs pre-tip news (inactive list / lineups); no data source is built.
- **Minutes-conservation constraint:** the played population's total minutes bias is fixed by the sim minutes given
  to players who then sit; any redistribution moves it between roles but cannot remove it (step 3b, 9b093f71).
- **Offline, Jan–Feb 2026:** β 0.85 (target ∝ target^β) + per-cell lognormal σ (<6 1.10, 6–12 .75, 12–20 .45,
  20–28 .20, ≥28 .10) gives bench .241 / width .98, starter .180 / .97, pts/reb/ast/threes .264/.246/.239/.222;
  chosen after reading that window, so it is graded FORWARD only (218c26dd: 2026-27 regular from 11-01, read once
  with the round-2 read ~mid-Dec, gates F1–F4). Engine build only on a pass; production only via
  `nba_engine_config.json` and a user decision.
- **REAL_ONLY minutes (players who played but the sim never pooled), 6.19 real min/team-game:** 76% (4.73) come
  from the K=2 recency rule (census 33d07f61). Deferring the rule to the injury report FAILS on the rule's own logged
  names (step 4b, 0e8746ce): A2 2.74 (in-box only 1.15) — 25% of re-admitted players play; the non-players are coach's
  decisions or absent from the box. **The 4.73 needs pre-tip news, like coach DNP.** The fleet's K=2 rule is unchanged.
- **Forward-read injury feed:** the 2026-27 feed is built (tip − 30 rule, B1–B3 pass on 11-01; c1ca9c0e). Its B2 gate is amended to B2' (decf567e): ≥ 95% listed, OR ≥ 85% listed with every unlisted team-game verified absent or Available-only in the PDF and a ≥ 99% listed control; verifier `C:/tmp/bball_sc/r2s/b2_verify.py` sha256 07dd34db.

## [college-basketball-boards] NCAAB + WNCAAB ON THE BOARDS: WNCAAB MODULE LIVE, PREGAME SIMS FOR BOTH (MARGIN LINES MARKET-ANCHORED), RAIL RUN/BONUS LINE `[verified 2026-11-02/03 on the fleet, lane wncaab-module, fleet HEAD 70b2bdf09; readings in deploys.md 20:05Z..00:24Z]`

- **WNCAAB:**
  - `/wncaab` cards / market-board / hub, D-I slate (`wncaab_source/data/scoreboard/`), chips (Q1..Q4/OT), Layer 1, Layer 2.
  - OddsAPI `basketball_wncaab`: bulk every sweep, plus in-play lane `live-odds-worker-wncaab-live` (240 s).
  - OddsAPI carries NO women's quarter/half lines (every quote is `full`), and prices only ~14 of ~94 D-I games a night.
- **NCAAB in-play capture cost: UNCAPPED by user decision (2026-11-03).** ~46-51 OddsAPI credits/h per live game; 3,707/h at 73-80 live games over a 20-minute window on the 11-02 evening slate. The ~1,850/h approval assumed a 40-game peak; the user kept capture uncapped rather than cap big slates (deploys.md 2026-11-03T13:50Z).
- **College config:** one league config, `college_basketball/league.py`. NCAAB modules take `league=` with an `ncaab` default.
- **Rail:**
  - Live college chips get the clock / period lines from ESPN's D-I board at serve time (`groups=50`); the slate's periods are kept when ESPN fails.
  - The run + bonus line comes from `college_basketball/momentum_capture.py` (live-odds-worker, 150 s).
  - Bonus is counted from the play-by-play: ESPN's college `fouls` header block is a placeholder.
- **Pregame sims (both leagues):**
  - Producer: `college_basketball/pregame_sim.py`, the live tier's engine from `GameState()`, launched by the live-odds-worker every 900 s, 600 s budget, incremental on an inputs key.
  - Artifact: `<league>_source/data/pregame_sim/pregame_sim_<date>.json`.
  - Priced by `shared/college_game_projections.py`.
  - **Spreads / moneylines are served at the de-vigged fair** (`SYNDICATE_COLLEGE_MARGIN_MODEL_WEIGHT`=0; user 2026-11-02).
    - Kept at 0 BY MEASUREMENT 2026-11-03: the prior's disagreement with the close carries no information about the final margin ((final - close) on (prior - close) = +0.04, 116 games).
    - Totals are served from the sim.
    - The old "sim slope 0.69 of the market's" was the regression the wrong way round (sim on market). Market on prior is 1.11, mostly a +4-point opening-week home/favourite gap.
- **Team prior:** a ratings table carrying `calibration_k` < 1 is not regressed again for the opening-week fallback, in the team model or in the producer's prior blend.
- **D-I set and opening-week priors `[verified 2026-11-04 on the fleet, b4cebb757, deploys.md 17:26:16Z]`:**
  - The ratings and player-prior producers read `ncaab_team_registry.registry_rows`: the CSV plus the D-I teams ESPN's `/teams` list omits (men's Queens, Lindenwood, Southern Indiana; women's Mercyhurst). Men's 365, women's 363. Before, they read the CSV and never rated those teams.
  - The stale-roster freshman tell counts only above 65% returning (`STALE_TELL_FLOOR`); alone it excluded 30 current rosters. The daily in-season run refills preseason-table gaps (`refresh_preseason_gaps`).
  - A game whose two teams sit in different seasons' tables is priced per side, re-scaled to this season's means (`live_team_model._mixed_table`, flagged `prior_season_fallback`).
- **WNCAAB inputs:**
  - `wncaab_source/data/processed/`: ratings 2026 (362 teams with Mercyhurst; 361 and 6,029 games before 11-04), preseason 2027 (363 teams from 11-04), player box 2026 (168,226 rows).
  - Refreshed once a day after 11:00Z by the pregame child (`--refresh-inputs`); no `local_production` job.
- **WNCAAB live re-sim: LIVE 2026-11-03** (`d6d56d925`, deploys.md 15:38:09Z). `ncaab/live_resim.py` with `league="wncaab"`: four quarters, its own thread on the live-odds-worker (switch follows `SYNDICATE_NCAAB_LIVE_RESIM` when absent), `live/wncaab_live_resim.json`, `WNCAAB_LIVE_RESIM_TICK`; the board prices live women's full-game rows from it (first: 16:11:25Z, 4 rows). Trace: `docs/ai_context/wncaab_live_tier.md`.
- **Live college margins are MARKET-ANCHORED** (both leagues; user 2026-11-03 "Anchor them"; `9cfd7f941` + `0a5dc86a2`, deploys.md 16:42:35Z). Each live full-game margin is shifted by the pregame gap (closing consensus home margin before the actual tip, minus the pregame sim's), times the share of regulation still to play; the win probability is re-derived. Totals stay raw. No close or no pregame sim -> `no_margin_anchor`. Off: `SYNDICATE_COLLEGE_LIVE_MARGIN_ANCHOR=0`. Verified on ECU 11-03: live spread edge -27 pp raw -> +6.2 (withheld by the interval gate).
- **College prior calibration: LIVE 2026-11-03** (`640c56bbf`, deploys.md 19:40:54Z; user "College model fit").
  - `college_basketball/prior_calibration.py` refits the team prior's mean margin and total daily (the pregame child, after 11:00Z):
    - margin: beta x margin + gamma at a home site;
    - total: a slope about the mean;
    - window: the trailing 21 days of this season;
    - target: the close (>= 60 games), else finals (>= 80), else uncalibrated by name.
  - Pregame AND live sims read it through `live_team_model.prior_for_game`. Switch `SYNDICATE_COLLEGE_PRIOR_CALIBRATION` (absent = on).
  - First fit (as_of 11-02):
    - ncaab: beta 1.117, gamma +2.19, total slope 0.734 (117 closes);
    - wncaab: beta 1.217, gamma +1.03, total slope 0.865 (94 finals).
  - 2025-26 walk-forward vs finals: men's in-season margins were already right (1.007) and men's totals over-spread (0.70). Women's margins were 12-19% narrow: they carry the men's `MARGIN_CALIBRATION_K`.
  - **Engine efficiency bounds: LIVE 2026-11-03** (`acd835ee1`, deploys.md 22:46:50Z; user "Yes, fix it here").
    - `LeagueParams.exact_target_solve_bounds` / `eff_mult_final_bounds`: NCAAB and WNCAAB 0.40-2.00; NBA/WNBA keep the vendored 0.70-1.30 / 0.75-1.25.
    - The narrower vendored clip (0.75-1.25, after the team prior stacks) had capped blowouts. Women's sims fell -3.2 total / -4.1 margin short of their own target.
    - Now the published pregame sims sit on their target: wncaab 11-04 total -1.06, margin -0.40; ncaab 11-03 -0.28 / -0.32 (22:56Z read).

- **NEUTRAL-SITE LIVE JOIN ORIENTATION** `[verified 2026-11-19 on the fleet, read-only, lane college-neutral-site-live-join, todo #854]`:
  - The live re-sim lanes are in ESPN's home/away: 459/459 NCAAB lanes 11-09..11-19 match ESPN's scoreboard.
  - The board's rows are in the odds feed's. The feed reorients some neutral-site games and flips mid-game, both ways.
  - The join keys the ordered pair, so a reversed game is dark: 24 NCAAB games 11-02..11-19, 24/24 dark while reversed, all neutral (of 61 neutral live games).
  - The lanes' numbers are right: the neutral prior has no home edge, and the anchor maps by team id.
  - Fix on main `e5a267c1d`: `SYNDICATE_COLLEGE_LIVE_JOIN_ORIENTATION`, absent = shadow (counts only); `on` = a betting change, NOT LOADED.

- **Rail interval projections: LIVE 2026-11-07 22:44Z** (`b13a1202a`, deploys.md 22:44:30Z). Every basketball chip with a sim carries an `intervals` block: per half (ncaab) or quarter, plus the projected final.
  - Source: the pregame sim, or the live re-sim lane for live chips (re-read at serve time).
  - No block when there is no sim. A projection, never a price.
  - Read 22:45:55Z: pregame 34/34; live blocks on every chip with a re-sim projection; settled periods == line score 7/7.
  - Other sports: lane `all-sport-interval-projections`.
- **Engine switches live per ROLE `[verified 2026-11-07 23:4xZ, /proc environ, booleans only]`:** the college pregame sims and the live re-sim run on live-odds-worker.
  - It has `SYNDICATE_NCAAB_HALF_SPLIT` and `SYNDICATE_NCAAB_EXACT_TARGET` truthy, and `SYNDICATE_NCAAB_LIVE_MECHANISMS` non-empty. refresh-worker has none of them.
  - `SYNDICATE_NCAAB_LIVE_MECHANISMS` holds #768's 7 fields (`solver_endgame_pts_per_team` 0.2, no `score_effect_k`) `[verified 2026-11-11 17:28Z, live-odds-worker pid 52912 environ parsed with the fleet's code, env sha 4a316bd1]`. RC46 (+ `score_effect_k` 0.005, `possession_alternation` 1.0, solver 0.46) was loaded 2026-11-10 07:49:46Z and REVERTED 22:56:28Z on outcome scoring before any live game (deploys.md 22:55:46Z; learnings 2026-11-11).
  - All 177 pregame sims 11-03..11-07 carry `halfSplit: True`. Production h1 vs 147 finals: +1.27 (n.s.), h2 -0.78, full +0.50 (#765 correction).
- **Live overtime counts in college full-game totals `[verified 2026-11-08 on the ledger]`:** 3 men's OT games' late totals sat at their finals (158-163 vs 163; 162.4 vs 163; 184.4 vs 186), not at the regulation score.
- **College quote-order gate (`59638f001`) refuses on both leagues `[verified 2026-11-07/08]`:**
  - men's: 6 of 12 rows at 17:05:08Z 11-07;
  - women's: 43 of 161 builds name `quote_older_than_the_score_the_model_saw`;
  - 0 builds with an absent quote or score time.
- **Women's live coverage is limited by the anchor `[measured at 2 instants, 2026-11-07]`:** a women's live lane refuses `no_margin_anchor` for a game with no market close. 16 of 18 live had no lane at 20:17Z; 2 of 3 at 22:45Z.
- **Live NCAAB totals run about 2 LOW in lopsided games, because the engine's BLOWOUT rule covers the whole college second half `[verified 2026-11-08: fleet ledgers 11-02..11-07 + an engine probe on main e2b7b2f45; lane ncaab-live-totals-bias, findings_2026-11-08_ncaab_live_totals_bias.md, todo #768]`:** `engine.py:2246-2250` flags `q >= N_PERIODS and |m| >= 15`, and NCAAB has 2 periods. h2 flag-on live update -1.97 +- 0.09 (715 states / 111 games) vs +0.69 +- 0.16 off; priced rows model - line -2.74 +- 0.37. The prior is level (pregame target - final +0.01 +- 1.06, 279 games). The fix (two `SYNDICATE_NCAAB_LIVE_MECHANISMS` fields, rule off) PASSED the paired harness gate `ncaab2026_blowout_off` `[verified 2026-11-08 20:07Z: 285 regular-season 2025-26 games; total |err| improves or ties at every checkpoint, -0.47 +- 0.30 at 30 m where the rule fires; margin ties]`. With its re-fit, rule off + `solver_endgame_pts_per_team` 0.2 PASSED the same gate against production `[verified 2026-11-08 23:33Z: runs ncaab2026_off_eg02 / _eg06, same 400 games and seed; production resim identical across runs; total and margin improve or tie at every checkpoint; tip +0.04 +- 0.10 from production's; ties rule off alone everywhere; 0.6 not recommended (worse than rule off alone at every in-game checkpoint, deepens the live low bias)]`. The end-game fit `ncaab2026_oos_B` was not adopted, so production's E1 is the pair's other half. **LOADED** on live-odds-worker (men's only) by a drained full down/up `[verified 2026-11-09 05:13:55Z: new pid 1754434's own environ parses to 7 mechanism keys (was 4), blowout_q4_margin=999 blowout_margin=999 solver_endgame_pts_per_team=0.2; first tick live=2 resimmed=2 refused=0; deploys.md 2026-11-09 05:13:12Z]`. Its live effect (model - line -1.95 -> about -1.45) is NOT yet measured.
- **College TOTALS are served CALIBRATED, pregame and live (todo #816) `[verified 2026-11-18: gate fallback loaded 14:42:44Z, deploys.md; NCAAB pregame rows read `fallback: market`, 246 of 246]`:** `logit p = logit p_mkt + a + c (logit p_raw - logit p_mkt)` per league x phase (`college_basketball/total_prob_calibration.py`), refit daily after 11:00Z by the pregame child, self-gated on a walk-forward. A phase that FAILS its scored walk-forward (>= 40 games) where the market beat raw serves the MARKET (a = 0, c = 0, `fallback: market`); a thin phase serves raw. On 11-18: NCAAB live fitted (a -0.159, c 0.250), NCAAB pregame failed -> market; WNCAAB live thin -> raw. `FIT_LEVEL` True, kept to the 11-24 grade (user "Keep until 11-24"). Off switch `SYNDICATE_COLLEGE_TOTAL_CALIBRATION=off` (env: drained down/up). The 7-day grade is pre-registered (findings_2026-11-16_ncaab_total_overprojection.md), task `college-total-cal-grade-816` Tue 11-24 10:00 AM CST.
  - **7-day grade (NCAAB 11-17..11-23, 284 live games) `[verified 2026-11-24 10:05 AM CST, registered script blob cf1ef20b44a2 on the fleet, deploys.md 2026-11-24 16:05Z]`:** served live Brier 0.23954 vs market 0.23805, raw 0.24305, spread only 0.23470. Registered verdict **FLIP TO SPREAD ONLY** (T3 +0.00484 [+0.00230, +0.00737]); NOT loaded, the user decides. Live level in force shrank −0.288 -> −0.040 over the window; every pregame fit from the 11-18 slate on serves the market (`fallback: market`).
- **A live college full-game total whose projected final is below the points scored is REFUSED (todo #824) `[verified 2026-11-17: loaded 18:03:56Z; first refusal 18:56:24Z WNCAAB Alabama St @ Mississippi St; survived the 13:50 CST WSL restart]`:** `live_gameline_join.model_behind_score_verdict`, after the quote and lane gates; reason `model_projected_final_below_points_scored`; switch `SYNDICATE_LIVE_MODEL_BEHIND_SCORE_GUARD` (absent = on). Every college live ledger record carries the re-sim's start state (`state_home_score`, `state_away_score`, `state_period`, `state_clock_seconds`). A lane merely BEHIND the score is NOT refused: those flags beat their price on 11-08..11-16 (+11.5 +- 1.8 pp, 285 games).
- **A college totals card shows the CALIBRATED total as "ours" (I-17) `[verified 2026-11-19: card fix served by web 4 of 4 fetches 04:59:30Z, deploys.md 04:58:14Z]`:** `live_gameline_join.college_calibrated_total` (the total where the calibrated P(over) is 50/50) published as `live_total` with `live_total_sim` + `live_total_basis: calibrated`; the rail card takes the SHOWN row's own (the flagged row, else the main line). Display only. The score floor (`d78a448c4`: never below the points scored) is on the fleet's disk; it is live in the refresh-worker parent only after that process restarts (believed: the memory-guard lane's 11-19 midday down/up).
## [nba-lens-live-state] THE NBA LIVE LENS'S GAME STATE FROZE AT TIP: THE CARDS-CONTEXT CACHE NEVER SAW ITS OWN ESPN READ. FIX `e21335809` LOADED ON THE FLEET 2026-11-07 AND VERIFIED ON A MULTI-GAME SLATE `[verified 2026-11-07/08 in code + on the fleet, lane nba-lens-live-state (CLOSED, GOAL MET), todo #762, deploys.md 2026-11-07 22:36:00Z + 2026-11-08 01:25:00Z]`

- **Where the lens's game state comes from:** `live/nba_live_lens.json` (live-odds-worker's lens loop) takes its games, `status` and `live_state` score from `nba/cards.build_cards_page_context`. That merges `_best_live_state_payload`: the keyvalue `nba_source/data/processed/live_snapshots/live_state_<date>.jsonl`, else an ESPN scoreboard read. The re-sim's keys (`gameLens`, `liveProps`, ...) are merged on top; status and score are not.
- **On the fleet, `live_state_<date>.jsonl` is written ONCE, pregame, and never during play.** 11-06: 1 line at 17:30:49 CST, every game Scheduled. 11-07: 06:41 CST. During play the live state is therefore ESPN's, through that fallback.
- **The defect (code before `e21335809`):** the context cache key covers the cards/sim/props/recommendations files and the `live_state` text, never the ESPN read. 11-06: `game_cards` 17:30:48 CST, sim detail from 11-05, so nothing in the key changed during play and the first pregame build was served all evening. The old `cards.py`, replayed on a fed ESPN tip, returned `Scheduled 0.0-0.0`.
- **Second defect:** `live_projection_join.build_live_prop_index` read `status` only as a Mapping; NBA's is the string `Live`/`Final`/`Scheduled`, so `lens_live_games` was structurally 0 for NBA.
- **Fix `e21335809`:**
  - the cache value carries a hash of the merged live state (a change replaces the date's entry);
  - the ESPN read goes through `basketball_pbp.espn_get` (both hosts, 1 attempt, 5 s), memoized 10 s / 60 s after a failure;
  - `native_resim.state_check` + `LENS_STATE_BEHIND_RESIM` in the lens;
  - `_status_text` takes strings.
- **Loaded:**
  - `_status_text` half: refresh-worker TERM at 17:39:56Z (lane `live-gameline-lane-age-gate`'s ff to `846016a91`).
  - Lens half: live-odds-worker's own uptime recycle at 21:04:22Z (new pid 757868), no deploy.
- **Measured on the 11-07 slate:**
  - The first lens write built after ESPN flipped DEN@IND to `in` read `Live` with ESPN's score, and so did the next one (`12-7` exact). 0 mismatches across 7 games.
  - `state_check.lens_not_started == []`.
  - `LIVE_PROJECTION_JOIN sport=nba lens_live_games=1` at 22:34:04Z.
  - Final: `Final 114-102` at the first lens write after ESPN's `post`. 01:20Z: 3 live + 1 final + 3 pregame, 0 mismatches. `lens_live_games` equalled ESPN's live count on every join since tip (1 x7, then 3 at 01:24:09Z).
- **The lens tick is ~170 s, not 60 s** (`TICK_COMPLETE` 22:13:33Z, then 22:16:24Z). A game can read `Scheduled` for up to one tick after tip.
- **Cost, measured on the fleet:** a cold cards build is ~0.3 s of work plus two ~0.2 s deepcopies of a 1.79 MB-pickle context; a hit is 0.22 s.
- **Diacritics in the live prop join: FIXED `[verified 2026-11-09 02:30Z, lane nba-live-proj-actuals, 7d72f8e9d]`:** the join folds accents. Lens `Karlo Matković` joins board `Karlo Matkovic` (7 of 7 rows), and Dončić joined on 11-09 LAL@ATL.

## [wnba-boxscore-web-polling] WNBA BOX-SCORE CALLS WERE 29.4% OF FLEET WEB REQUESTS IN THE OFFSEASON; the June "stuck backfill" was TESTS reaching the fleet `[verified 2026-11-17; both halves loaded + measured 2026-11-18, lane wnba-boxscore-polling-per-date CLOSED, todo #829 closed]`

- **The share.** The fleet's web.log, 10-31 03:14Z .. 11-17 21:39Z:
  - 29,449 of 100,005 web requests were `GET /wnba/api/live_player_boxscore` (17,756) or `GET /wnba/api/final_player_boxscore` (11,693);
  - no WNBA game falls on any of those dates;
  - clean window 19:52-21:52Z 11-17: 224 of 386 (58.0%), with 10.46 web recycles an hour.
- **The callers:**
  - live-odds-worker's live-lens capture (`live_lens_loop`), ~1,000-1,160 a day, p50 731 ms of a web worker;
  - refresh-worker's settlement count (`intelligence_state._refresh_wnba_boxscores`, today + yesterday), ~550-770 a day;
  - **the test suite**. Both box clients fell back to `http://127.0.0.1:10000`, the fleet. About 76 a day arrive in the nightly `ci-checkout` shards (08:14-08:58Z), plus sessions' own runs. Every request for 2026-06-03..06-05 / 06-09/10 / 09-09/10 is one of these.
- **EXONERATED: the WNBA postgame backfill** (`run_refresh_worker.py` `_run_wnba_postgame_producer_tick`). It calls ESPN directly over a 30-day window and settles hourly.
- **The fix, `920c19e70`, is LOADED on both callers.** Verified 2026-11-18 22:17Z (deploys.md 2026-11-18 22:21Z):
  - **Live capture (live-odds-worker),** since the 11-17 23:22:26Z TERM: `live_player_boxscore` to web 43/h -> 0, still 0 on 11-18.
  - **Settlement count (refresh-worker),** since the 11-18 08:02:54Z TERM at `3920a2d4d`. The first `WNBA_BOXSCORES_COUNT_SKIPPED ... reason=schedule_has_no_games` came at 08:10:14Z, and there were 354 by 22:17Z, with 0 SLATE_UNKNOWN and 0 DISAGREES. `count_only` to web went 30-32/h -> 0.
  - **Tests:** `tests/conftest.py` pins the box URL to a refusing port. Fixture-date requests to web: 80 in the 11-17 suite window -> 0 on 11-18 (a partial run, 3 of 8 chunks); daytime 549 on 11-17 -> 0 on 11-18.
  - **Effect:** the WNBA share of web requests at 19:51-21:52Z went 58.0% -> 0.0% (0 of 80). Web recycles in that window went 10.46 -> 3.96/h, but that is NOT attributable to #829: the hard-recycle stagger `db6a395ed` loaded on web at 19:14:22Z 11-18, and the non-WNBA mix halved.
  - **How it decides:** both loops skip a DATE whose `schedule_<YYYY>.csv` is readable, has rows and lists no game on it. Unknown polls and logs its reason. There is no sport or season switch.
  - **January 2027:** `schedule_2027.csv` will be absent, so every date polls as UNKNOWN until `fetch-schedule` writes it (todo.md operational notes).
- **The schedule is a safe skip signal.** Checked against the producer's ESPN finals, it never under-counts: 0 of 75 dates, and all 132 box files fall on listed dates.
- **The published cards context is NOT a skip signal.** On 11-17 it said `games: []` while its `source_path` was absent.
- Findings: `findings_2026-11-17_wnba_boxscore_polling.md`.

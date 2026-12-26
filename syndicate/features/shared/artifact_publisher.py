"""
Context: Syndicate Simulation System
See: docs/ai_context/architecture.md

Role:
- Pushes a small allowlist of frequently-refreshed ("hot") artifacts from a worker
  process to the web service's local disk, over HTTP, so the web dyno can serve
  current data without sharing a disk with the workers (Render disks are per-service).

Constraints:
- Must never raise: publish failures are logged and swallowed so a refresh loop
  never breaks because the web service is briefly unreachable.
- Only ever touches the fixed, explicit allowlist below. Bulk/historical/evaluation
  data is intentionally excluded and stays worker-local.
"""

from __future__ import annotations

import fnmatch
import hashlib
import re
import json
import logging
import os
import time
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any, NamedTuple
from urllib import error as urllib_error
from urllib import request as urllib_request

from syndicate.features.shared.timezone import central_today

logger = logging.getLogger("artifact_publisher")

HOT_ARTIFACT_PATTERNS: tuple[str, ...] = (
    # #246: the settlement inputs. `emit_settlement_inputs.emit_for_date`
    # writes these on refresh-worker and then tries to publish them, and every
    # attempt was refused -- measured 2026-08-06 23:07:
    #   [artifact_publisher] SKIP_NOT_ALLOWLISTED
    #     path=/opt/render/project/data/settlement_inputs/finals_2026-08-06.json
    # 15 refusals in a single emit pass. The emitter's own summary that run read
    # `closing_rows=7316 graded_rows=192`, so this is real settlement evidence
    # being produced on the worker and then discarded at the service boundary.
    #
    # Settlement itself runs on refresh-worker against its LOCAL copies, so this
    # does not by itself change what settles -- it is what makes the inputs
    # visible from web, which is the only place they can be inspected. #208's
    # lesson applies exactly: allowlisting permits a transfer, it does not make
    # one happen.
    # #322: the precomputed Layer 1 book grid. refresh-worker pivots the
    # 207MB book_quotes shard (measured 2026-08-09) and web reads the bounded
    # result -- web cannot do that pivot, one read is ~1.3GB resident on a 2GB
    # container. Allowlisting PERMITS the transfer; the worker autorun is what
    # makes one happen (#208).
    # `#440`: MLB sim INPUT artifacts. The sim consumes pitch-type and
    # batted-ball fields via `.get(key, NEUTRAL)`, so an unfed field is a silent
    # no-op -- measured 2026-08-17, **26 consumed fields at 0% population**.
    # These carry the data that feeds them. They are per-SEASON single documents
    # (73 pitchers / 450 batters), not per-date, so the egress cost is one small
    # file each, unlike the roster objects they feed.
    "*_source/source_artifacts/data/pitch_splits/pitch_splits_*.json",
    "*_source/source_artifacts/data/batted_ball/batted_ball_*.json",
    "*_source/source_artifacts/data/arsenal/arsenal_*.json",
    "*_source/source_artifacts/data/quality/quality_*.json",
    # Conditional pitch mix: pitcher x count-bucket x batter hand, 0.48 MB for
    # 728 pitchers. Same per-season single-document shape as the two above.
    "*_source/source_artifacts/data/conditional_mix/conditional_mix_*.json",
    # The checklist's own REPORT: the worker runs the audit and publishes the
    # bounded result, the same shape as book_grid above.
    #
    # **CORRECTED `[#638`, measured 2026-09-03]`.** This note used to say roster
    # objects were *"deliberately NOT allowlisted -- hundreds of large files per
    # date, and this allowlist drives publishing as well as reading."* All three
    # limbs were wrong, and it is worth being exact because the sentence is the
    # stated REASON a family is excluded -- `#625`(2) nearly acted on it:
    #
    #   1. THEY ARE ALLOWLISTED. `*_source/source_artifacts/data/daily/
    #      snapshots/*/*.json` (below) matches them, because in fnmatch `*`
    #      CROSSES `/` -- that pattern reaches arbitrarily deep, not one level.
    #   2. THE LAYOUT IT DESCRIBES IS NOT PRODUCTION'S. Production writes rosters
    #      FLAT as `snapshots/<date>/roster_*.json`, never into a `roster_objs/`
    #      subdirectory (`ask_the_syndicate_data.py:1290` says so). The
    #      `roster_objs/` shape exists only in the git mirror and on laptops:
    #      **0 of 2,552 snapshot files on web are deeper than
    #      `snapshots/<date>/<file>`.**
    #   3. THE FEARED COST IS AN ORDER OF MAGNITUDE OFF. Those flat roster files
    #      ARE published and mirrored: **1,348 files / 99.4 MB over 89 dates =
    #      15 files and 1.12 MB per date, mean 72 KB.** Not "hundreds of large
    #      files per date". `#625`'s mirror pull fetches them routinely.
    #
    # **THE GLOB IS DELIBERATELY LEFT BROAD, and it is a CONSTRAINT rather than
    # a preference: fnmatch cannot express "one level".** There is no glob that
    # fixes this -- the obvious attempt, `snapshots/*/[!/]*.json`, still matches
    # the deep path, because the trailing `*` crosses `/` regardless of what the
    # character class says (verified 2026-09-03). Narrowing therefore means
    # abandoning fnmatch for this pattern -- a change to a load-bearing
    # predicate -- to remove a risk that has never materialised in production
    # (0 of 2,552). What the breadth DOES leave is
    # a latent surprise: if any producer ever writes
    # `snapshots/<date>/roster_objs/*.json`, the sweep would start publishing
    # hundreds of files with nobody deciding to, which is the real version of
    # what the old note feared. `tests/test_export_only_patterns.py` pins both
    # halves so a future tidy-up cannot hit either one silently.
    "*_source/source_artifacts/data/sim_input_report/sim_input_report_*.json",
    "*_source/data/book_grid/book_grid_*.json",
    # THE SHARD DISTRIBUTION FOR NHL QUOTE CAPTURE, and it is here because a
    # `print()` could not do the job. `refresh_odds_sources._run_command` runs
    # every producer under `subprocess.run(capture_output=True)` and discards a
    # successful step's stdout, so the collector's own log line is invisible in
    # production -- measured 2026-09-25: 298 odds-refresh control lines since a
    # boot, 0 of the collector's. A deploy was gated on that line and the gate
    # could not fire.
    #
    # `local_nhl_odds._write_quote_shard_report` writes the counts here instead,
    # so `/api/ops/artifacts/stream?path=nhl_source/data/odds/quote_shards/<date>.json`
    # answers "which slate did today's captured rows land on" -- the question
    # that took a four-retraction investigation to answer once.
    #
    # Cost: a few hundred bytes per sport-date, one small object, no history.
    "*_source/data/odds/quote_shards/*.json",
    # RECONCILIATION OUTPUTS -- the graded "what actually happened" side of the
    # evaluation chain (`props_actuals_<date>.csv`, `game_results_<date>.*`),
    # written by `build_mlb_actuals` under the refresh-worker autorun.
    #
    # **MOVED HERE FROM `EXPORT_ONLY_ARTIFACT_PATTERNS` `[2026-09-03]`, and the
    # correction is mine.** `#625`(2) put them on the READ-only list on the
    # argument that "nothing on web serves these". That is true and it was the
    # WRONG TEST: export-only makes a family readable IF PRESENT, and nothing
    # published these, so they stayed unreachable and the list did nothing. The
    # question is not "does web serve it" but **"is there a serving HAZARD"**.
    #
    # THERE IS NONE HERE, checked rather than assumed:
    #   - `RECONCILIATION_ENABLE_REFRESH_WORKER_AUTORUN` is **false on web**
    #     (true only on refresh-worker), so no web path consumes them; and
    #   - `reconcile_prediction_results_for_date` defaults `result_roots` to
    #     **`_repo_root()/data`** (`prediction_reconciliation.py:349`) -- the
    #     CHECKOUT, not `data_root()` -- so even with the autorun on, web would
    #     not read the mounted copy.
    # Contrast `raw/statsapi/feed_live`, which stays export-only forever because
    # `_mlb_feed_live_payload` returns the cached file IF IT EXISTS: there,
    # PRESENCE is the trigger.
    #
    # COST, measured not assumed: a REAL `props_actuals` is **56,564 bytes for
    # 1,123 rows**; the worker's whole 12-date window is **~663 KB, published
    # ONCE each** because the sweep only sends CHANGED files. Against a
    # 12.7 MB/day `book_grid` that already publishes, this is noise.
    "*_source/reconciliation/*.csv",
    "*_source/reconciliation/*.json",
    "settlement_inputs/closing_lines_*.csv",
    "settlement_inputs/finals_*.json",
    "*_source/source_artifacts/data/live_lens/live_lens_report_*.json",
    "*_source/source_artifacts/data/live_lens/render_sync/*.json",
    # NBA/WNBA's in-game pace-adjusted live projections, written by the
    # vendored live-lens tick (now called in-process from
    # syndicate/features/wnba/live_lens.py instead of only over HTTP) and read
    # by wnba/cards.py's _artifact_live_player_lens_payload. Written on
    # live-odds-worker, read on web -- Render gives each service its own
    # disk, so this allowlist entry is what actually gets a live game's
    # projection from the worker that computes it to the service that serves
    # it, not just a path-naming fix.
    "*_source/source_artifacts/data/live_lens/live_lens_projections_*.jsonl",
    "*_source/source_artifacts/data/live_lens/live_lens_signals_*.jsonl",
    # `#514` Phase B: basketball attack momentum, appended per live tick by
    # `scripts/poll_basketball_momentum.py`. Same directory and the same twin
    # shape as the two entries above, so it inherits their transfer path rather
    # than inventing one.
    #
    # **ALLOWLISTED BEFORE ANYTHING WRITES IT, AND THAT IS NOT THE SAME AS
    # WIRED.** `#208`: allowlisting PERMITS a transfer, it does not make one
    # happen -- and nothing schedules that script yet. A pattern here with no
    # producer running is the state this comment exists to keep legible, since
    # the export endpoint returning `paths: []` for it means "never captured",
    # not "capture is broken".
    "*_source/source_artifacts/data/live_lens/live_momentum_*.jsonl",
    "*_source/source_artifacts/data/live_lens/momentum_events_*.json",
    # `#558`: the CFBD team registry. NOT a model output -- a resolver INPUT,
    # and the first one on this list that a WORKER needs and cannot get from a
    # checkout. Measured 2026-08-25T21:03:35Z on live-odds-worker, the first
    # live OddsAPI call ever made for NCAAF:
    #
    #     [ncaaf_odds] EVENTS events=111 teams=184 resolved=0 unresolved=184
    #
    # Every team, including "Alabama Crimson Tide". `_alias_map()` builds from
    # this CSV; `_csv_rows()` returns [] for a missing file, so an absent
    # registry and a registry that resolves nothing are the same silence.
    #
    # The asymmetry that hid it: this file IS git-tracked, so `bootstrap_data_root`
    # seeds it onto WEB's disk (`copied=0 unchanged=403`), and every local test
    # passed because a checkout has it. live-odds-worker has never run that
    # bootstrap -- zero log lines in seven days -- so its data root holds only
    # what the artifact sync delivers, and this matched none of the 155 patterns.
    # Allowlisting PERMITS the transfer; `fetch_ncaaf_oddsapi_game_lines.py`
    # pulls it explicitly before use, because nothing schedules it.
    "*_source/source_artifacts/data/processed/team_registry/*.csv",
    "*_source/source_artifacts/data/processed/recommendations*.json",
    "*_source/source_artifacts/data/processed/recommendations*.csv",
    "*_source/source_artifacts/data/processed/props_recommendations*.json",
    "*_source/source_artifacts/data/processed/props_recommendations*.csv",
    # THE PLAYOFF TRANSITION RECEIPT. `refresh_wnba_oddsapi_props`'s
    # `_run_playoff_transition_if_needed` calls the source app's
    # `run_playoff_transition`, which writes
    # `playoff_transition_<season>_<date>.json`. Until this entry that file was
    # invisible from outside: its `print` goes into the step's stdout, which the
    # orchestrator DISCARDS on success, and the artifact matched no pattern, so
    # `/api/ops/artifacts/stream` answered 403 -- "not permitted to look", which
    # is not "does not exist" and must not be read as it.
    #
    # WHY IT MATTERS NOW, and the timing is the whole point: the transition
    # returns `skipped` while "regular season has not completed". WNBA's regular
    # season ended 2026-09-24 and the playoffs open 2026-09-27, so this
    # mechanism has NEVER had to fire this season and gets one chance. A step
    # that is invisible on both available channels is the same defect that let
    # NHL publish an empty slate through six live games.
    #
    # Cost: one small JSON per season-date, written at most once a season.
    "*_source/source_artifacts/data/processed/playoff_transition_*.json",
    "*_source/source_artifacts/data/processed/game_cards_*.csv",
    "*_source/source_artifacts/data/processed/cards_sim_detail_*.json",
    "*_source/source_artifacts/data/processed/cards_props_snapshot_*.json",
    "*_source/source_artifacts/data/processed/smart_sim_*.json",
    "*_source/source_artifacts/data/market/*.json",
    # Phase 3 of migrating off the daily-update GHA cron: these were only
    # ever synced by the retired pipeline's blanket Sync-SportSourceArtifacts
    # robocopy. Confirmed live reads (not just worker-side generation) before
    # adding: season_betting_card_manifest -> nba/betting_card.py's
    # build_season_betting_card_manifest_payload, consumed by
    # blueprints/nba.py; live_player_lens_tuning -> nba/cards.py and
    # wnba/cards.py's live-game rendering. Deliberately NOT adding
    # calibration_active.json/prob_calibration.json/manifests/* -- those are
    # worker-only inputs to the odds refresh scripts, never read by any
    # blueprint, so pushing them would just reproduce the old robocopy's
    # "copy everything" bulk-data mistake.
    "*_source/source_artifacts/data/processed/season_betting_card_manifest_*.json",
    "*_source/source_artifacts/data/processed/live_player_lens_tuning_*.csv",
    "*_source/source_artifacts/current_week.json",
    # NBA/WNBA's raw (unfiltered, pre-recommendation-engine) OddsAPI player
    # props feed (scripts/fetch_basketball_oddsapi_props_local.py's flat
    # per-outcome rows). Confirmed via direct research 2026-07-23: this was
    # written worker-side but never allowlisted, so the market board's
    # Layer 1 join only ever saw the recommendation engine's own curated
    # picks -- the same gap MLB's oddsapi_pitcher_props/oddsapi_hitter_props
    # (already allowlisted above via the market/*.json pattern) had before
    # this session's market board work started reading it directly.
    "*_source/source_artifacts/data/processed/oddsapi_player_props_*.csv",
    "*_source/data/processed/oddsapi_player_props_*.csv",
    # NFL's equivalent lives one level up, directly under `nfl_source/` (not
    # `data/processed/`) -- `refresh_nfl_oddsapi.py` writes
    # `oddsapi_player_props_<season>_wk<week>.csv` there. Neither pattern
    # above matches it (confirmed live 2026-08-19: production export
    # returns count: 0), so NFL prop-odds coverage was unverifiable from
    # web despite the file existing worker-side -- the same gap class as
    # the two patterns immediately above, flagged by nfl-player-props-
    # backtest. Scoped to NFL specifically rather than broadening the
    # general pattern to `*_source/oddsapi_player_props_*.csv`, to avoid
    # unexpectedly matching an unrelated shallow-depth file in another
    # sport's tree.
    "nfl_source/oddsapi_player_props_*.csv",
    # `nfl-props-precompute`: the PRECOMPUTED prop projections that pair with
    # the capture immediately above. Without this entry the publish is refused
    # with "relative_path is not an allowed hot artifact" -- which is what it
    # did on the first attempt, and is exactly how a producer can be built,
    # deployed and wired and still never reach the service that reads it.
    #
    # WHY THE ARTIFACT EXISTS AT ALL. The prop model resolves player identity
    # and rolling rates from play-by-play. Measured 2026-09-08 from web's own
    # request log, with the week-1 cold-start fix already live:
    #
    #     [nfl_props] JOIN season=2026 week=1 odds_rows=2455 sim_rows=0
    #                 refused_wrong_team=0 refused_unknown_team=0
    #
    # Both refusal counters at zero prove nothing reached the team check, so
    # every row exited at `player_id is None` -- which requires
    # `player_name_index` empty for BOTH seasons, i.e. web has no pbp.
    # refresh-worker does. Three services, three disks; the model was being
    # computed on the one without the data. Scoped to `nfl_source/` for the
    # same reason as the line above.
    "nfl_source/nfl_prop_projections_*.json",
    # `nfl-ncaaf-live-props`: the per-quarter player box capture, written on
    # refresh-worker by `nfl/live_resim._maybe_capture_prop_snapshot` at quarter
    # boundaries. UNREADABLE BY ANYTHING until allowlisted -- three services,
    # three disks, so an artifact nobody publishes cannot be fitted, audited, or
    # even confirmed to exist from outside the worker. The first real capture
    # (2026-09-28T02:53:56Z, event 401872962, period 3, 62 rows) sat exactly
    # there.
    #
    # The data CANNOT BE REGENERATED -- a slate not captured is gone -- so the
    # cost of not publishing is permanent, while the cost of publishing is a
    # small append-only file: ~16 games x 3 boundaries x ~40 players, a few
    # hundred KB per slate, well inside the 8 MB `export` cap.
    #
    # DELIBERATELY NOT ADDED to `_NON_EMPTY_REQUIRED_PATTERNS`: this file is
    # legitimately ABSENT on any day with no NFL slate, and legitimately empty
    # until the first quarter boundary. Requiring it non-empty would raise a
    # false alarm every Tuesday.
    "nfl_source/live_prop_capture/*.jsonl",
    # `nfl-injuries-fetcher` / `nfl-roster-depth-autorun`: the three real
    # NFL data-ingestion artifacts wired into refresh-worker autoruns
    # 2026-08-20, none of which were allowlisted at the time -- production
    # presence of any of them was unauditable from `/api/ops/artifacts/
    # export` until now. Scoped to `nfl_source/` specifically, same
    # discipline the pattern immediately above already established (a
    # broader `*_source/...` wildcard risks matching an unrelated
    # shallow-depth "rosters"/"depth" dir in another sport's tree, not
    # verified here). `#208`'s lesson still applies: allowlisting PERMITS
    # the transfer, it does not by itself arm any autorun.
    # The nflverse schedule, promoted to a MODEL INPUT 2026-08-20. It carries
    # `spread_line` and `total_line` for every REG game (816/816 across
    # 2023-2025, measured), which is what `syndicate/features/nfl/game_context.py`
    # turns into an implied team total -- the first game-context input the NFL
    # prop model has ever had. Measured on a 2025 holdout, paired on 16,906
    # identical bets, it moves ROI -7.44% -> -6.26%.
    #
    # Allowlisted BECAUSE it became a model input, per model_engine_standard.md
    # 3b: "every model input must be in HOT_ARTIFACT_PATTERNS, or it cannot be
    # read or published through /api/ops/artifacts/* -- which means it cannot be
    # audited on Render at all". An unallowlisted input is an unauditable one,
    # and maintaining this list is part of shipping the input, not follow-up.
    #
    # `#208` as ever: this PERMITS the transfer, it does not make one happen.
    # The per-season schedule, and the one game_context.py actually reads in
    # production. Carries `spread_line` / `total_line`, is written by
    # scripts/fetch_nfl_schedule.py, and is what sources.real_schedule_path and
    # nfl_target_week already use. The nflverse dump on the next line is a
    # local-only fallback (gitignored, no writer in this repo), so WITHOUT this
    # entry the game-context mechanism is inert everywhere that matters.
    "nfl_source/schedule_*.csv",
    "nfl_source/tracking/nflverse/schedules_games.csv",
    "nfl_source/tracking/nflverse/injuries/injuries_*.csv",
    # ESPN GAME-DAY injury statuses (lane `nfl-game-day-injuries`). WRITTEN on
    # refresh-worker by `scripts/fetch_nfl_game_injuries.py`, READ on
    # live-odds-worker by the starting-soon injury trigger in
    # `live_refresh_loop` -- two services, two disks. Unallowlisted, the file
    # never left refresh-worker and the trigger was inert (found 2026-09-28).
    # The date is in the NAME, so live-odds-worker's `pull_hot_artifacts
    # (*<date>*)` in `live_lens_loop` brings it across every tick. The
    # per-game snapshots and `changes.jsonl` stay local: nothing off
    # refresh-worker reads them.
    "nfl_source/tracking/espn/game_injuries/*/statuses_*.json",
    "nfl_source/source_artifacts/data/processed/rosters/roster_*_snapshot.csv",
    "nfl_source/source_artifacts/data/processed/depth/depth_*_snapshot.csv",
    # NFL fantasy-football projection engine (`lane nfl-fantasy-projections`).
    # `model_engine_standard.md` s3: EVERY model input must be allowlisted, or
    # it cannot be read or published through `/api/ops/artifacts/*` -- which
    # means it cannot be audited on Render at all, and every question about it
    # falls back to a local guess. Maintaining this list is part of shipping an
    # input, not follow-up work.
    #
    # One document per season, not per week, deliberately: the allowlist drives
    # publishing as well as reading and this repo's egress history is expensive
    # (`#322`). The usage docs are ~4.7 MB each and there are four.
    # The SERVED artifact: stat lines the web scores per request. This is the
    # one the web dyno actually needs -- the usage/news docs below are worker
    # inputs, allowlisted for auditability rather than for serving.
    "nfl_source/fantasy/nfl_fantasy_projections_*.json",
    "nfl_source/fantasy/nfl_fantasy_usage_*.json",
    "nfl_source/fantasy/nfl_fantasy_news_*.json",
    # The news ARCHIVE: one document per day, append-only. Dated rather than
    # per-season because the point is a growing record -- the text half of the
    # news layer cannot be graded until there is history to grade it against.
    "nfl_source/fantasy/news_archive/nfl_news_*.json",
    "nfl_source/fantasy/nfl_fantasy_input_report_*.json",
    # The engine reads these three nflverse families directly. `schedules_games`
    # and `injuries` are already listed above; roster and depth charts were not,
    # and an unallowlisted input is an unauditable one.
    "nfl_source/tracking/nflverse/roster/roster_*.csv",
    "nfl_source/tracking/nflverse/depth_charts/depth_charts_*.csv",
    # THE SEASON-PROJECTION ARTIFACTS -- THE BOARD'S OWN MODEL OUTPUT FOR BOTH
    # FOOTBALL SPORTS. `lane ncaaf-cfbd-quota-latch`, measured 2026-09-01.
    #
    # Both generators have called `publish_hot_artifact` on their output since
    # 2026-08-19, and BOTH CALLS HAVE BEEN NO-OPS THE ENTIRE TIME, because
    # neither path was ever added here. `generate_smartsim2_nfl_projections.py`
    # says in its own comment "Fixed in both generators together because the
    # allowlist pattern covers both" -- the pattern it names does not exist.
    # That sentence is why this went unnoticed for 13 days: the publish side
    # was written, reviewed, and believed, and the half that PERMITS it was
    # never written. `#208` in reverse -- the usual failure is allowlisting
    # something nothing publishes; this is publishing something nothing
    # allowlists, and it is just as silent.
    #
    # MEASURED, refresh-worker, the run that proved it:
    #   2026-09-01T00:33:24Z  projections_written=51
    #   2026-09-01T00:33:24Z  artifact_path=/opt/render/project/data/ncaaf_source/data/smartsim2_projections_2026_wk1.csv
    #   2026-09-01T00:33:24Z  artifact_published=False
    # No `artifact_publish_error`, so this was the clean "not allowlisted"
    # return, not a network failure. Meanwhile `/ncaaf/api/cards` was serving
    # values byte-identical to the git-committed CSV stamped
    # `generated_at=2026-08-19T22:00:39Z`. NFL is the same
    # (`2026-08-31T21:28:40Z artifact_published=False`), which is why both go in
    # together -- fixing only the sport in front of you is how this class of
    # defect survives in the sibling.
    #
    # The board therefore only ever moved when someone COMMITTED a regenerated
    # CSV and rode a web deploy -- a deploy per model change, which is exactly
    # what the worker autorun exists to avoid.
    #
    # WRITE PATH -> READ PATH, checked rather than assumed, because an entry
    # that lands where nothing reads is inert and looks identical to this bug:
    #   ncaaf  worker writes  <SYNDICATE_DATA_ROOT>/ncaaf_source/data/...
    #          web reads      default_ncaaf_source_root()/"data" ==
    #                         $SYNDICATE_NCAAF_SOURCE_ROOT/data ==
    #                         /opt/render/project/data/ncaaf_source/data  [same]
    #   nfl    worker writes  nfl_artifact_output_root()/... ==
    #                         $SYNDICATE_NFL_SOURCE_ROOT/...
    #          web reads      shared/nfl_game_projections._source_roots()  [same]
    # NFL's shallower layout is `#389`'s doing and is deliberate; the two
    # patterns differ in depth for that reason and are NOT collapsible into one
    # `*_source/` wildcard.
    #
    # Bounded: ~10 KB per file, one file per sport per week. The wildcard also
    # covers prior seasons already on disk (17 files in the ncaaf mirror), a
    # one-time ~170 KB, and `sweep_changed_hot_artifacts` publishes only what
    # CHANGED, so the steady state is one file a day.
    #
    # NOT ADDED: `nfl_source/smartsim2_preseason_projections_*_wk*.csv`. That
    # generator has no `publish_hot_artifact` call at all, so an entry for it
    # would be the inert half of this same defect. `preseason_cards.py` and
    # `game_board_contract.py` both carry comments compensating for its
    # absence via `projection_provenance`; wire the publisher first.
    "ncaaf_source/data/smartsim2_projections_*_wk*.csv",
    "nfl_source/smartsim2_projections_*_wk*.csv",
    # The ratings those projections were built from, for the live re-sim.
    # Allowlisted beside the projections deliberately: the re-sim reads it on a
    # DIFFERENT service from the one that generates it, and an artifact that is
    # written but not allowlisted is invisible to every other service -- the
    # exact shape that left `espn_match_stats.json` off the worker for three
    # weeks while it sat git-tracked in the checkout (2026-09-07).
    "nfl_source/smartsim2_ratings_*_wk*.json",
    # THE SEGMENT DISTRIBUTIONS SIDECAR (`lane s1-football-segment-capture`),
    # beside the projections it was produced from, in the same run, by the same
    # generators. The sim already computed a per-quarter record per seed and
    # both generators discarded it; these carry `{outcome: count}` histograms
    # for `q1..q4 / h1 / h2 / full` so half and quarter markets can later be
    # priced and MEASURED.
    #
    # Allowlisted at the same time as the writer, not afterwards --
    # `model_engine_standard.md` s3: an artifact that is written but not
    # allowlisted cannot be read or published through `/api/ops/artifacts/*`,
    # so it is unauditable on Render. That matters here specifically because
    # the file is written on refresh-worker while every future consumer of it
    # lives on web -- the exact shape that left `espn_match_stats.json` off the
    # worker for three weeks (2026-09-07).
    #
    # `#208` as ever: this PERMITS the transfer, it does not make one happen --
    # and here nothing is even written until
    # `SYNDICATE_FOOTBALL_SEGMENT_DISTRIBUTIONS` is on. The two paths differ by
    # sport because the generators write to different roots (NFL directly under
    # `nfl_source/`, NCAAF under `ncaaf_source/data/`), exactly as their
    # projections CSVs two entries above do.
    "nfl_source/smartsim2_segment_distributions_*_wk*.json",
    "ncaaf_source/data/smartsim2_segment_distributions_*_wk*.json",
    # WHICH NCAAF WEEKS HAVE BEEN PLAYED. `lane ncaaf-games-cache-refresh`,
    # measured 2026-09-01.
    #
    # `ncaaf_target_week` -- "lowest week with an unplayed game" -- read
    # `historical_truth/games_<season>.json.gz` directly, and
    # `ensure_games_cached` writes that file ONCE. The 2026 copy was written
    # 2026-07-21 and still said `completed: False` on 888 of 888 games, so the
    # answer was 1 for the whole season and `_week_is_within_pregame_window`
    # trimmed the board to `week <= 1`: `/ncaaf/api/cards?week=2` and `?week=3`
    # both served "2026 Week 1" while projection artifacts existed for weeks
    # 1-13 and 15.
    #
    # THE CACHE ITSELF CANNOT BE THE TRANSFER. Refreshing it fixes the worker's
    # disk only, and this publisher cannot carry it: below
    # `_PUBLISH_STREAM_MIN_BYTES` a file goes up as `read_text(encoding="utf-8")`
    # and the 39 KB gzip raises `UnicodeDecodeError` -> SKIP_READ_FAILED. So the
    # worker derives per-week played/unplayed COUNTS -- small, JSON, and the
    # platform's own statement rather than a mirror of a vendor payload -- and
    # web reads those instead of calling CFBD from a request handler.
    #
    # WRITE PATH -> READ PATH: both sides call
    # `week_state.week_state_path(season)`, which is `ncaaf/sources.data_path`,
    # which is `$SYNDICATE_NCAAF_SOURCE_ROOT/data/week_state/...` ==
    # /opt/render/project/data/ncaaf_source/data/week_state/... on both
    # services. ONE function, so the two cannot drift -- the sibling entry
    # above was inert for 13 days because two different expressions were
    # believed to name one location.
    #
    # Bounded: one ~2 KB file per season, rewritten daily by the projection
    # generator, and `sweep_changed_hot_artifacts` publishes only what changed.
    "ncaaf_source/data/week_state/ncaaf_week_state_*.json",
    # THE NCAAF LIVE RE-SIM'S RATING INPUT. `lane ncaaf-live-resim-wire`,
    # measured 2026-09-05.
    #
    # Allowlisted BECAUSE it is a MODEL INPUT, per model_engine_standard.md 3b,
    # the same clause the nflverse schedule entry above cites: an input that is
    # in neither list cannot be read or published through
    # `/api/ops/artifacts/*`, which means it cannot be audited on Render at all.
    # `syndicate/features/ncaaf/live_resim.py` prices its live moneyline off
    # `sp_offense_defense_rating` pairs derived from this file and REFUSES the
    # game by name when a team is missing from it -- so "was the rating there"
    # is a question production has to be able to answer.
    #
    # WRITE PATH -> READ PATH, checked rather than assumed, and the two are NOT
    # the same file today:
    #   generator  `scripts/generate_smartsim2_ncaaf_projections.sp_ratings_cache_path`
    #              resolves off `__file__`, so on Render it writes
    #              /opt/render/project/**src**/data/ncaaf_source/historical_truth/
    #              -- the EPHEMERAL CHECKOUT. Confirmed on refresh-worker's own
    #              logs 2026-09-04T01:03:29Z and 2026-09-05T01:15:49Z, both
    #              `source=api ... cached=/opt/render/project/src/...`, i.e. the
    #              cache was empty each time because the prior deploy erased it.
    #   re-sim     `run_refresh_worker._ncaaf_sp_ratings_durable_path` mirrors it
    #              to `default_ncaaf_source_root()/historical_truth/`, which is
    #              `$SYNDICATE_NCAAF_SOURCE_ROOT` ==
    #              /opt/render/project/data/ncaaf_source  -- the MOUNTED disk,
    #              == `ncaaf_source/historical_truth/...` relative to
    #              `data_root()`, which is what this pattern matches.
    # THIS ENTRY COVERS THE MIRROR, NOT THE GENERATOR'S COPY, and only the
    # mirror is under `data_root()` at all -- a pattern cannot match a path
    # outside it (`relative_to_data_root` returns None), so an entry aimed at
    # the checkout copy would have been the inert half of the same defect the
    # `smartsim2_projections` note above records.
    #
    # `#208` as ever: this PERMITS the transfer, it does not make one happen.
    # Bounded: one ~9 KB JSON per season (138 teams), rewritten at most daily by
    # the re-sim's 24-hour staleness bound, and `sweep_changed_hot_artifacts`
    # publishes only what CHANGED.
    "ncaaf_source/historical_truth/sp_ratings_*.json",
    # THE NCAAF GAME CARD'S PLAYER BOX SCORE. `lane ncaaf-player-stats-wiring`,
    # 2026-09-09.
    #
    # `syndicate/features/ncaaf/player_stats_refresh.py` (entry point
    # `scripts/refresh_ncaaf_player_game_stats.py`) refreshes the CFBD
    # player-game-stats snapshot per completed week on refresh-worker;
    # `_ncaaf_player_box_section` in `syndicate/features/ncaaf/cards.py` reads it
    # on WEB and joins STRICTLY on the card's own season. So a snapshot that
    # never crosses the service boundary renders a stated empty state on every
    # current-season card no matter how current the worker's copy is.
    #
    # CHECKED BEFORE ADDING, not assumed: no existing pattern in this tuple
    # matched this path. The nearest sibling is
    # `*_source/source_artifacts/data/processed/team_registry/*.csv`, which stops
    # at its own directory name.
    #
    # THE ENTRY IS A LITERAL PATH, ON PURPOSE. There is exactly ONE file in that
    # directory and its name is fixed --
    # `sources.player_game_stats_snapshot_path()` takes no arguments. In fnmatch
    # `*` CROSSES `/` (the `roster_objs` note at the top of this tuple is the
    # worked example), so any wildcard here would reach further than the one
    # artifact it is meant to carry, into a directory a future producer may
    # share. A literal cannot, and this repo has a `_publish_refused_as_empty`
    # guard precisely because publishing the wrong thing has cost before.
    #
    # NO SERVING HAZARD -- the `#413` test, applied rather than skipped. Web's
    # reader joins on season and REFUSES a season it does not match, so the
    # PRESENCE of a fresher file cannot freeze or fabricate a box score. Contrast
    # `raw/statsapi/feed_live`, where presence IS the trigger and which is
    # export-only forever. That is why this belongs on the HOT list and not the
    # read-only one.
    #
    # `#208` AS EVER: this PERMITS the transfer, it does not make one happen --
    # and on refresh-worker there is no blanket sweep at all
    # (`sweep_changed_hot_artifacts`'s only production caller is
    # `live_lens_loop`, on another service). The push is an explicit
    # `publish_hot_artifact` call at the end of
    # `scripts/refresh_ncaaf_player_game_stats.py`, the same shape
    # `build_nfl_roster_snapshot.py` already uses.
    #
    # SIZE, measured not guessed: 4,198,470 B at 35,829 rows == ~117 B/row, so a
    # full 2026 season on top of 2025 lands near ~13 MB -- just ABOVE
    # `_PUBLISH_MAX_BYTES` (12 MiB). The direct call streams and never consults
    # that ceiling (see the `book_grid` note at `_FAILED_DIRECT_PUBLISH`), so the
    # transfer keeps working; what is lost past that point is the SWEEP's
    # repair-on-failure. Stated here so a future stale-snapshot complaint starts
    # in the right place.
    "ncaaf_source/source_artifacts/data/processed/player_game_stats/ncaaf_player_game_stats_snapshot.csv",
    # NCAAF PLAYER-PROP PROJECTIONS (lane `ncaaf-player-data`, 2026-09-18).
    # Built on refresh-worker by `ncaaf/prop_projections.py` at the end of the
    # player-stats refresh above, which publishes it itself (`#208`: this entry
    # only PERMITS the transfer). Read by web's NCAAF prop board join and Ask's
    # player_sim layer. The producer never writes an empty file; readers only
    # read the game's own week or an earlier one, so HOT, not export-only.
    # Checked with the real matcher: no existing entry matched it, and it
    # matches no smartsim2/week_state/oddsapi path. 1.15-2.12 MB per week
    # (2025 checkout, weeks 2-16).
    "ncaaf_source/data/ncaaf_prop_projections_*_wk*.json",
    # THE NCAAF GAME CARD'S PER-SIDE SIM PLAYER PROJECTIONS.
    # `lane ncaaf-roster-snapshot-publish`, 2026-09-09.
    #
    # `scripts/build_ncaaf_roster_snapshot.py` writes the CFBD-derived roster
    # snapshot on the worker; `_roster_index_cached` in
    # `syndicate/features/ncaaf/player_projections.py` reads it on WEB and joins
    # STRICTLY on the card's own season. `16d5d811` shipped the per-side
    # projection tables and they render on all 51 cards with ZERO rows and an
    # honest body -- "The 2026 roster snapshot carries no skill-position players
    # for <team>." MEASURED 2026-09-09 23:2xZ: that empty state is CORRECT. The
    # code works; the file is simply not on web.
    #   local  15,496 rows for 2026 across 138 teams (44,395 total with 2025)
    #   web    `/api/ops/artifacts/export?pattern=ncaaf_source/**/
    #          ncaaf_roster_snapshot.csv` -> 0 artifacts
    #
    # CHECKED BEFORE ADDING with the real matcher, not assumed: NONE of the 181
    # existing entries matched this path. The three that mention a roster or a
    # sibling `processed/` directory all stop short of it --
    # `*_source/source_artifacts/data/processed/team_registry/*.csv` stops at its
    # own directory name, and both `nfl_source/.../rosters/roster_*_snapshot.csv`
    # and `nfl_source/tracking/nflverse/roster/roster_*.csv` are the other sport.
    #
    # THE ENTRY IS A LITERAL PATH, ON PURPOSE -- the same reason the
    # `player_game_stats` entry above is one. There is exactly ONE file in that
    # directory and its name is fixed: `sources.roster_snapshot_path()` takes no
    # arguments. In fnmatch `*` CROSSES `/` (the `roster_objs` note at the top of
    # this tuple is the worked example), so any wildcard here would reach further
    # than the single artifact it is meant to carry, into a directory a future
    # producer may share. It must also not swallow `team_registry/*.csv`, which
    # is separately allowlisted and stays that way; a literal cannot reach it.
    #
    # NO SERVING HAZARD -- `#413`'s test applied rather than skipped. Web's
    # reader filters every row on the requested season and drops anything else,
    # so the PRESENCE of a fresher file cannot fabricate or freeze a projection;
    # the worst it can do is show the season it actually contains. Contrast
    # `raw/statsapi/feed_live`, where presence IS the trigger and which is
    # export-only forever. So this belongs on the HOT list, not the read-only
    # one.
    #
    # `#208` AS EVER: this PERMITS the transfer, it does not make one happen --
    # and on refresh-worker there is no blanket sweep at all
    # (`sweep_changed_hot_artifacts`'s only production caller is
    # `live_lens_loop`, on another service). NOTHING published this path before
    # today, checked: `build_ncaaf_roster_snapshot.py` had no
    # `publish_hot_artifact` call of any kind. The push is now an explicit,
    # UNCONDITIONAL call at the end of that script, the same shape
    # `build_nfl_roster_snapshot.py` already uses -- unconditional so a stale
    # bootstrapped copy on web converges on the next completed build rather than
    # only when a flag happens to be set.
    #
    # SIZE, measured not guessed: 2,588,538 B at 44,395 rows == ~58 B/row, so
    # 2025 plus a FULL 2026 lands near ~3.4 MB -- comfortably under
    # `_PUBLISH_MAX_BYTES` (12 MiB), and it would take four more accumulated
    # seasons to approach it. Unlike the `player_game_stats` sibling this one is
    # not near the bound. If it ever crosses, the direct call streams and never
    # consults that ceiling (see the `book_grid` note at `_FAILED_DIRECT_PUBLISH`)
    # so the transfer keeps working; what is lost past that point is the SWEEP's
    # repair-on-failure.
    "ncaaf_source/source_artifacts/data/processed/roster/ncaaf_roster_snapshot.csv",
    # `#310`, DIAGNOSTIC. The WNBA grader's actual result inputs, and the file
    # both recon builders are built from. Until now `recon_games_*`,
    # `recon_props_*` and dated `boxscores_*` were in no pattern here (only the
    # UNDATED `boxscores_history.csv`, two blocks down), so they could never
    # cross services and could never be inventoried from web -- meaning an
    # `/api/ops/artifacts/export` query returning nothing for them was an
    # ALLOWLIST ARTIFACT, not evidence of absence. That is the specific hole
    # that stopped this lane proving whether WNBA's zero graded rows are a
    # missing producer or a missing join.
    #
    # #208'S LESSON, CARRIED DELIBERATELY: allowlisting PERMITS a transfer, it
    # does not MAKE one happen. Adding these does not by itself publish
    # anything.
    #
    # WHAT SHOULD CHANGE: `sweep_changed_hot_artifacts` on the writing service
    # now has these in scope, so after the next WNBA refresh cycle writes them,
    # `?names_only=1&pattern=*wnba_source/data/processed/recon_*` should return
    # a non-empty listing on web.
    # WHAT WOULD PROVE IT DID: that listing being non-empty. If it stays empty
    # AND `/api/ops/wnba/artifact-counts` reports `boxscores_present: true` with
    # `recon_games: false` for the same date, the files are genuinely not being
    # produced -- the builders had their precondition and wrote nothing -- and
    # that is a producer defect, not a visibility one. Those two readings are
    # otherwise indistinguishable, which is why both are named here.
    # WNBA ONLY, and the glob is `boxscores_2*` so it takes the small dated
    # per-slate files and never `boxscores_history.csv` (NBA's is ~20MB and is
    # deliberately excluded two blocks down). A `*_source/` wildcard here would
    # pull NBA's and NHL's dated boxscores into every sweep as well, and web is
    # already OOMing at 2Gi on oversized payloads (`#302`) -- widening this is a
    # separate decision with its own measurement, not a free side effect of a
    # WNBA diagnostic.
    "wnba_source/data/processed/recon_games_*.csv",
    "wnba_source/data/processed/recon_props_*.csv",
    "wnba_source/data/processed/boxscores_2*.csv",
    "wnba_source/source_artifacts/data/processed/recon_games_*.csv",
    "wnba_source/source_artifacts/data/processed/recon_props_*.csv",
    "wnba_source/source_artifacts/data/processed/boxscores_2*.csv",
    # `recon_quarters_*` settles the half- and quarter-total markets
    # (`live_lens_local::_actual_total` reads `actual_q1..q4_total` and
    # `actual_h1/h2_total` from it, and from nothing else). It was absent from
    # this list while its two siblings were present, so once
    # `scripts/build_wnba_recon.py` began producing it the file would have sat
    # on the worker disk and never reached web -- the exact shape of gap this
    # block already exists to close. Added 2026-08-31 with the producer, not
    # after the first period-total reads zero.
    "wnba_source/data/processed/recon_quarters_*.csv",
    "wnba_source/source_artifacts/data/processed/recon_quarters_*.csv",
    # `linescores_<date>.json` is the per-quarter sidecar `build_wnba_boxscores`
    # writes beside the final box (2026-09-08, lane restore-measurement) and the
    # ONLY thing `bet_status_wnba` grades a q1..q4/h1/h2 segment order from. The
    # path is one spelling, `bet_status_wnba.linescores_relative_path`, imported
    # by the producer. Settlement reads it worker-local, so grading does not
    # need this entry; export/mirroring does, and an absent entry would make the
    # sidecar invisible from web while the grader quietly used it. Dated glob,
    # same shape as `boxscores_2*` above, so no history file can match.
    "wnba_source/data/processed/linescores_2*.json",
    "wnba_source/source_artifacts/data/processed/linescores_2*.json",
    # Same set again, one directory shallower: some sports (confirmed for WNBA)
    # write their processed artifacts straight to "<sport>_source/data/processed/"
    # rather than nesting under a "source_artifacts" nested root, so the patterns
    # above alone silently match zero files for those sports.
    "*_source/data/live_lens/live_lens_report_*.json",
    "*_source/data/live_lens/render_sync/*.json",
    "*_source/data/live_lens/live_lens_projections_*.jsonl",
    "*_source/data/live_lens/live_lens_signals_*.jsonl",
    # `#514`'s twin of the entry in the block above. Both depths are needed:
    # the two live_lens families immediately above are declared at both, and a
    # sport whose root resolves to the shallow layout would otherwise transfer
    # its projections and silently drop its momentum.
    "*_source/data/live_lens/live_momentum_*.jsonl",
    "*_source/data/live_lens/momentum_events_*.json",
    # Fitted model calibration, read by the engines at build time. Disk-backed
    # under SYNDICATE_DATA_ROOT and allowlisted here because an input that is
    # not in this list cannot be published to the worker OR audited through
    # /api/ops/artifacts/*, which makes every question about it a local guess.
    "*_source/calibration/*.json",
    # The staked-probability blend profile (lane pricing-plane-v1, P2, 2055798c)
    # lives at the DATA ROOT, not under a sport tree, because its cells span
    # sports; the glob above cannot match it. Declared single-entry write under
    # this file's region-split convention. Absent profile = beta 0 = bit-identical.
    "calibration/staked_probability_profile.json",
    "*_source/data/processed/recommendations*.json",
    "*_source/data/processed/recommendations*.csv",
    "*_source/data/processed/props_recommendations*.json",
    "*_source/data/processed/props_recommendations*.csv",
    "*_source/data/processed/game_cards_*.csv",
    "*_source/data/processed/cards_sim_detail_*.json",
    "*_source/data/processed/cards_props_snapshot_*.json",
    "*_source/data/processed/smart_sim_*.json",
    "*_source/data/market/*.json",
    "*_source/data/processed/season_betting_card_manifest_*.json",
    "*_source/data/processed/live_player_lens_tuning_*.csv",
    "*_source/current_week.json",
    # #43. The intelligence board state, moved off the keyvalue store. It is
    # data, not coordination state: measured at 15.5MB for 150 candidates
    # against an 8MB ceiling the store cannot be raised past (~9MB closes the
    # connection). Deduplication could not close that -- the payload is five
    # near-copies of the candidate list and they are enriched differently, so
    # they are not aliasable. This path already moves tens of MB routinely and
    # matches the stated architecture: workers write artifacts, web reads them.
    "reports/intelligence/intelligence_state.json",
    "reports/intelligence/intelligence_state_*.json",
    # The CLV opening ledger. refresh-worker records the price we PUBLISHED for
    # each market (audit §7 #1) and web is the only place it can be inspected --
    # the same worker-writes/web-reads split the settlement inputs above sit in.
    #
    # Bounded by DISTINCT MARKETS PER DAY rather than by ticks (first-sighting
    # only), which is why it is allowlisted at all -- but "small" is NO LONGER
    # TRUE and the number that said so was 345x stale.
    #
    # THE ORIGINAL NOTE, kept because it is what the sizing decision rested on:
    # "584 bytes/record, ~90KB a day", against the evaluation chunk ledger's
    # 40,555 bytes/record.
    #
    # MEASURED 2026-09-20 on web's disk (`/api/ops/artifacts/export`, lane
    # `pull-window-dated-scope`, after lane `layer2-line-movement-scoring`
    # reported it): **09-19 is 31.1 MB and 09-20 is 15.7 MB**, and the export
    # REFUSES both -- `count 0, oversize_skipped 1, oversize_bytes 31,120,228`
    # -- because it caps a single file at 8 MiB. Every day since 2026-09-01 is
    # over that cap. So this pattern still PERMITS the worker->web push (the
    # files are on web's disk), while the CONTENT export of it returns nothing,
    # which is a backup hole rather than a live-path failure.
    #
    # NOT ESTABLISHED: whether `pull_hot_artifacts` is affected too. The files
    # being present on web is consistent with the sync working; nobody has
    # measured it. Do not infer it from this comment.
    #
    # `#208`'s lesson applies here as it does everywhere in this tuple:
    # allowlisting PERMITS the transfer, it does not make one happen.
    # `record_openings` calls `publish_hot_artifact` itself, and only when it
    # actually wrote something.
    "reports/intelligence/clv_openings/*.jsonl",
    # The DEPARTURE log beside it (`clv_departure_ledger`, lane
    # `layer2-live-scorecard-gate`, 2026-09-13): which +EV prices LEFT the Layer 2
    # board between builds, so "was it still there to bet" is measured by the
    # service that builds the board instead of by a PC polling it. Bounded the
    # same way -- by distinct markets that leave per day, plus one heartbeat per
    # build -- under an 8 MiB tripwire in the producer. `.jsonl` ONLY: the
    # `<date>.state.json` beside it is rewritten whole every build and must never
    # be swept. `record_departures` publishes it itself, only when a market left
    # or came back. Web must carry this pattern BEFORE refresh-worker pushes, or
    # the push is refused as not allowlisted.
    "reports/intelligence/clv_departures/*.jsonl",
    # The PRICE TRAIL beside the two ledgers above (lane
    # `layer2-line-movement-scoring`, session 105fd5dd, 2026-09-20): the
    # per-market price path a movement score is computed from. Added by lane
    # `pull-window-dated-scope`, which holds this module, at that lane's request
    # and on its owner's user decision -- the pattern list itself is unheld, and
    # this lane recorded "no objection" to the same shape for
    # `model-scorecard-cron` and `prop-evidence-parity` on 2026-09-17.
    #
    # THIS ENTRY IS INERT FOR THE TRAIL TODAY, and the ceiling is NOT why.
    # MEASURED 2026-09-20 17:36Z, the positive/negative contrast rather than an
    # absence: on refresh-worker `PUBLISH_OK` 339 (its per-path direct
    # publishes) but `publishedArtifacts` **0** and `PUBLISH_SKIPPED_UNCHANGED`
    # **0** since 16:30Z, while live-odds-worker emits both constantly. So NO
    # SWEEP RAN ON refresh-worker IN THAT 75-MINUTE WINDOW -- which is NOT the
    # same as never, and the stronger claim was wrong when this lane first wrote
    # it. The MAIN LOOP there does not sweep; a sweep reaches that service only
    # from a SPAWNED JOB -- `publish_changed_hot_artifacts` at
    # `run_queued_refresh_job.py:229/241` (spawned by `_spawn_pending_job`,
    # `run_refresh_worker.py:4174`) and `run_mlb_daily_sim_job.py:666`. Those are
    # rare: `run_refresh_worker.py:4183` measured the queued path at **0 samples
    # >0 in 1.5 h** while the autorun path took 33. So the trail reaches web
    # INTERMITTENTLY at best, and silently truncated above 12 MiB when it does --
    # partial data that reads as data, which is worse than not arriving.
    # `pipeline/layer2_shortlist.py`
    # writes the trail THERE (`[clv_price_trail] TRAIL date=2026-09-20
    # rows_in=4956 written=1182` at 17:14:36Z), with no `publish_hot_artifact`
    # call of its own. A file that is neither swept nor directly published does
    # not travel at any size.
    #
    # Which service sweeps is a FLAG, not a fact of the code: `live_lens_loop`
    # and `live_refresh_loop` both call the sweep (`live_refresh_loop.py:5993`
    # calls itself "one of FOUR paths into that sweep"), and both runners call
    # `start_live_lens_loop()` behind `SYNDICATE_ENABLE_LIVE_LENS_LOOP`. So do
    # not settle this from the source -- read the positive markers per service.
    #
    # The entry STAYS: it is harmless, it is required the moment the trail is
    # published by any route, and removing it guarantees nothing transfers.
    # Reported and corrected by lane `layer2-line-movement-scoring`; this lane
    # had earlier read the trail's absence from `SWEEP_SKIPPED` as "producer not
    # deployed", which was WRONG on both halves -- it is deployed (`aebc040d`
    # carries the module and 3 `record_price_trail` call sites), and the absence
    # is unreachability, not a file that fits.
    #
    # The ceiling below is real but SECONDARY for this path, and binds the
    # swept services: the sweep obeys `_PUBLISH_MAX_BYTES` (12 MiB) and
    # `_publish_skip_reason` returns
    # `too_large:<size>` UNLESS the path sits in `_FAILED_DIRECT_PUBLISH`, which
    # only a FAILED DIRECT publish ever populates. `clv_openings` clears the
    # ceiling because it calls `publish_hot_artifact` itself
    # (`clv_opening_ledger.py:369-371`); `clv_price_trail.py` has NO such call
    # (verified 2026-09-20), so it can never enter that set and the ceiling has
    # no fallback for it.
    #
    # The failure mode is therefore NOT a clean refusal: the trail publishes
    # while under 12 MiB and is skipped above it, so web ends up with a copy
    # TRUNCATED IN TIME -- the morning without the evening -- which reads as
    # complete. For a forward-CLV harness that is the wrong half, since the
    # observations nearest the close are the ones lost.
    #
    # NOT MEASURED: whether the trail crosses 12 MiB at all. `clv_openings` runs
    # 15.7-31.1 MB at ~1,053 bytes/record; a trail record is ~150 bytes, so it
    # may sit comfortably under. Two independent ways to settle it once anything
    # deploys: `record_price_trail`'s `bytes_on_disk`, and this sweep's own
    # `skipped` counter with reasons. Reported by lane
    # `layer2-line-movement-scoring`, whose first read (that the trail could
    # never publish at all) it then retracted; the ceiling is the real ceiling.
    #
    # Allowlisting PERMITS the transfer; the producer still has to publish.
    "reports/intelligence/clv_price_trail/*.jsonl",
    # The PRE-PUBLICATION population (`opportunity_population_ledger`, lane
    # `accuracy-assessment-0914`, user decision "Build it for all sports"): every
    # candidate a Layer 2 build priced, published or not, first sighting per side per
    # day, so buckets can be graded without the publication filter. Bounded the same
    # way as the two ledgers above -- by distinct markets per day -- in ~320 B records,
    # written to PARTS that close at 4 MiB under a 64 MiB/day tripwire, and only parts
    # written in a build are pushed. `.jsonl` ONLY: the `<date>__<sport>.keys` dedup
    # sidecar beside them is never swept. The producer is default-OFF
    # (`SYNDICATE_OPPORTUNITY_POPULATION_LEDGER`); web must carry this pattern BEFORE
    # refresh-worker is switched on, or its pushes are refused.
    "reports/intelligence/opportunity_population/*.jsonl",
    # The daily MODEL SCORECARD (lane `model-scorecard-cron`, 2026-09-17): the Render cron
    # `model-scorecard` publishes its dated scorecard (JSON + markdown, no ISO date in the name
    # so the date-scoped worker pulls skip it), its incremental grading state, and the
    # validated-bucket overlay the Layer 2 scorer reads (`skill_overlay`). EXPLICIT names, not
    # an open `reports/model_scorecard/*`: `artifact_walk.iter_pattern_matches` lists each
    # pattern's parent on EVERY export walk and stats each match, so an open family that
    # accumulates costs every request (review by session 0f5b256e, 2026-09-17). Growth is two
    # dated files a day plus one weekly report; the state is one file pruned to 35 days.
    "reports/model_scorecard/model_scorecard_*.json",
    "reports/model_scorecard/model_scorecard_*.md",
    "reports/model_scorecard/measured_bucket_skill_overlay.json",
    "reports/model_scorecard/state/scorecard_state.json.gz",
    "reports/model_scorecard/weekly/weekly_backtests_*",
    # The SHADOW shared cell grade (`scripts/publish_cell_grades.py`; display only, step 2): the latest JSON the
    # `/api/evaluation/cell-grades` route serves. EXPLICIT name: the dated copies and the short disagreement list stay
    # on the worker's disk (the publisher reads the dated copies there for hysteresis).
    "evaluation/cell_grades/cell_grades_latest.json",
    # Syndicate Fair v1 params (`#736` Phase 1, lane `syndicate-decision-engine`): the DecisionRecord reads them to
    # RECORD sigma_fair_v1 / p_fair_v1 in shadow (never for EV, pricing or staking). One file, explicit name.
    "reports/syndicate_fair/syndicate_fair_v1_params.json",
    # The PROJECTED evaluation ledger (`evaluation_ledger_projection.py`). This
    # is the only form of the ledger that can cross to web at all: the RAW
    # chunks are 95-332 MB/day against the 12 MiB `_PUBLISH_MAX_BYTES` below,
    # 8-27x over, and refresh-worker serves no HTTP of its own, so nothing else
    # can carry them. Allowlisting the raw chunks instead would 404 forever --
    # `/api/ops/artifacts/stream` gates on `target.is_file()` against WEB's
    # disk, which never holds them.
    #
    # Bounded by the PROJECTION, not by hope: `_project_evaluation_record`
    # keeps ~20 scalars, and that cost SATURATES at ~560 B/record regardless of
    # how fat the source record is (measured over 1,463 records: raw quartiles
    # 11,397 -> 566 B, 12,336 -> 563 B, 13,226 -> 558 B). Against production's
    # 42,595 B/record density a typical 250 MB chunk projects to ~3.3 MB and
    # the largest 332 MB one to ~4.4 MB -- under `_PUBLISH_STREAM_MIN_BYTES`
    # (4 MiB), so the ordinary JSON envelope carries them, and a 3.6x margin
    # under the sweep ceiling.
    #
    # This is the `clv_openings` case above, not the `odds_events` case it
    # refuses: bounded by DISTINCT RECORDS PER DAY through a fixed field list,
    # not by ticks. The producer prints `PROJECTION_OVER_CEILING` if a
    # projection ever lands near 12 MiB, which is the falsifier for that sizing.
    "reports/intelligence/evaluation_ledger_projected/*.jsonl",
    # #83's bounded per-date steam record. capture_phase and steam detection
    # are otherwise only observable through the raw per-observation lifecycle
    # log (odds_events/<date>.jsonl), which reached 1.2GB in a single day
    # (odds_lifecycle.py) -- allowlisting that would reproduce the exact
    # oversized-payload pattern that caused #43/#50/#54. This file is the
    # opposite by construction: capped at the newest 200 events
    # (_STEAM_EVENTS_KEEP in odds_refresh_tracking.py), each event carrying
    # capture_phase directly, so it is the cheap, bounded way to verify both
    # without exporting bulk data.
    "reports/steam/steam_events_*.json",
    # Same-moment odds-events-coverage diagnostic for the pitcher live-lens
    # investigation (see fetch_mlb_oddsapi_local.py::_diagnose_live_events_coverage):
    # OddsAPI's raw/date-filtered event counts vs. MLB's own schedule-derived
    # live count, written on whichever service runs the odds-refresh
    # subprocess. Tiny (a handful of ints per date), so allowlisting it is
    # cheap; without this it is only readable on the writing service's own
    # disk, and the writer isn't necessarily the one this is investigated from.
    "reports/mlb_odds_diag/live_events_coverage_*.json",
    # #207. Same-moment provenance of odds_history as it exists on the ODDS
    # WORKER's own disk. odds_history is written to three paths and the third
    # (reports/odds_control_plane/odds_history/) sits outside data_root() by
    # construction, so it can never be allowlisted and never crosses services --
    # meaning web literally cannot see the copy the writing service keeps. This
    # tiny summary (book counts, bookmaker-coverage %, closing-capture %) is the
    # only way to compare what the odds worker CAPTURES against what web
    # RECEIVES, which is what decides whether #205/#206's single-book and
    # missing-closing-line findings are a capture defect or a publish defect.
    "reports/mlb_odds_diag/odds_history_provenance_*.json",
    # `soccer-odds-capture-cadence-gap`. `_launch_autorun_soccer_pregame_refresh`
    # (run_live_odds_refresh_worker.py) writes this status file on
    # live-odds-worker's OWN disk after every 4h attempt -- epoch, runStamp,
    # artifactsDir, and any contention/launch error. It is the one artifact
    # that would show WHY a cycle failed directly rather than by inference:
    # confirmed live 2026-08-19 via `render_logs.py` (the worker's own stdout,
    # not this file) that 3 of that day's cycles reported `steps=0` with no
    # error -- this file's `epoch`/`error` history is the next thing needed to
    # tell "genuinely zero steps attempted" from "the reporting code's own
    # parse of the result artifact doesn't match what a pregame child writes".
    # Tiny by construction (one small JSON, overwritten each cycle, same shape
    # as `hot_artifact_pull_watermark.json` two entries below).
    # A refresh run's OWN RESULT. Added 2026-08-21 after a triggered NFL refresh
    # could not be diagnosed from outside at all.
    #
    # THE SPECIFIC DEAD END. `nfl_schedule_refresh` was added to
    # `_build_nfl_steps` and deployed; the run launched (03:53:40Z,
    # `--sports nfl --phase pregame`) and web's `schedule_2026.csv` never moved
    # off its boot copy across 14 polls. Whether the step RAN and failed, or
    # never ran, was unanswerable, because BOTH channels that would say are
    # invisible from web:
    #   - the child's stdout goes to `--stdout-path` on the WORKER's disk and
    #     never reaches Render's log collector, so a missing `games_written=`
    #     line is a fact about the emitter, not the step;
    #   - this file, which captures that stdout (including the
    #     `[refresh_odds_sources] START step=<name>` / `END step=<name>` trace)
    #     plus `ok`/`returnCode`, was not allowlisted.
    # That is exactly `model_engine_standard.md` 3b's "unallowlisted =
    # unauditable", applied to the diagnostic rather than to a model input.
    #
    # Bounded on purpose: these are ~4-20KB each (measured on a real run dir),
    # and the glob is per-segment so it cannot walk the whole reports tree.
    # `#208` as ever -- this PERMITS the read, the worker still has to write it.
    "reports/migration_runs/*/odds_refresh_*/odds_refresh.json",
    "reports/migration_runs/*/odds_refresh_*/odds_refresh.stderr.txt",
    "reports/migration_runs/*/odds_refresh_*/refresh_and_gate_run.json",
    "reports/migration_runs/*/odds_refresh_*/refresh_job_status.json",
    "reports/refresh_status/latest/soccer_pregame_autorun_status.json",
    # MLB's vendored daily sim (vendor/mlb_bettingv2/tools/daily_update.py,
    # triggered from live_refresh_loop.py's MLB daily-sim gate) writes under
    # data/daily/, data/manager/, data/park/, data/umpire/ -- none of which
    # the processed/live_lens/market patterns above cover. Bulk/historical
    # paths (data/cache, data/raw/statcast, data/eval/seasons/...) are
    # deliberately excluded here, consistent with this module's "no
    # bulk/historical data" constraint above.
    "*_source/source_artifacts/data/daily/daily_summary_*.json",
    "*_source/source_artifacts/data/daily/ladders/daily_ladders_*.json",
    "*_source/source_artifacts/data/daily/top_props/daily_top_props_*.json",
    "*_source/source_artifacts/data/daily/lineups_last_known_by_team.json",
    # Daily odds/lineup snapshots: confirmed live reads on web -- MLB cards.py
    # reads snapshots/<date>/{oddsapi_game_lines,oddsapi_hitter_props,
    # oddsapi_pitcher_props,lineups}.json for market tiles and lineup state,
    # and hr_targets.py walks the date dir. These are written worker-side by
    # refresh_mlb_oddsapi.py; without publishing them the web board renders
    # ml/totals as null (observed 2026-07-16). Small per-date JSONs, not bulk.
    "*_source/source_artifacts/data/daily/snapshots/*/*.json",
    # The odds-refresh RECORD, one small JSON rewritten every pass
    # (refresh_mlb_oddsapi.py's `latest_refresh_oddsapi.json`). It carries
    # `frozenPregame` -- the freeze's own list of every destination it copied,
    # per family -- which is the only direct answer to "did the pregame seal
    # fire, and for which markets".
    #
    # Added 2026-08-31 (`#611`) because that question was unanswerable from
    # outside: the prop seal has produced nothing since 2026-08-16, and
    # verifying why meant inferring from file sizes and card `inputs` because
    # neither `market/oddsapi/**` nor this record was reachable. Two successive
    # hypotheses were built on an export returning nothing, and BOTH were wrong
    # -- an unallowlisted path is structurally invisible, not absent.
    #
    # Allowlisting PERMITS the transfer and nothing more (see the note above);
    # refresh_mlb_oddsapi.py publishes this explicitly, the same way it already
    # publishes its live-lens report and render-sync payload.
    "*_source/source_artifacts/data/live_lens/cron_meta/latest_refresh_oddsapi.json",
    "*_source/data/live_lens/cron_meta/latest_refresh_oddsapi.json",

    # Per-game sim artifacts: cards.py hydrates output segments and starter
    # ladder badges from data/daily/sims/<date>/sim_*.json (and game detail
    # rides the same lookup). In the GHA era these reached web via git sync;
    # worker-centric sims left them stranded worker-side, so compact cards
    # rendered without sim tiles (observed 2026-07-17). ~200-400KB per game,
    # current + next day only -- not the bulk/historical case above.
    "*_source/source_artifacts/data/daily/sims/*/sim_*.json",
    "*_source/source_artifacts/data/manager/manager_tendencies.json",
    "*_source/source_artifacts/data/manager/probable_pitcher_overrides.json",
    "*_source/source_artifacts/data/park/park_factors.json",
    "*_source/source_artifacts/data/umpire/umpire_factors*.json",
    "*_source/data/daily/daily_summary_*.json",
    "*_source/data/daily/ladders/daily_ladders_*.json",
    "*_source/data/daily/top_props/daily_top_props_*.json",
    "*_source/data/daily/lineups_last_known_by_team.json",
    "*_source/data/daily/snapshots/*/*.json",
    "*_source/data/daily/sims/*/sim_*.json",
    "*_source/data/manager/manager_tendencies.json",
    "*_source/data/manager/probable_pitcher_overrides.json",
    "*_source/data/park/park_factors.json",
    "*_source/data/umpire/umpire_factors*.json",
    # #68. The per-date betting-card payload. It lives UNDER data/eval/seasons,
    # which the comment above excludes as bulk/historical -- correctly for that
    # tree in general, and wrongly for this one file, which is a small
    # per-date artifact that merely happens to be stored there (measured:
    # 5.4KB for a full slate, one per day, same category as
    # daily_summary_*.json two blocks up).
    #
    # Excluding it had a large consequence. mlb/cards.py's
    # _betting_payload_by_game reads exactly this file, and it is the ONLY
    # source of game["markets"] -- which _mlb_game_market_recommendation_rows
    # turns into the game_market_recommendations that
    # _game_bet_candidates_from_game reads. Measured on refresh-worker
    # 2026-07-26: BETTING_PAYLOAD_READ exists=False, betting_game_count 0,
    # every MLB market block 0, MLB contributing nothing to the board, while
    # web served the same games with a full 7-key markets dict. Not
    # allowlisted meant neither the push nor the pull could ever move it, so
    # the worker could not converge no matter how long it ran.
    #
    # Deliberately narrow: scoped to the betting_day_payloads_* directory and
    # the season_betting_day_* filename, so data/eval/seasons/** at large --
    # statcast, caches, season rollups -- stays excluded as before.
    "*_source/source_artifacts/data/eval/seasons/*/betting_day_payloads_*/season_betting_day_*.json",
    "*_source/data/eval/seasons/*/betting_day_payloads_*/season_betting_day_*.json",
    # #84. NWS park weather, one small per-date JSON written worker-side by
    # scripts/fetch_mlb_weather.py; the board and (once joined, #84's open
    # half) the sim read it.
    "*_source/source_artifacts/data/weather/weather_*.json",
    # Ask the Syndicate focused-evidence inputs (syndicate/blueprints/
    # ask_the_syndicate_data.py). These are live web-side reads: the Ask
    # endpoint builds last-10 game-log tables from the boxscore histories and
    # the sim-accuracy trend from sim_vs_actual. One file per day (evals,
    # ~4.5MB) or one rolling file per sport (boxscores). NBA's
    # boxscores_history.csv (~20MB) is deliberately NOT listed -- it rides
    # the git+bootstrap lane instead; the WNBA/NHL equivalents are small.
    "mlb_source/source_artifacts/data/eval/batches/*/sim_vs_actual_*.json",
    "wnba_source/source_artifacts/data/processed/boxscores_history.csv",
    "wnba_source/data/processed/boxscores_history.csv",
    # `#469`/`#472`, 2026-08-19: `refresh_wnba_oddsapi_props.py`'s own
    # `_append_log` writes to `<source_root>/logs/syndicate_refresh_
    # oddsapi_props_<date>.log` (confirmed live, real process cmdline:
    # `--log-file /opt/render/project/data/wnba_source/logs/
    # syndicate_refresh_oddsapi_props_2026-08-18.log`) -- but that file was
    # NEVER allowlisted (confirmed: 403 on export). This left the boxscore-
    # bootstrap's own diagnostic lines (STALLED/success reasons) genuinely
    # unreadable for autorun-launched runs specifically: `launch_refresh_run`
    # spawns the child with stdout=DEVNULL by design (soccer's own comment,
    # `#433`), so the `print(..., flush=True)` STALLED marker never reaches
    # Render's log collector either -- `_append_log`'s file is the ONLY
    # surviving signal for those runs. One file per date, same bounded shape
    # as the already-allowlisted per-date artifacts above.
    "wnba_source/logs/syndicate_refresh_oddsapi_props_*.log",
    "nba_source/logs/syndicate_refresh_oddsapi_props_*.log",
    "nhl_source/source_artifacts/data/raw/player_game_stats.csv",
    "nhl_source/data/raw/player_game_stats.csv",
    # `docs/ai_context/basketball_sim_engine_reference.md` Sec7 / `todo.md`
    # `#462`: the NBA/WNBA smart-sim engine's own INPUT artifacts had zero
    # `HOT_ARTIFACT_PATTERNS` coverage -- only the final `smart_sim_*.json`
    # OUTPUT (already allowlisted, :95/:173 above) was visible via
    # `/api/ops/artifacts/*`. `team_advanced_stats_*.csv` is read on every
    # smart-sim call (Sec4) and is the file `#461`'s fix rebuilds. The four
    # calibration JSONs are currently ABSENT for both leagues (Sec5, unwired
    # builders) -- allowlisted anyway, per `model_engine_standard.md` Sec3:
    # allowlisting PERMITS a transfer, it does not require the file to exist
    # yet. `player_logs`/`player_priors` (also named in `#462`'s original
    # grep) are NOT separate artifacts: priors are computed in-memory per call
    # from `boxscores_history.csv`, already allowlisted for WNBA (a few lines
    # up) and deliberately excluded for NBA (~20MB, rides the git+bootstrap
    # lane instead -- confirmed git-tracked at
    # `data/nba_source/source_artifacts/data/processed/boxscores_history.csv`)
    # -- so no new pattern is needed for either name.
    # `#482`. `#477` made `player_logs.csv` a REAL, separately-built artifact
    # (derived from boxscores+schedule), and `#474` added
    # `home_court_advantage.json`. Both are written worker-side by `#479`'s
    # scheduled builders and READ worker-side by the sim, so neither needs to
    # cross for the engine to work -- the allowlist is not a functional
    # dependency here.
    #
    # They are listed anyway because WITHOUT them the artifacts are
    # UNOBSERVABLE: `/api/ops/artifacts/export` serves WEB's disk, and only an
    # allowlisted publish sweep moves a worker file there. That made `#479`
    # unverifiable -- an absent reading meant "not built" and "built but
    # invisible" identically, which is exactly the instrument-blindness trap
    # where a null result gets mistaken for evidence.
    #
    # NOTE: this supersedes the older comment a few lines above claiming
    # `player_logs` is "NOT a separate artifact" and is computed in-memory
    # from `boxscores_history.csv`. That was true when written and `#477`
    # made it false.
    "*_source/source_artifacts/data/processed/player_logs.csv",
    "*_source/data/processed/player_logs.csv",
    "*_source/source_artifacts/data/processed/home_court_advantage.json",
    "*_source/data/processed/home_court_advantage.json",
    "*_source/source_artifacts/data/processed/team_advanced_stats_*.csv",
    "*_source/data/processed/team_advanced_stats_*.csv",
    "*_source/source_artifacts/data/processed/smart_sim_total_calibration.json",
    "*_source/data/processed/smart_sim_total_calibration.json",
    "*_source/source_artifacts/data/processed/intervals_band_calibration.json",
    "*_source/data/processed/intervals_band_calibration.json",
    "*_source/source_artifacts/data/processed/intervals_time_profile.json",
    "*_source/data/processed/intervals_time_profile.json",
    "*_source/source_artifacts/data/processed/player_stat_calibration.json",
    "*_source/data/processed/player_stat_calibration.json",
    # WNBA smart-sim game-total level calibration (`a6d45144`,
    # scripts/build_wnba_totals_calibration.py): written by the WNBA refresh as
    # `calibration_totals_<date>.json` and read by `_apply_totals_calibration_local`.
    # Owed under model_engine_standard.md Sec3 since 2026-10-01 (deploys.md
    # "WNBA RAW GAME TOTAL"). Cross-lane write into lane `nhl-live-resim`'s claim,
    # USER-APPROVED 2026-10-01 ("yes add the wnba allowlist line"), lane `local-prod-gap-fixes`.
    "wnba_source/data/processed/calibration_totals_*.json",
    "wnba_source/source_artifacts/data/processed/calibration_totals_*.json",
    # `docs/ai_context/hockeysim_engine_reference.md`: two hockeysim engine inputs
    # (`HockeyTeamFeatures.xgf_per_60`/`xga_per_60` and `.elo_rating`) had loaders
    # (`load_team_xg_map`, `load_team_elo_map`) but no allowlist entry -- per
    # `model_engine_standard.md` §3, unallowlisted means unauditable via
    # `/api/ops/artifacts/*` and, for any engine that DOES rely on the
    # worker-writes/web-reads push, unreachable regardless of what produces it.
    # (This comment once said `predictions_*.csv` is "self-generated per-service".
    # That stopped being true: generation now runs only inside live-odds-worker's
    # refresh loop -- SYNDICATE_ENABLE_LIVE_ODDS_REFRESH_LOOP is false on web and
    # refresh-worker, read 2026-09-16 -- so the NHL board files are allowlisted
    # below, lane nhl-season-readiness.) `team_xg_*.csv` has no
    # producer yet (genuinely absent, not merely unfed -- same doc). `team_elo_*.csv`
    # is produced by `scripts/build_nhl_elo_artifact.py`; per-season single
    # document, same bounded shape as the MLB `#440` entries above.
    "nhl_source/source_artifacts/data/processed/team_xg_*.csv",
    "nhl_source/data/processed/team_xg_*.csv",
    "nhl_source/source_artifacts/data/processed/team_elo_*.csv",
    "nhl_source/data/processed/team_elo_*.csv",
    # Same category, added once `HockeyTeamFeatures.special_teams` (`pp_pct`/`pk_pct`/
    # `committed_per_game`) got a real producer (`scripts/build_nhl_special_teams_artifact.py`).
    "nhl_source/source_artifacts/data/processed/team_special_teams_*.csv",
    "nhl_source/data/processed/team_special_teams_*.csv",
    # Same category, added once `HockeyTeamFeatures.shots_per_60`/`faceoff_win_pct` got a real
    # producer (`scripts/build_nhl_team_rates_artifact.py`). `blocks_per_60`/`penalties_per_60`
    # were ALSO produced here at first, then REMOVED from `HockeyTeamFeatures`/`TeamRates` entirely
    # once proven a confirmed dead gate (`hockeysim_engine_reference.md` §2l) -- the CSV this
    # pattern allowlists may still carry a `blocks_per_60` column from an older producer run; it is
    # simply unread now, not a reason to un-allowlist the file (`shots_per_60`/`faceoff_win_pct`
    # still need it).
    "nhl_source/source_artifacts/data/processed/team_rates_*.csv",
    "nhl_source/data/processed/team_rates_*.csv",
    # Same category, added once `HockeyPlayerFeatures.shot_weight`/`goal_weight`/`block_weight`
    # got a real producer (`scripts/build_nhl_player_rates_artifact.py`) -- the last 3
    # genuinely-absent inputs `hockeysim_engine_reference.md` §5 tracked.
    "nhl_source/source_artifacts/data/processed/player_rates_*.csv",
    "nhl_source/data/processed/player_rates_*.csv",
    # THE NHL BOARD FILES, lane nhl-season-readiness (2026-09-16). Web's
    # `/nhl/api/cards` builds games from `predictions_{date}.csv` /
    # `predictions_sim_{date}.csv`, falling back to the scoreboard snapshot, and
    # reads player positions from `lineups_{date}.csv` (`nhl/cards.py:350-361`,
    # `:639-668`, `:877`) -- all from web's OWN disk. They are generated only on
    # live-odds-worker (`scripts/refresh_nhl_oddsapi.py` -> `build_nhl_artifacts.py`,
    # root `<data_root>/nhl_source`), so without these entries the worker cannot
    # publish them and web serves an empty NHL board. Small per-date CSVs in the
    # one `processed/` directory the dated-pull walk already lists. The scoreboard
    # fallback (`odds/games/date=*/scoreboard.csv`) is deliberately NOT here: a
    # `date=*` directory pattern makes every dated pull list every historical
    # game-date folder, and web's export walk already runs past the pull timeout
    # (lane web-export-timeout, deploys.md 2026-09-16 16:52Z). Predictions are the
    # primary source; the scoreboard only matters when they are missing.
    "nhl_source/data/processed/predictions_*.csv",
    "nhl_source/data/processed/predictions_sim_*.csv",
    "nhl_source/data/processed/lineups_*.csv",
    # #163's MLB player game-log index (last-N starts/games, history vs
    # opponent -- syndicate/features/mlb/player_game_log.py, read by
    # ask_the_syndicate_data.py's _mlb_player_history_evidence) is the same
    # category as WNBA/NHL's boxscore/game-stats CSVs two lines up and was
    # missed when those were added: written by refresh-worker
    # (run_mlb_daily_sim_job.py's post-sim hook) but read on web, so without
    # this entry it would build correctly forever on refresh-worker's disk
    # and never once reach the service that answers Ask The Syndicate
    # questions -- confirmed live 2026-07-30 (a real "Eury Perez outs" query
    # against production returned no visuals at all post-deploy). Small
    # per-season CSVs (thousands of rows, not the NBA-scale ~20MB case that
    # rides the git+bootstrap lane instead).
    "mlb_source/source_artifacts/data/processed/mlb_pitcher_game_log.csv",
    "mlb_source/data/processed/mlb_pitcher_game_log.csv",
    "mlb_source/source_artifacts/data/processed/mlb_batter_game_log.csv",
    "mlb_source/data/processed/mlb_batter_game_log.csv",
    # #163's MLB advanced Statcast profile (whiff/barrel/xwOBA/pitch-mix --
    # syndicate/features/intelligence.py's _mlb_statcast_feature_payload,
    # read on web by both Ask The Syndicate and other MLB features). Same
    # gap as the two entries above: worker-written, web-read, never
    # allowlisted. ~9-10MB, bounded (one curated feature file per season, not
    # a growing/unbounded tree like data/cache or data/raw/statcast).
    "mlb_source/source_artifacts/data/statcast/features/player_features_latest.json",
    "mlb_source/data/statcast/features/player_features_latest.json",
    # `prop-evidence-parity` (2026-09-17): Ask's MLB batter-vs-pitcher index --
    # 64 shards keyed by pitcher_id % 64, built weekly on refresh-worker from its
    # own raw Statcast chunks by `scripts/build_mlb_bvp_index.py`. Measured over
    # the 384,382 pairs the legacy cache holds: 91-269 KB per shard, 10.45 MB in
    # total. It replaces web aggregating ~70 MB of git-tracked cache (newest date
    # 2026-05-11) per pitcher per Ask. Narrow on purpose (agreed with
    # `nhl-season-readiness`, which holds this list): one directory, one name
    # shape, a fixed shard count.
    "mlb_source/source_artifacts/data/statcast/bvp/bvp_pairs_*.json",
    # Soccer has no source_artifacts/data/processed nesting -- build_soccer_artifacts.py,
    # poll_soccer_live_state.py, build_soccer_schedule.py, fetch_soccer_oddsapi_odds_local.py,
    # fetch_soccer_oddsapi_props_local.py, and build_soccer_picks.py all write directly
    # under soccer_source/<league>/api/ (or soccer_source/<league>/props/), so the generic
    # "*_source/..." patterns above never match soccer's files. Literal sport prefix, same
    # as the mlb_source/wnba_source/nhl_source eval/boxscore entries above.
    "soccer_source/*/api/recommendations/recommendations_*.json",
    "soccer_source/*/api/live_state/live_state_*.json",
    # poll_nfl_live_state.py. INERT under the keyvalue backend, where the
    # capture never touches disk -- it is here so a backend change does not
    # silently strand the one artifact NFL settlement reads.
    "nfl_source/api/live_state/live_state_*.json",
    # poll_ncaaf_live_state.py, same reasoning as the nfl entry above.
    "ncaaf_source/api/live_state/live_state_*.json",
    "soccer_source/*/api/display_prediction_dates.json",
    "soccer_source/*/api/schedule/schedule_*.json",
    # Raw bookmaker odds/props/picks (2026-07-24 market-board work): these
    # three were never allowlisted even though the refresh dispatcher has
    # scheduled fetch_soccer_oddsapi_odds_local.py/build_soccer_picks.py for a
    # while -- confirmed live in production that the fetch step runs to
    # completion (return_code=0) and presumably writes its file on whichever
    # service happened to run it, but the market board (served by web) never
    # saw a single row, because these three patterns were missing here and
    # the file never got published/pulled to web's disk.
    "soccer_source/*/api/odds/game_odds_current.csv",
    "soccer_source/*/props/*.csv",
    # `game_markets_<date>.json` -- btts/corners from the per-event endpoint.
    # JSON rather than CSV because the cross-service store is JSON-only, and
    # the card reads this on WEB while the poller writes it on a worker. The
    # `*.csv` line above does NOT cover it, and without this entry the artifact
    # is invisible to web exactly as the CSV version was.
    "soccer_source/*/props/game_markets_*.json",
    "soccer_source/*/api/picks/picks_*.csv",
    # `#636`. Per-league SEASON player files -- `players_2026.csv` and friends,
    # 15 files / ~880KB total, largest 69KB. These carry `shots_per90`, which is
    # the DENOMINATOR of the only composition-invariant reading of the soccer
    # shot-shrinkage divisor: back the Poisson mean out of a served row's
    # `model_prob_over` and divide by that player's own season rate. Without
    # this entry that reading cannot be run from web at all.
    #
    # NOT a keyvalue path, and that distinction is the whole reason this note
    # exists -- the 2026-08-27 standing rule is that allowlisting a
    # keyvalue-backed path turns a 403 into an EMPTY RESULT and looks like a
    # fix. Checked BEFORE the edit rather than after:
    # `soccer_source/epl/api/schedule/schedule_2026.json` is the exact analog
    # (season-suffixed, git-tracked, same tree, already allowlisted) and served
    # 200 / count=1 / 113,410 bytes off web's disk, while
    # `soccer_source/epl/players/players_2026.csv` returned 403 "path is not an
    # allowed hot artifact" -- the ALLOWLIST branch, not `count=0`. So the file
    # is on disk and the guard was the only block.
    #
    # The season suffix means the worker's date-scoped `pull_hot_artifacts`
    # (`?pattern=*<today>*`) can never match these, and that is FINE HERE while
    # NOT being fine for a new model input: the engine that needs `shots_per90`
    # already reads them out of the git-tracked checkout. This entry buys the
    # WEB READ and nothing else. Do not cite it as precedent for shipping a
    # season-named file to a worker.
    "soccer_source/*/players/players_*.csv",
    # Lane `soccer-roster-refresh` (2026-10-06): the ESPN squad roster, now refreshed by
    # `refresh_odds_sources._soccer_rosters_step`. A sim input (the departed-player rescue)
    # and a web read (team roster pages); season-named like the players file above.
    "soccer_source/*/api/rosters/rosters_*.csv",
    # Lane `uefa-display-sims` (2026-12-08): the display-only UEFA projections the cards read, and their weekly
    # ratings and nightly grades. Written only when SYNDICATE_SOCCER_UEFA_PROJECTIONS is on. NOT the ~0.7 GB
    # `uefa_model/raw/` pull cache, `domestic_rows.json` or `uefa_venues.json`: those are worker-side inputs only.
    "soccer_source/*/api/projections/uefa_projections_*.json",
    "soccer_source/uefa_model/ratings_*.json",
    "soccer_source/uefa_model/grades/grades_*.json",
    # CORRECTED 2026-08-08. This note used to read: "reports/intelligence/
    # board_snapshot.json and intelligence_state.json are intentionally excluded
    # here. They're written through refresh_state_store's write_json_file, which
    # already goes over the shared keyvalue (Redis) backend on Render, so all
    # three services see them without needing this HTTP push at all."
    #
    # BOTH HALVES ARE FALSE, and believing either one costs a board.
    #
    # `intelligence_state.json` IS in this list (see #43's entries above) and the
    # HTTP push is currently the ONLY way a rich board reaches web at all.
    #
    # And neither file fits the keyvalue store. Measured in production
    # 2026-08-08: intelligence_state 27,420,309 bytes and board_snapshot
    # 33,524,880 bytes, against an 8,388,608 ceiling -- rejected on every cycle.
    # `board_snapshot` is genuinely still excluded, but for the opposite reason
    # to the one stated: not because keyvalue carries it, but because web's only
    # reader of it (`read_json_file(BOARD_SNAPSHOT_PATH)`) consults the keyvalue
    # store and never looks at disk, so an entry here would push ~33.5MB every
    # cycle to a file nothing reads. Allowlisting PERMITS a transfer; it does not
    # make a reader. Add the entry with a disk-consulting read, not before.
    #
    # (It is also a near-duplicate: its `response` key is the whole state, and
    # its top-level `board_contract` is a second copy of the 6.54MB already
    # inside that -- so it carries nothing intelligence_state_<date>.json lacks.)
    #
    # #112: odds_history's per-shard payload is ALSO written through
    # write_json_file/the keyvalue backend by default -- but it can exceed the
    # 8MB keyvalue ceiling (confirmed live 2026-07-28, same class of failure
    # as #43's board_snapshot/intelligence_state), at which point
    # odds_refresh_tracking._sync_odds_history_for_refresh falls back to a
    # local-disk write + publish_hot_artifact via the #108 _write_state_payload
    # pattern. Two of the three paths it writes live under data_root() (the
    # third, reports/odds_control_plane/odds_history/, is outside data_root()
    # by construction and can't be matched by is_hot_artifact_relative_path --
    # that copy only ever reaches the SAME service's own disk, which is
    # sufficient for the refresh-worker's own next-cycle convergence but not
    # for cross-service reads). Without these two entries, publish_hot_artifact
    # would SKIP_NOT_ALLOWLISTED every fallback write and web would never see
    # an oversized shard no matter how many refresh cycles ran.
    "*_source/tracking/odds_history/*.json",
    "*_source/artifacts/*/odds_history/*.json",
    # #209: per-book quote log (syndicate/features/shared/odds_book_quotes.py).
    # Deliberately NOT a bookmaker dimension on the odds_history shards above --
    # that shard is already 54MB at 3,682 MLB keys and restoring ~5 books to its
    # 3,437 prop keys would push it toward 250MB, published every cycle on 2GB
    # services, while silently changing which book four existing single-book
    # consumers pick. This family carries the per-book truth (CLV, best-price
    # re-grade) and odds_history keeps its display-oriented single-book shape.
    # Written on live-odds-worker, read on web -- so like odds_history it needs
    # this entry to cross services at all, and unlike the #207 diagnostic it is
    # published explicitly by its own writer rather than relying on the
    # allowlist alone (allowlisting only PERMITS a push; something has to make
    # it).
    "*_source/tracking/book_quotes/*.jsonl",
    # LIVE GAMELINE LEDGER. `#440` / live-game-line-projection.
    #
    # The board's model-vs-market record: `model_home_win_prob`,
    # `market_fair_prob`, `edge_pp`, `priceable`, `sigma`, `prob_std_err`,
    # `sims_run`, quote age and the sharp-book set -- one row per market per
    # build. 3,748 rows were recorded on 2026-08-17 and NOT ONE has ever been
    # evaluated, because the file is UNREADABLE OFF-WORKER: it is written to
    # the refresh-worker's disk and `/api/ops/artifacts/stream` returned
    # `403 path is not an allowed hot artifact` -- re-verified 2026-08-18 and
    # again 2026-08-20, no pattern matched. The lane's own note said whoever
    # picks it up "needs the artifact route, or the allowlist entry first".
    #
    # STREAMED, like book_quotes above and for the same reason: the file caps
    # at 20,000 rows, which lands near `_PUBLISH_MAX_BYTES`, so the sweep would
    # refuse it exactly as it refused the MLB ladder at 13.7MB on 2026-08-20.
    # `pull_streamed_artifact` is the route; the sweep is not.
    "*_source/data/live_gameline_ledger/live_gameline_ledger_*.jsonl",
    "*_source/source_artifacts/data/live_gameline_ledger/live_gameline_ledger_*.jsonl",
    # The SCORE of that ledger, retained per sport-date by the board build --
    # the accumulating model-vs-market history. Written with a direct
    # `path.open("a")` under `data/`, NOT through `write_json_file`, so this
    # allowlist entry is meaningful: a keyvalue-backed path would make it inert
    # and turn a 403 into an empty result (`learnings.md`, 2026-08-27).
    #
    # SWEEPS, unlike the ledger above: one row per date at a few hundred bytes
    # is well under `_PUBLISH_MAX_BYTES` for years, so it needs no streaming
    # route. The ledger is megabytes PER DAY and must stream; this is the
    # reduction of it that answers "is the model worth anything".
    "*_source/data/live_gameline_accuracy/live_gameline_accuracy_*.jsonl",
    "*_source/source_artifacts/data/live_gameline_accuracy/live_gameline_accuracy_*.jsonl",
    # The change log's SIDECAR, and without it the log is only half readable
    # across services. `append_book_quotes` writes rows only when (line, price)
    # CHANGES, and records "when did we last OBSERVE this market" in
    # `<date>.state.json` next to it. The `.jsonl` publishes; the sidecar did
    # not, so the service that reads quotes (refresh-worker, via
    # `pipeline/layer2_shortlist`) could never see last-seen data written by the
    # service that captures them (live-odds-worker). Different disks.
    #
    # Measured 2026-08-08 with the threading deployed and sweeps confirmed
    # running (MLB capture 21:38:09Z): `quote_seen_age_seconds` was None on
    # 112 of 112 board rows and `_freshness_factor` fell back to movement age,
    # scoring every row 0.25 -- the harshest discount -- for markets that had
    # simply not moved. The feature was live and inert.
    #
    # Cost, sized rather than assumed: 1.4MB per sport-date against the 13MB
    # `.jsonl` already published from this same directory -- roughly 10% more
    # on a path that already crosses. Deliberately narrow: this one filename
    # pattern in one already-allowlisted directory, not `tracking/**`.
    "*_source/tracking/book_quotes/*.state.json",
    # #124 -- READ THE MECHANISM BELOW WITH A CAVEAT ADDED 2026-09-24. This
    # block attributes the zeroes to the missing allowlist entry, but on today's
    # config these paths are keyvalue-backed on every service and never reach
    # disk, so a missing entry could not have been the channel. Either the
    # backend/routing differed then or the real cause was elsewhere; the
    # 2026-08 config was NOT re-measured, so this is flagged as unresolved
    # rather than overturned. The observations below (the prop-row counts) are
    # measurements and stand; the CAUSAL story is the part in doubt.
    #
    # #124: the actual root cause of MLB live props reading zero everywhere
    # except web. syndicate/features/shared/live_lens_loop.py runs on
    # live-odds-worker (per its own header comment: "runs independently ...
    # in the same process (live-odds-worker)"), builds a real per-game
    # live-lens snapshot with populated liveProps/archivedLiveProps (a real
    # in-game Monte Carlo re-sim for MLB), writes it to
    # data_root()/live/{mlb,nba,wnba}_live_lens.json via write_json_file, and
    # then calls publish_changed_hot_artifacts EVERY TICK specifically to
    # push files like this one to web. None of these three paths were ever
    # in this allowlist, so that periodic push always skipped them
    # (SKIP_NOT_ALLOWLISTED) -- not a keyvalue-size failure like #43/#112,
    # just a plain missing entry. Every other service (web serving a direct
    # page request, refresh-worker's candidate-pool build) has no path to
    # this data at all and falls back to an independent, thinner recompute
    # (mlb/live_lens.py's build_live_lens_snapshot_internal) from the lighter
    # live_lens_report_*.json artifact alone, which structurally carries the
    # liveProps/archivedLiveProps keys but never actually populates them --
    # confirmed live: web's own direct recompute had real data (24/18/16
    # prop rows across 3 games), refresh-worker's had prop_row_counts=[0]*9
    # across all 9 real live games, unchanged even after fixing two other
    # once-daily artifact gaps in the same investigation. These paths are
    # NOT under a "*_source/..." prefix like everything else in this list --
    # data/live/ is its own top-level tree -- so the pattern has to be
    # written out per sport rather than reusing the generic prefix.
    "live/mlb_live_lens.json",
    "live/nba_live_lens.json",
    "live/wnba_live_lens.json",
    # `nhl` ADDED 2026-09-24 (lane `nhl-live-resim`). I FIRST WROTE THAT THIS WAS
    # A REQUIREMENT -- that without an entry the snapshot "is a file that exists
    # and cannot cross". THAT WAS WRONG, corrected the same day, and the correct
    # statement matters for all four entries above:
    #
    # ON RENDER THESE PATHS ARE NEVER FILES AT ALL. `live/` matches none of
    # `_KEYVALUE_EXCLUDED_PATH_MARKERS`, and `SYNDICATE_REFRESH_STATE_BACKEND` is
    # `keyvalue` on web, refresh-worker AND live-odds-worker (all three read
    # 2026-09-24). So `write_json_file` returns after the Redis SET and
    # `read_json_file` after the Redis GET -- neither touches disk. The board
    # reader is literally `read_json_file(data_root()/"live"/f"{sport}_live_lens.json")`
    # (`board_enrichment.attach_live_gamelines_for_sport`), so the snapshot
    # crosses services through Redis whether or not it is named here.
    #
    # THE CROSSING'S REAL PRECONDITION IS KEY IDENTITY, NOT THIS LIST.
    # `_state_key_for_path` is `{namespace}:refresh-state:{ABSOLUTE RESOLVED
    # PATH}`, so two services agree only if they agree on both. Measured
    # 2026-09-24: `SYNDICATE_DATA_ROOT` is `/opt/render/project/data` on all
    # three, and the namespace is `syndicate` on all three -- set explicitly on
    # web, ABSENT on both workers where `_state_namespace()` defaults to the
    # same string. A future service given a different data root would break
    # every one of these joins silently, and nothing here would say so.
    #
    # THE ENTRIES STAY, and are not dead: with a non-keyvalue backend (local
    # dev, `SYNDICATE_REFRESH_STATE_BACKEND` unset) `_keyvalue_backed` is False,
    # these DO go to disk, and then the allowlist is what publishes them.
    # Inert on Render, load-bearing off it.
    "live/nhl_live_lens.json",
    # Game id map (ESPN id / odds event id / Kalshi milestone id per game), written by the refresh worker when
    # SYNDICATE_GAME_ID_MAP=1 (default off); web only reads it.
    "live/game_id_map.csv",
    "live/game_id_map.meta.json",
    # `soccer`, `nfl` and `ncaaf` publish a live-lens snapshot and are absent
    # from this list. THAT IS NOT A CROSSING GAP, and the 2026-09-23 note here
    # that implied it was has been corrected: by the routing above they cross
    # through Redis exactly like the four named entries, so adding them would
    # change nothing on Render.
    #
    # The measured fact is narrower and still true --
    # `/api/ops/artifacts/stream?path=live/nfl_live_lens.json` answers 403 `path
    # is not an allowed hot artifact`. That route reads DISK and gates on
    # `target.is_file()`; a keyvalue-backed path has no file, so 403 here means
    # "not on disk", NOT "the data cannot reach another service". Reading it as
    # the latter is precisely the 403-vs-404 conflation this same file warns
    # about ~20 lines below ("a check that collapses 403 onto 404 turns 'I am
    # not permitted to look' into 'it does not exist'"), and it cost a wrong
    # recommendation on 2026-09-24 before it was caught.
    #
    # The REAL reason not to wire nfl is unchanged and has nothing to do with
    # this list: its lens is pregame-carried by its own docstring ("Win
    # probability and edges stay pregame-computed in this pass",
    # `nfl/live_lens.py`), so putting it on the board would ship a pregame
    # number under a live label -- `#340`. Soccer's board join reads a
    # different path entirely. Both need ENGINE work, not an allowlist entry.
    # The LOCKED CARD -- the day's actual recommendations, and the one input a
    # betting-day payload cannot be rebuilt without. `season_betting_day_*.json`
    # already crosses and names this file in its own `summary.card_path`, so the
    # payload has been referring to something no other service could open.
    #
    # WHY IT MATTERS NOW. The pregame game-line freeze was unreachable until
    # 2026-08-08, so the live game-lines file collapsed overnight to whatever
    # was still in progress and the payload builder dropped every game it could
    # no longer match -- 07-20 graded 1 of 14, 08-07 3 of 16. `book_quotes` can
    # rebuild the missing lines (it is append-only and kept them), but a rebuild
    # also needs the recommendations, and those live only here.
    #
    # DIAGNOSED THROUGH A MISREAD, recorded so the next person does not repeat
    # it: probing this path returned no content for EVERY date including one
    # with a known-good 10-game payload, which reads as "the cards are gone".
    # They are not -- `/api/ops/artifacts/stream` was returning **403 not
    # allowlisted**, and a check that collapses 403 onto 404 turns "I am not
    # permitted to look" into "it does not exist". Those have opposite fixes.
    #
    # Cost, measured not assumed: 7,115 bytes for a real card, and the sweep
    # only republishes files touched since its watermark, so this is ~7KB on the
    # day a card is written. Narrow on purpose, matching the sidecar entry
    # above: this one directory under `eval/seasons/*/`, not `eval/**`.
    "*_source/source_artifacts/data/eval/seasons/*/locked_cards_retuned/*.json",
    # Lane `basketball-native-live-state` (P2 of docs/ai_context/basketball_live_native_plan.md):
    # the Syndicate-owned basketball rotation producer (scripts/build_basketball_rotation_stints.py)
    # and live game state (syndicate/features/shared/basketball_live_state.py). Every one is a
    # smart-sim INPUT or its verification evidence (model_engine_standard Sec3). Dated files are
    # one per game day (stints / player stints / checks / pair minutes ~10-200 KB; play context
    # parquet ~0.1-0.5 MB); a live state is ~15-25 KB a game. The consolidated histories are
    # undated: NBA's rotation_stints_history.csv is ~15 MB a season, over _PUBLISH_MAX_BYTES, so
    # the sweep will not ship it and /api/ops/artifacts/stream reads it -- the sim reads it on the
    # disk it is written to, so the allowlist is observability here, not a functional dependency.
    "*_source/data/processed/rotation_stints/*.csv",
    "*_source/data/processed/rotation_stints/*.parquet",
    "*_source/data/processed/rotation_stints/_dates.json",
    "*_source/data/processed/rotation_stints_history.csv",
    "*_source/data/processed/rotation_stints_history.parquet",
    "*_source/data/processed/rotation_stints_*_*.csv",
    "*_source/data/processed/pair_minutes_history.csv",
    "*_source/data/processed/pair_minutes_history.parquet",
    "*_source/data/processed/play_context_history.parquet",
    "*_source/data/processed/live_state/*/*.json",
    "*_source/data/processed/live_state/*/*.ticks.jsonl",
    # Lane `nba-sim-team-adj-473` (`#473`): the smart sim's starter-flag feed. WNBA's is written by its refresh, NBA's
    # by `nba_team_inputs.ensure_starters` (starter columns only); ~3-8 KB a slate date. The NBA team-ratings file it
    # writes beside it is already covered by `team_advanced_stats_*.csv` above.
    "*_source/data/processed/pregame_expected_minutes_*.csv",
    "*_source/data/processed/pregame_expected_minutes_*.parquet",
)


def _env(name: str) -> str:
    return str(os.environ.get(name) or "").strip()


def _data_root() -> Path:
    from syndicate.features.shared.refresh_state_store import data_root

    return data_root()


def relative_to_data_root(path: Path) -> str | None:
    try:
        relative = Path(path).expanduser().resolve().relative_to(_data_root())
    except Exception:
        return None
    return str(relative).replace("\\", "/")


def _is_safe_relative_path(relative_path: str) -> str | None:
    """Normalise, or reject. Returns the normalised path or None."""
    normalized = str(relative_path or "").strip().replace("\\", "/")
    if not normalized or normalized.startswith("/") or ".." in normalized.split("/"):
        return None
    return normalized


def is_hot_artifact_relative_path(relative_path: str) -> bool:
    """May this path be WRITTEN to web, and swept for publishing?

    Unchanged in meaning. `#625`(2) deliberately did NOT widen this predicate --
    see `EXPORT_ONLY_ARTIFACT_PATTERNS` for why widening it would arm `#413`.
    """
    normalized = _is_safe_relative_path(relative_path)
    if normalized is None:
        return False
    return any(fnmatch.fnmatch(normalized, pattern) for pattern in HOT_ARTIFACT_PATTERNS)


# `#625`(2) -- READ-ONLY. Never swept, never publishable.
#
# THE CONFLATION THIS SPLITS. One list gated both directions, and this file said
# so itself in the `roster_objs` note above: *"hundreds of large files per date,
# and this allowlist drives publishing as well as reading."* That sentence names
# a real coupling -- a family that merely needs to be READABLE could only be
# made readable by also making it WRITABLE and SWEPT.
#
# **THE LIST IS TWO FAMILIES, NOT THE FOUR `#625` NAMES, AND THE OTHER TWO WERE
# CHECKED RATHER THAN ACCEPTED** (measured 2026-09-02 against the live hot-set
# inventory, 33,229 files):
#
#   - `eval/batches` was ALREADY allowlisted
#     (`mlb_source/.../eval/batches/*/sim_vs_actual_*.json`) and is ALREADY on
#     web: **51 files, 199,281,869 bytes**. There was never a gap.
#   - `roster_objs` was ALREADY matched, by `*_source/source_artifacts/data/
#     daily/snapshots/*/*.json` -- fnmatch `*` crosses `/`, so that pattern
#     reaches arbitrarily deep. **The note above claiming roster objects are
#     "deliberately NOT allowlisted" is STALE**: production writes its rosters
#     DIRECTLY under `snapshots/<date>/roster_*.json`, not into a `roster_objs/`
#     subdirectory (`ask_the_syndicate_data.py:1290` says so, and a mirror pull
#     on 2026-09-02 fetched 16 of them from web). The `roster_objs/` layout
#     exists only in the git mirror and on laptops. Nothing here is broken; the
#     COMMENT is wrong, and it is left for its owner rather than rewritten in
#     passing. Carried as a todo.
#
# **`#413`, and why `feed_live` is READ-ONLY FOREVER.** `_mlb_feed_live_payload`
# (`blueprints/home.py:3560`) is:
#
#     payload = load_json_or_gz_file(raw_feed_live_path(selected_date, game_pk))
#     if isinstance(payload, dict):
#         return payload                      # <- PRESENCE, not freshness
#     if selected_date == central_today_iso():
#         return _fetch_mlb_feed_live(game_pk)
#
# The live fetch is reached ONLY when the file is absent. So a `feed_live` file
# on web's disk for a current date freezes that game's state for every reader --
# measured 2026-08-13 against a board artifact FIVE MINUTES OLD: MIL @ SD read
# `live / TOP 9` while the live lens read `Final`. **The hazard is PRESENCE ON
# DISK, which no allowlist can prevent** -- so this family may be read, and must
# never be published. `tests/test_export_only_patterns.py` asserts both.
#
# **BOTH ENTRIES ARE LIVE, AND I PREDICTED THE OPPOSITE.** Measured on
# production immediately after this shipped (web `8da0eddc`, 2026-09-02):
#
#     feed_live      146 files   16,721,077 bytes   11 dates, 2026-06-14..06-25
#     props_history   18 files   11,142,087 bytes   MLB + soccer
#
# I had written that both were absent from web, on the strength of an inventory
# taken BEFORE the split -- an inventory that could not see them precisely
# because they were not allowlisted. **That is the 403-vs-absent confusion this
# very file warns about twice, made while writing the fix for it.** They were
# invisible, not absent; `bootstrap_data_root` seeds the git-tracked copies onto
# web's disk at boot, and `data/mlb_source/source_artifacts` is a BOOTSTRAP_ROOT.
# So this list is not an allowlist-ahead-of-a-producer (`#208`) after all -- it
# unlocked ~28 MB of artifacts that were already sitting there unreadable.
#
# **`#413` IS NOT ARMED, and that was checked rather than hoped.** Every
# `feed_live` file on web is from 2026-06-14..06-25 -- the git-tracked window,
# most recent 69 days old. The trap needs a file for a date somebody is watching
# LIVE, and nothing writes current-date `feed_live` to web. It stays a live
# hazard for any future producer, which is why this family is read-only here.
#
# Binary note: these are `.json.gz`. `export?path=` returns a JSON envelope of
# DECODED TEXT and answers 415 pointing at `stream`; `stream` serves them
# correctly (verified: 111,585 bytes, gunzips to a real StatsAPI payload).
EXPORT_ONLY_ARTIFACT_PATTERNS: tuple[str, ...] = (
    # Raw StatsAPI feed_live. READ-ONLY IS LOAD-BEARING: see `#413` above.
    # Never add this to HOT_ARTIFACT_PATTERNS.
    "*_source/source_artifacts/data/raw/statsapi/feed_live/*/*/*.json",
    "*_source/source_artifacts/data/raw/statsapi/feed_live/*/*/*.json.gz",
    # Prop-history CSVs, under `tracking/` -- not a bootstrap root, not swept.
    "*_source/tracking/odds_*_props_history_*.csv",
    # Lane `basketball-native-live-state`: one normalised play-by-play log per completed basketball
    # game (~10-20 KB gzipped, thousands a season) -- P3's backtest substrate. Auditable, never swept.
    "*_source/data/processed/pbp_events/*/*.jsonl.gz",
    # Lane `nba-native-live-resim` (P3): the pregame engine inputs per NBA game (~100 KB pickle), written at pregame
    # sim time and read by the live re-sim on the SAME host. Auditable, never swept or published.
    "nba_source/data/processed/engine_inputs/*/*.pkl",
    # Lane `ncaab-native-live-tier` (P4): the NCAAB live re-sim's two dated input tables and the player
    # box they are built from (model engine standard section 3: every engine input auditable). Read on the
    # SAME host by the re-sim; never swept or published.
    "ncaab_source/data/processed/player_priors_*_asof_*.csv",
    "ncaab_source/data/processed/player_game_box_*.csv",
    "ncaab_source/data/processed/team_ratings_*_asof_*.csv",
    # lane ops-export-schedules (user request 2026-10-20): the per-league season schedules the refresh's fetch-schedule rewrites
    # (NBA schedule_2025_26 / 2026_27, WNBA schedule_2026). The offline basketball calibration builders read them over
    # this export (they used to read a vendored copy, deleted 2026-10-19/20); a remote run got 403 without this.
    # READ-ONLY on purpose: a schedule is rewritten in place on the data root each run, so it must not be swept or
    # published from wherever a reader happens to run.
    "*_source/data/processed/schedule_*.csv",
    "*_source/data/processed/schedule_*.json",
    # lane nba-current-rosters (USER OVERRIDE 2026-10-20 of ncaab-native-live-tier's claim on this file, owner archived):
    # the ESPN current NBA rosters the props features re-key players to and the sim's roster filter reads
    # (syndicate/features/shared/nba_current_rosters.py; model engine standard section 3: every engine input
    # auditable). READ-ONLY: rewritten in place on the data root by the props refresh, never swept or published.
    "nba_source/data/processed/rosters_*.csv",
    # `#709` step 2 (lane `decision-record-shadow`): the per-line DecisionRecord
    # (`<date>.json.gz`, use /stream) and its agreement report. READ-ONLY: nothing on
    # web serves it, it must only be auditable.
    "reports/intelligence/decision_records/*",
)


def is_export_only_artifact_relative_path(relative_path: str) -> bool:
    """Is this path in the READ-ONLY set? True does NOT imply publishable."""
    normalized = _is_safe_relative_path(relative_path)
    if normalized is None:
        return False
    return any(fnmatch.fnmatch(normalized, pattern) for pattern in EXPORT_ONLY_ARTIFACT_PATTERNS)


def is_exportable_artifact_relative_path(relative_path: str) -> bool:
    """May this path be READ back out of web -- exported, streamed, mirrored?

    The READ predicate. Union of the hot set and the export-only set. Use this
    at `/api/ops/artifacts/export` and `/stream`; use
    `is_hot_artifact_relative_path` at `/publish` and in the sweep. Wiring the
    read predicate into a write path would silently undo `#413`.
    """
    return is_hot_artifact_relative_path(relative_path) or is_export_only_artifact_relative_path(
        relative_path
    )


# `#394`. relative_path -> sha256 of the content last successfully published
# from THIS process. Bounded by the artifact set, which is bounded by the
# allowlist, so it does not grow without limit.
_LAST_PUBLISHED_CHECKSUM: dict[str, str] = {}

# DELIBERATELY THE SAME LIFETIME AS `_LAST_PUBLISHED_CHECKSUM` ABOVE, because the
# pairing IS the invariant. That dict is in-process by design -- "a restart
# clears this and the next sweep republishes everything once" -- and on this
# service the season-scoped MLB inputs (arsenal / quality / batted_ball) can
# never be REBUILT here: they come from pybaseball Statcast leaderboards, not in
# this image. So after every restart the first sweep republished whatever stale
# copy the disk happened to hold, over whatever web was serving.
#
# MEASURED TWICE, 2026-09-07: `arsenal` and `quality` reverted to their
# 2026-08-18 build at 18:38Z and again at 20:17:47Z, the second time on a boot
# that already CONTAINED a fix -- because that fix sat on one of the sweep's
# callers rather than on the sweep. Both facts are the peer lane
# `segment-regrade-apply`'s measurement, re-derived here only far enough to
# confirm the call graph.
_SEASON_ARTIFACTS_PULLED_THIS_PROCESS = False


def _pull_season_artifacts_once_per_process() -> None:
    """Make the disk current before a sweep decides what is 'changed'.

    HERE, NOT IN A CALLER. `sweep_changed_hot_artifacts` has FOUR paths into it:
    `live_lens_loop.py:979`, `live_refresh_loop.py:5849`, and anything using the
    `publish_changed_hot_artifacts` wrapper (`run_mlb_daily_sim_job.py`,
    `run_queued_refresh_job.py`). A guard on one of them is bypassed by the
    other three -- which is exactly what happened: the fix went on the
    live_refresh path, the live-lens loop swept first on the next boot, and the
    artifacts reverted anyway while a reassuring log line never printed.
    `learnings.md` already carries the rule (fix the choke point all callers
    share, not the one you can see); this is that choke point.

    BEFORE THE CANDIDATE SCAN, not after: the scan compares `st_mtime` against
    the watermark, so a pull that lands after it has refreshed nothing the scan
    can see.

    THE FLAG IS SET BEFORE THE ATTEMPT, ON PURPOSE. Setting it after would make
    a failing or slow endpoint cost every subsequent sweep another attempt --
    and `pull_season_artifacts` carries a 60s timeout per pattern, inside a loop
    that runs on a live cadence. Attempt-once is the bounded choice; the cost of
    a transient failure is one process running the old behaviour, which is
    precisely the behaviour that existed before this function.

    Never fatal, never raises: `pull_season_artifacts` already promises that, and
    the try/except is belt-and-braces so a future change to it cannot take the
    sweep down with it.
    """
    global _SEASON_ARTIFACTS_PULLED_THIS_PROCESS
    if _SEASON_ARTIFACTS_PULLED_THIS_PROCESS:
        return
    _SEASON_ARTIFACTS_PULLED_THIS_PROCESS = True
    try:
        written = pull_season_artifacts()
        # `written=0` is NOT success and not failure -- `pull_season_artifacts`
        # says so itself: it is equally consistent with "already current" and
        # "nothing matched". Logged as the raw count rather than a verdict.
        print(f"[artifact_publisher] SEASON_PULL_BEFORE_SWEEP written={written}", flush=True)
    except Exception as exc:  # noqa: BLE001 - a pull must never fail a sweep
        print(f"[artifact_publisher] SEASON_PULL_BEFORE_SWEEP_FAILED "
              f"{type(exc).__name__}: {exc}", flush=True)


# `#395` -- HOURLY EGRESS CIRCUIT BREAKER.
#
# `#394` stops re-uploading UNCHANGED artifacts. It does nothing for artifacts
# that genuinely change every cycle, and odds artifacts legitimately do. So the
# de-duplicator is not a spend ceiling and must not be mistaken for one.
#
# WHY A CEILING EXISTS AT ALL: on 2026-08-12 outbound bandwidth reached 1.62 TB
# for the month climbing ~7.8 GB/hr, and both workers had to be suspended by
# hand to stop it. There was no mechanism anywhere that could have stopped it
# automatically -- the publisher had no notion of how much it had sent.
#
# 2 GB/hour is a RUNAWAY BRAKE, not a tuned quota. It sits ~4x under the
# observed 7.8 GB/hr and well above anything a healthy sweep should need once
# `#394` removes the unchanged re-uploads. **It is deliberately loose**: a brake
# that trips in normal operation gets raised until it is meaningless, so this is
# sized to catch a runaway and nothing finer.
#
# IT ALSO SUPPLIES THE MEASUREMENT NOBODY HAD. Artifact SIZE was the missing
# term all day -- publish COUNTS were measurable and bytes were not, so "50/min"
# could not be turned into GB/hr without guessing an average. Every publish now
# adds to a rolling total that is logged, so the next person reasons from bytes.
#
# Rolling window, not a fixed hour: a calendar-hour reset lets a burst spend the
# whole budget at :59 and the whole budget again at :01.
_PUBLISH_BUDGET_WINDOW_SECONDS = 3600.0
_PUBLISH_BUDGET_DEFAULT_BYTES = 2 * 1024 * 1024 * 1024
_PUBLISH_BUDGET_LOG_EVERY = 25

# (epoch_seconds, bytes) for uploads inside the window. In-process, like
# `#394`'s checksum store, and cleared by a restart for the same reason: the
# safe direction is to allow work after a reboot, not to inherit a stale
# refusal that nothing can clear.
_PUBLISH_BYTES: list[tuple[float, int]] = []
_PUBLISH_BUDGET_COUNTER = [0]


def _publish_budget_max_bytes() -> int:
    raw = str(_env("SYNDICATE_PUBLISH_HOURLY_BYTE_BUDGET") or "").strip()
    if raw:
        try:
            value = int(float(raw))
            if value > 0:
                return value
        except (TypeError, ValueError):
            pass
    return _PUBLISH_BUDGET_DEFAULT_BYTES


def _publish_budget_used_bytes() -> int:
    cutoff = time.time() - _PUBLISH_BUDGET_WINDOW_SECONDS
    while _PUBLISH_BYTES and _PUBLISH_BYTES[0][0] < cutoff:
        _PUBLISH_BYTES.pop(0)
    return sum(size for _, size in _PUBLISH_BYTES)


def _publish_budget_blocks(relative_path: str, size_bytes: int) -> bool:
    """True when sending `size_bytes` would break the hourly ceiling.

    Checked BEFORE the upload, so the breaker prevents the spend rather than
    reporting it afterwards.
    """
    ceiling = _publish_budget_max_bytes()
    used = _publish_budget_used_bytes()
    if used + max(0, int(size_bytes)) <= ceiling:
        return False
    print(
        f"[artifact_publisher] PUBLISH_BUDGET_EXCEEDED path={relative_path} "
        f"size_bytes={size_bytes} used_mb={used / 1024 / 1024:.1f} "
        f"ceiling_mb={ceiling / 1024 / 1024:.1f} window_s={int(_PUBLISH_BUDGET_WINDOW_SECONDS)} "
        f"-- REFUSING UPLOAD, set SYNDICATE_PUBLISH_HOURLY_BYTE_BUDGET to change",
        flush=True,
    )
    return True


def _publish_budget_record(size_bytes: int) -> None:
    _PUBLISH_BYTES.append((time.time(), max(0, int(size_bytes))))
    _PUBLISH_BUDGET_COUNTER[0] += 1
    if _PUBLISH_BUDGET_COUNTER[0] % _PUBLISH_BUDGET_LOG_EVERY == 0:
        used = _publish_budget_used_bytes()
        print(
            f"[artifact_publisher] PUBLISH_BUDGET uploads={len(_PUBLISH_BYTES)} "
            f"used_mb={used / 1024 / 1024:.1f} "
            f"ceiling_mb={_publish_budget_max_bytes() / 1024 / 1024:.1f}",
            flush=True,
        )


def _publish_url() -> str:
    base = _env("SYNDICATE_WEB_PUBLISH_URL")
    if not base:
        return ""
    return base.rstrip("/") + "/api/ops/artifacts/publish"


def _admin_token() -> str:
    return _env("ADMIN_TOKEN") or _env("SYNDICATE_ADMIN_TOKEN")


def shared_disk_fleet() -> bool:
    """True on the LOCAL fleet when it runs without a publish URL.

    There every role reads and writes ONE data root, so the file a worker
    wrote is already the file web serves: a publish is delivered by the write,
    and a pull is already current. `local_production` drops
    `SYNDICATE_WEB_PUBLISH_URL` for exactly that reason, and before this every
    publish reported a FAILURE instead -- measured 2026-10-02: 2,838
    `BOOK_GRID_PUBLISH_FAILED` and 2,202 `*SKIP_NOT_CONFIGURED` lines while
    `/api/board/book-grid` served each worker file to the microsecond. Render
    (and a fleet started with `--publish-loopback`) sets the URL, so this is
    False there and nothing changes.
    """
    return _env("SYNDICATE_LOCAL_PRODUCTION").lower() in {"1", "true", "yes", "on"} and not _env(
        "SYNDICATE_WEB_PUBLISH_URL"
    )


def _hot_artifact_pull_watermark_path(date_str: str | None = None) -> Path:
    """Where ONE puller's floor lives: per SERVICE and per DATE SCOPE.

    THIS WAS ONE SHARED KEY, AND IT SKIPPED FILES. [2026-09-15, lane
    soccer-live-scoreboard-range-stale] The path was
    `.../latest/hot_artifact_pull_watermark.json`, written through
    `write_json_file` -- keyvalue-backed, and every worker points at the same
    store with the same `SYNDICATE_REPORTS_ROOT`. live-odds-worker pulls today
    every ~2-3 min; refresh-worker pulls each board date every ~15-30 min. So
    refresh-worker's floor was whatever live-odds-worker last recorded:
    MEASURED, its 20:41:05Z pull asked `since=20:39:04Z`, the start of
    live-odds-worker's own pull. It could only receive files changed in the
    last two minutes and never re-fetched an older change it already held;
    the Layer 2 soccer chips served a pre-deploy live state for 26 minutes
    while web held the fresh file.

    PER DATE as well as per service: refresh-worker alternates today and
    tomorrow through this same function, so a service-only key would still let
    tomorrow's pull advance today's floor -- the same skip inside one service.

    `disk_maintenance._service_slug` is the identity because it fixed this
    exact shape (a keyvalue stamp shared across workers) on 2026-08-12, and
    `SYNDICATE_REFRESH_LANE` reads `web` / `refresh-worker` / `live-odds-worker`
    on the three services. The old shared key is left in the store untouched;
    a scope with no key yet starts from `_MAX_PULL_WINDOW_SECONDS`, measured not
    to grow the response (15.5 MB at 30 min and at 2 h, 2026-09-15 21:00Z).
    """
    from syndicate.features.shared.disk_maintenance import _service_slug
    from syndicate.features.shared.refresh_state_store import reports_root

    scope = str(date_str or "").strip() or "all"
    scope = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in scope)
    return (
        reports_root()
        / "refresh_status"
        / "latest"
        / "hot_artifact_pull_watermark"
        / _service_slug()
        / f"{scope}.json"
    )


# Hard ceiling on how far back a pull will ever reach.
#
# Without it this had two unbounded paths, and production hit both on
# 2026-07-25 (refresh-worker OOM crash loop + cascading web 502s):
#
# 1. No watermark meant "pull everything". Every deploy boots a worker with
#    no watermark, so every deploy pulled the entire artifact set at once.
#    That is the single OOM seen after each deploy that day.
# 2. The watermark only advances on a fully successful pull -- correct on its
#    own, but it means a FAILING pull leaves the window to grow forever. Each
#    failure makes the next attempt strictly heavier, so once the response
#    crossed what a 2GB container could parse, it could never get back under
#    it. That is a self-amplifying loop, not a transient.
#
# Both sides load the whole response in memory (the worker json.loads() it,
# the web service builds the dict to serve it), so window size translates
# directly into peak memory on two services at once.
#
# A bounded pull that succeeds beats an unbounded one that crashes: missing
# an artifact older than this window degrades one cycle, whereas the loop
# above pulls nothing at all and takes the worker down with it.
_MAX_PULL_WINDOW_SECONDS = 2 * 3600

# A DATED scope reaches back further (lane `pull-window-dated-scope`, 2026-09-17).
#
# The 2 h ceiling above is right for an UNDATED pull, where nothing but time
# bounds the request. A dated pull is bounded three other ways that did not
# exist on 2026-07-25: the export filters by `*<date>*` BEFORE touching a file
# (`artifact_walk` prefilter), fills at most a 48 MB body with an 8 MB per-file
# cap, and returns `next_since` so a cut-off read resumes rather than skips. So
# for a dated scope the 2 h clamp no longer bought safety -- it only skipped.
# MEASURED on production over the 24 h to 2026-09-17 12:13Z: refresh-worker
# clamped `scope=2026-09-17` 3 times, skipping 3.9, 36.7 and 47.0 minutes of
# tomorrow's changes, and every NEW date scope's first request looked back
# exactly 2.00 h, never asking for anything written for that date earlier.
# 24 h still bounds a floor frozen for days; hitting it is logged.
_MAX_DATED_PULL_WINDOW_SECONDS = 24 * 3600


def _hot_artifact_pull_since_epoch(*, pull_started_epoch: float, date_str: str | None = None) -> float | None:
    # Mirrors live_refresh_loop.py's _hot_artifact_publish_since_epoch on the
    # push side: floor = the start of the last successful pull, not each
    # call's own start time, so a slow or delayed cycle still catches
    # everything written since the last time this actually completed --
    # clamped to _MAX_PULL_WINDOW_SECONDS so neither a missing watermark nor
    # a stalled one can turn this into an unbounded fetch.
    #
    # "The last successful pull" means THIS service's, for THIS date scope --
    # see `_hot_artifact_pull_watermark_path`.
    from syndicate.features.shared.refresh_state_store import read_json_file

    payload = read_json_file(_hot_artifact_pull_watermark_path(date_str))
    try:
        stored = float(payload.get("epoch")) if isinstance(payload, dict) and payload.get("epoch") is not None else None
    except (TypeError, ValueError):
        stored = None
    max_window = _MAX_DATED_PULL_WINDOW_SECONDS if str(date_str or "").strip() else _MAX_PULL_WINDOW_SECONDS
    window_floor = float(pull_started_epoch) - max_window
    if stored is None or stored <= 0.0:
        return window_floor
    if stored < window_floor:
        # A SECOND, time-based skip, and the one the resume cursor cannot fix:
        # the clamp bounds a request's size by jumping the floor forward, and
        # anything changed between `stored` and the new floor is never pulled.
        # For a dated scope that now needs a floor frozen for over 24 h, and
        # it must be LOUD when it happens.
        print(
            f"[artifact_publisher] PULL_WINDOW_CLAMPED scope={date_str or 'all'} stored={stored} "
            f"floor={window_floor} skipped_seconds={window_floor - stored:.1f}",
            flush=True,
        )
    return max(stored, window_floor)


def _record_hot_artifact_pull_watermark(epoch: float, date_str: str | None = None) -> None:
    from syndicate.features.shared.refresh_state_store import write_json_file

    try:
        write_json_file(_hot_artifact_pull_watermark_path(date_str), {"epoch": epoch})
    except Exception:
        # Must never raise (module-wide constraint) -- worst case, the next
        # pull just doesn't advance the watermark and re-fetches everything.
        pass


# Above this, publish the file as a raw streamed body rather than a JSON
# envelope.
#
# THE COST THIS REMOVES, which #29746931 diagnosed correctly and then did not
# fix. `publish_hot_artifact` holds FOUR full copies of every file at once:
# read_text (str) -> .encode() for the checksum (bytes) -> json.dumps (str) ->
# .encode() (bytes). That commit bounded which files the SWEEP selects, by slate
# age and by 12MB of size. It did not touch the mechanism, and it does not apply
# to `publish_hot_artifact`'s DIRECT callers at all -- the #43 board-state
# fallback, #112's odds_history fallback, and #124's live-lens loop all call it
# straight and are bounded by nothing.
#
# So the four-copy path is not hypothetical and not historical: it is what
# carries today's board state. Measured 2026-08-08, refresh-worker published
# `intelligence_state_2026_08_08.json` at 27,420,309 bytes -- and web receives it
# by json.loads-ing that whole body on a 2Gi instance that had 675MB of headroom
# at the time. odds_history shards reach 51MB on a real MLB slate.
#
# 4MB: comfortably above the ordinary artifact (kilobytes) so the common path
# keeps the proven JSON envelope, and comfortably below anything that has ever
# caused a problem here.
_PUBLISH_STREAM_MIN_BYTES = 4 * 1024 * 1024

_PUBLISH_STREAM_CHUNK_BYTES = 1024 * 1024

# Status codes that mean "this receiver predates the streaming form", as opposed
# to a real refusal. 403 is deliberately NOT here: that is the allowlist saying
# no, and retrying the same file as JSON would only be refused again.
_PUBLISH_STREAM_UNSUPPORTED_STATUSES = frozenset({400, 404, 405, 415})


def _should_stream_publish(file_path: Path) -> bool:
    try:
        return file_path.stat().st_size >= _PUBLISH_STREAM_MIN_BYTES
    except OSError:
        return False


def _file_checksum(file_path: Path) -> str:
    """sha256 of the file, one chunk resident at a time."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while True:
            chunk = handle.read(_PUBLISH_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


# gzip on the PUBLISH side (worker -> web). Flipped to False in-process by
# `_disable_publish_gzip` when the receiver proves it cannot decode it, and
# re-armed by a restart -- exactly like `_LAST_PUBLISHED_CHECKSUM` above and
# for the same reason: this is a negotiation cache, not a config store, and
# the correct failure direction is "try again after a deploy".
_PUBLISH_GZIP_ENABLED = True

# Below this the gzip envelope and the temp file are not worth it. It is set to
# the streamed-publish threshold on purpose: everything that reaches
# `_publish_streamed` is already >= 4 MiB, so this bound only ever fires for a
# caller that routed a small file here deliberately.
_PUBLISH_GZIP_MIN_BYTES = 256 * 1024

_PUBLISH_GZIP_CHUNK_BYTES = 1024 * 1024


def _gzip_publish_enabled(size_bytes: int) -> bool:
    """Whether to gzip this streamed publish body.

    THE MEASUREMENT, 2026-09-05, lane `render-egress-transport`. **The volume
    is real; the BILLING claim originally written here was wrong and is
    retracted** -- internal traffic is not billed, and the hour below happens
    to match the metered figure by coincidence (the control hour, 09-05
    04:00-05:00Z, carried 5,243 MB of the same transport and metered 33.9 MB).
    What this saves is web's memory and both services' time.

    Web served the hour 2026-09-04 17:00-18:00Z with **3,461 MB of INBOUND
    publishes** in it -- soccer `tracking/odds_history`
    1,274 MB over 117 uploads (avg 11.2 MB), `artifacts/soccer` 1,038 MB over
    97, soccer `tracking/book_quotes` 850 MB over 25 (**avg 34.8 MB**), ncaaf
    book_quotes 244 MB, mlb book_quotes 56 MB. Every one of those is
    materialised whole on both sides of the wire.

    These are append-heavy JSONL/JSON odds captures, which is gzip's best
    case: `mlb_source/tracking/book_quotes/2026-07-07.jsonl`, 13.92 MB on
    disk, compresses to **0.49 MB at level 1 in 0.20s** (3.5%); level 6 gives
    0.33 MB for 0.41s. Level 1 is chosen because the publisher runs on the
    workers alongside sims and board builds and 3.5% is already a 28x cut.

    The env key is a kill switch, not a feature flag: ABSENT MEANS ON, so a
    service nobody has configured still stops paying for the uncompressed
    transport. `#284`'s rule -- check what absent means -- applies here and
    the answer is deliberate.
    """
    if not _PUBLISH_GZIP_ENABLED:
        return False
    if str(os.environ.get("SYNDICATE_PUBLISH_GZIP") or "on").strip().lower() in {"0", "off", "false", "no"}:
        return False
    return int(size_bytes) >= _PUBLISH_GZIP_MIN_BYTES


def _gzip_to_tempfile(file_path: Path) -> tuple[Path | None, int]:
    """gzip `file_path` to a temp file. Returns (path, size) or (None, 0).

    A TEMP FILE RATHER THAN A BUFFER, on purpose. `_publish_streamed`'s whole
    reason for existing is that urllib streams a file-like body in blocks so
    the sender never holds the artifact in memory (see its docstring: the JSON
    envelope held FOUR copies, and that is what put web at its 2Gi ceiling).
    Compressing into a `bytes` would give that property straight back for the
    34.8 MB shards this fires on. Writing to a temp file keeps peak memory at
    one chunk and lets `Content-Length` be exact, which is what makes urllib
    stream rather than buffer.
    """
    import gzip as _gzip
    import tempfile

    try:
        fd, temp_name = tempfile.mkstemp(prefix="syndicate-publish-", suffix=".gz")
        os.close(fd)
        temp_path = Path(temp_name)
        with file_path.open("rb") as source, _gzip.open(temp_path, "wb", compresslevel=1) as sink:
            while True:
                chunk = source.read(_PUBLISH_GZIP_CHUNK_BYTES)
                if not chunk:
                    break
                sink.write(chunk)
        return temp_path, int(temp_path.stat().st_size)
    except Exception as exc:
        # Compression is an optimisation. Failing to compress must degrade to
        # publishing uncompressed, never to not publishing.
        print(f"[artifact_publisher] PUBLISH_GZIP_FAILED path={file_path} error={exc}", flush=True)
        return None, 0


def _discard_temp(temp_path: Path | None) -> None:
    if temp_path is None:
        return
    try:
        temp_path.unlink(missing_ok=True)
    except Exception:
        pass


def _disable_publish_gzip(relative_path: str, exc: Exception) -> None:
    global _PUBLISH_GZIP_ENABLED

    _PUBLISH_GZIP_ENABLED = False
    print(
        f"[artifact_publisher] PUBLISH_GZIP_UNSUPPORTED path={relative_path} error={exc} "
        "disabled_for_process=1 -- the receiver rejected a gzip body (an older web deploy "
        "stores the compressed bytes and then fails the checksum). Next sweep publishes "
        "uncompressed; a restart re-arms this.",
        flush=True,
    )


def _publish_streamed(
    file_path: Path,
    *,
    relative_path: str,
    url: str,
    token: str,
    timeout_seconds: int,
    publisher: str | None = None,
) -> bool | None:
    """Publish by streaming the file's bytes. True/False on a real outcome,
    None when the receiver does not support this form and the caller should
    fall back.

    The metadata rides in headers precisely so the body can stay raw: the
    moment relative_path and checksum live *inside* the body, the body has to
    be built in memory, which is the cost being removed. urllib sends a
    file-like `data` in blocks when Content-Length is set, so the sender never
    holds more than one block.
    """
    try:
        size = file_path.stat().st_size
        checksum = _file_checksum(file_path)
    except OSError as exc:
        print(f"[artifact_publisher] SKIP_READ_FAILED path={file_path} error={exc}", flush=True)
        return False

    # `#394`/`#395` on the streamed path too. This is the path LARGE artifacts
    # take, so leaving it unguarded would exempt exactly the uploads that cost
    # the most -- the failure mode where a guard exists and the expensive case
    # routes around it.
    if _LAST_PUBLISHED_CHECKSUM.get(relative_path) == checksum:
        print(
            f"[artifact_publisher] PUBLISH_SKIPPED_UNCHANGED path={relative_path} "
            f"checksum={checksum[:12]} transport=stream",
            flush=True,
        )
        return True
    # gzip the WIRE body. See `_gzip_publish_enabled` for the measurement:
    # inbound publishes were 3,461 MB of one 4,050 MB hour, and 2,124 MB of
    # that was soccer `odds_history` + `book_quotes` at 11-35 MB apiece.
    body_path = file_path
    wire_bytes = size
    encoding = ""
    temp_gz: Path | None = None
    if _gzip_publish_enabled(size):
        temp_gz, gz_size = _gzip_to_tempfile(file_path)
        if temp_gz is not None:
            body_path, wire_bytes, encoding = temp_gz, gz_size, "gzip"

    # `#395`'s budget counts the bytes that CROSS THE WIRE -- its own comment
    # says "the bill counts" the request body, and after this change the
    # request body is the compressed one. That does mean the same budget now
    # admits ~28x more artifacts, which is the intended effect and not a
    # loosened brake: the brake exists to bound the BILL, and the bill fell.
    if _publish_budget_blocks(relative_path, wire_bytes):
        _discard_temp(temp_gz)
        return False

    try:
        with body_path.open("rb") as handle:
            headers = {
                "Content-Type": "application/octet-stream",
                "Content-Length": str(wire_bytes),
                "X-Artifact-Path": relative_path,
                # STILL the checksum of the UNCOMPRESSED file. The receiver
                # decompresses first and then hashes, so this header means
                # exactly what it always meant and an old receiver that
                # ignores `Content-Encoding` fails LOUDLY (checksum mismatch,
                # HTTP 400) instead of silently storing gzip bytes under a
                # `.json` name.
                "X-Artifact-Checksum": checksum,
                # `#488`: lets the receiver detect two services alternately
                # overwriting one path. Absent on older senders, which the
                # receiver handles as UNKNOWN rather than as "same sender".
                # `publisher` lets an OPERATOR SCRIPT name itself; None keeps
                # the service-lane default every in-service caller relies on.
                "X-Artifact-Publisher": (
                    _publisher_identity() if publisher is None else publisher
                ),
                "Authorization": f"Bearer {token}",
            }
            if encoding:
                headers["Content-Encoding"] = encoding
            request_obj = urllib_request.Request(
                url,
                data=handle,
                method="POST",
                headers=headers,
            )
            with urllib_request.urlopen(request_obj, timeout=timeout_seconds) as response:
                response.read()
        _discard_temp(temp_gz)
        # Recorded only after the upload is acknowledged, same rule as the JSON
        # path: a failed publish must retry next sweep, not be suppressed by its
        # own attempt.
        _LAST_PUBLISHED_CHECKSUM[relative_path] = checksum
        _note_direct_publish_succeeded(relative_path)
        _publish_budget_record(wire_bytes)
        print(
            f"[artifact_publisher] PUBLISH_OK path={relative_path} url={url} transport=stream "
            f"bytes={wire_bytes} raw_bytes={size} encoding={encoding or 'identity'}",
            flush=True,
        )
        return True
    except urllib_error.HTTPError as exc:
        _discard_temp(temp_gz)
        # AN OLD RECEIVER IS DETECTED BY ITS ANSWER, NOT BY A VERSION NUMBER.
        # A web deploy that predates the `Content-Encoding` support writes the
        # gzip bytes straight to the staged file and then compares their
        # sha256 against the header, which is the hash of the DECOMPRESSED
        # file -- so it answers HTTP 400. That is the whole negotiation: on
        # that specific failure, turn gzip off for this process, and let the
        # ordinary next-sweep retry send it uncompressed. It re-arms on the
        # next restart, so a real truncated transfer costs one cycle of
        # compression rather than permanently disabling it.
        if encoding and int(getattr(exc, "code", 0) or 0) == 400:
            _disable_publish_gzip(relative_path, exc)
            return False
        if int(getattr(exc, "code", 0) or 0) in _PUBLISH_STREAM_UNSUPPORTED_STATUSES:
            print(
                f"[artifact_publisher] PUBLISH_STREAM_UNSUPPORTED path={relative_path} "
                f"status={exc.code} falling_back_to_json bytes={size}",
                flush=True,
            )
            return None
        _note_direct_publish_failed(relative_path)
        _note_publish_failure_status(relative_path, exc)
        print(
            f"[artifact_publisher] PUBLISH_FAILED path={relative_path} url={url} transport=stream error={exc}",
            flush=True,
        )
        return False
    except (urllib_error.URLError, TimeoutError, OSError) as exc:
        _discard_temp(temp_gz)
        _note_direct_publish_failed(relative_path)
        print(
            f"[artifact_publisher] PUBLISH_FAILED path={relative_path} url={url} transport=stream error={exc}",
            flush=True,
        )
        return False
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        _discard_temp(temp_gz)
        _note_direct_publish_failed(relative_path)
        print(
            f"[artifact_publisher] PUBLISH_UNEXPECTED_ERROR path={relative_path} url={url} transport=stream error={exc}",
            flush=True,
        )
        return False


# ARTIFACTS THAT ARE MEANINGLESS WHEN EMPTY, and must never be published as
# such. Registry rather than a special case in one caller, for the reason
# `_pull_season_artifacts_once_per_process` already records at length: the
# sweep has FOUR paths into it and a guard on one is bypassed by the other
# three.
#
# MEASURED 2026-09-08. refresh-worker cannot BUILD the NFL prop artifact -- it
# has the odds (2,463 rows) but not the player-level play-by-play, which is not
# allowlisted and is 97.9 MB against a 12 MiB ceiling. Its autorun therefore
# wrote a 284-byte zero-row artifact to local disk, and the next queued refresh
# job swept it up and published it over web's healthy 966-row copy:
# `PUBLISH_OK ... bytes=284` at 19:19:57, 19:22:34 and 20:01:38, taking
# `/nfl/api/props` from 1,684 cards to 0 twice.
#
# The producer already refuses to WRITE an empty artifact, and the autorun now
# repairs a local copy that is already empty. Both were necessary and neither is
# sufficient: the first cannot help when the bad file predates it, and the
# second is a RACE -- it won by 66 seconds on the 21:34:40Z boot and a slower
# boot loses it. This guard is the one that does not race, because it sits on
# the act that does the damage.
#
# EMPTY IS NOT THE SAME AS ABSENT OR UNREADABLE. Only a file that parses and
# carries an explicitly empty row list is refused. A file this cannot read is
# published exactly as before -- refusing on "I could not tell" would turn a
# parse bug into a silent publishing outage, which is a worse failure than the
# one being fixed.
_NON_EMPTY_REQUIRED_PATTERNS = (
    "nfl_source/nfl_prop_projections_*.json",
)

# The row key differs by artifact family, so try each and use the first the
# payload actually has. `sim_rows` is what
# `write_nfl_prop_projection_artifact` emits -- and reading the wrong key here
# is not hypothetical: an earlier guard in this same chain read `rows`, which
# that artifact has never had, and shipped completely inert.
_NON_EMPTY_ROW_KEYS = ("sim_rows", "rows", "records")

# A populated NFL week-1 prop artifact is ~404 KB; the empty one is 284 B. Only
# a suspiciously small file is ever parsed, so the steady state costs one
# `stat()` and no JSON decode.
_NON_EMPTY_SUSPECT_BYTES = 8192


def _publish_refused_as_empty(file_path: Path, relative_path: str) -> bool:
    """True only when this path is registered non-empty AND is provably empty."""
    if not any(
        fnmatch.fnmatch(relative_path, pattern)
        for pattern in _NON_EMPTY_REQUIRED_PATTERNS
    ):
        return False
    try:
        if file_path.stat().st_size > _NON_EMPTY_SUSPECT_BYTES:
            return False
        payload = json.loads(file_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 -- unreadable is not empty; publish as before
        return False
    if not isinstance(payload, dict):
        return False
    for key in _NON_EMPTY_ROW_KEYS:
        if key in payload:
            rows = payload.get(key)
            return isinstance(rows, list) and not rows
    return False


# A SERVICE THAT CANNOT BUILD AN ARTIFACT MUST NOT PUBLISH IT.
#
# The empty-payload registry above catches a zero-row file. It does NOT catch a
# STALE one, and on 2026-09-08 that gap became live: the NFL prop artifact's row
# keys changed from `stat::player` to `stat::player::line` (the old shape applied
# one probability to every line of a market and mispriced 56% of the board).
# refresh-worker still holds the OLD-key copy it pulled at 21:36:21Z. That file
# is not empty, so nothing above refuses it -- and on the worker's next boot the
# sweep would publish it over web's line-keyed copy, whereupon web matches
# NOTHING and the board serves zero cards. A stale artifact is as damaging as an
# empty one and is invisible to a row-count check.
#
# The honest rule is narrower and does not depend on knowing the schema: this
# worker cannot BUILD the NFL prop artifact -- `_pbp_path` reads
# `nfl_source/tracking/nflverse/pbp/pbp_<season>.csv`, that path is not
# allowlisted and `pbp_2025.csv` is 97.9 MB against a 12 MiB ceiling, so the pbp
# is on developer machines only. A service holding no pbp can only ever be
# republishing somebody else's copy, and it has no way to know whether that copy
# is current. So it must not push it at all.
#
# NOT AN IMPORT: checking the file directly keeps this module free of a
# `syndicate.features.nfl` dependency, which would be a new import cycle in the
# lowest layer of the publisher.
_PRODUCER_INPUT_REQUIRED = (
    ("nfl_source/nfl_prop_projections_*.json", "nfl_source/tracking/nflverse/pbp"),
)


def _publish_refused_no_producer_input(relative_path: str) -> str:
    """Returns the missing producer input for a registered path, else ""."""
    for pattern, required_dir in _PRODUCER_INPUT_REQUIRED:
        if not fnmatch.fnmatch(relative_path, pattern):
            continue
        try:
            probe = _data_root() / Path(required_dir)
            if probe.is_dir() and any(probe.glob("*.csv")):
                return ""
        except Exception:  # noqa: BLE001 -- unknown must not silently permit
            pass
        return required_dir
    return ""


# A QUOTE-STATE PUBLISH REFUSED AT MERGE CAPACITY IS RETRIED NOW, NOT NEXT SWEEP
# (lane `quote-state-publish-retry`).
#
# Web merges `book_quotes/*.state.json` in a child process and runs ONE at a
# time (`ops._merge_published_artifact`, cap=1); a publish arriving while
# another merge is in flight is refused BEFORE staging with HTTP 503 "retry next
# sweep". The failure branches below then only mark the path for sweep repair,
# so the sidecar's last-seen stamps reach web 2-8 minutes late -- and the
# in-play gate kills a live row whose last-seen age passes 300 s
# (`opportunity_gate.LIVE_QUOTE_MAX_OBSERVED_AGE_SECONDS`).
#
# Measured 2026-09-13, NFL live: web refused the 09-13 state publish at
# 22:37:02, 22:38:40, 22:41:15, 22:47:54 (x2) and 22:49:20Z, while each merge
# child took ~0.3-0.7 s. Layer 2 live NFL props read 278 (22:44:36Z), 0
# (22:49:15Z, every live row seen 461.6 s ago with book quotes 94-154 s old),
# then 216 (23:05:18Z, seen 280.7 s).
#
# SCOPED TO QUOTE STATE AND TO 503 ONLY. Other paths keep next-sweep repair: an
# `odds_history` shard is tens of MB and re-sending it seconds later is
# bandwidth the at-capacity refusal exists to shed. Any other status is not a
# capacity refusal and is not made more likely to succeed by waiting.
_QUOTE_STATE_RETRY_DELAYS_SECONDS: tuple[float, ...] = (1.0, 2.0, 4.0)
_LAST_PUBLISH_FAILURE_STATUS: dict[str, int] = {}


def _is_quote_state_path(relative_path: str | None) -> bool:
    """Same predicate as `artifact_merge.is_mergeable_quote_state`, inlined so
    the publisher does not import the receiver's merge module."""
    text = str(relative_path or "")
    return "/book_quotes/" in text and text.endswith(".state.json")


def _note_publish_failure_status(relative_path: str | None, exc: BaseException) -> None:
    code = getattr(exc, "code", None)
    if relative_path and isinstance(code, int):
        _LAST_PUBLISH_FAILURE_STATUS[relative_path] = code


def _retry_sleep(seconds: float) -> None:
    time.sleep(seconds)


def _sanitize_append_only_before_publish(path: Path) -> None:
    """[lane book-quotes-splice-repair] Drop unreadable lines from a local
    book_quotes shard before it is sent; see
    `odds_book_quotes.sanitize_book_quotes_shard`. Never blocks a publish."""
    try:
        from syndicate.features.shared.odds_book_quotes import sanitize_book_quotes_shard

        sanitize_book_quotes_shard(path)
    except Exception as exc:
        print(f"[artifact_publisher] PUBLISH_SANITIZE_FAILED path={path} error={type(exc).__name__}: {exc}", flush=True)


def publish_hot_artifact(path: Path, *, timeout_seconds: int = 10) -> bool:
    """Best-effort push of a single allowlisted artifact to the web service.

    Returns False (and never raises) on any condition that prevents publishing:
    not configured, not an allowlisted path, file missing, or a network error.
    A quote-state sidecar refused with HTTP 503 is retried in-call; see
    `_QUOTE_STATE_RETRY_DELAYS_SECONDS`.
    """
    relative_path = relative_to_data_root(Path(path)) or ""
    if _is_append_only(relative_path):
        _sanitize_append_only_before_publish(Path(path))
    _LAST_PUBLISH_FAILURE_STATUS.pop(relative_path, None)
    if _publish_hot_artifact_once(path, timeout_seconds=timeout_seconds):
        return True
    if not _is_quote_state_path(relative_path):
        return False
    for attempt, delay in enumerate(_QUOTE_STATE_RETRY_DELAYS_SECONDS, start=1):
        if _LAST_PUBLISH_FAILURE_STATUS.get(relative_path) != 503:
            return False
        print(
            f"[artifact_publisher] PUBLISH_RETRY_AT_CAPACITY path={relative_path} "
            f"attempt={attempt} delay_s={delay}",
            flush=True,
        )
        _retry_sleep(delay)
        _LAST_PUBLISH_FAILURE_STATUS.pop(relative_path, None)
        if _publish_hot_artifact_once(path, timeout_seconds=timeout_seconds):
            print(f"[artifact_publisher] PUBLISH_RETRY_OK path={relative_path} attempt={attempt}", flush=True)
            return True
    print(
        f"[artifact_publisher] PUBLISH_RETRY_EXHAUSTED path={relative_path} "
        f"attempts={len(_QUOTE_STATE_RETRY_DELAYS_SECONDS)} "
        f"last_status={_LAST_PUBLISH_FAILURE_STATUS.get(relative_path)}",
        flush=True,
    )
    return False


def _publish_hot_artifact_once(path: Path, *, timeout_seconds: int = 10) -> bool:
    """One publish attempt; `publish_hot_artifact` owns the quote-state retry."""
    if shared_disk_fleet():
        # Delivered by the write itself -- see `shared_disk_fleet`. A MISSING
        # file is still a failure: there is nothing on the disk to serve.
        return Path(path).is_file()
    url = _publish_url()
    token = _admin_token()
    if not url or not token:
        print(f"[artifact_publisher] SKIP_NOT_CONFIGURED path={path} url_set={bool(url)} token_set={bool(token)}", flush=True)
        return False

    relative_path = relative_to_data_root(Path(path))
    if not relative_path or not is_hot_artifact_relative_path(relative_path):
        print(f"[artifact_publisher] SKIP_NOT_ALLOWLISTED path={path} relative_path={relative_path}", flush=True)
        return False

    file_path = Path(path)

    # BEFORE the stream/envelope fork, so BOTH publishing forms are covered.
    missing_input = _publish_refused_no_producer_input(relative_path)
    if missing_input:
        print(
            f"[artifact_publisher] REFUSED_NOT_THE_PRODUCER path={relative_path} "
            f"missing_input={missing_input} "
            f"(this service cannot build it, so it must not republish it)",
            flush=True,
        )
        return False

    if _publish_refused_as_empty(file_path, relative_path):
        print(
            f"[artifact_publisher] REFUSED_EMPTY_PAYLOAD path={relative_path} "
            f"bytes={file_path.stat().st_size} "
            f"(a registered non-empty artifact; existing published copy kept)",
            flush=True,
        )
        return False

    # Big files go up as a raw streamed body instead of a JSON envelope. See
    # _PUBLISH_STREAM_MIN_BYTES for the measurement and the reasoning; below the
    # threshold nothing changes, because the four-copy cost of a kilobyte file
    # is four kilobytes and the JSON envelope is the proven path.
    if _should_stream_publish(file_path):
        streamed = _publish_streamed(
            file_path,
            relative_path=relative_path,
            url=url,
            token=token,
            timeout_seconds=timeout_seconds,
        )
        if streamed is not None:
            return streamed
        # None means the receiver does not understand the streaming form (an
        # older web deploy). Fall through to the JSON envelope, which every
        # deploy understands. This is what makes the change safe in either
        # deploy order, including live-odds-worker being deliberately pinned.

    try:
        content = file_path.read_text(encoding="utf-8")
    except Exception as exc:
        print(f"[artifact_publisher] SKIP_READ_FAILED path={file_path} error={exc}", flush=True)
        return False

    checksum = hashlib.sha256(content.encode("utf-8")).hexdigest()

    # `#394` -- DO NOT RE-UPLOAD AN ARTIFACT WHOSE CONTENT HAS NOT CHANGED.
    #
    # The checksum above was already computed and already SENT, and nothing ever
    # compared it to anything. So every hot artifact was re-uploaded in full on
    # every sweep whether or not a byte had moved.
    #
    # Measured 2026-08-12 before this: refresh-worker and live-odds-worker each
    # published ~30-60 files/minute continuously, all day, in every window
    # sampled from 09:00Z onward (`hasMore=True` on all of them, so those are
    # floors). Outbound bandwidth 1.62 TB for the month and climbing ~7.8 GB/hr.
    # Both workers were suspended to stop it.
    #
    # IN-PROCESS ON PURPOSE. A restart clears this and the next sweep republishes
    # everything once, which is the correct failure direction: the risk of a
    # persisted cache is claiming something is published when the remote lost it,
    # and re-uploading a whole slate once per boot is cheap next to doing it every
    # minute forever. It is a de-duplicator, not a publish ledger.
    previous = _LAST_PUBLISHED_CHECKSUM.get(relative_path)
    if previous == checksum:
        print(
            f"[artifact_publisher] PUBLISH_SKIPPED_UNCHANGED path={relative_path} "
            f"checksum={checksum[:12]}",
            flush=True,
        )
        return True

    body = json.dumps(
        {"relative_path": relative_path, "content": content, "checksum": checksum}
    ).encode("utf-8")

    # `#395`: measured on the ACTUAL request body, not the file on disk -- the
    # JSON wrapper is what crosses the wire and is what the bill counts.
    if _publish_budget_blocks(relative_path, len(body)):
        return False

    request_obj = urllib_request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
            # `#488`, and it was MISSING ON THIS PATH ONLY.
            #
            # `_publish_streamed` has sent this since #488; `publish_hot_artifact`
            # -- the JSON path, which is what small artifacts take -- never did.
            # So the receiver's publisher field was populated for large files and
            # `unknown` for small ones, which is worse than uniformly absent: it
            # looks like a working field with gaps rather than a missing one.
            #
            # MEASURED 2026-09-07: every `[ops.publish] ACCEPTED` line on web
            # read `publisher=unknown`, including
            # `arsenal_2026.json bytes=546739` -- a JSON-path publish. The field
            # #488 added specifically to spot two services alternately
            # overwriting one path was empty for exactly the incident it was
            # built for. `SYNDICATE_REFRESH_LANE` is set ('refresh-worker',
            # read off the live service), so the identity existed the whole
            # time and only this header was dropping it.
            "X-Artifact-Publisher": _publisher_identity(),
        },
    )
    try:
        with urllib_request.urlopen(request_obj, timeout=timeout_seconds) as response:
            response.read()
        # Recorded only after the upload is acknowledged -- a failed publish must
        # be retried next sweep, not suppressed by its own attempt.
        _LAST_PUBLISHED_CHECKSUM[relative_path] = checksum
        _note_direct_publish_succeeded(relative_path)
        _publish_budget_record(len(body))
        print(
            f"[artifact_publisher] PUBLISH_OK path={relative_path} url={url} bytes={len(body)}",
            flush=True,
        )
        return True
    except (urllib_error.URLError, TimeoutError, OSError) as exc:
        _note_direct_publish_failed(relative_path)
        # `HTTPError` is a `URLError`, so a 503 merge-capacity refusal lands here.
        _note_publish_failure_status(relative_path, exc)
        print(f"[artifact_publisher] PUBLISH_FAILED path={relative_path} url={url} error={exc}", flush=True)
        return False
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        # Marked for repair on the UNEXPECTED path too. A publish that failed
        # in a way nobody predicted is not more likely to have landed.
        _note_direct_publish_failed(relative_path)
        print(f"[artifact_publisher] PUBLISH_UNEXPECTED_ERROR path={relative_path} url={url} error={exc}", flush=True)
        return False


def publish_hot_artifacts(paths: Any) -> int:
    """Publish an iterable of paths, returning the count that succeeded."""
    published = 0
    for path in paths or ():
        if publish_hot_artifact(path):
            published += 1
    return published


class HotArtifactSweepResult(NamedTuple):
    """Outcome of a publish_hot_artifacts_since sweep.

    publish_hot_artifact never raises -- a network blip or a momentarily
    unreachable web service just returns False and is logged, not thrown.
    That means a bare published-count return can't tell a caller "every
    candidate in this window went through" from "some silently failed" --
    a caller that advances a persisted watermark on any non-raising return
    would permanently skip a file that failed for a transient reason, the
    exact same class of "async output missing on web forever" bug this was
    built to prevent in the first place. all_succeeded lets watermark-based
    callers only advance past a window once every candidate in it is
    confirmed published, so a real failure retries on the next sweep
    instead of vanishing.
    """

    published_count: int
    failed_paths: tuple[Path, ...]

    @property
    def all_succeeded(self) -> bool:
        return not self.failed_paths


# Only TODAY's slate is hot. Everything older is an archive and belongs on disk,
# not on the wire every cycle.
#
# THE BUG THIS FIXES, measured 2026-08-08: the sweep selected purely on mtime, so
# any file the artifact PULL rewrote looked "changed" and was republished --
# regardless of the slate it described. live-odds-worker was republishing
# `oddsapi_player_props_2026-05-25.csv`, `game_cards_2026-05-26.csv` and
# `smart_sim_2026-05-27_*.json` -- MAY artifacts, two and a half months dead --
# on every boot. Web then wrote them, which moved their mtime again, so the next
# sweep picked them up once more: a publish/pull ping-pong over an archive.
#
# That is what killed the service. `publish_hot_artifact` holds FOUR full copies
# of each file at once (read_text -> encode for checksum -> json.dumps ->
# encode), so a 51MB odds-history shard is ~200MB resident, and both the sender
# (2Gi) and the receiver (web, also 2Gi, which parses the body whole) were dying
# on it. One root cause, two OOMing services.
#
# 1 = today and yesterday, because a slate crosses UTC midnight and last night's
# finals still settle this morning.
_PUBLISH_MAX_AGE_DAYS = 1

# Belt and braces, and independent of the date rule: an UNDATED file cannot be
# aged out, and `boxscores_history.csv` is exactly that shape. Sized well above a
# normal artifact and well under what four copies of it would cost on 2Gi.
#
# DELIBERATELY NOT RAISED when the streamed transport landed, even though the
# "four copies on 2Gi" half of its justification no longer applies to files this
# large. The other half still does: this bound is what stops the SWEEP shipping
# bulk artifacts (51MB odds_history shards) on every cycle, and that cost is
# bandwidth, disk churn and receiver time, not just sender memory. Making the
# transport cheap is not a reason to start moving more through it -- that would
# be the #29746931 ping-pong again, wearing a performance fix's clothes. Raise
# it only with a measured reason and its own verification.
_PUBLISH_MAX_BYTES = 12 * 1024 * 1024

# PATHS WHOSE DIRECT PUBLISH FAILED AND WHICH THE SWEEP MUST THEREFORE REPAIR,
# regardless of `_PUBLISH_MAX_BYTES`.
#
# `publish_hot_artifact` records its checksum ONLY after the upload is
# acknowledged, and says why: "a failed publish must be retried next sweep, not
# suppressed by its own attempt." That is the whole recovery design — and for
# any file over the ceiling THE RETRY IT NAMES DOES NOT EXIST, because
# `_publish_skip_reason` refuses it before `publish_hot_artifact` is ever
# reached. So the biggest artifacts are precisely the ones with no repair path,
# which is the inverse of what anyone would assume from reading either half
# alone.
#
# MEASURED 2026-08-22: `soccer_source/data/book_grid/book_grid_2026-08-22.json`
# is 14.3MB against a 12MB ceiling and appears in `SWEEP_SKIPPED_DETAIL` on
# every cycle. Its direct stream publishes were succeeding, so nothing was
# broken that day — but a single failed one would have stranded the board on a
# stale grid until the file next changed AND a direct publish happened to work.
#
# WHY NOT JUST RAISE THE CEILING: the bound's own comment forbids it without a
# measured reason, and the reason it gives still holds — the sweep would then
# ship 51MB `odds_history` shards on every cycle, which is bandwidth, disk churn
# and receiver time. This does not raise it. It exempts ONLY paths a direct
# publish has already tried and failed on, so the sweep resumes being the retry
# it was always documented to be. A path leaves the set as soon as any publish
# of it succeeds.
_FAILED_DIRECT_PUBLISH: set[str] = set()


def _note_direct_publish_failed(relative_path: str) -> None:
    if relative_path:
        _FAILED_DIRECT_PUBLISH.add(relative_path)


def _note_direct_publish_succeeded(relative_path: str) -> None:
    _FAILED_DIRECT_PUBLISH.discard(relative_path)


_DATE_TOKEN = re.compile(r"(20\d{2})[-_](\d{2})[-_](\d{2})")


def _artifact_date(path: Path) -> date | None:
    """The slate a file describes, from its name. None when it carries no date.

    Undated files (`current_week.json`, `boxscores_history.csv`) are NEVER aged
    out on this rule -- there is nothing to judge them against, and silently
    dropping them would be a coverage bug wearing a memory fix's clothes.
    """
    match = _DATE_TOKEN.search(path.name)
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None


def _publish_skip_reason(path: Path, today: date) -> str | None:
    """Why this file must not be published, or None to publish it."""
    artifact_date = _artifact_date(path)
    if artifact_date is not None and (today - artifact_date).days > _PUBLISH_MAX_AGE_DAYS:
        # Checked FIRST and never exempted: repairing a stale slate is not a
        # repair, it is shipping something the receiver correctly does not want.
        return f"stale_slate:{artifact_date.isoformat()}"
    try:
        size = path.stat().st_size
    except OSError:
        return None
    if size > _PUBLISH_MAX_BYTES:
        # THE ONE EXEMPTION: a file whose direct publish failed. See
        # `_FAILED_DIRECT_PUBLISH` — without this the ceiling silently removes
        # the retry that `publish_hot_artifact` documents as the recovery path.
        relative_path = relative_to_data_root(path)
        if relative_path and relative_path in _FAILED_DIRECT_PUBLISH:
            return None
        return f"too_large:{size}"
    return None


def _publisher_identity() -> str:
    """Which service is sending this artifact.

    `#488`. The receiver cannot otherwise tell "one service pruned its own
    file" from "a second service just overwrote the first's newer copy with
    an older one" -- and those need opposite responses. `SYNDICATE_REFRESH_LANE`
    is already set per-service in `render.yaml` (web / refresh-worker /
    live-odds-worker), so this reuses an identity that exists rather than
    inventing one.

    Empty when unset. The receiver treats unknown as UNKNOWN and says so,
    rather than assuming same-publisher, because assuming same-publisher is
    the permissive branch and would silence exactly the case this detects.
    """
    return str(os.environ.get("SYNDICATE_REFRESH_LANE") or "").strip()


def publisher_identity_for_tool(tool_name: str) -> str:
    """Identity for an OPERATOR SCRIPT that publishes directly.

    `_publish_streamed`'s three script callers -- `publish_sim_input_reports`,
    `publish_mlb_season_artifacts`, `refresh_mlb_statcast_features` -- are not
    services. They run wherever an operator or a session runs them, so
    `SYNDICATE_REFRESH_LANE` is usually unset and every artifact they publish
    arrived at the receiver as `publisher=unknown`. Measured 2026-09-07: five
    `sim_input_report` files (wnba/nba/nhl/nfl/ncaaf) were the ONLY remaining
    unknowns on web's ACCEPTED lines after both worker services were fixed.

    PREFERS THE LANE WHEN THERE IS ONE. Run on the worker, this still says
    `refresh-worker`, which is the accurate answer and keeps `#488`'s
    two-services-one-path detection working.

    `tool:` PREFIX ON THE FALLBACK, deliberately. A bare `publish_sim_input_reports`
    in the publisher field would read like a service name to anyone scanning the
    log, and `#488` is specifically about telling services apart. The prefix says
    "this was a tool run, not a service" without inventing a service.

    This does NOT weaken the empty-means-UNKNOWN contract: that exists so an
    unidentifiable sender is never assumed to be the same publisher as the last
    one. A tool that names itself is MORE distinguishable, not less -- it can
    now be told apart from both workers, which is what the guard wants.
    """
    return _publisher_identity() or f"tool:{tool_name}"


def sweep_changed_hot_artifacts(since_epoch_seconds: float) -> HotArtifactSweepResult:
    """Sweep the allowlisted hot-artifact locations under the data root and publish
    any file modified at or after ``since_epoch_seconds``.

    Used after a refresh tick that runs per-sport work in a detached subprocess,
    where we can't easily hook every downstream write site directly.
    """
    if not _publish_url() or not _admin_token():
        return HotArtifactSweepResult(published_count=0, failed_paths=())
    # After the config guard (an unconfigured process cannot pull either) and
    # BEFORE the scan below, whose mtime comparison is the thing being corrected.
    _pull_season_artifacts_once_per_process()
    root = _data_root()
    published = 0
    failed: list[Path] = []
    today = central_today()
    skipped: dict[str, int] = {}
    # `#402`: WHICH files, not just how many. The counter below has always said
    # a class was skipped and never which artifact, and that gap cost real time:
    # `{'too_large': 2}` was read across three sessions as "book_grid is being
    # refused at the ceiling", which is false -- book_grid exceeds
    # `_PUBLISH_MAX_BYTES` and publishes anyway, because the ceiling lives in
    # `_publish_skip_reason` (sweep-only) while the direct path streams and never
    # consults it. Verified in production: `PUBLISH_OK ... book_grid ...
    # transport=stream bytes=12855903` against a 12,582,912 ceiling.
    #
    # So the question this answers is whether those skips are the 51MB
    # odds_history shards this bound exists to stop -- the design working -- or an
    # artifact that genuinely needs publishing and is not covered elsewhere.
    #
    # BOUNDED at three per reason: a sweep can skip a whole class at once, and a
    # log line naming hundreds of files is as unreadable as one naming none.
    # The size detail is kept because it is the discriminator -- a 12MB grid and
    # a 51MB shard are the same count and completely different facts.
    skipped_examples: dict[str, list[str]] = {}
    for pattern in HOT_ARTIFACT_PATTERNS:
        for candidate in root.glob(pattern):
            try:
                if not candidate.is_file() or candidate.stat().st_mtime < since_epoch_seconds:
                    continue
            except OSError:
                continue
            reason = _publish_skip_reason(candidate, today)
            if reason is not None:
                # Counted and logged, never silent: a sweep that quietly stops
                # publishing a whole class of artifact is indistinguishable from
                # one that has nothing to publish.
                kind = reason.split(":", 1)[0]
                skipped[kind] = skipped.get(kind, 0) + 1
                examples = skipped_examples.setdefault(kind, [])
                if len(examples) < 3:
                    try:
                        shown = str(candidate.relative_to(root))
                    except ValueError:
                        shown = candidate.name
                    detail = reason.split(":", 1)[1] if ":" in reason else ""
                    examples.append(f"{shown}({detail})" if detail else shown)
                continue
            # SAY WHEN A REPAIR IS HAPPENING. A file over the ceiling that the
            # sweep publishes anyway is the exemption doing its job, and it is
            # otherwise indistinguishable in the logs from the ceiling having
            # been raised — which is the change this deliberately did NOT make.
            repairing = ""
            try:
                rel = relative_to_data_root(candidate)
                if rel and rel in _FAILED_DIRECT_PUBLISH:
                    repairing = rel
            except Exception:
                repairing = ""
            if repairing:
                print(
                    f"[artifact_publisher] SWEEP_REPAIRING path={repairing} "
                    f"reason=direct_publish_failed bytes={candidate.stat().st_size}",
                    flush=True,
                )
            if publish_hot_artifact(candidate):
                published += 1
            else:
                failed.append(candidate)
    if skipped:
        # The existing line is left EXACTLY as it was -- it is greppable and
        # other things read it. The detail rides alongside, same shape as
        # `#382`'s cadence detail next to its skip line.
        print(f"[artifact_publisher] SWEEP_SKIPPED {skipped}", flush=True)
        print(
            "[artifact_publisher] SWEEP_SKIPPED_DETAIL "
            + " ".join(
                f"{kind}=[{','.join(paths)}]"
                for kind, paths in sorted(skipped_examples.items())
            ),
            flush=True,
        )
    return HotArtifactSweepResult(published_count=published, failed_paths=tuple(failed))


def publish_changed_hot_artifacts(since_epoch_seconds: float) -> int:
    """Back-compat wrapper over sweep_changed_hot_artifacts for callers that
    only care about the published count, not per-file success (e.g. callers
    that publish synchronously right after their own subprocess finishes,
    where there's no persisted watermark to protect against advancing past
    a failed file -- see run_mlb_daily_sim_job.py / run_queued_refresh_job.py).
    """
    return sweep_changed_hot_artifacts(since_epoch_seconds).published_count


def _export_url(pattern: str | None = None, *, since_epoch: float | None = None, exact_path: str | None = None) -> str:
    base = _env("SYNDICATE_WEB_PUBLISH_URL")
    if not base:
        return ""
    url = base.rstrip("/") + "/api/ops/artifacts/export"
    params: list[str] = []
    if exact_path:
        from urllib.parse import quote

        # ?path= is the endpoint's single-artifact form: it skips the glob
        # entirely and returns one file, so a repair fetch costs one stat and
        # one read rather than a scan of the matched set.
        params.append(f"path={quote(exact_path, safe='')}")
    elif pattern:
        from urllib.parse import quote

        params.append(f"pattern={quote(pattern, safe='')}")
    if since_epoch is not None:
        params.append(f"since={since_epoch}")
    if params:
        url += "?" + "&".join(params)
    return url


def _read_possibly_gzipped(response: Any) -> bytes:
    """Read a urllib response body, gunzipping it when the server encoded it.

    urllib does NOT do this for you. Unlike `requests`, it hands back the raw
    encoded bytes and leaves `Content-Encoding` in the headers, so a caller
    that sends `Accept-Encoding: gzip` and then decodes the body as UTF-8 gets
    a UnicodeDecodeError on the gzip magic bytes -- which reads as "the
    endpoint is broken" rather than "I asked for this".
    """
    raw = response.read()
    if str(response.headers.get("Content-Encoding") or "").strip().lower() != "gzip":
        return raw
    import gzip as _gzip

    return _gzip.decompress(raw)


class _PullOutcome(NamedTuple):
    """One export request's result, including whether it was COMPLETE.

    `succeeded` is transport success and nothing else: a truncated 200 is a
    success. That conflation is the defect this type exists to end -- see
    `pull_hot_artifacts`.
    """

    succeeded: bool
    written: int
    truncated: bool
    next_since: float | None


def _pull_hot_artifacts_request_outcome(url: str, token: str, *, timeout_seconds: int) -> "_PullOutcome":
    """Returns (succeeded, files_written). succeeded distinguishes a genuine
    request failure from a successful-but-empty response (e.g. nothing
    changed since the caller's own watermark) -- pull_hot_artifacts only
    advances its persisted watermark when every sub-request succeeded, so a
    transient network blip doesn't permanently skip files modified during
    the failed window.
    """
    request_obj = urllib_request.Request(
        url,
        method="GET",
        headers={
            "Authorization": f"Bearer {token}",
            # `render-egress-transport`, 2026-09-05.
            #
            # NOT A BANDWIDTH-BILL FIX, and it was built believing it was.
            # Internal traffic is NOT billed -- measured, 5,243 MB of this
            # transport in one hour against 33.9 MB metered -- so what this
            # buys is web's memory and both services' time, not money. The
            # retraction and the three eliminated hypotheses are in
            # `lanes.md`, lane `render-egress-transport`. The volume below is
            # still real and still worth removing.
            #
            # Measured on web's gunicorn access log: this exact request,
            # `/api/ops/artifacts/export?pattern=*<date>*`, returned
            # **15.4 MB on average, 38 times in one hour** (2026-09-04
            # 17:00-18:00Z) and **11.4 MB, 50 times** in another (09-01
            # 22:00-23:00Z) -- BOTH workers pull it, every ~90s, all slate.
            # A month's included bandwidth is 25 GB and the workspace was at
            # 24.4 GB on day 5.
            #
            # The payload is an envelope of JSON artifact bodies, and JSON
            # odds data is the best case gzip has: a real 13.92 MB
            # `book_quotes` shard compresses to 0.49 MB at level 1 (3.5%).
            # The watermark is NOT the problem and was checked -- `since=`
            # advances every cycle and the chain across that hour is
            # unbroken. 17.7 MB genuinely changes every 90 seconds, because
            # odds capture rewrites whole shards. So the fix is the
            # TRANSPORT, not the filter.
            #
            # Safe against an OLD web: a receiver that does not compress
            # simply answers uncompressed and `_read_possibly_gzipped` reads
            # the `Content-Encoding` it actually got rather than the one it
            # asked for. No deploy order is load-bearing.
            "Accept-Encoding": "gzip",
        },
    )
    try:
        with urllib_request.urlopen(request_obj, timeout=timeout_seconds) as response:
            payload = json.loads(_read_possibly_gzipped(response).decode("utf-8"))
    except (urllib_error.URLError, TimeoutError, OSError) as exc:
        print(f"[artifact_publisher] PULL_FAILED url={url} error={exc}", flush=True)
        return _PullOutcome(False, 0, False, None)
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        print(f"[artifact_publisher] PULL_UNEXPECTED_ERROR url={url} error={exc}", flush=True)
        return _PullOutcome(False, 0, False, None)

    artifacts = payload.get("artifacts") if isinstance(payload, dict) else None
    if not isinstance(artifacts, dict):
        print(f"[artifact_publisher] PULL_EMPTY_RESPONSE url={url}", flush=True)
        return _PullOutcome(False, 0, False, None)

    root = _data_root()
    written = 0
    for relative_path, content in artifacts.items():
        normalized = str(relative_path or "").strip().replace("\\", "/")
        if not normalized or normalized.startswith("/") or ".." in normalized.split("/"):
            continue
        if not is_hot_artifact_relative_path(normalized):
            continue
        target_path = root / Path(normalized)
        try:
            target_path.parent.mkdir(parents=True, exist_ok=True)
            # Keyed by pid alone, this collided whenever two pulls for the
            # same artifact ran concurrently in the same process (the
            # intelligence_state background loop's periodic tick and an
            # on-demand request both bypassing the cache around the same
            # moment, e.g.) -- both computed the identical temp_path, the
            # first os.replace() consumed it, and the second's os.replace()
            # then failed with ENOENT ('src' -> 'dst', the exact shape seen
            # in production PULL_WRITE_FAILED errors for soccer's MLS
            # recommendations/live_state artifacts). A uuid4 suffix makes
            # every write's temp file unique regardless of what's calling
            # concurrently, without needing to know why.
            temp_path = target_path.parent / f"{target_path.name}.{os.getpid()}.{uuid.uuid4().hex}.pull.tmp"
            temp_path.write_text(str(content), encoding="utf-8")
            os.replace(temp_path, target_path)
            written += 1
        except Exception as exc:
            print(f"[artifact_publisher] PULL_WRITE_FAILED path={normalized} error={exc}", flush=True)
            # temp_path is only ever unique to this one write attempt (see
            # above), so if it still exists here the failure happened after
            # it was written but before/during os.replace() -- clean it up
            # rather than leaving it orphaned on disk forever.
            try:
                if "temp_path" in locals() and temp_path.exists():
                    temp_path.unlink()
            except Exception:
                pass
            continue

    # WHAT THE SERVER SHED, SAID OUT LOUD. `#632`/lane `web-export-timeout`,
    # 2026-09-16: the export has always reported `truncated`, and NOTHING here
    # read it -- so a response carrying 4 of 133 changed files was logged
    # `PULL_OK` and the watermark advanced past the other 129, which are then
    # below the floor and never re-requested. The measurement that found it: a
    # 30-minute window was 312.4 MB against a 24 MB budget, 96% of it in twelve
    # append-only accumulators.
    #
    # THIS IS DELIBERATELY LOGGING ONLY. The watermark semantics are NOT changed
    # here: refusing to advance re-fetches the same first budget-worth forever
    # and never reaches the tail, so making the loss visible comes first and the
    # bookkeeping is a separate decision. `oversize_skipped` is the server's
    # per-file cap doing its job, not an error -- those files travel by
    # `?path=` / `/api/ops/artifacts/stream`.
    truncated = bool(payload.get("truncated"))
    # The server's resume cursor for a truncated `since` read. Absent from an
    # older web, and null when resuming could not make progress -- both mean
    # the caller must HOLD its watermark, never record its own start time.
    try:
        next_since = float(payload["next_since"]) if payload.get("next_since") is not None else None
    except (TypeError, ValueError):
        next_since = None
    oversize_skipped = int(payload.get("oversize_skipped") or 0)
    oversize_bytes = int(payload.get("oversize_bytes") or 0)
    print(
        f"[artifact_publisher] PULL_OK url={url} artifacts_received={len(artifacts)} "
        f"written={written} truncated={truncated} oversize_skipped={oversize_skipped}",
        flush=True,
    )
    if truncated or oversize_skipped:
        largest = ""
        named = payload.get("oversize")
        if isinstance(named, list):
            entries = [n for n in named if isinstance(n, dict) and n.get("path")]
            if entries:
                biggest = max(entries, key=lambda n: int(n.get("bytes") or 0))
                largest = f" largest_skipped={biggest.get('path')} largest_bytes={int(biggest.get('bytes') or 0)}"
        print(
            f"[artifact_publisher] PULL_INCOMPLETE url={url} truncated={truncated} "
            f"oversize_skipped={oversize_skipped} oversize_bytes={oversize_bytes}{largest} "
            f"received={len(artifacts)} written={written}",
            flush=True,
        )
    return _PullOutcome(True, written, truncated, next_since)


def _pull_hot_artifacts_request(url: str, token: str, *, timeout_seconds: int) -> tuple[bool, int]:
    """Returns (succeeded, files_written) -- the contract six callers unpack.

    Kept exactly, because exact-path callers (the repair pass, the live-lens
    snapshot fetch, `publish_sim_input_reports`) cannot be truncated and have
    no use for a cursor. The dated pattern pull, which can, calls
    `_pull_hot_artifacts_request_outcome` directly.
    """
    outcome = _pull_hot_artifacts_request_outcome(url, token, timeout_seconds=timeout_seconds)
    return outcome.succeeded, outcome.written


def _pull_watermark_after(
    outcomes: list["_PullOutcome"], *, pull_started_epoch: float, since_epoch: float | None, scope: str
) -> float | None:
    """The floor a SUCCESSFUL pull may record, or None to hold the current one.

    THE DEFECT THIS ENDS (lane `web-export-timeout`, 2026-09-16). This used to
    be unconditionally `pull_started_epoch`. A truncated export is an HTTP 200,
    so a pull that received 4 of 133 changed files recorded its START time and
    the other 129 were below the floor forever -- the repair pass only fetches
    files missing OUTRIGHT, never ones present and stale. The docstring above
    promised "a partial failure re-fetches that same window"; truncation is not
    a failure, so it walked straight through that promise.

    - Nothing truncated: `pull_started_epoch`, exactly as before.
    - Something truncated WITH a cursor: the EARLIEST `next_since` across the
      date's patterns. Two patterns share one floor, so a complete pattern
      re-sends files at or after that point -- bytes, never a skipped file.
    - Something truncated WITHOUT a cursor (an older web, or a resume the server
      judged could not progress): None. Hold the floor and re-read the window.
      Re-fetching is recoverable; skipping is not.
    """
    cut = [o for o in outcomes if o.truncated]
    if not cut:
        return pull_started_epoch
    cursors = [o.next_since for o in cut]
    if any(c is None for c in cursors):
        print(
            f"[artifact_publisher] PULL_WATERMARK_HELD scope={scope} truncated={len(cut)} "
            f"reason=no_resume_cursor floor={since_epoch}",
            flush=True,
        )
        return None
    resume = min(float(c) for c in cursors)  # type: ignore[arg-type]
    print(
        f"[artifact_publisher] PULL_WATERMARK_RESUME scope={scope} truncated={len(cut)} "
        f"resume_at={resume} instead_of={pull_started_epoch} held_back_seconds={pull_started_epoch - resume:.1f}",
        flush=True,
    )
    return resume


# 90 s, raised from 30 s on 2026-09-16 (lane `web-export-timeout`, user decision).
#
# MEASURED on production that afternoon: refresh-worker's dated pulls timed out
# 10 of 12 between 15:46Z and 16:27Z, leaving tomorrow's board artifacts stuck at a
# 15:11:37Z floor. On the exact failing request, web's directory WALK ALONE
# (`names_only=1`, no bodies) took 54.20 s and 78.86 s; with the walk fast, the
# whole export took 16.33-16.56 s at either budget. So the cost is the walk, and
# its distribution now straddles 30 s far more often than it did at 03:40Z
# (13.10-38.13 s). The slowest single request measured was 91.51 s.
#
# SAFE WITH RESPECT TO SKIPPING, which it was not before: a longer timeout lets
# more large windows complete, and a large window can truncate -- but the pull
# now records the server's `next_since` cursor instead of its start time, so a
# truncation re-reads the tail rather than losing it.
#
# NOT for the live-lens loop. `live_lens_loop._live_lens_background_loop` calls
# this INLINE before each ~60 s tick, and passes `timeout_seconds=30` explicitly:
# at 90 s two slow date patterns could hold the tick back three minutes and stale
# the soccer live aggregate the Layer 2 chips read. refresh-worker's board build
# takes the default; `tests/test_pull_timeout_scope.py` pins both.
_BOARD_PULL_TIMEOUT_SECONDS = 90


def pull_hot_artifacts(*, date_str: str | None = None, timeout_seconds: int = _BOARD_PULL_TIMEOUT_SECONDS) -> int:
    """Best-effort pull of hot artifacts from the web service's disk onto
    this process's own disk.

    2026-07-20: refresh-worker's board-computation loop reads sport artifacts
    (recommendations_slate, props_recommendations, game_cards, etc.) from its
    own Render disk, which is a separate physical disk from the one
    live-odds-worker (or an on-demand web request) actually writes them to --
    Render disks are per-service, not shared, and publish_hot_artifact/
    sweep_changed_hot_artifacts above only ever push worker -> web. Confirmed
    in production: refresh-worker computed a genuinely empty candidate pool
    for hours (repeated "Missing WNBA artifact" errors reading its own local
    disk) while the identical computation, run against the web service's
    disk, produced real candidates. This is the missing other direction: web
    -> refresh-worker, pulled (refresh-worker doesn't run an HTTP server, so
    it can't receive a push). Never raises -- a network blip here should
    degrade to stale local data, not break board computation.

    date_str scopes the request to today's ?pattern=*<date>* instead of the
    full combined hot-artifact set: an unfiltered call reproducibly hit
    Render's proxy timeout (502) in production once enough sports/days had
    accumulated hot artifacts -- this module's own docstring calls the
    allowlist "small", but small-per-file times many files times many days
    is not small in aggregate. Almost every hot artifact is date-suffixed
    (recommendations/props/game_cards/sims/snapshots), so this still covers
    the files board computation actually needs; a handful of non-dated
    files (current_week.json, park_factors.json, etc.) are out of scope for
    this per-cycle pull and would need a separate, infrequent full sync.

    2026-07-20: a plain f"*{date_str}*" (date_str = ISO "YYYY-MM-DD") only
    matched hyphen-separated filenames (WNBA's
    recommendations_slate_2026-07-20.json) and silently missed
    underscore-separated ones (MLB's live_lens_report_2026_07_20.json,
    season_betting_day_2026_07_20.json) -- confirmed in production: MLB's
    candidate_generation stayed at 0 on every cycle, with artifact_status
    showing artifact_exists=false, while WNBA worked fine, because MLB's
    required artifacts were never being pulled at all.

    A single combined bracket-expression pattern (matching either
    separator in one request) was tried first and also 502'd in
    production -- matching both separators at once roughly doubles the
    combined WNBA+MLB result set, and that larger payload hit the exact
    same Render proxy timeout this date-scoping was already built to
    avoid. Two separate, smaller requests (one per format) each stay
    close to the original per-request size that was already confirmed
    safe, and a failure on one doesn't cost the other.

    2026-07-24: every call re-fetched full content for every matching file,
    every ~30s (this function's only caller ticks on that interval) --
    confirmed as the dominant contributor to two 8.6MB/28.9MB responses
    every cycle once odds-history-driven artifact growth made the matched
    set large, which itself fed sustained near-ceiling memory on a 2GB web
    instance. Now passes a persisted since= watermark (floor = the start of
    the last successful pull) so the export endpoint only returns files
    modified since then; the watermark only advances when every sub-request
    for this call succeeds, so a partial failure re-fetches that same
    window next time instead of silently skipping it.
    """
    if shared_disk_fleet():
        return 0  # one disk: nothing to pull (see `shared_disk_fleet`)
    token = _admin_token()
    if not token or not _env("SYNDICATE_WEB_PUBLISH_URL"):
        print(f"[artifact_publisher] PULL_SKIP_NOT_CONFIGURED url_set={bool(_env('SYNDICATE_WEB_PUBLISH_URL'))} token_set={bool(token)}", flush=True)
        return 0
    pull_started_epoch = time.time()
    # The floor is this service's, for this date scope -- never another
    # worker's or another date's. See `_hot_artifact_pull_watermark_path`.
    since_epoch = _hot_artifact_pull_since_epoch(pull_started_epoch=pull_started_epoch, date_str=date_str)
    if not date_str:
        outcome = _pull_hot_artifacts_request_outcome(_export_url(None, since_epoch=since_epoch), token, timeout_seconds=timeout_seconds)
        if outcome.succeeded:
            floor = _pull_watermark_after([outcome], pull_started_epoch=pull_started_epoch, since_epoch=since_epoch, scope="all")
            if floor is not None:
                _record_hot_artifact_pull_watermark(floor, date_str=None)
        return outcome.written
    written = 0
    all_succeeded = True
    outcomes: list[_PullOutcome] = []
    for pattern in _date_glob_patterns(date_str):
        outcome = _pull_hot_artifacts_request_outcome(_export_url(pattern, since_epoch=since_epoch), token, timeout_seconds=timeout_seconds)
        outcomes.append(outcome)
        written += outcome.written
        all_succeeded = all_succeeded and outcome.succeeded
    if all_succeeded:
        floor = _pull_watermark_after(outcomes, pull_started_epoch=pull_started_epoch, since_epoch=since_epoch, scope=date_str)
        if floor is not None:
            _record_hot_artifact_pull_watermark(floor, date_str=date_str)
    # Repair pass, AFTER the watermark is recorded and deliberately not part of
    # all_succeeded. It fetches only artifacts this worker is missing outright,
    # one exact ?path= request each and no since= filter, so it is the one
    # thing the incremental pull structurally cannot do for itself. Costs
    # nothing on a healthy worker: the list is empty once the files exist, so
    # no request is made at all. If web is missing them too it retries each
    # cycle -- one small request, and the log line says so rather than
    # pretending the board is merely quiet.
    for relative_path in _missing_required_artifact_relative_paths(date_str):
        # #233: STREAM the big ones. /export loads the whole artifact into the
        # web service's memory to answer, and book_quotes shards are 52MB
        # (measured 2026-08-06, MLB) -- every repair request for one came back
        # PULL_FAILED / written=0 against a 2GB web instance, so the file the
        # Layer 2 board's prices depend on could be correctly requested and
        # still never arrive.
        #
        # pull_streamed_artifact already exists for exactly this and reads in
        # 1MB chunks ("a 51MB shard is ~51 reads", per its own note). Routing
        # the known-large families through it makes the repair pass able to
        # deliver them at all; everything else keeps /export, which is fine for
        # the small once-a-day artifacts this list was originally built for.
        if "/book_quotes/" in relative_path or "/odds_history/" in relative_path:
            repair_succeeded, repair_written = pull_streamed_artifact(
                relative_path, timeout_seconds=max(timeout_seconds, 300)
            )
        else:
            repair_succeeded, repair_written = _pull_hot_artifacts_request(
                _export_url(exact_path=relative_path), token, timeout_seconds=timeout_seconds
            )
        written += repair_written
        print(
            f"[artifact_publisher] PULL_REPAIR_MISSING path={relative_path} "
            f"ok={repair_succeeded} written={repair_written}",
            flush=True,
        )
    # #124: the live-lens snapshots (data/live/{mlb,nba,wnba}_live_lens.json,
    # now allowlisted above) are continuously rewritten -- every ~60s while
    # games are live -- but carry no date in their filename at all, so
    # _date_glob_patterns' *2026-07-28*/*2026_07_28* patterns can NEVER match
    # them; the incremental, date-scoped pull above structurally cannot ever
    # request them, regardless of watermark freshness. The missing-artifact
    # repair pass above doesn't fit either: it only fires once, the first
    # time a path is absent, and then skips forever once ANY copy exists
    # locally -- exactly wrong for a file that needs to be fresh every
    # cycle, not merely present once. So these three are fetched
    # unconditionally, every cycle, via the same cheap single-file ?path=
    # form (one stat, one read, no since=/pattern= glob over anything else).
    # Confirmed this is where the actual live MLB prop data lives: web's own
    # direct-request recompute has real liveProps (24/18/16 rows across 3
    # live games), while every other service's independent recompute from
    # the lighter, dated live_lens_report_*.json alone produces the
    # liveProps/archivedLiveProps keys with zero rows in them.
    # `nhl` added 2026-09-24 for the same reason the other three are here: the
    # file carries NO DATE in its name, so `_date_glob_patterns` can never match
    # it and the incremental pull structurally cannot request it. It has to be
    # fetched unconditionally or it is only ever as fresh as the last
    # missing-artifact repair, which fires once and then never again.
    for relative_path in (
        "live/mlb_live_lens.json",
        "live/nba_live_lens.json",
        "live/wnba_live_lens.json",
        "live/nhl_live_lens.json",
    ):
        live_lens_succeeded, live_lens_written = _pull_hot_artifacts_request(
            _export_url(exact_path=relative_path), token, timeout_seconds=timeout_seconds
        )
        written += live_lens_written
        print(
            f"[artifact_publisher] PULL_LIVE_LENS_SNAPSHOT path={relative_path} "
            f"ok={live_lens_succeeded} written={live_lens_written}",
            flush=True,
        )
    # Week-keyed families ride along, throttled to 30 min -- see
    # `_pull_season_artifacts_if_due`. Nothing else on refresh-worker calls it,
    # and this sweep is the only thing that ticks reliably.
    _pull_season_artifacts_if_due(timeout_seconds=timeout_seconds)
    return written


def _required_daily_artifact_paths(date_str: str) -> list[Path]:
    """Absolute paths to board-critical artifacts that are written ONCE a day.

    #68. The incremental pull can repair a copy that is OLDER than web's; it
    can never repair one that is MISSING, because `since=` filters on web's
    mtime and a once-a-morning artifact stops being newer than the watermark
    within minutes. That is fine for the continuously-rewritten artifacts this
    module was designed around, and permanently wrong for these.

    Kept as an explicit, tiny list rather than derived from
    _artifact_specs_for_sport: that lives in syndicate.features.intelligence,
    which imports most of the app, and this module is called from the pull
    path on every cycle.
    """
    paths: list[Path] = []
    try:
        from syndicate.features.mlb.sources import season_betting_card_day_path

        season = int(str(date_str).strip()[:4])
        paths.append(season_betting_card_day_path(season, str(date_str).strip()))
    except Exception:
        # Must never raise -- a repair that cannot be computed just means the
        # normal incremental pull is all this cycle gets.
        pass
    try:
        # 2026-07-28: the exact same "written once, permanently un-repairable"
        # gap as season_betting_card_day_path above, confirmed live for MLB
        # props specifically absent from the board. daily_top_props is
        # generated once (or a few times) per day by the vendored daily
        # pipeline, IS allowlisted (HOT_ARTIFACT_PATTERNS), and web's own
        # disk had it fully populated (307 pitcher + hitter rows, verified
        # live) -- but refresh-worker's incremental since= pull can only
        # repair a copy OLDER than web's, never one that never arrived, and
        # this file was never in the explicit repair list that exists
        # specifically to cover that case. home.py's
        # _load_mlb_home_top_prop_items (the sole source of MLB pregame
        # props for candidate generation, via _MLBDataProvider.pregame_props)
        # reads exactly this path, so a permanently-missing copy on
        # refresh-worker means zero MLB pregame prop candidates every cycle,
        # regardless of anything downstream (filter_candidates, freshness
        # gates) -- confirmed live: MLB prop rejections in filter_candidates
        # were exactly zero, meaning props never reached it at all.
        from syndicate.features.mlb.sources import daily_top_props_path

        paths.append(daily_top_props_path(str(date_str).strip()))
    except Exception:
        pass
    try:
        # Same class of gap again, found chasing MLB LIVE props specifically
        # (pregame props were fixed by daily_top_props above and confirmed
        # live: pregame_count 0 -> 18/28). Live props stayed at zero even
        # after that fix, with a diagnostic confirming _MLBDataProvider.
        # live_props independently finds real prop-backed live games
        # (prop_backed_games=9) but every one of them has an EMPTY
        # liveProps/archivedLiveProps list (prop_row_counts=[0]*9) --
        # structurally present, no actual rows. Traced to
        # _cards_recommendation_payload_by_game (mlb/cards.py), which merges
        # betting_games (season_betting_card_day_path, already required
        # above) with recos_by_game built from THIS file
        # (daily_artifact_path(date, "_locked_policy") ->
        # daily_summary_<date>_locked_policy.json) to populate
        # markets.{pitcher,hitter,extraPitcher,extraHitter}Props, which is
        # exactly what _live_props_from_card (live_lens.py) reads to build
        # each live game's liveProps. It matches the allowlist's existing
        # "daily_summary_*.json" glob (so incremental pulls DO carry it when
        # fresh), but like season_betting_card_day_path and daily_top_props
        # it is generated once per slate and can go permanently missing on a
        # worker that booted, or had its disk reset, after the since=
        # watermark first advanced past it.
        from syndicate.features.mlb.sources import daily_artifact_path

        paths.append(daily_artifact_path(str(date_str).strip(), suffix="_locked_policy"))
    except Exception:
        pass
    try:
        # #128: the base daily_summary_<date>.json (no suffix) is a DIFFERENT
        # file from the _locked_policy one just above -- build_cards_page_context
        # (mlb/cards.py) loads it separately as `summary_path`/`summary` for its
        # own `outputs`/game_pks list AND to decide its own source_title
        # ("MLB cards unavailable" whenever `summary` is falsy). Missing from
        # this list entirely until now: confirmed live on live-odds-worker,
        # after the _locked_policy repair above landed and ran, cards still
        # reported source_title "MLB cards unavailable" and zero props --
        # this is the file that check actually gates on.
        from syndicate.features.mlb.sources import daily_artifact_path

        paths.append(daily_artifact_path(str(date_str).strip()))
    except Exception:
        pass
    try:
        # Same "written once, permanently un-repairable if never pulled"
        # class of gap as the four MLB entries above, confirmed to exist in
        # principle (not yet observed in production) for WNBA during a
        # 2026-07-29 cross-sport comparison after MLB's own version of this
        # bug was fixed. recommendations_slate_<date>.json is WNBA's sole
        # pregame-props source (syndicate.features.wnba.picks._summary_for_date,
        # the only reader _WNBADataProvider.pregame_props -> home_rails.pregame
        # ultimately depends on) -- the normal incremental pull DOES cover a
        # stale copy (HOT_ARTIFACT_PATTERNS already globs recommendations*.json),
        # but not one that never arrived at all after the since= watermark
        # advanced past it, e.g. a worker that booted or had its disk reset
        # post-watermark. processed_path_or_default never raises (returns a
        # plain path even when the file doesn't exist yet), matching this
        # function's own "must never raise" contract without needing the
        # try/except below to do that work.
        from syndicate.features.wnba.sources import processed_path_or_default as _wnba_processed_path_or_default

        selected = str(date_str).strip()
        paths.append(_wnba_processed_path_or_default(f"recommendations_slate_{selected}.json"))
        paths.append(_wnba_processed_path_or_default(f"props_recommendations_{selected}.csv"))
    except Exception:
        pass
    try:
        # Same class of gap again, found chasing why soccer's steam-move
        # board candidates couldn't resolve a real matchup: confirmed live
        # 2026-07-29 that refresh-worker's own overview build reported
        # dashboard_games_count=0 for soccer on every cycle (both today and
        # tomorrow), while web's own /soccer/mls/api/cards correctly showed
        # 16 real games -- refresh-worker never had a usable copy of the
        # per-league season schedule at all. schedule_<season>.json is a
        # once-a-season artifact (week_matches/schedule_payload,
        # syndicate/features/soccer/sources.py), already allowlisted for
        # the normal incremental pull ("soccer_source/*/api/schedule/
        # schedule_*.json" in HOT_ARTIFACT_PATTERNS above), but a
        # since=-scoped pull can never repair a copy that never arrived in
        # the first place -- same shape as every entry above. Scoped to
        # only the leagues actually in season for this date (soccer tracks
        # 10 leagues; most of the year only 1-3 are active), so this stays
        # a handful of small requests, not ten.
        from syndicate.features.soccer.sources import active_leagues_for_date
        from syndicate.features.soccer.sources import default_season
        from syndicate.features.soccer.sources import schedule_path

        selected = str(date_str).strip()
        for league in active_leagues_for_date(selected):
            try:
                paths.append(schedule_path(league, default_season(league)))
            except Exception:
                continue
    except Exception:
        pass
    try:
        # #232: the per-book quote log, for every sport that keeps one.
        #
        # This is the file the Layer 2 board's price context is built from, and
        # it had NEVER reached refresh-worker -- zero book_quotes log lines
        # there, ever, while web's copy was fine. The board consequently served
        # 138 candidates with a canonical market_key and not one price.
        #
        # It was assumed to self-heal because it IS allowlisted and DOES match
        # the `*<date>*` incremental glob. Both are true and it still never
        # arrived: the incremental pull filters on `since=`, and a 502 on that
        # path holds the watermark back, so a file that is missing outright can
        # stay missing indefinitely. That is exactly the gap this repair list
        # exists for -- an exact `?path=` request with no `since=` filter -- and
        # book_quotes simply was not on it. Costs nothing once the file exists,
        # because _missing_required_artifact_relative_paths only asks for
        # artifacts this service does not already have.
        from syndicate.features.shared.odds_book_quotes import book_quotes_path

        selected = str(date_str).strip()
        for sport in ("mlb", "nba", "wnba", "nhl", "nfl", "ncaaf", "ncaab", "soccer"):
            try:
                paths.append(book_quotes_path(sport, selected))
            except Exception:
                continue
        # #239: soccer alone shards by each FIXTURE's date, not by the slate
        # date. `_append_soccer_prop_book_quotes` buckets rows by
        # `commence_time[:10]` before writing, so asking only for today gets a
        # 404 forever while the quotes sit in tomorrow's file. Verified on
        # production 2026-08-06: soccer/2026-08-06 was absent while 08-07
        # (120,637 B), 08-08 (533,825), 08-09 (483,682) and 08-10 (23,318) all
        # existed on web and had never been pulled -- which is the whole reason
        # soccer rows on the board carried no price.
        #
        # Soccer only, because it is the only writer that does this; every other
        # sport writes to the slate date and a forward window for them would be
        # 404s every cycle for nothing.
        for offset in range(1, _SOCCER_FIXTURE_LOOKAHEAD_DAYS + 1):
            try:
                future = (date.fromisoformat(selected) + timedelta(days=offset)).isoformat()
                paths.append(book_quotes_path("soccer", future))
            except Exception:
                continue
    except Exception:
        pass
    return paths


# How far ahead to fetch soccer's fixture-dated quote shards (#239). Kept
# through the #237/#241 revert: it only widens which paths the EXISTING
# presence-based repair pass asks for, and adds no periodic work.
_SOCCER_FIXTURE_LOOKAHEAD_DAYS = 7


_SOURCE_TREE_MARKER = re.compile(r"(?:^|/)([a-z0-9]+_source/.*)$")


def _relative_under_data_root(path: Path, root: Path) -> str | None:
    """This artifact's path RELATIVE TO THE RUNTIME DATA ROOT, wherever the
    caller's helper happened to resolve it.

    THE BUG THIS FIXES, measured 2026-08-08. Some per-sport path helpers resolve
    through `preferred_source_roots(...)`, which appends the REPO checkout as a
    cold-start fallback. `schedule_path('mls', 2026)` therefore returns the
    repo's copy, not the runtime disk's:

        SYNDICATE_DATA_ROOT = <empty temp dir>
        schedule_path       -> <repo>/data/soccer_source/mls/api/schedule/schedule_2026.json
        is_file()           -> True          <- the git-tracked cold-start copy
        relative_to(root)   -> ValueError

    So the repair pass concluded soccer's season schedule was PRESENT because it
    found the mirror in git, and skipped it -- while the runtime disk had none.
    Both branches of the old code dropped it silently: `is_file()` short-circuits
    on the repo copy, and the `relative_to` that would have caught it raises into
    a bare `continue`. A required artifact that can never be requested is exactly
    the class this repair pass exists to eliminate, and it had a blind spot for
    precisely the sport whose helpers do the fallback.

    This is CLAUDE.md's own warning as a code path: "don't diagnose missing data
    from the local checkout". The repair pass was doing exactly that.

    Re-anchors on the `<sport>_source/...` segment, which every artifact path in
    this repo carries and which is identical under either root. Returns None when
    there is no such segment, since then there is genuinely nothing to ask for.
    """
    try:
        resolved = path.resolve()
    except Exception:
        return None
    try:
        return resolved.relative_to(root).as_posix()
    except Exception:
        pass
    match = _SOURCE_TREE_MARKER.search(resolved.as_posix())
    return match.group(1) if match else None


def _missing_required_artifact_relative_paths(date_str: str) -> list[str]:
    relative_paths: list[str] = []
    try:
        root = _data_root().resolve()
    except Exception:
        return relative_paths
    for path in _required_daily_artifact_paths(date_str):
        try:
            relative = _relative_under_data_root(path, root)
            if not relative:
                continue
            # Presence is judged ON THE RUNTIME DISK, never at whatever path the
            # helper returned -- see _relative_under_data_root. Asking "does the
            # repo have a copy" answers a question nobody asked.
            if (root / relative).is_file():
                continue
        except Exception:
            continue
        # The same allowlist the writer enforces. Asking for something outside
        # it would just be refused, and silently: worth failing here instead.
        if is_hot_artifact_relative_path(relative):
            relative_paths.append(relative)
    return relative_paths


# Sports whose odds_history shard key is the plain ISO date. Deliberately
# excludes nfl/ncaaf: _shard_key_for_row scopes those by season/week, so a
# date-named shard never exists for them and asking would just 404 every
# cycle. Kept as an explicit tuple for the same reason
# _required_daily_artifact_paths is an explicit list -- this runs on the pull
# path every cycle and must not import syndicate.features.intelligence.
_ODDS_HISTORY_DATE_SHARDED_SPORTS: tuple[str, ...] = ("mlb", "nba", "wnba", "nhl", "ncaab", "soccer")

# 1MB. Large enough that a 51MB shard is ~51 reads, small enough that peak
# resident cost of a transfer is a rounding error on a 4GB worker -- the
# entire point of streaming this rather than taking it through export's
# read-whole-file-into-a-dict path.
_STREAM_CHUNK_BYTES = 1024 * 1024


def odds_history_relative_paths_for_date(date_str: str, *, sports: tuple[str, ...] | None = None) -> list[str]:
    """Allowlisted odds_history shard paths the board build needs for a date.

    Only the "artifacts" path, not "tracking": both are allowlisted and both
    hold the same payload (odds_refresh_tracking._sync_odds_history_for_refresh
    writes all three copies), so pulling both would move ~51MB twice for one
    usable file. The reader's own precedence
    (odds_control_plane.odds_history_paths_for_sport) is shared -> artifacts
    -> tracking, and the shared copy lives under reports/odds_control_plane/,
    which is NOT allowlisted and so can never cross services -- on a worker
    that copy simply doesn't exist and the reader falls through to this one.
    """
    shard_key = str(date_str or "").strip()
    if not shard_key:
        return []
    return [
        f"{sport}_source/artifacts/{sport}/odds_history/{shard_key}.json"
        for sport in (sports or _ODDS_HISTORY_DATE_SHARDED_SPORTS)
    ]


def _stream_url(relative_path: str, *, since_epoch: float | None = None) -> str:
    base = _env("SYNDICATE_WEB_PUBLISH_URL")
    if not base:
        return ""
    from urllib.parse import quote

    url = base.rstrip("/") + "/api/ops/artifacts/stream?path=" + quote(relative_path, safe="")
    if since_epoch is not None:
        url += f"&since={since_epoch}"
    return url


def _is_append_only(relative_path: str) -> bool:
    """Families that only ever grow, so a tail fetch is safe (#248).

    Deliberately a tiny explicit list rather than "ends with .jsonl". An
    append-only assumption applied to a file that is rewritten in place would
    silently concatenate two versions into corruption, and the whole point of
    this module is that a wrong transfer is worse than a slow one. `book_quotes`
    is written exclusively by `append_book_quotes`.

    `.jsonl` IS REQUIRED, not decoration (`#331`). The directory test alone also
    matched `book_quotes/<date>.state.json`, which sits in the same directory and
    is the one file here that is REWRITTEN WHOLE on every flush -- it is a dict
    of quote-key -> [line, price, last_seen]. Tail-appending to that produces a
    second JSON document glued onto the first: not a parse error the caller
    handles, but a file `read_quote_last_seen` silently returns `{}` for, which
    turns `seen_age_seconds` into "unknown" for every market on the board.
    Exactly the "looks fixed, reads wrong" failure the 11.9h-stale investigation
    ended on.

    It was latent rather than live -- the repair pass only fetched files missing
    outright, where the offset is 0 and the fetch is whole anyway -- so nothing
    had corrupted yet. `#331` reconciles the state file deliberately, which is
    what would have made it fire.
    """
    text = str(relative_path or "")
    return "/book_quotes/" in text and text.endswith(".jsonl")


def pull_streamed_artifact(relative_path: str, *, timeout_seconds: int = 120) -> tuple[bool, int]:
    """Stream ONE allowlisted artifact to local disk. Returns (ok, written).

    Never raises, same contract as the rest of this module. `ok` is False only
    on a genuine failure -- a 304 (this worker's copy is already current) is a
    success that writes nothing, which is the normal steady state.
    """
    normalized = str(relative_path or "").strip().replace("\\", "/")
    if not normalized or not is_hot_artifact_relative_path(normalized):
        return False, 0
    if shared_disk_fleet():
        return True, 0  # already current: the same disk (see `shared_disk_fleet`)
    token = _admin_token()
    if not token or not _env("SYNDICATE_WEB_PUBLISH_URL"):
        return False, 0

    target_path = _data_root() / Path(normalized)
    local_mtime: float | None = None
    local_size = 0
    try:
        if target_path.is_file():
            stat = target_path.stat()
            local_mtime = stat.st_mtime
            local_size = int(stat.st_size)
    except Exception:
        local_mtime = None
        local_size = 0

    headers = {"Authorization": f"Bearer {token}"}
    # APPEND-ONLY FAMILIES WITH A LOCAL COPY ARE SYNCED BY OFFSET, never by a
    # blind tail append.  [2026-09-15, lane book-quotes-splice-repair, P2]
    #
    # #248 fetched them by `Range: bytes=<local size>-` (a whole re-stream of a
    # ~100MB shard had put refresh-worker into #241's restart loop), and
    # 2026-09-13 dropped `since=` from that tail. Both assumed the local file is
    # a byte prefix of web's. On refresh-worker it is not: this worker ALSO
    # appends its own venue rows to the same shard, so a tail after a local
    # append started mid-line and spliced a headless fragment in -- 29 in web's
    # mlb 09-03, 190 in soccer 09-13 -- and the whole-file publish carried each
    # one back to web. `_pull_append_only_synced` tracks how much of the local
    # file is web's and verifies an overlap before writing anything.
    if local_size > 0 and _is_append_only(normalized):
        return _pull_append_only_synced(normalized, target_path, headers, timeout_seconds)
    url = _stream_url(normalized, since_epoch=local_mtime)
    if not url:
        return False, 0
    request_obj = urllib_request.Request(url, method="GET", headers=headers)

    temp_path: Path | None = None
    try:
        with urllib_request.urlopen(request_obj, timeout=timeout_seconds) as response:
            remote_mtime_raw = response.headers.get("X-Artifact-Mtime")
            target_path.parent.mkdir(parents=True, exist_ok=True)
            # uuid4-suffixed for the same concurrency reason the bulk pull's
            # temp names are (see _pull_hot_artifacts_request).
            temp_path = target_path.parent / f"{target_path.name}.{os.getpid()}.{uuid.uuid4().hex}.stream.tmp"
            total = _stream_response_to(response, temp_path)
        os.replace(temp_path, target_path)
        temp_path = None
        if _is_append_only(normalized):
            # A whole copy of web's file: every byte of it is web's.
            _write_webpos(target_path, total)
        # Stamp the copy with web's mtime, not now(): the next cycle sends
        # this back as since=, and a local mtime later than the source would
        # make an updated shard look already-current forever.
        if remote_mtime_raw:
            try:
                remote_mtime = float(remote_mtime_raw)
                os.utime(target_path, (remote_mtime, remote_mtime))
            except Exception:
                pass
        print(f"[artifact_publisher] STREAM_PULL_OK path={normalized} bytes={total}", flush=True)
        return True, 1
    except urllib_error.HTTPError as exc:
        if exc.code == 304:
            # Already current. The steady state, and the reason this is cheap
            # enough to call every cycle.
            return True, 0
        if exc.code == 404:
            # Web doesn't have it either (no refresh has written this date's
            # shard yet). Not an error worth failing the caller over, but say
            # so rather than letting the board look merely quiet.
            print(f"[artifact_publisher] STREAM_PULL_ABSENT path={normalized}", flush=True)
            return False, 0
        print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} status={exc.code}", flush=True)
        return False, 0
    except (urllib_error.URLError, TimeoutError, OSError) as exc:
        print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} error={exc}", flush=True)
        return False, 0
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        print(f"[artifact_publisher] STREAM_PULL_UNEXPECTED_ERROR path={normalized} error={exc}", flush=True)
        return False, 0
    finally:
        try:
            if temp_path is not None and temp_path.exists():
                temp_path.unlink()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# APPEND-ONLY SYNC  [2026-09-15, lane book-quotes-splice-repair, P2]
# ---------------------------------------------------------------------------
#
# `.<shard>.webpos` beside the shard records how many LEADING bytes of the local
# file are web's bytes. Everything after it is rows this service appended itself
# that web may not have merged yet.
#
#   * TAIL (the normal case): ask web for `bytes=<webpos - overlap>-`, check the
#     overlap is byte-identical to our own bytes there, and only then -- under
#     the lock `append_book_quotes` also takes -- cut the file at `webpos`,
#     write web's new bytes, and re-append our local rows web's tail does not
#     already contain. Cheap: the transfer is the new tail plus 4KB.
#   * WHOLE (overlap mismatch, 416, or a non-206 answer): one full pull, plus our
#     local rows web lacks. Fragments on our side are dropped (not JSON objects);
#     web's bytes are kept exactly, so the next cycle's overlap matches again.

_SYNC_OVERLAP_BYTES = 4096


def _webpos_path(target_path: Path) -> Path:
    return target_path.with_name(f".{target_path.name}.webpos")


def _read_webpos(target_path: Path) -> int | None:
    try:
        return int(_webpos_path(target_path).read_text(encoding="utf-8").strip())
    except Exception:
        return None


def _write_webpos(target_path: Path, value: int) -> None:
    try:
        sidecar = _webpos_path(target_path)
        temp = sidecar.with_name(f"{sidecar.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp")
        temp.write_text(str(int(value)), encoding="utf-8")
        os.replace(temp, sidecar)
    except Exception:
        pass


def _stream_response_to(response: Any, path: Path) -> int:
    total = 0
    with open(path, "wb") as handle:
        while True:
            chunk = response.read(_STREAM_CHUNK_BYTES)
            if not chunk:
                break
            handle.write(chunk)
            total += len(chunk)
    return total


def _line_digest(line: bytes) -> bytes:
    return hashlib.blake2b(line, digest_size=16).digest()


def _is_json_object_line(line: bytes) -> bool:
    try:
        return isinstance(json.loads(line), dict)
    except Exception:
        return False


def _ends_with_newline(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            handle.seek(-1, os.SEEK_END)
            return handle.read(1) == b"\n"
    except OSError:
        return True


def _pending_path(target_path: Path) -> Path:
    return target_path.with_name(f".{target_path.name}.pending")


def _read_pending_rows(target_path: Path) -> list[bytes]:
    """Local-only rows parked by a sync that cut the shard and then failed."""
    try:
        data = _pending_path(target_path).read_bytes()
    except OSError:
        return []
    return [line for line in (raw.rstrip(b"\r") for raw in data.split(b"\n")) if line]


def _write_pending_rows(target_path: Path, rows: list[bytes]) -> None:
    """RAISES on failure, deliberately: the caller must not cut the shard
    without these rows safe somewhere else first."""
    pending = _pending_path(target_path)
    temp = pending.with_name(f"{pending.name}.{os.getpid()}.tmp")
    with open(temp, "wb") as out:
        for line in rows:
            out.write(line + b"\n")
    os.replace(temp, pending)


def _clear_pending(target_path: Path) -> None:
    try:
        _pending_path(target_path).unlink(missing_ok=True)
    except OSError:
        pass


def _pull_append_only_synced(
    normalized: str, target_path: Path, headers: dict[str, str], timeout_seconds: int
) -> tuple[bool, int]:
    try:
        size = int(target_path.stat().st_size)
    except OSError:
        size = 0
    webpos = _read_webpos(target_path)
    if webpos is None or webpos <= 0 or webpos > size:
        # No record yet (the first sync after this shipped) or the file shrank:
        # assume all of it is web's. If that is wrong the overlap says so.
        webpos = size
    start = max(0, webpos - _SYNC_OVERLAP_BYTES)
    try:
        with open(target_path, "rb") as handle:
            handle.seek(start)
            overlap = handle.read(webpos - start)
    except OSError as exc:
        print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} error={exc}", flush=True)
        return False, 0
    url = _stream_url(normalized, since_epoch=None)
    if not url:
        return False, 0
    tail_headers = dict(headers)
    tail_headers["Range"] = f"bytes={start}-"
    temp = target_path.parent / f"{target_path.name}.{os.getpid()}.{uuid.uuid4().hex}.tail.tmp"
    reason = ""
    try:
        try:
            request_obj = urllib_request.Request(url, method="GET", headers=tail_headers)
            with urllib_request.urlopen(request_obj, timeout=timeout_seconds) as response:
                status = getattr(response, "status", None)
                received = _stream_response_to(response, temp)
        except urllib_error.HTTPError as exc:
            if exc.code == 404:
                print(f"[artifact_publisher] STREAM_PULL_ABSENT path={normalized}", flush=True)
                return False, 0
            if exc.code != 416:
                print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} status={exc.code}", flush=True)
                return False, 0
            status, received = 416, 0
        if status == 206:
            with open(temp, "rb") as handle:
                head = handle.read(len(overlap))
            if head == overlap:
                new_bytes = received - len(overlap)
                if new_bytes <= 0:
                    return True, 0
                return _apply_synced_tail(normalized, target_path, temp, len(overlap), webpos, new_bytes)
            reason = "overlap_mismatch"
        else:
            reason = f"status_{status}"
    except (urllib_error.URLError, TimeoutError, OSError) as exc:
        print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} error={exc}", flush=True)
        return False, 0
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        print(f"[artifact_publisher] STREAM_PULL_UNEXPECTED_ERROR path={normalized} error={exc}", flush=True)
        return False, 0
    finally:
        try:
            temp.unlink(missing_ok=True)
        except Exception:
            pass
    return _resync_append_only_whole(
        normalized, target_path, headers, timeout_seconds, reason, local_size=size, webpos=webpos
    )


def _apply_synced_tail(
    normalized: str, target_path: Path, temp: Path, skip: int, webpos: int, new_bytes: int
) -> tuple[bool, int]:
    from syndicate.features.shared.odds_book_quotes import shard_append_lock

    try:
        web_digests: set[bytes] = set()
        with open(temp, "rb") as handle:
            handle.seek(skip)
            for raw in handle:
                line = raw.rstrip(b"\r\n")
                if line:
                    web_digests.add(_line_digest(line))
        merged = dropped_bad = 0
        keep: list[bytes] = []
        with shard_append_lock(target_path):
            with open(target_path, "r+b") as handle:
                handle.seek(webpos)
                candidates = handle.read().split(b"\n") + _read_pending_rows(target_path)
                kept_digests: set[bytes] = set()
                for raw in candidates:
                    line = raw.rstrip(b"\r")
                    if not line:
                        continue
                    digest = _line_digest(line)
                    if digest in web_digests:
                        merged += 1
                        continue
                    if digest in kept_digests:
                        continue
                    if not _is_json_object_line(line):
                        dropped_bad += 1
                        continue
                    kept_digests.add(digest)
                    keep.append(line)
                # Local-only rows exist nowhere else once the cut below runs. Park
                # them in a sidecar FIRST, so a write that fails after the cut
                # (ENOSPC, a kill) leaves them for the next sync instead of losing
                # them. A sidecar that cannot be written aborts here, before any
                # byte of the shard is cut. [lane book-quotes-splice-repair]
                if keep:
                    _write_pending_rows(target_path, keep)
                handle.seek(webpos)
                handle.truncate()
                with open(temp, "rb") as source:
                    source.seek(skip)
                    while True:
                        chunk = source.read(_STREAM_CHUNK_BYTES)
                        if not chunk:
                            break
                        handle.write(chunk)
                if keep:
                    handle.flush()
                    handle.seek(-1, os.SEEK_END)
                    if handle.read(1) != b"\n":
                        handle.write(b"\n")
                    for line in keep:
                        handle.write(line + b"\n")
            _write_webpos(target_path, webpos + new_bytes)
            _clear_pending(target_path)
    except Exception as exc:
        print(f"[artifact_publisher] STREAM_TAIL_SYNC_FAILED path={normalized} error={type(exc).__name__}: {exc}", flush=True)
        return False, 0
    print(
        f"[artifact_publisher] STREAM_TAIL_SYNC_OK path={normalized} from_offset={webpos} web_bytes={new_bytes}"
        f" local_rows_kept={len(keep)} local_rows_now_on_web={merged} local_bad_dropped={dropped_bad}",
        flush=True,
    )
    return True, 1


def _resync_append_only_whole(
    normalized: str,
    target_path: Path,
    headers: dict[str, str],
    timeout_seconds: int,
    reason: str,
    *,
    local_size: int,
    webpos: int,
) -> tuple[bool, int]:
    from syndicate.features.shared.odds_book_quotes import shard_append_lock

    url = _stream_url(normalized, since_epoch=None)
    if not url:
        return False, 0
    temp = target_path.parent / f"{target_path.name}.{os.getpid()}.{uuid.uuid4().hex}.whole.tmp"
    try:
        try:
            request_obj = urllib_request.Request(url, method="GET", headers=dict(headers))
            with urllib_request.urlopen(request_obj, timeout=timeout_seconds) as response:
                total = _stream_response_to(response, temp)
        except urllib_error.HTTPError as exc:
            if exc.code == 404:
                print(f"[artifact_publisher] STREAM_PULL_ABSENT path={normalized}", flush=True)
            else:
                print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} status={exc.code}", flush=True)
            return False, 0
        web_digests: set[bytes] = set()
        with open(temp, "rb") as handle:
            for raw in handle:
                line = raw.rstrip(b"\r\n")
                if line:
                    web_digests.add(_line_digest(line))
        dropped_bad = 0
        keep: list[bytes] = []
        with shard_append_lock(target_path):
            if target_path.is_file():
                with open(target_path, "rb") as handle:
                    for raw in handle:
                        line = raw.rstrip(b"\r\n")
                        if not line:
                            continue
                        digest = _line_digest(line)
                        if digest in web_digests:
                            continue
                        if not _is_json_object_line(line):
                            dropped_bad += 1
                            continue
                        web_digests.add(digest)
                        keep.append(line)
            for line in _read_pending_rows(target_path):
                digest = _line_digest(line)
                if digest in web_digests or not _is_json_object_line(line):
                    continue
                web_digests.add(digest)
                keep.append(line)
            if keep:
                needs_newline = bool(total) and not _ends_with_newline(temp)
                with open(temp, "ab") as out:
                    if needs_newline:
                        out.write(b"\n")
                    for line in keep:
                        out.write(line + b"\n")
            os.replace(temp, target_path)
            _write_webpos(target_path, total)
            _clear_pending(target_path)
    except (urllib_error.URLError, TimeoutError, OSError) as exc:
        print(f"[artifact_publisher] STREAM_PULL_FAILED path={normalized} error={exc}", flush=True)
        return False, 0
    except Exception as exc:  # pragma: no cover - defensive, must never raise
        print(f"[artifact_publisher] STREAM_PULL_UNEXPECTED_ERROR path={normalized} error={exc}", flush=True)
        return False, 0
    finally:
        try:
            temp.unlink(missing_ok=True)
        except Exception:
            pass
    print(
        f"[artifact_publisher] STREAM_SYNC_WHOLE path={normalized} reason={reason} local_size={local_size}"
        f" webpos={webpos} web_bytes={total} local_rows_kept={len(keep)} local_bad_dropped={dropped_bad}",
        flush=True,
    )
    return True, 1


# Season-scoped sim inputs. **These are the files `pull_hot_artifacts` cannot
# reach**, and its own docstring says so: it scopes every request to
# `*<date>*`, and "a handful of non-dated files ... are out of scope for this
# per-cycle pull and would need a separate, infrequent full sync." This is that
# sync.
#
# Measured 2026-08-18: every input the MLB sim engine consumes is season-scoped,
# not date-scoped -- arsenal, quality, batted-ball, pitch-splits and the
# conditional pitch mix are all `*_<season>.json`. So the per-cycle pull, which
# is the ONLY web -> worker direction that exists, matched none of them. The
# artifacts were built, allowlisted, published, and unreachable by the process
# that needs them. Publishing is not delivery.
#
# `refresh-worker` runs no HTTP server, so a push cannot reach it -- pulling is
# the only option, and it has to be asked for explicitly.
# LEADING `*` IS LOAD-BEARING -- do not "tidy" it away. `#440`.
#
# The export endpoint matches with `fnmatch(relative_path, pattern)`
# (`ops.py:1349`), and `relative_path` is the FULL path, e.g.
# `mlb_source/source_artifacts/data/arsenal/arsenal_2026.json`. fnmatch anchors
# at both ends, so the bare filename form matches NOTHING:
#
#     fnmatch(".../arsenal/arsenal_2026.json", "arsenal_*.json")  -> False
#     fnmatch(".../arsenal/arsenal_2026.json", "*arsenal_*.json") -> True
#
# MEASURED 2026-08-20: with the bare form, all five requests returned zero
# files, `pull_season_artifacts()` returned 0, and EVERY season-scoped sim input
# was absent from the refresh-worker's disk -- `sim_input_report.season_artifacts`
# read `exists=False` for all five. Downstream that read as
# `pitch_type_whiff_mult` / `conditional_arsenal` / `statcast_splits_*` sitting
# at 0.0% while the artifacts were built, allowlisted, published, schema-valid
# on web, and their consumers provably reached. Four hypotheses died before the
# probe made the disk readable.
#
# It was invisible because this function's `SEASON_PULL pattern=... written=0`
# line prints to the sim job's stdout, which is redirected to a disk file that
# Render's log API cannot serve (control: `[artifact_publisher]` lines reach the
# collector, `[mlb_sim_job]` lines return zero hits).
_SEASON_ARTIFACT_PATTERNS: tuple[str, ...] = (
    # WEEK-KEYED PROP PROJECTIONS, ALL SPORTS. `pull_hot_artifacts` scopes its
    # request to `?pattern=*<date>*`, so a file keyed by SEASON+WEEK rather than
    # by date can never match it -- that function's own docstring says non-dated
    # files are out of scope. Measured 2026-09-29: the wk4 NFL prop artifact was
    # published to web at 16:53Z and refresh-worker was still serving the wk3
    # file hours later, because NOTHING on the worker ever asked for it. The
    # board's fallback to wk3 was correct given a disk that could not have wk4;
    # the daily autorun's `SEASON_PROJECTION_ARTIFACT_MISSING` was truthful and
    # permanent; and the autorun that would "fix" it cannot succeed either,
    # because the pbp it needs is not allowlisted. Three mechanisms each doing
    # their job, combining into a file with no route.
    "*_prop_projections_*.json",
    "*arsenal_*.json",
    "*quality_*.json",
    "*batted_ball_*.json",
    "*pitch_splits_*.json",
    "*conditional_mix_*.json",
)


_LAST_SEASON_PULL_EPOCH: list[float] = []
_SEASON_PULL_MIN_INTERVAL_SECONDS = 1800.0


def _pull_season_artifacts_if_due(*, timeout_seconds: int = 60) -> int:
    """`pull_season_artifacts` at most every 30 min, for the hot sweep to call.

    WHY THROTTLED AND NOT JUST CALLED. `pull_hot_artifacts` ticks every ~30s, and
    `pull_season_artifacts`'s own docstring says to call it "BEFORE a roster
    build, not on a per-cycle schedule" -- the reason the hot pull is date-scoped
    at all is that unfiltered pulls hit Render's proxy timeout. This keeps the
    week-keyed families arriving without paying that cost 120 times an hour:
    each pattern is one narrow request, and an unchanged file writes nothing.

    WHY FROM THE HOT SWEEP AT ALL. Because no other caller exists on
    refresh-worker -- `pull_season_artifacts` is reached only from
    `publish_mlb_season_artifacts` and `run_mlb_daily_sim_job`, both MLB-only. A
    week-keyed artifact for any other sport therefore had no route onto the
    machine that BUILDS the board.
    """
    now = time.time()
    if _LAST_SEASON_PULL_EPOCH and (now - _LAST_SEASON_PULL_EPOCH[-1]) < _SEASON_PULL_MIN_INTERVAL_SECONDS:
        return 0
    _LAST_SEASON_PULL_EPOCH.append(now)
    del _LAST_SEASON_PULL_EPOCH[:-1]
    try:
        return pull_season_artifacts(timeout_seconds=timeout_seconds)
    except Exception as exc:  # a pull must never break the sweep that carries it
        print(f"[artifact_publisher] SEASON_PULL_FROM_SWEEP_FAILED error={exc}", flush=True)
        return 0


def pull_season_artifacts(*, timeout_seconds: int = 60) -> int:
    """Pull the non-dated, season-scoped sim inputs onto this process's disk.

    Call this BEFORE a roster build, not on a per-cycle schedule: these files
    change a few times a season, and the reason `pull_hot_artifacts` is date
    scoped in the first place is that unfiltered pulls hit Render's proxy
    timeout once enough artifacts accumulated. One narrow request per pattern
    keeps each response small.

    Never raises. Returns the number of files written. **A return of 0 is not
    proof of success** -- it is equally consistent with "already current" and
    with "nothing matched"; the caller that needs certainty should check the
    file on disk, which is what `sim_input_checklist.py` does.
    """
    if shared_disk_fleet():
        return 0  # one disk: nothing to pull (see `shared_disk_fleet`)
    token = _admin_token()
    if not _publish_url() and not _env("SYNDICATE_WEB_PUBLISH_URL"):
        print("[artifact_publisher] SEASON_PULL_SKIP_NOT_CONFIGURED", flush=True)
        return 0
    if not token:
        print("[artifact_publisher] SEASON_PULL_SKIP_NO_TOKEN", flush=True)
        return 0
    written = 0
    for pattern in _SEASON_ARTIFACT_PATTERNS:
        try:
            # no `since_epoch`: these are infrequent and a watermark that
            # skipped one would leave the engine silently on a stale input
            ok, n = _pull_hot_artifacts_request(
                _export_url(pattern), token, timeout_seconds=timeout_seconds
            )
            written += int(n or 0)
            print(f"[artifact_publisher] SEASON_PULL pattern={pattern} ok={ok} written={n}", flush=True)
        except Exception as exc:
            print(f"[artifact_publisher] SEASON_PULL_FAILED pattern={pattern} "
                  f"error={type(exc).__name__}", flush=True)
    return written


def pull_odds_history_artifacts(
    *, date_str: str, sports: tuple[str, ...] | None = None, timeout_seconds: int = 120
) -> int:
    """Pull every date-sharded odds_history artifact for a date. Returns files written.

    Separate from pull_hot_artifacts on purpose: these are the files that do
    not fit its bulk transport (see api_ops_artifacts_stream's comment), and
    keeping them out of that call leaves its watermark semantics untouched.
    """
    written = 0
    for relative_path in odds_history_relative_paths_for_date(date_str, sports=sports):
        _, files = pull_streamed_artifact(relative_path, timeout_seconds=timeout_seconds)
        written += files
    return written


def _date_glob_patterns(date_str: str) -> list[str]:
    parts = str(date_str or "").strip().split("-")
    if len(parts) == 3 and all(parts):
        joined = "-".join(parts)
        return [f"*{joined}*", f"*{'_'.join(parts)}*"]
    return [f"*{date_str}*"]

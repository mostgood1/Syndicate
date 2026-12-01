# Findings 2026-11-30 — the NHL pages call the NHL API inside web requests (todo #881)

Lane `nhl-web-api-offload` (area nhl, owner lane `nhl-owner`), session db579b68. User, 2026-11-30 ~11:50 AM CST:
"Yes, start it", answering "Start moving the NHL pages' web-request NHL API calls into a worker-written file?".

## 1. Measurement (read-only, fleet, 2026-11-30 17:5xZ)

Three web paths fetch `api-web.nhle.com` inside the request, for today's date only:

| path | code (before) | call |
|---|---|---|
| `/nhl/api/scoreboard` (the cards page polls it) | `blueprints/nhl.py:61` `_load_scoreboard_rows` | `NhlWebClient().scoreboard_day` -> `/v1/schedule/<date>` |
| live lens page + `/nhl/api/live-lens` | `nhl/live_lens.py:76` `_load_scoreboard_index` | the same |
| `/nhl/api/live-lens`, per game | `nhl/live_lens.py:316-319` `_live_game_payload` -> `_official_boxscore_payload` | `/gamecenter/<id>/boxscore` |

`NhlWebClient._get` sleeps 1/3 s before every call (`rate_limit_per_sec=3.0`, `local_nhl_odds.py:297`). The
boxscore call passes the cards' ROW COUNTER as the id (`/gamecenter/1/boxscore`; the API's live games keep the
counter, #877 findings section 6), so it has never returned data. It costs one sleep and one failed request
per game per poll.

Web log `~/syndicate-prod/logs/web.log`, 2026-11-25 19:09Z .. 11-30 17:52Z (gunicorn access lines carry the
request time):

| route | n | p50 | p90 | max |
|---|---|---|---|---|
| `/nhl/api/scoreboard` | 39 | 573 ms | 1,490 ms | 2,482 ms |
| `/nhl/api/live-lens` | 40 | 1,643 ms | 2,639 ms | 5,329 ms |
| `/nhl/api/live-lens`, today-dated (11-29, 2-game slate) | 39 | mean 2,005 ms | | |
| `/nhl/api/live-lens`, past-dated (11-26) | 1 | 108 ms | | |

The cost per call grows with the slate: on a 10-game night one live-lens poll is 1 schedule call plus 10 boxscore
calls, at least ~3.7 s of sleeps alone, holding a web thread (2 workers x 4 threads).

DEMAND IS SMALL. There were 85 such requests in 5 days; 80 were one session's measurement on 11-29 (the cards page
open, polling about once a minute). `web.log.1` (10-30..11-25) has 2. So the case for the fix is the rule
(web does no fetching, CLAUDE.md "Web vs. worker split"), not load. It is also not linked to #880's
`WORKER TIMEOUT` kills: a thread blocked on a socket releases the GIL, so it cannot stall the heartbeat.

## 2. What already exists on the worker side

- The live-odds-worker's live-lens loop runs the NHL tick (`live_resim.build_live_lens_snapshot`) about every 60 s
  (`[live_lens_loop] TICK_COMPLETE ... nextIntervalSeconds=60`), all day. Each tick fetches `/v1/score/<date>`
  (`fetch_score_rows`, `live_resim.py:1069`), which carries state, score, period and the live CLOCK.
  `/v1/schedule` returns `clock: null` on live games (that function's docstring, 7 of 7 on 2026-09-22; again
  in section 4).
- The sweep's `scoreboard.csv` (`local_nhl_odds.write_scoreboard_snapshot`, run by `refresh_nhl_oddsapi.py` in
  each live sweep). The live sweep's median gap was 335 s on 11-17 (`findings_2026-11-17_nhl_inplay_props_drop.md`),
  and the last write of a date is ~05:3x-05:5xZ, after which a late game can freeze (#877 section 7).
- `/v1/score`'s `name.default` is the SHORT name ('Wild'); the board and the CSV spell 'Minnesota Wild'. The tick
  already resolves that through the slate features (`_published_team_names`, `live_resim.py:539`).

## 3. The fix (on main, both switches default off, absent = today)

- NEW `syndicate/features/nhl/web_scoreboard.py`: the switches, the file `live/nhl_scoreboard.json` (via
  `refresh_state_store.write_json_file`, i.e. the fleet's keyvalue store; `{"date","generatedAt","source","rows"}`),
  the converter (a `/v1/score` game -> a `scoreboard_day` row, the same 11 keys in the same order), the reader
  (`read_web_scoreboard`: this date, at most `FRESH_SECONDS` = 300 s old) and `load_disk_scoreboard_rows`. That
  last one returns the tick's rows, with `home`/`away`/tri-codes taken from the CSV by `gamePk` when the CSV has
  the game. Otherwise it returns the CSV, exactly what today's code reads when its fetch fails, and for any past date.
- `SYNDICATE_NHL_WEB_SCOREBOARD_WRITE` (live-odds-worker): `live_resim._write_web_scoreboard`, called once in
  `build_live_lens_snapshot` after the slate features load and before any sim. It runs on the production path
  only (no injected `score_rows`) and never after a failed fetch (the last good file stays and ages out). It
  NEVER RAISES: a failure is one `WEB_SCOREBOARD_WRITE_FAILED` line. `WEB_SCOREBOARD_WRITTEN date= rows= live=`
  prints only when that triple changes. The write makes no API call; the rows are the ones the tick already fetched.
- `SYNDICATE_NHL_WEB_DISK_ONLY` (web): `_load_scoreboard_rows` and `_load_scoreboard_index` call
  `load_disk_scoreboard_rows` instead of `NhlWebClient`; `_live_game_payload` skips the boxscore call.
- NOT a betting change. Web is display-only. Only the NHL blueprint imports `nhl/live_lens.py`
  (`git grep`, 11-30). The tick publishes exactly the same snapshot with the switch on: test
  `test_tick_snapshot_is_the_same_with_the_switch_on`.

## 4. Evidence

- Tests: `tests/test_nhl_web_scoreboard.py`, 25 new. They cover off == today (the fetch happens), on == no
  `NhlWebClient` construction, a past date the same either way, reachability on the route, the lens and the
  tick, the stale/other-date/absent fallbacks, a failing write and a failed fetch. The converter's keys are
  read off the real `scoreboard_day`. 247 of 247 pass across `test_nhl_live*`, `test_nhl_cards*` and the new
  file, and 47 of 47 across the live-lens loop tests. `scripts/nhl_live_resim_input_checklist.py` reads the
  same as before (UNMEASURED in a worktree, no data).
- Fleet replay, 18:11:54Z, read-only (`C:\tmp\w885_nhl_webcalls\replay_881.py`). It ran from this worktree with
  a temp data root and the filesystem backend, every keyvalue/redis env dropped, and one public `/v1/score` GET.
  On 11-30 (6 games, OTT @ NSH LIVE in P1) the tick's own hook wrote 6 rows
  (`WEB_SCOREBOARD_WRITTEN date=2026-11-30 rows=6 live=1`):
  - the worker's own names equal the CSV's for 6 of 6 (slate features = scoreboard spelling);
  - the disk-only reader gave 6 rows, states FUT + LIVE;
  - the live lens's join index has the same 18 keys as the CSV-only index;
  - `NhlWebClient` was constructed 0 times.
- Same-instant A/B, 18:12:12Z (`ab_881.py`, two public GETs back to back). OTT @ NSH: `/v1/schedule` (today's
  fetch) LIVE P1 0-0 with clock `None`; `/v1/score` (the tick) LIVE P1 0-0 with clock `19:10`. On the 5 FUT
  games, `/v1/schedule` says `period` 1 and `/v1/score` says `None`. The fetches took 0.418 s and 0.099 s.

## 5. What changes on the page with both switches on (today's date only)

1. Live games gain their clock (`/v1/schedule` gives none).
2. A not-started game's `period` reads `None` instead of 1.
3. The state is at most one tick old (~60 s; past 300 s the reader falls back to the CSV) instead of fetched
   per request.
4. The live lens makes no boxscore call. Nothing is lost: that call never returned data (section 1).
5. `/nhl/api/scoreboard` and the live lens answer at the past-date speed.

## 6. Load and pre-registered prediction

Two lines at a drained full down/up (env is built only at `up`), on a fleet checkout that contains the code:
`LIVE_ODDS_WORKER__SYNDICATE_NHL_WEB_SCOREBOARD_WRITE=on` and `WEB__SYNDICATE_NHL_WEB_DISK_ONLY=on`.
Not a betting change, so not window-bound. The user's yes is required (lane `nhl-web-api-offload`). The env
kit and the after-load check are named in that lane's STATUS once the code commit's SHA is on main.

Predicted, written before any load:
- P1: `[nhl_live_resim] WEB_SCOREBOARD_WRITTEN date=<today CST> rows=<the CSV's row count>` in
  `live-odds-worker.log` within 2 min of the up. 0 `WEB_SCOREBOARD_WRITE_FAILED` lines that day.
- P2: through the NHL evening, every read of the worker file finds `generatedAt` within 120 s.
- P3: today-dated `/nhl/api/scoreboard` and `/nhl/api/live-lens` p50 at most 300 ms in the web log (before: 573 ms
  and a 2,005 ms mean). This needs a request population; the after-load check makes its own reads.
- P4: during a live game, `/nhl/api/scoreboard?date=<today>` gives that game a non-null `clock` and the worker
  file's `gameState`.
- P5: the NHL live-lens snapshot the board reads is unchanged (the tick test pins it). The NHL tick's
  `elapsedSeconds` does not move beyond its own spread; the write is one small JSON set.

FALSIFIED if any of P1-P4 fails on the first NHL evening after the load. P5 failing is a DEFECT that is
reverted at once (`restore` in the kit).

## 7. Not in this change (named so they are not lost)

- The cards page (`nhl/cards.py _apply_scoreboard_state`, #877) still reads only the CSV, so its Live/Final
  state lags by the sweep gap. It could read `load_disk_scoreboard_rows` under #877's switch. Separate change;
  `cards.py` sections are held by `surface-consistency-oversight` and `nhl-cards-game-state`.
- The live lens's official per-player lens (`_live_game_payload`'s `lens` block) has never had data. The tick
  already reads each live game's box (`_attach_live_player_stats`, lane `live-player-exit-gate`'s section). Feeding
  the page from that would need that lane's section.
- Lead, not this lane: `/nhl/api/cards` p50 1,592 ms, p90 12,923 ms, max 20,567 ms (n 27, same window). It makes
  no NHL API call, so the time is spent elsewhere.

## 8. Result: the first NHL evening after the load (2026-11-30; read 00:07-00:22Z 12-01) -- MET

Loaded 20:48:24Z (deploys.md "2026-11-30 20:48:24Z"); the reading is deploys.md "2026-12-01 00:25Z".

| prediction | reading | verdict |
|---|---|---|
| P1 | `WEB_SCOREBOARD_WRITTEN date=2026-11-30 rows=6` 45 s after the up; 0 WRITE_FAILED all evening | MET |
| P2 | 12 reads 20 s apart 00:18-00:22Z: `generatedAt` age max 87.4 s, 0 over 120 s; rewritten every 85-92 s | MET |
| P3 | web.log after the up: scoreboard p50 42 ms (n 13), live lens p50 33 ms (n 7). Every request is a probe | MET (probe population only) |
| P4 | `after_up_881.py` MET at 00:07Z (1 live) and 00:11Z (2 live); the clock moves between reads 75 s apart | MET |
| P5 | tick spacing p50 93.2 s before the load (afternoon, 1 live game) vs 85.1 s after (2 live); 11-28/11-29 81.1/103.9 s | MET (spacing proxy) |

- The P2 sampler needs the fleet venv (`~/.venvs/syndicate/bin/python`). Ubuntu's system `python3` has no
  `redis`, and `read_json_file` returns None for a failed read as for an absent key. `read_json_file_result`'s
  flag tells the two apart.
- `WEB_SCOREBOARD_WRITTEN` prints only when the rows' signature changes (3 lines by 00:11Z), so a count of those
  lines is not a write count. The payload's `generatedAt` is.
- The worker's scoreboard payload carries the tick's start time; the live-lens snapshot with the same
  `generatedAt` lands about `elapsedSeconds` later (seen at 00:19:19Z: scoreboard 18:19:12, lens still 18:17:47).

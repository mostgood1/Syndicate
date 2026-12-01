# NHL cards: final and live games read "Scheduled", and the page's puck drop is a day early (todo #877)

Lane `nhl-cards-game-state` (area nhl, owner lane `nhl-owner`), session db579b68, 2026-11-29.
Lead from lane `surface-consistency-oversight`, 11-29: "`/nhl/api/cards?date=2026-11-29` served
`status: "Scheduled"` at 22:36Z for Wild @ Blackhawks and Canucks @ Bruins while Layer 1 had them `final` and
`live`" (evidence `C:\tmp\scc_oversight_d5aa\nhl_bias_861.py 2026-11-29`).

## 1. What was measured (read-only on the fleet, 2026-11-29)

| when (Z) | reader | MIN @ CHI | VAN @ BOS |
|---|---|---|---|
| 23:05:42 | `/nhl/api/cards` `status` | Scheduled | Scheduled |
| 23:05:42 | `/api/board/layer1` `state` | final | live |
| 23:10:53 | snapshot `odds/games/date=2026-11-29/scoreboard.csv` (written 22:54:17Z) | `OFF` 3-2, P3 | `LIVE` 2-0, P1 |
| 23:11:57 | `/nhl/cards` page in a browser, after its client JS | FINAL; "PUCK DROP 11/28, 6:00 PM CST"; a "FUT" badge | LIVE 2nd; "PUCK DROP 11/28, 6:00 PM CST"; a "FUT" badge |
| (bundle) | `/nhl/api/cards/bundle` prediction rows | `gamePk` 2026020428, `game_state` FUT, `start_time_utc` "2026-11-29" | `gamePk` 2026020429, FUT, "2026-11-29" |

The real starts were 2026-11-29T19:00:00Z and T22:00:00Z (snapshot `gameDate`). So the page's status badges were
right (its client overlay reads `/nhl/api/scoreboard`), but its puck drop and its FUT badge were wrong, and the API
JSON was wrong on state.

## 2. The cause (file:line on main before the fix)

There is one artifact and two readers, and neither reads it correctly.

- **The artifact.** `syndicate/local_nhl_odds.py:352` `write_scoreboard_snapshot` (called from
  `scripts/refresh_nhl_oddsapi.py:129` on each NHL odds sweep) writes `odds/games/date=<d>/scoreboard.csv`. Its
  columns are `gamePk, gameDate, home, away, home_abbr, away_abbr, home_goals, away_goals, gameState, period, clock,
  ...`.
- **(a) The page's bundle** (`/nhl/api/cards/bundle`, `blueprints/nhl.py:289` -> `cards.py`
  `build_source_bundle_payload` -> `_prediction_bundle_rows`).
  - It joins that row by team names. The join MATCHES: the real `gamePk` lands (`cards.py:578-579`).
  - It reads `schedule_row["scheduled_start_utc"]` (`cards.py:571-573`) and `schedule_row["game_state"]` (`cards.py:576-577`), which the
    snapshot never has. So `game_state` keeps the `setdefault` "FUT" (`cards.py:565`), and the start keeps the
    predictions row's bare `date`.
  - The page JS `startTimeMs` (`templates/nhl/cards_source.html:2888`) parses "2026-11-29" as UTC midnight, which
    is 6:00 PM CST on 11-28.
- **(b) The API cards** (`/nhl/api/cards` -> `build_cards_page_context` -> `_games_from_artifact`, `cards.py:473`).
  - Each game is built from the predictions row alone (`_game_from_row`, `cards.py:302`), with
    `in_progress=False, final=False` hard-wired (`cards.py:322-323`).
  - The snapshot is never joined, so nothing can make a game Live or Final.
  - `gamePk` is the row counter (1, 2).
- **Why Layer 1 is right.** The board's NHL provider (`home.py:6409`) reads the same cards games and then overlays
  `_apply_nhl_live_scores` (`home.py:4870`). That overlay reads the NHL API, or the same snapshot as a fallback.

## 3. The fix (on main, default OFF)

`SYNDICATE_NHL_CARDS_SCOREBOARD_STATE` (only `on/1/true/yes`; absent = today), in `syndicate/features/nhl/cards.py`:

- **(a)** `_prediction_bundle_rows` also reads the snapshot's own `gameState` -> `game_state` and `gameDate` ->
  `scheduled_start_utc` / `start_time_utc`. The writer's `<date>T00:00:00Z` placeholder is ignored (the same rule
  `home._apply_nhl_live_scores` uses).
- **(b)** `build_cards_page_context` runs `_apply_scoreboard_state` on prediction-row games. It is a disk-only read
  of the snapshot, matched by names and then tri-codes, and it sets:
  - `status` (Live / Final / Scheduled through `_normalized_game_status`);
  - `detail` ("P2 12:34", "Final", or the existing detail);
  - `live_state` (in_progress, final, scores, period, clock, startTime);
  - scores (live or final only);
  - `startTime`, `gameDate` and `odds.commence_time`.
  `apply_game_board_contract` then derives `shared_game_state` / `shared_is_live` from `live_state`. **`gamePk` is
  not changed**: it is the board's game identity.

**Why a switch, and why web only.** `home.py`'s NHL provider builds the BOARD from `build_cards_page_context`.
`_game_status_state` (`home.py:600`) reads `shared_game_state.final`, and the board's live-edge guard keys on that
state. With the key on refresh-worker (the board builder), (b) could change the board. Loaded as
`WEB__SYNDICATE_NHL_CARDS_SCOREBOARD_STATE=on`, it reaches only web, which builds no board and places no bets. So it
is NOT a betting change.

**Freshness.** The snapshot is only as fresh as the odds sweep that wrote it: written 22:54:17Z, and still P1 at
23:10:53Z. At 23:20Z it read P2. With (b) on, the API is never "Scheduled" for a game the sweep has seen start, and
the page's client overlay still supplies the live clock. A FUT -> LIVE flip between sweeps can lag by one sweep.

## 4. Tests and the A/B

- `tests/test_nhl_cards_scoreboard_state.py`, 22 tests, all pass. With the 18 existing NHL cards tests, 40 of 40
  pass. They cover:
  - switch parsing;
  - off never calls the join and the cards say Scheduled;
  - final (score, real start);
  - live (P1, through the contract: `shared_is_live` true);
  - reachability (`off != on` on the same files);
  - `gamePk` and an unmatched game untouched;
  - no snapshot is a no-op;
  - the placeholder is not a start;
  - a future FUT game stays Scheduled with its detail;
  - the tri-code fallback;
  - the bundle off (FUT, date-only, real gamePk) and on (OFF/LIVE, real starts, only three keys change);
  - off does not depend on the new helpers.
- **Read-only fleet replay**, 2026-11-29 23:20:13-15Z: the fleet's python, `SYNDICATE_DATA_ROOT=~/syndicate-prod/data`,
  nice 19, three processes:
  - The fleet checkout's current code vs the new code with the switch OFF: **the full cards context and the full
    bundle are byte-identical**.
  - Switch ON: MIN @ CHI `Final` "Final", start 19:00:00Z, `shared_game_state.final` true. VAN @ BOS `Live` "P2",
    start 22:00:00Z, `shared_is_live` true. The bundle reads `OFF` / `LIVE` with the real starts. The hypotheses
    (a) and (b) both held.

## 5. The load and the prediction (pre-registered)

- **Load:** one line in `~/syndicate-prod/local_production.env`,
  `WEB__SYNDICATE_NHL_CARDS_SCOREBOARD_STATE=on`, taken at a drained full down/up (env is built only at `up`).
- **Betting change: no** (web only). The `WEB__` prefix resolves on web only: read 2026-11-29 ~23:24Z from
  `/proc/<pid>/environ` (presence only). The loaded `WEB__SYNDICATE_WEB_WORKER_ANON_LIMIT_MB` is present on
  `local-web` (pid 2724428) and absent on `local-refresh-worker` (2724497) and `local-live-odds-worker` (3395939).
  `SYNDICATE_NHL_CARDS_SCOREBOARD_STATE` is in no role and not in the env file.
- **Revert:** remove the line, then a drained down/up.
- **Prediction, on the first NHL evening after the load:**
  - At any read while an NHL game is live or final, `/nhl/api/cards` `status` equals the snapshot's state for
    every game: `LIVE`/`CRIT` -> Live, `OFF` -> Final, `FUT`/`PRE` -> Scheduled.
  - The `/nhl/cards` page's puck drop equals the snapshot `gameDate` (NHL schedule) for every game.
  - The page shows no "FUT" badge on a game the snapshot calls `LIVE` or `OFF`.
  - The board (`/api/board/layer1`) game states are unchanged vs the same read before the load.
  - Falsified by any game where the API says Scheduled while the snapshot says `LIVE`/`OFF`, by a puck drop on the
    wrong day, or by a board state change.

## 6. Follow-up checked 2026-11-29 ~5:52 PM CST: does the NHL live-lens page lose games on the row-counter `gamePk`?

**Question.** The cards games carry a row-counter `gamePk` (1, 2), and `/nhl/live-lens` is built from them
(`nhl/live_lens.py:506`, `build_live_lens_page_context`).

**It does NOT drop games. Exonerated:**
- The scoreboard join tries `("gamepk", "1")` first, then the team names, then the tri-codes (`_lookup_keys`,
  `live_lens.py:51`). The names match.
- `/nhl/api/live-lens?date=2026-11-29` at 23:51:46Z carried both games with their periods (3 and 2).

**The game link is wrong. A DEFECT, display only:**
- `_live_lens_card` takes `game_pk` from the cards game (`live_lens.py:427`). So the served `/nhl/live-lens` page
  (23:52:34Z) links "Open game detail" to `/nhl/game/1` and `/nhl/game/2`.
- That route redirects to `/nhl/cards?date=...&gamePk=1` (`blueprints/nhl.py:482`).
- The cards page's cards carry the REAL ids: `data-game-pk` 2026020428 / 2026020429, read in the browser.
- So `focusRequestedGameCard` (`cards_source.html:4254`) matches no card, and the link opens the slate at the top
  with no game selected.
- On a 15-game slate that is the wrong place.

**Who reads it.** Only the two web routes (`blueprints/nhl.py:334` page, `:385` API). The cards page JS merges the
live-lens games by `gamePk` first, then by team key, so its badges were unaffected. No worker and no board path calls
the live-lens build. No lane claims `nhl/live_lens.py`.

**Fix (NOT built; put to the user).** In `_live_lens_card`, prefer the matched scoreboard row's real `gamePk` over the
cards game's row counter. It is display only and web only, so not a betting change.

**BUILT 2026-11-30 ~00:10Z** (user "Yes, build both"). It is behind the same switch,
`SYNDICATE_NHL_CARDS_SCOREBOARD_STATE`, and changes only `_live_lens_card`'s link id.

**Deliberately NOT changed: `_live_game_payload`** (the API's live games, `live_lens.py:295`). It keeps the row counter.
For today's date it fetches the official boxscore by id inside the web request (`_official_boxscore_payload`,
`live_lens.py:216-222`, `NhlWebClient()._get("/gamecenter/<id>/boxscore")`). With id "1" that call fails. A real id
would START one NHL API call per live game on every `/nhl/api/live-lens` poll (the cards page polls it), against the
web-does-no-heavy-work rule. Giving the API games the real id needs that boxscore moved into a worker artifact first:
a lead, not this lane.

## 7. Known limitation of `07f8e0eab`: a past date's snapshot can freeze mid-game (measured 2026-11-29 23:59Z)

Each date's `scoreboard.csv` is rewritten by the odds sweep until the CST day ends, then never again:

| date | last write (Z) | rows | states |
|---|---|---|---|
| 11-24 | 11-25 05:41:37 | 1 | OFF 1 |
| 11-25 | 11-26 05:39:57 | 14 | OFF 11, FINAL 3 |
| 11-26 | 11-27 05:36:36 | 0 | (empty file) |
| 11-27 | 11-28 05:54:02 | 15 | OFF 15 |
| 11-28 | 11-29 05:42:17 | 13 | OFF 12, **CRIT 1** (last start 03:00Z) |
| 11-29 | 11-29 23:56:11 (still written) | 2 | OFF 1, LIVE 1 |

So a late game still in progress at the day's last write stays `CRIT`/`LIVE` in that date's snapshot for good.

**What #877 does with it:**
- With the switch on, `/nhl/api/cards` for 11-28 reads that game **Live**. With it off, it reads Scheduled; both are
  wrong.
- The page already shows the frozen state client-side: `/nhl/api/scoreboard` serves the snapshot for past dates.
- The 11-30 04:00 AM load check reads 11-29, whose last game (22:00Z start) ends long before that day's last write.

**Follow-up fix (not built):** treat `LIVE`/`CRIT` as Final once the scheduled start is more than 6 h old. That is
the same idea as `_normalized_game_status`'s 3 h rule for a stale `FUT`. It changes only the switched-on path.

**BUILT 2026-11-30 ~00:10Z** (user "Yes, build both"), at **8 h**, not 6, to clear a long multi-OT playoff game:
- `_scoreboard_stale_live` / `_scoreboard_effective_state` in `cards.py` turn a `LIVE`/`CRIT` state whose scheduled
  start is at least 8 h old into `OFF`.
- That covers both the API cards and the page bundle.
- The frozen mid-game score is dropped, not shown as final, and `live_state.stale_snapshot_state` names the frozen
  state.

## 8. The follow-ups: tests, replay, load

- **Tests:** 3 new in `tests/test_nhl_cards_scoreboard_state.py` (25 there) and 4 in the new
  `tests/test_nhl_live_lens_game_link.py`. The cards tests pin the clock to the fixture's own read time (23:10:53Z), so
  the 22:00Z LIVE row stays live. With the existing NHL cards, live-lens and live-actuals tests, **105 of 105 pass**.
- **Read-only fleet replay, 2026-11-28, 00:09:11-13Z** (fleet code `ac0ef86ea` vs the new code; fleet python, nice
  19):
  - **Off:** the cards context and the bundle are byte-identical. The live-lens context differs only in its
    generated-at timestamp (3 fields, 1 s apart).
  - **On:** all 13 games read Final, including EDM @ SEA, frozen `CRIT` (03:00Z start), Final with no score. The bundle
    reads 13 `OFF`. All 13 live-lens links carry the real 10-digit id. The API's live-game ids are unchanged (the row
    counter).
- **Load:** the switch is the same one #877 loads tonight (web only), so the follow-ups need only their code on web: an
  ff past the follow-up commit plus reload-web. Not a betting change.
- **Check:** `C:\tmp\w877_nhl_cards\after_reload_877b.py <past date>` (sha16 `542980b8e7c5c4f3`): SWITCH_OFF /
  NOT_LOADED / MET / DEFECT. The dry run at 00:09:56Z read SWITCH_OFF, 0 of 13 links with a real id, and EDM @ SEA
  "Scheduled", so it sees the defect.

## 9. Result: the first NHL evening after the load (2026-11-30; read 00:24-00:27Z 12-01) -- MET

Loaded 2026-11-30 16:32:46Z in lane `fleet-ops-owner`'s drained down/up. The reading is deploys.md "2026-12-01 00:25Z".

- API state: `after_up_877.py 2026-11-30` MET at 00:24:49Z. 6 of 6 games carry the snapshot state; the 3
  decided games (OTT @ NSH Final; CAR @ NYR and CBJ @ PIT Live) read as the snapshot says; every start equals
  `gameDate` on `/nhl/api/cards` and on the bundle.
- Page: `/nhl/cards?date=2026-11-30` after its JS shows 6 puck drops on 11/30, matching the snapshot starts. Its
  one "FUT" badge is on MTL @ UTA, which is FUT.
- Board: `/api/board/layer1?sport=nhl` reads final 1 / live 2 / pregame 3, the same as `/v1/score`. There is no
  stored pre-load board read to diff; the switch is web only.
- Not falsified on any of section 5's three conditions.

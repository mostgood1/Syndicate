# Findings: past-date full-board game-chips latency (lane `past-date-chips-latency`, todo `#871`)

Session f796f721 (started by session 313ab61c after lane `game-chips-request-path-espn` closed). Fleet only,
read-only probes at nice 19 unless marked LOAD. Times UTC with CST in brackets.

## 1. The three slow requests (Saturday 11-28)

All `GET /api/board/game-chips?date=2026-11-27&sports=<all nine>`, all 200:

| end (UTC) | CST | ms | client | serving web pid | that pid's fate |
|---|---|---|---|---|---|
| 16:19:05.816Z | 10:19 AM | 80,041 | Windows browser | 1903093 | timer recycle 16:18:39 (anon 622 > 621 MB), drained, `Worker exiting` 1 ms after the 200 |
| 19:37:22.568Z | 1:37 PM | 72,490 | Windows browser | 2058418 | HARD recycle 19:36:52 (anon 807.5 > 650 MB), drained, exited 0 ms after the 200 |
| 00:44:50.515Z 11-29 | 6:44 PM | 68,715 | iPad (`carry_prior_live=1`) | 2337430 | HARD recycle 00:44:27 (anon 965 MB at age 121 s), drained, exited 0 ms after the 200 |

**Why inline at all:** for a past date the worker's chip artifact is always older than the 120 s freshness bound
(`_game_chip_artifact_max_age_seconds`), so the route rebuilt all nine sports in the request thread
(`source=inline_artifact_stale`). The 11-27 artifact existed the whole time: written 11:53:15Z 11-28 (5:53 AM CST),
498 chips, 0 live.

**The same build alone costs little:** the 8 AM grader built 11-27's full board on 11-28 in 2-10 s (p99 9.5 s,
08:19-09:50 CST); a curl at 01:18 CST took 10.5 s.

## 2. Per-stage spans of each slow request (log markers, in the build's sport order)

The build runs sports in `sorted()` order: mlb, nba, **ncaab, ncaaf**, nfl, nhl, soccer, wnba, wncaab. Each span runs
from one provider's marker to the next: MLB_GAMES_STAGE_MS, NCAAF_LIVE_STATE_FROM_WORKER, `[nfl_cards] LIVE_STATE`,
`[nhl_cards] RESOLVED requested=2026-11-27`, `SOCCER_GAMES_TIMING date=2026-11-27`, WNBA_HAS_GAMES_REQUEST_NO_FETCH and
`[game_chip_intervals] ATTACHED date=2026-11-27`. Only the markers dated 11-27 are counted; lines for 11-28 belong to
other builds. The spans sum to each request's ms within 0.2 s. CAVEAT: the lines carry no pid, so a marker could in
principle come from another build of 11-27. None was in flight.

| stage | #1 10:19 AM | #2 1:37 PM | #3 6:44 PM |
|---|---|---|---|
| mlb | 1.5 | 0.2 | 3.5 (`build_cards_page_context=3004` for 0 games) |
| nba + ncaab | 6.3 | 7.4 | 18.4 |
| ncaaf | **21.9** | **41.4** | 13.6 |
| nfl | **33.1** | 11.4 | **19.5** |
| nhl | 7.6 | 2.4 | 6.5 |
| soccer | 4.3 | 2.3 | 6.4 |
| wnba + wncaab + attach | 5.3 | 7.4 | 0.8 |
| **total** | **80.0** | **72.5** | **68.7** |

**What ran beside it in the SAME process** (one interpreter, one GIL):
- #1, pid 1903093: the page's `POST /api/intelligence/query` started the same millisecond (36.4 s,
  `board_read` 20.8 s). The overlay warmer started at the request's first second; the worker had no board copy
  (`COMBINED_BOARD_SHARED_BUILD own=empty`), so it built and published 36.8 MB (`write_s=4.90`), then rebuilt at
  16:18:27 (`own=expired`). Gen-2 GC pauses in this pid during the request: ~9.6 s.
- #2, pid 2058418: `GET /` 41.5 s with `home_embed BUILD source=request ms=35299`, the board query 49.5 s
  (`board_read` 31.0 s), and the overlay warmer's first build (`own=empty`, `write_s=17.88`). Gen-2 GC pauses ~6.5 s.
- #3, pid 2337430: a background `home_embed` rebuild (20.4 s), board queries 32.5 s and 17 s, overlay adoption
  (`load_s=13.87`) and a rebuild, and GC pauses (2.9 s at 00:44:27).

The stretched stage is whichever sport was building while those peaks ran. NFL in #1 spans the query's end, the
overlay rebuild and the recycle. NCAAF in #2 spans the 17.9 s shared-board write and the 35 s embed build.

## 3. The instrument, and the intrinsic cost per sport

`GAME_CHIPS_INLINE_BUILD` (loaded 18:50:41Z 11-29) gives each stage `[wall_ms, thread_cpu_ms, chips]` for a build
inside a request. The first full-board inline build it caught: the user's iPad loading yesterday (11-28) at
18:51:03-18:51:24Z, on a worker 30 s old, during the page's own board query:

    wall 20,376 ms, cpu 8,645 ms, WAIT 11,731 ms (57%)
    soccer 9,967 / 4,111 (317 chips)   ncaaf 7,082 / 3,369 (53)   nhl 1,628 / 230 (13)   nba 993 / 500 (5)
    attach 315 / 311   nfl 222 / 49   ncaab 88 / 43   mlb 45 / 10   wnba 19 / 18   wncaab 5 / 5

So a nine-sport build is ~8.6 s of CPU. Soccer and NCAAF are the largest stages, about 4 s and 3.4 s CPU. Wall
exceeds CPU by however much other threads in the worker are running. No sport is intrinsically 20-40 s.

## 4. Hypotheses (written into the lane before testing)

- **H1 contention, not cost: CONFIRMED.** Thread CPU is 42% of wall on the measured build. The same date builds in
  2-10 s alone. And the slowness reproduced on 11-29 after the recycle limit was raised (section 5).
- **H2 cold worker: PARTLY.** Workers #1 and #2 were ~14 min old, but each had NO board copy, so the page load made
  it build one in-process while the chips built (`own=empty`). Worker #3 was 121 s old. A recycle was never the
  cause by itself (section 5).
- **H3 one sport intrinsically slow: FALSIFIED.** The largest stage is 4.1 s CPU (soccer).

## 5. The confounder: todo #857's 1,500 MB limit (drained down/up 08:23:28Z 11-29)

- Recycles since then: **6 in ~10.7 h** (it was ~476 a day at 650 MB); 0 WORKER TIMEOUT.
- **It did not remove the slowness.** Four sequential past-date full-board GETs at 18:30-18:34Z 11-29 (12:30 PM
  CST, NFL live), on the old code:
  - 11-27: 17.7 s
  - **11-26: 97.4 s**
  - 11-25: 51.9 s
  - 11-21: 8.8 s

  The 97.4 s request (18:30:59-18:32:36Z) had **no recycle** in its window. Beside it were the user's board query
  (32.5 s), an overlay rebuild (`COMBINED_BOARD_SHARED_BUILD pid=3163782 own=expired`) and **11.4 s of gen-2 GC
  pauses in pid 3163782**. Probe: scratchpad `confound.sh`.
- So the task brief's "re-read on the next busy Saturday before changing code" was answered on 11-29 itself: the
  slowness persists without recycles, so waiting for 12-05 could not show it gone.

## 6. The fix (LOADED on web, three rolling reloads, betting change no)

`board_game_chips_api` (`syndicate/blueprints/intelligence.py`): a date before Central today whose artifact was
written after that date's Central midnight is served from the artifact whatever its age, with
`source=worker_artifact_past_date` (no stale badge). Switch `SYNDICATE_GAME_CHIP_PAST_DATE_ARTIFACT` (absent = on;
`off` = the old inline build). At the serve:
- later-dated chips (soccer's matchday window, the NFL week: 206-292 a date) take the same game's copy from today's,
  tomorrow's or their own date's artifact;
- a same-day chip not final / postponed / cancelled (an undated one counts as that day's) takes the freshest
  artifact copy that lists it (today, tomorrow, then each day back). Only if none lists it is that ONE sport rebuilt
  inline;
- `plays` are re-read from the record (prop grading lands after the worker's last write).

Each request prints `GAME_CHIPS_PAST_DATE ... spliced= stale= resolved= rebuilt= serve_ms= pid=`.

**Parity** (same-day chips, every field; served after the 19:03:54Z load vs the inline build saved at 18:30Z):
11-27 268/268, 11-26 171/171, 11-25 233/233, 11-21 228/228 identical. Later-dated chips differ only by time moving
forward (live -> final, pregame -> live).

Two defects surfaced by reading the first loads against that baseline, and fixed before the third:
- **11-28 went inline:** DAL @ POR stuck at `live 101'` (kickoff 10 PM CST 11-28) blocked it, although the inline
  build shows the same stuck chip.
- **11-25 and 11-27 differences:** 11-25's GB @ LA (NFL) froze undated and `pregame`, while the inline build had
  it FINAL. 11-27's two postponed soccer games (dated 12-03, no artifact for that date) read `pregame`.

**Before / after, same afternoon (11-29, NFL live), same requests:**

curl `time_total` per GET; L1 / L2 / L3 = after the 18:50:41Z / 18:57:39Z / 19:03:54Z loads:

| date | before (inline) | after (artifact) | at L3: refreshed / rebuilt |
|---|---|---|---|
| 11-27 | 17.7 s (18:30Z), 17.7 s (18:49Z) | L1 3.40 s (first request on a worker 8 s old), L2 0.53 s, L3 1.68 s | 230 later-dated, none rebuilt |
| 11-26 | 97.4 s | L1 0.74 s, L3 0.37 s | 206, none |
| 11-25 | 51.9 s | L2 2.41 s, L3 3.67 s | 212 later-dated + 16 same-day; NBA + NCAAB rebuilt (0.63 / 0.96 s) |
| 11-21 | 8.8 s | L1 1.67 s, L3 0.53 s | 265, none |
| 11-28 | 20.4 s (user's iPad, 18:51Z), 2.76 s, 3.35 s | L2 1.80 s, L3 4.40 s (serve 1.86 s) | 263 + 1 (DAL @ POR from 11-29's artifact) |

## 7. Owed

- **The busy-Saturday reading:** past-date full-board browser GETs on Sat 12-05 (p99 / max, n), against 11-28's
  68.7 / 72.5 / 80.0 s, with `GAME_CHIPS_PAST_DATE` `rebuilt=` counts and recycles per day beside it.
- **Not in this lane:** the same contention slows today's requests too (dated browser GETs 11-28: p50 3.2 s, p99
  11.7 s, max 23.9 s), and the board query itself (36-50 s on a cold worker). Lanes `board-read-cold-share` (#853) and
  `layer2-board-process-split` own those mechanisms.

# NCAAF schedule cache misses late-added games (2026-12-04, lane ncaaf-schedule-refresh)

SYMPTOM (Amyn, 12-04 ~5:36 PM CST): the board card "North Dakota State @ New Mexico" (Mountain West title game,
12-04 8 PM CT) showed no time, score, line or sim. Live rail owner: real game, missing from the schedule cache.

CAUSE. The fleet's `ncaaf_source/historical_truth/games_2026.json.gz` was last fetched 11-29 16:00Z.
`refresh_games_cache` refetches only when `games_payload_is_stale` sees a past game not completed or a TBD kickoff
inside 10 days. A game ADDED after the last fetch is invisible to both rules.

FIX ON MAIN, DEFAULT OFF (6084d1aa9): `SYNDICATE_NCAAF_GAMES_CACHE_AGE_REFRESH=on` also refetches when the last
successful fetch (new stamp `games_<season>.refreshed_at`, written only with the switch on) is >24 h old or unstamped.
Throttle and quota latch unchanged. Tests: tests/test_ncaaf_games_cache_age_refresh.py (off keeps today's behaviour
and writes no stamp; on refetches; recent stamp fresh; old stamp refetches; throttle still applies). 41 cache tests pass.
Load = env line + drained down/up; it changes which games the board can price and bet, so it is classed a betting change.

ONE-OFF REFRESH FOR 12-04: blocked by auto mode (the script reads the refresh-worker's CFBD key); asked Amyn.

LEAD, NOT FIXED: the fetch is `seasonType=regular` only, so BOWLS are never fetched. Adding postseason is not a
one-liner: CFBD numbers postseason weeks from 1, and `ncaaf/sources.ncaaf_target_week` = min(week with an unplayed
game) would pin the board to week 1. Needs a postseason week mapping (e.g. postseason week n -> 15 + n) through the
week state, the generator and the cards. Owner: football-owner; due before the first bowl (~12-13).

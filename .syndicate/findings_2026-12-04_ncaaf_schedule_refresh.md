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

ONE-OFF REFRESH DONE (Amyn "proceed" 12-05 01:23Z). 01:29Z: forced `refresh_games_cache(2026)` on the fleet with only
CFBD_API_KEY + SYNDICATE_DATA_ROOT forwarded: 901 -> 902 rows; `North Dakota State @ New Mexico` (id 401874049,
2026-12-05T02:00Z) now present. The board still showed 8 cards because `smartsim2_projections_2026_wk14.csv` (built
10:44Z) predates it, so 01:31Z I reran the worker's own job (`generate_smartsim2_ncaaf_projections.py --season 2026
--week 14`, nice 19, 127 s, rc 0, projections_written=10). 01:36Z `/ncaaf/api/cards`: 10 games, NDSU @ NM card with
startTime 02:00Z and the sim (New Mexico 21.5 - 18.6, total 40.1, home 57.3%). Old CSV kept at C:\tmp\ncaaf_sched\wk14_before.csv.

LEAD, NOT FIXED (football-owner / accuracy): the same refresh flipped CFBD's home/away label on the NEUTRAL-site
Big Ten title game (401869534, Lucas Oil, neutralSite=True): UCLA-home -> Indiana-home. Same ratings, same profile, yet
the projection moved from UCLA 12.0 - Indiana 26.9 (total 38.9, margin 14.9) to Indiana 35.6 - UCLA 17.6 (total 53.2,
margin 18.0). A neutral-site game must be invariant to which team is labelled home; a 14-point total swing says some
input is keyed on the home/away SLOT rather than the team (the home_flag at generator:1143 honours neutralSite, so it
is elsewhere). Texas @ Georgia (also neutral) was unchanged because its labels did not flip. Kickoff 12-06 01:00Z.

ROOT CAUSE + FIX (12-05 ~02:10Z). Labels-swapped probe on the fleet (production ratings/profile, writes nothing):
Indiana-UCLA total 53.2 vs 38.9, Georgia-Texas 56.0 vs 46.0, New Mexico-NDSU 40.1 vs 36.8. Cause: H4 -- with
`possession_aware_priors` off (shipped NCAAF profile; on owes the scenario re-fit) `drive_priors.build_drive_priors`
reads the HOME team's offense AND defense for every drive, and the generator never passes `neutralSite` to the sim.
Neutral games on/after 12-04: Utah-TT, Miami-Wake, Buffalo-Toledo, Georgia-Texas, Indiana-UCLA, Navy-Army; every bowl.
FIX 92d333d24 (default OFF, `SYNDICATE_NCAAF_NEUTRAL_SITE_SYMMETRIC=on`): neutralSite games alternate orientation per
seed, scores mapped back (segment accumulator too); campus games unchanged. 8 tests; the 20 failures in the NCAAF
projection test files are identical on origin/main without the change. Fleet dry run, switch on, fleet profile
(SYNDICATE_CALIBRATION_PROFILE_DIR -- a worktree run without it silently loads the DEFAULT profile): both labellings
agree within seed noise; listed orientation vs the served CSV: Indiana-UCLA total 53.2 -> 45.1 (margin 18.0 -> 15.5),
Georgia-Texas 56.0 -> 51.1, Miami-Wake margin +2.9 -> -0.6 (side flips), Buffalo-Toledo 40.8 -> 42.7.
LOAD = betting change. Asked Amyn 12-05 ~02:15Z: yes = flip default on, ff fleet (3 behind, ledger only), rerun wk14
before the 17:00Z kickoffs (the worker's own run is ~16:44Z). No = 12-08 window.

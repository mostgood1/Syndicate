# NFL injuries and weather for Ask: why they were empty, and the file that fixes it (2026-12-27)

**Why Ask had key injuries for 2 of 32 teams.** `nfl_team_form.json` (built 12-25) read the nflverse injuries file fetched 12-25 01:26Z. At that moment week 16 held a game status for 14 players league-wide (the report is filed Wednesday to Friday; only the Thursday game had one). nflverse today holds 153 statuses on all 32 teams. The builder is a one-off static build with no refresh, and it then kept only players it could name-match to the usage file. Reserve-list players (IR, PUP, NFI) are not on the weekly report at all, so Ask would have treated them as available.

**Why "no forecast loaded".** nflverse schedules fill `temp` and `wind` only after a game; for a future game they are always empty. Nothing in the app read a forecast. The NWS collector (PR 430) was already running daily on the laptop but nothing read it.

**What was built.** `scripts/build_nfl_game_status.py` writes `nfl_status.json` (whole file, then rename): per game, kickoff, venue, roof, weather (NWS hourly at kickoff for outdoor and retractable stadiums, "indoor" for domes), and per team every player with a status. A report status is `confirmed` only when nflverse (the NFL report) and ESPN list the same status; reserve-list players carry `list: "reserve"` and are confirmed when ESPN and the nflverse weekly roster agree (ESPN's feed lists few of them, so most show `confirmed: false`; treat any reserve entry as unavailable). `inactives` is null until ESPN flags the game-day inactives (about 90 minutes before kickoff), a list after. Standard library only, no AI, no keys. Refresh every 20 minutes; a reader treats `built` older than 3 hours as missing. Display only: nothing loaded.

**Proof, week 16 finals with snap counts so far (6 games, 12 teams; `scripts/nfl_status_proof.py`):**
- nflverse report Out: 0 of 37 played. ESPN pregame snapshot Out: 0 of 19. Both agree Out: 0 of 19. One source only: 0 of 18 (the ESPN snapshots, taken twice a day from 12-25, predate the Friday report for the earlier games).
- Questionable: 10 of 19 (nflverse) and 7 of 12 (ESPN) played, so "Questionable" is a coin flip, as expected.
- ESPN inactive flag: 0 of 77 played.
- Regulars (50%+ of snaps the week before) with no snaps and not listed anywhere: 2 of the 12 teams' absentees (both likely healthy scratches or practice-squad moves).
- Not proven yet: the other week 16 games (snap counts post a day or more later; rerun the proof) and the forecast against actual temp and wind (nflverse fills those later). Inactive flags were read after the games, not at 90 minutes before kickoff; from now the 20-minute refresh gives a real pregame record if its output is kept.

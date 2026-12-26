# Laptop cutover runbook, 12-22 window (fleet-ops-owner, written 2026-12-21)

Window: Tue 2026-12-22 08:00Z-13:00Z (2-7 AM CST). LOAD YES: Amyn 2026-12-21 03:06Z, commit `062cc8562` ONLY (message id in the lanes.md fleet-ops-owner block).
Laptop: `mostgood@100.121.106.115` (Tailscale), key `~/.ssh/syndicate_box_ed25519`. Old fleet: WSL `Ubuntu-24.04` on this PC.
Betting change: YES. Rehearsed: restore drill, smoke test (paper, 15+ h), x86-vs-ARM MLB/NHL/soccer bit-identical, rsync delta 6 min 16 s.

## 0. Preconditions (check at 07:30Z; any red = stop, stay on the old fleet)
- `python scripts/betting_change.py window` says OPEN (not before 08:00Z).
- Laptop healthy: healthz 200, watchdog green, last nightly backup OK AND present on OneDrive `SyndicateBackupLaptop` (read it back).
- Old fleet: `check_deploy_safety.py` CLEAR (no in-flight MLB sim, no board build).

## 1. Claims + preflight (from a worktree at origin/main)
    python scripts/deploy_claim.py acquire --service web --holder fleet-ops-owner      # then refresh-worker, live-odds-worker
    python scripts/deploy_preflight.py --service <svc> --holder fleet-ops-owner --target-commit <full sha of 062cc8562> \
        --betting-change yes --expect "<field>=<value>" --baseline "<field>=<value>" --baseline-read-at <UTC>
Each service needs CLEAR within 15 min. Field: `board_chips` from `python scripts/cutover_readings.py` on the OLD fleet (`--baseline board_chips=N --baseline-read-at <UTC>`), and `--expect board_chips=N` (a machine move changes nothing served; 405 = 405 measured 12-21). Fresh reading within 15 min each time; do not reuse one.

## 2. Drained stop of the old fleet (this PC)
    wsl -d Ubuntu-24.04 -- bash -lc 'cd ~/Syndicate && ~/.venvs/syndicate/bin/python scripts/local_production.py --home ~/syndicate-prod down'
Disable the supervisor launcher BEFORE it can restart: `Disable-ScheduledTask SyndicateLocalProduction`, `Disable-ScheduledTask SyndicateFleetWatchdog`.
Confirm nothing is running (`ps`), Redis stopped (consistent dump written by `down`).

## 3. Copy state to the laptop (old fleet is DOWN, so this is consistent)
    # data delta (rehearsal: 6 min 16 s, 42k files / 9.8 GB), from WSL with ~/.ssh/laptop_cutover
    rsync -a --delete-after ~/syndicate-prod/data/ mostgood@100.121.106.115:/home/mostgood/syndicate-prod/data/
    # redis: the dump/AOF dir
    rsync -a ~/syndicate-prod/redis/ mostgood@100.121.106.115:/home/mostgood/syndicate-prod/redis/
Stop the laptop's paper supervisor first: `systemctl --user stop syndicate-prod` (it runs `down` itself). Redis must be stopped before its dir is replaced.

## 4. Go live (laptop)
    ~/cutover/go_live.sh        # installs the live drop-in (up --allow-live-execution), restarts under systemd, prints "money:"
Expect `money: LIVE`. Then `~/syndicate-tasks/enable_all.sh` (13 ported tasks) and `systemctl --user enable --now syndicate-offsite-sync.timer` is already on.
Undo / paper: `~/cutover/back_to_paper.sh`.

## 5. Verify (read these, do not infer)
healthz 200; first board build `ok=True`; live-odds log shows ticks; Kalshi lip pilot unchanged (`mode=shadow`, WOULD_POST lines are normal; shadow by config on both machines); exit tick `positions=` back to the old fleet's order of magnitude (the first tick after boot reads 0 until the plan is rebuilt, next tick ~15 min later); ledger writes land;
watchdog green; web poll answering; `redis-cli dbsize` close to the copied dump.

## 6. Record
`betting_change.py add --kind yes --loaded-at <UTC the roles picked it up> --what "fleet moved to the laptop (062cc8562)" --lane fleet-ops-owner`,
`.syndicate/deploys.md` entry (`- betting change: yes`, `verify:` = the readings above), release the three claims.
Then, in this order, one restart each: the college-basketball env lines (kit `C:\SyndicateProd\research\cbb_owner\kit_1222_college.md`, 3 betting changes), and ONLY IF
their owners confirm: PR #162 consensus guard, football PR 305, evaluation 064f18eed, board census, stagger, recycle, backup floor.

## 7. This PC afterwards
Starts the tunnel (`C:\SyndicateProd\laptop_tunnel\tunnel.ps1`, register the task) so Windows monitors read the laptop; stays up ONLY until the not-yet-ported
monitors/recorders are ported (ledger list). Then shutdown, remove Syndicate, revoke the OneDrive token, remove the two SSH keys from the laptop's authorized_keys, remove `/etc/sudoers.d/90-fleetops`.

## Lessons from the 12-22 run
- A same-commit machine move reads as 'redundant' to preflight: pass `--reinject-env`. Needed a lane marker `.syndicate/.current-lane.<session id>` containing `fleet-ops-owner` in the tree the guard reads, or the guard blocks `down` with `lane: <none>`.
- WSL `wsl --` timed out intermittently (WSAETIMEDOUT): retry in a loop; `setsid` does not exist in Git Bash (use `nohup ... &`). The refresh-worker preflight HOLDs while a board build is in flight on the old fleet: loop it, it clears in a few minutes.
- `go_live.sh` ends with a doctor line that runs against the already-running service and prints PAPER / port FAIL: trust the supervisor startup line `money: LIVE`.
- Trading gap this run: 08:38 -> 08:47Z. Data copy 4 min 51 s, redis 15 s.

## REDIS KEYS CARRY THE HOME PATH (found 12-22 09:05Z, cost: 21 min on paper after a live start)
Shared state (ledger, spend, exits, pilot, ...) lives in Redis under `syndicate:refresh-state:<abs path of the data root>/...`. This PC's roots are `/home/amyn/...`; the laptop's are `/home/mostgood/...`. Copying the redis dir moves the VALUES under the OLD names, the new fleet reads the NEW names (its own empty/paper state), and `go_live.sh` then runs live against the wrong ledger. Between go_live and the next exit tick the signs are: `EXIT_TICK positions=` far from the old fleet's, `EXECUTION skipped no_plan`, ledger `strlen` of the new-path key (417 KB paper vs 5.9 MB real).
**Fix before `go_live.sh`** (laptop supervisor stopped; `/tmp/keyfix.sh apply`, scripts kept in `C:\tmp\lt\keyfix.sh/.py`): back up `~/syndicate-prod/redis`, start a temp `redis-server --port 6391 --dir ~/syndicate-prod/redis --appendonly yes`, `COPY <old-prefix key> <new-prefix key> REPLACE` for every `syndicate:refresh-state:/home/amyn/*` key (TTLs are kept), `bgrewriteaof`, `shutdown save`. 20,132 keys, about 1 minute. Check: `GET` of the ledger key under the new path hashes the same as under the old path. Values that mention `/home/amyn` still resolve because `/home/amyn` is a symlink to `/home/mostgood`.
**Rollback to THIS PC has the same fault in reverse:** a redis dir copied back carries the laptop's `/home/mostgood/...` keys, and this PC reads `/home/amyn/...`. Run the same copy with the prefixes swapped before `up`.

## Getting a NEW commit onto the laptop (no `.git` there) [2026-12-22, fleet-ops-owner; the 01-05 window needs this]
`~/Syndicate` on the laptop is a copy, not a clone. Measured 12-22 10:35Z: `git rev-parse HEAD` there fails, so `local_production.git_commit()`
returns "" and **no role carries `SYNDICATE_GIT_COMMIT`** (preflight cannot read the loaded commit from the roles; read it from
`~/.deployed_commit_log` below instead). `ci-suite` refuses for the same reason. The decision (coordinator, 12-22): keep CI and GitHub
access OFF the laptop; remove `ci-suite` from its schedule at the next planned restart.
Route, no GitHub access on the laptop, from a worktree at the target `origin/main` SHA on this PC:
1. `git archive --format=tar <sha> | ssh mostgood@100.121.106.115 'tar -x -C ~/Syndicate-incoming'` (tracked files only; `data/` is not in git, so the data root is untouched).
2. On the laptop, under the deploy claims and CLEAR preflight as usual, drained down: `rsync -a --delete --exclude data --exclude .deployed_commit ~/Syndicate-incoming/ ~/Syndicate/`, then `echo <sha> > ~/Syndicate/.deployed_commit` and append `<UTC> <sha>` to `~/.deployed_commit_log`.
3. Up. **Owed (queued, not done):** `git_commit()` in `scripts/local_production.py` must read `.deployed_commit` when git fails, or the roles keep starting with no commit marker. A tested patch is in this lane's scratch (`git_commit_fallback.patch`, 25 lines); the file is claimed by the decision-policy-paper, nfl-qb-change-adj and product-optimization-program lanes, so it goes to them as a lead rather than an edit from here.

## Handoff for the next laptop code update (01-05 window) [2026-12-22, fleet-ops-owner]
The laptop runs `062cc8562`. `origin/main` was `fc9da376b` on 12-22 (124 commits ahead; 65 runtime files changed under `syndicate/ pipeline/ scripts/`). Route: "Getting a NEW commit onto the laptop" above. Read as of 12-22, re-run `git log 062cc8562..origin/main` before the window.
**Must be in the jump:** `dbdffaa91` (NHL owner: fixes the false `nhl-boxscore-pbp-cache` alarm; it checked last season's frozen `_latest` files while the sims read the in-season ones; no setting change). Also `3af90fd88` (board-child heap census, PR 302; turn it on with `REFRESH_WORKER__SYNDICATE_BOARD_PROCESS_CHILD_CENSUS=on` at the first restart, then tell the board-memory thread how to read the laptop). **Not loadable until `.deployed_commit` fallback lands** (todo/leads: `git_commit()` returns "" on a checkout without `.git`).
**On at load, NOT default-off (need Amyn's LOAD YES or a decision for 01-05):**
- `064f18eed` shared cell grade step 2: rail colour hysteresis (7 days), stake shadow = min across sources, new `GET /api/evaluation/cell-grades` + allowlist entry. Display only per its message, but it changes what the rail shows.
- `817a380a4` supervisor job `self-tune-nightly` at 13:00Z (report-only; apply stays off behind `SYNDICATE_SELF_TUNE_APPLY`). A new daily job on the fleet.
- `fe03a3cf2` `HOST_PRESSURE` log line (reads `/proc/pressure/memory` once a minute; prints only on a stall). Log only.
- `dbdffaa91` NHL player-data job alarm now checks the in-season files (alarm only).
- `51301bd7b` drops a cell_grades `.md` line from the artifact allowlist (serves fewer files).
**Default-off or not fleet-loaded (loading adds nothing until a switch is set):** `5f58ad049` job stagger (`SYNDICATE_JOB_STAGGER`), `acd0ef7ca` live-odds RSS recycle (`SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB`; the 01-05 memory-ceiling candidate), `4ccbd796b` drain stops job launches, `8a64468d0` maker pilot scale (betting change yes, not loaded), `10e26cded` / `b09e420c6` live-rail S2 and WNCAAB B1 green (own switches), `ed35d450c` NFL props, `c13ef2e5d` NCAAF reversed pair, `1e2fb775b` NHL prop hold, `4ebab746b` soccer blend keys, `d0e3a474c` NBA anchor keys, `ba990df9b` / `0608f188b` books config (byte-identical), `8a3523576` alert DELAYED mark, `5d54753fc` backup C: floor. Scripts and dashboards that never run on the fleet: `fda1b9dd0` `5da5a85a3` `a086b575b` `97eff7e` `481672129` `c5633c8b8` `780ffb785` `488a1d355` and the owner_watch / self_tune files.
**Also at that restart:** remove `ci-suite` from the laptop schedule (kept off the laptop, coordinator 12-22).

### 01-05 env list (betting changes; each needs Amyn's LOAD YES; nothing loads before the window) [2026-12-22]
- Live-odds memory ceiling: LOADED 12-22 16:21Z at 6144 MB (BC-132, outside window); settle it, and any `SYNDICATE_LIVE_ODDS_MEMORY_RECYCLE_OVER_MB` (needs >= 5,000, not 3,500: it counts the worker's own RSS, ~3.15 GB idle) from the tonight peak reading.
- NHL (owner list, commits up to 44e4a4713): `REFRESH_WORKER__SYNDICATE_NHL_PROP_RUNG_ROWS=on`, `..._PROP_RUNG_LIMIT=on`, `..._CLUB_SAVES_RELIEF=on`, `..._TEAM_ROWS=on`, `..._PERIOD_RUNG_ROWS=on`, `..._PREDICTIONS_HISTORY=1` (record-only). Measured on the laptop 12-22 16:30Z: none of the six is set. Already set and loaded: `SYNDICATE_NHL_TEAM_GOAL_PMFS=on` (both workers), `SYNDICATE_NHL_PERIOD_PMFS=1` (both), `REFRESH_WORKER__SYNDICATE_NHL_RUNG_ROWS=on` (refresh-worker).
- Goes with them: `SYNDICATE_LAYER2_MODEL_ONLY_ROW_REFUSAL=on` (execution; waits behind PR 325; can only reduce bets). If PR 325 has not merged by 01-05, hold the four row switches (PROP_RUNG_ROWS, PROP_RUNG_LIMIT, TEAM_ROWS, PERIOD_RUNG_ROWS).
- Added 2026-12-23 by the coordinator (all default off, each needs Amyn's LOAD YES with the rest of this list; role prefixes confirmed below): `SYNDICATE_BASKETBALL_PROPS_DROP_STARTED=on` (PR 375; drops NBA and WNBA prop quotes taken after tip-off; `basketball_props_edges.py` is imported by `nba/cards.py`, `wnba/cards.py` and `intelligence.py`, so it runs in web AND the workers: set it UNPREFIXED in `local_production.env`, not `REFRESH_WORKER__`); `REFRESH_WORKER__SYNDICATE_LIVE_EDGE_KICKOFF_FALLBACK_SPORTS=nba` (PR 377; `board_enrichment.py`, worker-side); `REFRESH_WORKER__SYNDICATE_THREE_WAY_LIVE_EDGE_HOLD=on` (PR 378; soccer live moneyline, `layer2_board.py`, worker-side); `SYNDICATE_PAPER_AFTER_TIP_GUARD=on` (execution, PR to come after 371; paper bets only; prefix to confirm when the PR lands). NHL props may add two more after the 12-23 replay.
- Added 2026-12-26 (decision-engine owner; PR 490, merged; **betting change: no**, records only, but it is a fleet event so it still needs Amyn's yes): `REFRESH_WORKER__SYNDICATE_SIGNAL_SCORE_WRITE=on` writes `signal_score/counts.json` once per board build (throttled to one count a minute). Code loads with the fleet fast-forward plus a **refresh-worker** TERM (check no MLB sim is in flight); the key is env, so it needs the drained full `down`/`up`. Web and live-odds-worker need nothing. Measured on a full Saturday (12-19): 0.55 s per count, 46 MB peak for the whole process. Optional: `SYNDICATE_SIGNAL_SCORE_MIN_INTERVAL_S` (default 60). Undo: remove the key, restart the role; the file is only read by the funnel page.
- Added 2026-12-26 (coordinator; PR 477, merged as `ebcbdeb204cdfceb99903178b0553609b670a71c`; **betting change: no**, no credits; still needs Amyn's yes): `SYNDICATE_QUOTE_GAME_CLOCK=1` in `local_production.env` stamps the game clock on quotes. Roles: **refresh-worker and live-odds-worker**. Env, so it needs the drained full `down`/`up`. **It loads in the same restart as the signal-score row above (PR 490); do both in one `down`/`up`.**
- Added 2026-12-26 (decision-engine owner; PR 518, draft until green; **betting change: yes**, it moves started games out of the pregame lane, so it loads only in a betting-change window and only with Amyn's own LOAD YES): `SYNDICATE_GATE_STARTED_GAME_CLOCK=on` makes `opportunity_gate.game_state_of` read a stuck-pregame row as live when the grid says so (`is_live` or `market_state == "live"`) or its own kickoff has passed; delayed and warm-up games are exempt on the clock only. **It is the other half of execution's PR 517 (`SYNDICATE_PORTFOLIO_REFUSE_STARTED_GAME=on`, refuses pregame-priced rows after kickoff): the two switches should load together, in one drained full `down`/`up`**, because they use the same started-game rule and the gate switch alone moves rows between lanes without the plan refusing them. Roles: web and refresh-worker (both call `game_state_of`); set it global or per role, and check the env reading with `fleet_role_env_reading.py` before and after. Off, the answer is byte-for-byte the old one. Undo: remove the key, restart. Reason: 12-26 Virginia-Northwestern sat on the college football card as pregame at halftime. `betting_change.py add --kind yes --pending web,refresh-worker` at the ff, then `resolve` at the load.
- MUST stay unset: every venue admission key for these rows, including `SYNDICATE_POLYMARKET_NHL_CLUB_SAVES` (measured unset 12-22).
- Needed before the window: preflight/check_deploy_safety that read the LAPTOP (12-22 preflight returned UNKNOWN: its fleet shell is this PC's WSL), and `ride_along_check.py` over `062cc8562..<commit to load>`.

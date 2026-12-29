# Live feed writer: running it all season

What it is: `syndicate/features/live_feed/feed.py`, run by `scripts/run_live_feed_writer.py`. It keeps `<data_root>/live/feed_<sport>.json` (NBA, NFL, men's college basketball) from Kalshi's public live data, with ESPN's scoreboard as backup. **Default off** (`SYNDICATE_LIVE_FEED_WRITER=1` plus starting the process). It places no orders, uses no keys and signs nothing. Format and freshness rule: PR 499's body, section "The feed file".

## Measured (12-26 to 12-29, our own recordings)

| League | Kalshi vs ESPN scoreboard, median (p90) | Notes |
|---|---|---|
| NBA | Kalshi 13.1 s earlier (20.2), first on 417 of 421 changes | 4 games |
| Men's college basketball | 18.0 s earlier (29.2), first on 405 of 494 | ESPN was first on 18%: the newer score wins at once |
| NFL | 15.8 s earlier (19.1), 8 of 8 (one game, 12-28); Sunday 12-27 NFL, first seen 13.0 s earlier than ESPN (9 games, 110 changes) | |
| Women's college basketball | Kalshi sent no live scores for the one matched live game | left on ESPN |
| College football | ESPN first by about 10 s (one bowl game, 4 changes) | left on ESPN |

## Requests, and not crowding out live betting

- **Unsigned only.** Kalshi meters unsigned requests in their own bucket, separate from the signed Read bucket and from the Write bucket that order placement, amends, cancels and exits use (Kalshi's rate-limit page; our `kalshi_client` signs its reads when credentials exist, so the app's price reads and exits are not in the writer's bucket). The writer therefore cannot delay an order or an exit. It can only share the unsigned bucket (limit 600 tokens, 10 per request, window about 3 s) with other unsigned callers on the same address: the fleet's hourly `kalshi_combo_capture` (74 to 376 paged requests a run, it logs `http_429` in every run), and our scripts. I did not inventory every unsigned Kalshi caller in the fleet.
- **Cost:** one `/live_data/batch` request every 2 s (0.5 a second = 5 tokens a second) covers every live game of every sport (up to 100). None while no game is live. One game list per sport type every 5 minutes (10 tokens a page; basketball is shared by NBA and college, cached 30 s). Idle cost: about one ESPN scoreboard read a minute per sport and a few list calls an hour.
- **429s seen:** 7 in 5 hours of NBA/college (about 9,000 batch calls, 0.08%), 52 in 12 hours of NFL Sunday (about 21,000 calls, 0.25%). Every one was a single error; the next request, 2 s later, went through.
- **Back-off, in order:** a 429 doubles the wait between Kalshi requests (2 s, 4 s, 8 s max), honouring Retry-After, and the interval halves back after 5 minutes without one. Five errors in a row of any kind: a 5-minute cool-down, one probe request, a failed probe doubles the wait (max 1 hour). A 403 stops Kalshi for good until restart. While Kalshi is backing off the file is filled from ESPN, so a reader sees `source: "espn"`. Every 429 is logged with its headers (`LIVE_FEED kalshi_429`).
- **If live betting ever loses a request to this,** turn the writer off first (unset the flag or stop the process). Nothing else depends on it: the readers fall back to ESPN when the file is stale or missing.

## Starting and stopping around games

The writer is cheap when idle, so run it all season and let it idle rather than scheduling start and stop times: no Kalshi batch calls without a live game, one ESPN read a minute per sport. Use `python scripts/run_live_feed_writer.py --supervise`: it restarts the writer when it exits (at most 6 starts in 10 minutes, then it logs `supervisor_giving_up` and stops) and logs `LIVE_FEED writer_exited rc=... after=...s`. Outside a sport's season, leave it out of `--sports`. Women's college basketball and college football exist in the code (`--sports ncaawb,ncaaf`) but are off by default.

Men's college basketball needs the game id map matcher (`syndicate/features/shared/game_id_map.py`, PR 492); without it the writer logs `LIVE_FEED college_off` and leaves college on ESPN. Only "certain" pairings are used.

## Dead-man alert

`scripts/check_live_feed_heartbeat.py` (read-only, no network; exit 0 healthy, 1 warn, 2 fail; silent while the flag is off) reads the writer's heartbeat file `<data_root>/live/writer_heartbeat.json`, which the writer rewrites every 10 seconds, and the feed files:

- `writer_dead` (fail): no heartbeat file, or it is older than 60 s (also true when a supervisor was killed along with the writer).
- `feed_stale:<sport>` (warn): the writer is up but a feed file with a game in progress has not been rewritten for 25 s (an unchanged feed is rewritten every 5 s).
- `kalshi_cooldown` (warn): the writer is up and Kalshi is in cool-down (running from ESPN).

To alert the way the rest of the fleet does, add one check to `scripts/local_watchdog.py` that runs `feed.deadman(data_root)` when the writer is loaded and turns a `fail` into the fleet's usual alert. That file belongs to fleet ops, so it was not changed here.

## Loading it (needs Amyn's yes, not a betting change)

1. Put `SYNDICATE_LIVE_FEED_WRITER=1` in `local_production.env`.
2. Run `run_live_feed_writer.py --supervise` as one more supervised process of the fleet (or on the laptop for a trial), writing under the fleet's `SYNDICATE_DATA_ROOT`. It does not run inside web.
3. Readers (Ask, pages) use the file only when `now - updated_at <= 15` and `now - read_at <= 20` for the game, otherwise ESPN.
Undo: unset the flag and stop the process.

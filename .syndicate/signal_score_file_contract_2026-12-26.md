# Shared scored list: file contract (draft 4, 2026-12-26)

Owner of the writer: decision-engine lane. Readers: Ask front, Bet slip, parlay page, rail. Web never computes a score; it reads these files. Betting change: no (display and record only). Default OFF; shadow first (written, not shown).

## Where and how written
- Directory: `<SYNDICATE_DATA_ROOT>/signal_score/` (add to `HOT_ARTIFACT_PATTERNS`).
- Writers: refresh-worker writes `phase: pregame`; live-odds-worker writes `phase: live`. Each file is written to a temp name in the same folder, fsynced, then renamed (atomic). A reader never sees half a file.
- Cadence: pregame every refresh tick; live every live-odds tick (about 30 s). Every file carries `updated_at` (UTC ISO); a reader treats a file older than `stale_after_s` (in the file, default 180 live / 1800 pregame) as stale and shows "not current".
- Switch: `SYNDICATE_SIGNAL_SCORE_WRITE` (absent = off). Reader switch belongs to the question engine.
- Missing file = no score shown, never a computed fallback.

## Files
1. `counts.json` (small, always loaded)
2. `top.json` (best N, loaded by Ask's front)
3. `games/<game_key>.json` (every line of one game, loaded when opened)
4. `graded.json` (stage records on graded results)

`game_key` = `<sport>|<YYYY-MM-DD>|<away>@<home>` lower case, ASCII, `|` replaced by `_` in the filename.

## counts.json
```
{ "schema": 1, "updated_at": "...", "stale_after_s": {"pregame":1800,"live":180},
  "model_version": "ss-0",
  "proven": { "any": false, "signals": [],            // each proven signal: {name, cell, n_games, gain_lb}
              "why_empty": "No signal has improved log loss on unseen games with its lower bound above 0 (4 tests, 2026-12-26). The chance used equals the market's chance, so nothing is promoted on a signal." },
  "stages": [   // one row per sport x phase x type
    { "sport":"nba","phase":"live","type":"prop",
      "all_lines":15938, "opportunity":0, "place":0,
      "blocked": {"opportunity": "no_proven_signal", "place": "no_opportunity"} } ],
  "record": { "opportunity": {"n":0,"roi_pct":null,"ci":null}, "place": {"n":0,"roi_pct":null,"ci":null} } }
```
`blocked.<stage>` is a code from this list so the page can say plainly why a stage is empty: `no_proven_signal`, `no_opportunity`, `fewer_than_3_families`, `price_gate`, `cell_tripped`, `stale_data`, `unclear_injury`, `same_game_contradiction`, `model_off`. Each code has a fixed sentence in `reason_text` (below); Ask may reword.
`reason_text`: object mapping every code used to one plain English sentence.

## top.json
```
{ "schema":1, "updated_at":"...", "model_version":"ss-0",
  "lists": [ { "sport":"nba","phase":"live","type":"prop","stage":"opportunity",   // stage 1 "all" lists are sorted by chance score minus its own uncertainty
              "items":[ <line> ... up to 10 ] } ],
  "per_game": { "<game_key>": [ <line> ... up to 3 ] } }
```
`stage` is one of `all`, `opportunity`, `place`. While the proven set is empty, `opportunity` and `place` lists are present and have `items: []` plus `"empty_because": "<code>"` and the sentence.

## <line> object
Identity: `key` (sport|date|away@home|type|stat|player-or-side|line|side), `event_id` (odds event id, doubles as quote-log id), `game_key`, `box_game_id` (NBA only, else null), `sport`, `phase`, `type` (`game`|`prop`), `market`, `stat`, `player`, `team`, `line`, `side`, `label` (short), `graded_id` (recommended bets `sport|key|phase`; logged bets `logged:<id>`).
Scores: `stage` (`all`|`opportunity`|`place`), `score` (0-100, of `p_use`), `uncertainty`, `p_market` (no-vig chance, null when under 2 two-sided books), `p_use` (chance used = `p_market` + proven adjustments; equal while none), `p_signals_only` (audit only, never used), `thresholds` {opportunity, place}.
Price (second score, never earns points): `best_price`, `best_book`, `book_updated_at`, `prices` [{book, price, updated_at}], `fee_net_ev_pct`, `honest_edge_pct`, `worst_price_to_take`, `price_gate` (`ok`|`gone`|`unknown`).
Why: `reason_code`, `reason_numbers` {}, `signals` [{name, family, points, direction, reason_code, age_s}] (points 0 until proven; context signals listed with `points:0`), `missing` [{what, effect}], `drop_if` [{condition, value}] (quote older than limit, price past worst price to take, injury status change, line move past X), `disqualifiers` [code].
Live (null for pregame): `live` {score_home, score_away, period, clock, possession, as_of, age_s, source}. All six values are copied as-is from the swings thread's live feed file, which already chooses between Kalshi and ESPN (it switches at 20 s). The scored-list worker applies no freshness rule of its own: `source` (`kalshi`|`espn`|`none`) and `age_s` are passed through, and the reader decides how to show age. `possession` is null when the feed has none. Each value is null on its own when absent; readers must not infer. (Feed file path and field names: to be confirmed with the swings thread.)
Exit plan: `exit` {even_out_price: number|null, trigger: null}. `trigger` stays null until the execution owner decides a rule for bets placed outside the rail.

## games/<game_key>.json
`{schema, updated_at, game_key, live: {...}|null, lines: [<line>, ...up to 200 by rank], truncated: bool, total_lines: n}`.

## graded.json
`{schema, updated_at, stages: [{stage, population:"recommended"|"logged", n, wins, losses, roi_pct, ci_95, n_games}], populations: recommended | logged (Ask singles) | logged_parlay (Ask tickets) }`. Logged bets are graded at the real price and stake with the same method as Suggested; reported separately from recommended (a different population). Individual bets are not copied into this file (stakes are private); only counts, hit rates and ROI.

## Plainly empty last stage
While `proven.any` is false: `stages[].place` and `opportunity` are 0 and `blocked` says why; `top.json` lists carry `empty_because`; the page must show the sentence from `reason_text`, not hide the stage.

## Ask side (question engine writes, I only read)
One bet log, settled 2026-12-26: Ask writes its bets to the manual ledger (`prediction_ledger`), the same store as the Bet slip's "I placed this". Ids start `ask:`, `source: "ask"`, joined to a scored line on `features_snapshot.line_key`. No `logged_bets.jsonl`. Stakes stay on the laptop's data disk, never in the repo or a PR.
- **Singles** grade like slip bets (same grader, real price and stake).
- **Parlays** have `bet_type: "parlay"` and their legs in `features_snapshot.legs`. Nothing grades them leg by leg yet; I own that grader: read-only, counts a ticket once (by ticket id), handles void legs (a void leg drops out and the payout is recomputed from the remaining legs, a ticket with all legs void is a push) and boosts (graded at the price actually received, with the boost shown separately). Output feeds `graded.json` as population `logged` (singles) and `logged_parlay` (tickets), with leg hit rates beside the ticket ROI.
- **Exposure:** the exposure reader stays as it is. Counting Ask bets in exposure would change betting, so that is a separate default-off item for the 01-05 list or later.

## Versioning
Add fields freely; never rename or change a field's meaning without bumping `schema`. Readers ignore unknown fields.

## Draft 2 changes (answers to the question engine thread's nine asks)
1. **Prose.** Per line: `reason_code` and `reason_numbers` from me; Ask owns the sentence templates. In `counts.json` I still supply one plain fallback sentence per code (`reason_text`), because the empty-stage message must not depend on Ask.
2. **box_game_id.** NBA now. NFL (ESPN id): supplied only when the missing-data thread's pregame table maps the odds event id to it; null until then. `event_id` stays the quote-log id.
3. **Stat values (one list, lower case).** NBA: `pts`, `reb`, `ast`, `threes`, `pra`. NFL: `rec`, `rec_yds`, `rush_yds`, `car`, `pass_yds`, `att`, `pass_td`, `comp`. Side is `over`|`under` for props and `home`|`away`|`over`|`under` for games. Other sports use the recorder's stat code; the first additions are listed in `counts.json` as `stats_seen`.
4. **Stage history.** `prev_stage` and `stage_changed_at` (UTC) on every line, kept in `signal_score/stage_state.json` (writer-owned, small).
5. **Game file.** `game_script` is supplied as numbers (market total, spread, sim margin and total, pace) plus `game_script_codes`; Ask writes the two lines. `correlation_group` on every line: `<team or game>:<stat family>` (e.g. `LAL:scoring`, `LAL:rebounding`, `game:total`).
6. **p_use** is null (never 0) with fewer than two books, as `p_market`.
7. **Live** block carries `age_s` and `source` from the swings feed file, as in draft 1.
8. **Price times.** Each price carries `updated_at` and `updated_at_basis` (`book` = the book's own clock, `capture` = our capture time). `book_updated_at` on the line is the best book's, with its basis.
9. **Logged bets.** Settled: one log, the manual ledger (`prediction_ledger`), ids `ask:...`, `source: "ask"`. See "Ask side" above.

## Draft 4: ids from the game-id map
`box_game_id` (the ESPN game id) is filled for every sport from `funnel_tables/game_id_map.csv` (missing-data thread, PR 492), one row per ESPN game, joined on `odds_event_id`. Only rows whose odds match grade is `certain` are used; any other grade, or a missing odds id, gives `box_game_id: null`. The map also carries `kalshi_milestone_id`; the line gets `kalshi_milestone_id` the same way (certain only, else null). NBA odds ids are already ESPN ids; college basketball and soccer use OddsAPI ids, so they join through the map. `event_id` stays the quote-log id. The map is read as a file on the data disk, never recomputed by the worker; a missing or old map means nulls, not a guess.

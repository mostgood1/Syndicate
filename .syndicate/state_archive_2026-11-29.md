# state.md archive, 2026-11-29: the previous [open-problems] section, verbatim

Replaced in `state.md` on 2026-11-29 (user "yes", 1:44 PM CST). The September CLV bullets and the lane-hook notes are
kept as history here too; their facts are shipped, not open problems.

## (archived) [open-problems] OPEN PROBLEMS as of 2026-11-28

- **The refresh-worker anon floor is UNNAMED** (`#423`). Allocator, GC-tracked
  objects, the board build and the MLB cards cache are all eliminated.
- **The 20:03:11Z OOM is UNEXPLAINED**, and the 3000 MB floor in front of MLB
  stays until it is.
- **Why the soccer pregame odds step fails is UNKNOWN.** No error observed.
- **Something allocates 493–878 MB in-process on refresh-worker and nothing knows
  what** (`#327` residual). Released within ~72s, arriving 11–42 min apart.
  `post_mlb_sim_tick` is a BYSTANDER. **Only counts have been measured, never
  bytes.**
- **`#312`'s `sync: false` protection is on `main` and live on NOTHING**, and the
  `blueprint_sync` mechanism remains untested — the only deploy carrying it was
  cancelled. That is the wrong experiment, not a null result.
- **Chronic instance restarts across the fortnight**, instance count dropping to
  0, pegged CPU. Cause unconfirmed.
- **MLB sim model-side as-of-ness is UNKNOWN.** The backtest is PIT-safe by
  replay, which says nothing about the model's own inputs.
- **`Daily Update`'s artifact-backup steps (12-13) have not executed since
  2026-07-15** `[verified 2026-08-19, #481]`. Three blockers stood in front of
  them and all three are now cleared: `ADMIN_TOKEN` (absent 07-16, added the
  same day), an account **billing lock** that killed every run 07-16..08-15
  before any step (3-second jobs, empty `steps[]`, no retrievable log — which is
  why the per-step API reported no failing step for that whole month), and the
  test step `#480` fixed. The step itself was also rebuilt (`#481`) and hand-run
  green against production. **Nothing has yet been proven END TO END by the
  workflow. The next scheduled 06:00Z run is the first; do not record the backup
  path as working until one shows both steps green.**
- **NBA / NHL / NCAAB feature point-in-time status UNKNOWN** — no harness reaches
  them.
- **NHL and soccer market anchoring** make those engines' market-relative
  evaluation partly circular. Quantify before believing any CLV number for them.

- **NFL / WNBA / NCAAF CLV CLOSES EXIST AS OF 2026-09-21 (web `de6da1b7`)** -- from the per-book quote
  log (`book_quotes`), for any market odds history lacks: 09-20 nfl 3,056 / wnba 4,116 resolved,
  ncaaf 09-19 board 5,346, all same-book; mlb's 4,947 history rows byte-identical. Unstarted games and
  in-play openings are refused by name (`not_started`, `opened_in_play`) on EVERY close source --
  `a720941d`, live on all three services (web `00cc059b` 19:25:27Z): mlb 2026-09-21 report read
  19:27:11Z had 0 resolved rows for unstarted games (971 of 1,102 before). Lane
  `clv-close-from-book-quotes`, CLOSED 2026-09-21.
- **`/api/ops/clv/report` WORKS AS OF 2026-08-15 19:36:45Z, and it produced this
  system's first unbiased CLV number.** It had been blind: the route runs on
  **web**, `load_openings` is a `path.exists()` on a local file, and web was
  answering refresh-worker's publish with `HTTP 403 FORBIDDEN` because web's
  `HOT_ARTIFACT_PATTERNS` lacked `reports/intelligence/clv_openings/*.jsonl`
  while the worker's had it. Shipping that one allowlist line to web
  (`bebe87c9`; also `baec34a8` on main — it had existed on NO main branch)
  flipped `PUBLISH_FAILED`×8/16h to `PUBLISH_OK` 15s after deploy, zero failures
  since. MLB 2026-08-15: `openings 0→520`, `resolved 0→293`, `same_book_n 0→144`.
- **CLV ON 2026-08-15 IS `-0.2714` (n=151, beat 27.2%), MLB, same-book AND
  pregame.** Web `c8810f45` live 21:58:19Z. Verified by recomputing the mean from
  the served rows at the same instant (`-0.2714` both ways). **PRELIMINARY —
  taken 21:5xZ, before the last first pitch (2026-08-16T01:40Z). NOT the settled
  number; the settled read was never taken (see OWED, below).**
- **THREE JOIN DEFECTS FOUND AND TWO FIXED, in order of severity:**
  1. **FIXED — `observed_transition` was side-blind.** `closing_price` is
     `entity`'s price and **`entity == home_team` on 18/18** stamped markets, so
     every away-side opening was differenced against the HOME close. A stamp is
     now used only when the opening IS the entity's side, else it falls through
     to the side-aware `last_pregame_quote` path. Measured: 20 refusals,
     `observed_transition` 48 -> 22, `same_book_n` 131 -> **151** (rows that were
     being discarded now resolve correctly).
  2. **FIXED — the headline counted in-play prices.** `close_age_seconds` is
     `(commence - stamp)`; negative means post-first-pitch. Now excluded and
     reported as `by_close_timing`. **The in-play bucket flipped sign between
     readings (-ve at 21:1xZ, `+0.7937` at 21:4xZ), so it was NOISE, not a bias**
     — the old code would have published `-0.0124` at 21:4xZ.
  3. **NOT FIXED — the odds-history feed transposes `home_line`/`away_line`.**
     Event `69928d29…` FanDuel spreads carried identical prices (`-205`/`+168`)
     under OPPOSITE labels at 06:02Z and 21:26Z. The line guard checks numeric
     equality, so it matched the wrong bet. **Severe per row, self-cancelling in
     aggregate** (the two extremes are a mirror pair; spreads n=42 mean `+0.515`
     median `0.000`; h2h/totals n=128 have zero |clv|>10). Corrupts
     per-recommendation CLV, variance, CIs and any "worst bets" list.
- **`clv_pct` per recommendation is NOT built** — the lane's original goal. The
  ledger's `PredictionResult.clv_pct` field exists and is never populated, which
  is why `/api/portfolio/summary` returns `avg_clv: null`.

- **Lane markers are per-session as of 2026-08-15.** `lane-guard.py` reads
  `.syndicate/.current-lane.<session_id>` first and falls back to the shared
  `.syndicate/.current-lane`. Write your slug to YOUR file; the global one is
  contended by every live session and will block edits to your own lane's
  files. Verified: global-only still blocks, per-session allows own lane,
  per-session naming a different lane still blocks.
- **Lane LOANS are honoured by all three lane hooks as of 2026-10-08** (`a99d1c1c`). `lane-guard`, `scope-guard` and `lane-postwrite-check` judge a `(LOAN from <lender>` on the borrower's `Files:` line against origin/main + local additions, and only when the lender truly holds the path (`lane_claims_source.honoured_loan`). Verified live in the primary tree: a borrower is allowed, a non-borrower is blocked; a self-granted loan still blocks/warns (tests).
- **lane-guard and scope-guard apply in DESKTOP-APP WORKTREES as of 2026-11-14** (`25ea482e4`). Until then, `is_exempt` exempted any path with a `.claude` segment, which covered every file under `<repo>/.claude/worktrees/<name>/`. It now judges a path relative to its own tree (`lane_claims.tree_relative`). Verified live, primary hook, 20:53Z: a claimed worktree edit got rc 2, and the ledger and harness got rc 0. A desktop session's marker is read from the PRIMARY `.syndicate/.current-lane.<sid>` (`lane_open.py` writes it there). One marker means one lane, so a session holding several lanes is blocked on the others' files. A section claim must be ONE comma-free parenthetical ending in `only` (`lane_claims._SECTION_RE`, fragments split on commas); anything else is a WHOLE-FILE claim, and on a shared file like `todo.md` one such claim blocks every other lane's section edit. Verified 2026-11-14 22:47Z: `syndicate-decision-engine`'s `(#736 section, plus ...)` was the only unscoped one of 26 todo.md holders; repaired `cabd980f0`, after which a worktree section edit got rc 0 and a claimed file still rc 2.


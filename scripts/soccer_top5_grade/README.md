Per-league grading of the top-five soccer leagues (research only, read-only on production data).

Inputs are copied to a scratch dir first (paths are constants at the top of `common.py`, `S`):
`sched/<league>.json` (api/schedule/schedule_2026.json), `led/*.jsonl` (live_gameline_ledger),
`pop/games.jsonl.gz` and `pop/props.jsonl.gz` (opportunity_population kind=game / kind=prop),
`logs/<league>.csv` (history/player_match_log_2026.csv). Run with `python -I` and low priority.
Findings: `.syndicate/findings_2026-12-24_soccer_top5_per_league_grade.md`.

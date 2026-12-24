Independent check of the Suggested record (2026-12-24, evaluation owner). Read-only, scratch scripts; they expect these files in the working directory:
`sg_all.jsonl` (ledger lines with sg true: `ssh syndicate-ro "grep -r -h -a -E --include=*.jsonl sg.:true <opportunity_population dir>"`), `state.json` (`suggested_set_state.json`),
`finals.json` and `nba_box.json` (ESPN scoreboards and box scores for 2026-10-13..12-25), `pl.jsonl` (decision_records pregame_lines, slimmed to key, lt, ct, last p_market).
Order: 01, 02, 03 (writes d.pkl), 04/05 (re-settle), 06 (writes d2.pkl), 07. Intervals: game-clustered bootstrap, 1,000 draws, seed 7.
Findings: .syndicate/findings_2026-12-24_suggested_record_check.md

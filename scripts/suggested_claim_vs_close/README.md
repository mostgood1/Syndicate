Read-only analysis behind `.syndicate/findings_2026-12-24_suggested_claimed_vs_realized.md` (each script takes the data directory as argv[1]).
Inputs, pulled with `ssh syndicate-ro` (reads only): `sg.jsonl` = lines with `"sg":true` from `data/reports/intelligence/opportunity_population/2026-1*.jsonl`;
`sss.json` = `data/reports/suggested_set/suggested_set_state.json`; `pl.jsonl` = every `decision_records/*.pregame_lines.jsonl.gz` piped through `slim.py`.
Order: `build.py` (joins graded outcome + closing consensus -> `joined.jsonl`), then `an.py`, `cal.py`, `split.py`, `holm.py`, `flb.py`, `shrink.py`.
Train = kickoff dates before 2026-12-01, test = from 2026-12-01. Intervals are bootstrapped or cluster-robust by game (event).

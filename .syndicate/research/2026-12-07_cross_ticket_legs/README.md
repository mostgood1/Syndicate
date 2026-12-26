# Cross-ticket leg calibration (cheat-sheets lane, 2026-12-07)

Read-only studies over ~/syndicate-prod/data/cheatsheets_cross/*.graded.json joined to <date>.json.
Run inside WSL at nice 19: `nice -n 19 python3 cs_cross_leg.py`.

- cs_cross_cal.py: ticket record by (kind, scope) -- win rate vs mean p_joint, units, ROI.
- cs_cross_leg.py: per UNIQUE leg calibration by (kind, sport, leg kind, football market).
- cs_cross_rush.py: every graded NFL rushing leg with p, result, actual.

Pre-registered forward read (lanes.md cheat-sheets block, 006bd36ae): NFL rushing legs 12-08..12-28; build a
default-off exclusion only if 20+ new unique legs hit at or below p minus 15pp. Read on 12-29: restrict the glob
to dates >= 2026-12-08.

Dry run 2026-12-26 (nfl-games owner, copies of the fleet files via the read-only login, `cs_cross_rush.py <root> 2026-12-08`): runs clean.
Through 12-24's grades there are 4 unique graded NFL rushing legs since 12-08 (2 won, mean p 0.61, hit 0.50), so the 20-leg bar is far off
unless weeks 17-18 add many; expect "not enough legs, no build" on 12-29. Command for the read: `python cs_cross_rush.py ~/syndicate-prod/data/cheatsheets_cross 2026-12-08`.

# Cross-ticket leg calibration (cheat-sheets lane, 2026-12-07)

Read-only studies over ~/syndicate-prod/data/cheatsheets_cross/*.graded.json joined to <date>.json.
Run inside WSL at nice 19: `nice -n 19 python3 cs_cross_leg.py`.

- cs_cross_cal.py: ticket record by (kind, scope) -- win rate vs mean p_joint, units, ROI.
- cs_cross_leg.py: per UNIQUE leg calibration by (kind, sport, leg kind, football market).
- cs_cross_rush.py: every graded NFL rushing leg with p, result, actual.

Pre-registered forward read (lanes.md cheat-sheets block, 006bd36ae): NFL rushing legs 12-08..12-28; build a
default-off exclusion only if 20+ new unique legs hit at or below p minus 15pp. Read on 12-29: restrict the glob
to dates >= 2026-12-08.

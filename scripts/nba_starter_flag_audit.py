"""Audit pregame_expected_minutes starter flags against ESPN box-score starters (area nba-props, 2026-12-23).
Usage: python scripts/nba_starter_flag_audit.py <pem_dir> <player_checks_dir> <from> <to> <out.csv>
pem_dir: pregame_expected_minutes_<date>.csv copied as <date>.csv; player_checks_dir: rotation_stints/player_checks_<date>.csv as <date>.csv.
Writes every ACTUAL starter whose source row has is_starter False, with starter_prob and box minutes."""
import glob, sys
import pandas as pd
pem_dir, pc_dir, d0, d1, out = sys.argv[1:6]
pem = pd.concat([pd.read_csv(f) for f in glob.glob(pem_dir + "/*.csv")])
pc = pd.concat([pd.read_csv(f) for f in glob.glob(pc_dir + "/*.csv")])
pc = pc[pc.date.between(d0, d1) & (pc.starter == 1)]
m = pc.merge(pem[["date", "player_name", "starter_prob", "is_starter"]], on=["date", "player_name"], how="left")
bad = m[m.is_starter == False][["date", "team", "player_name", "starter_prob", "box_minutes"]]  # noqa: E712
bad.sort_values(["date", "team"]).to_csv(out, index=False)
print(f"actual starters {len(m)}, flagged non-starter {len(bad)}, no source row {int(m.starter_prob.isna().sum())}")

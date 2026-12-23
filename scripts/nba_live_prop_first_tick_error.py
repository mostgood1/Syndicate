"""First-tick live projection error by player (area nba-props, 2026-12-23): liveProjection at a player's first logged tick
minus his final box-score stat. Usage: python scripts/nba_live_prop_first_tick_error.py <data_root> <from> <to> <out.csv>
Reads <data_root>/live_evidence/nba/<date>.props.jsonl and nba_source/data/processed/player_logs.csv."""
import glob, json, sys
import pandas as pd
root, d0, d1, out = sys.argv[1:5]
L = pd.read_csv(root + "/nba_source/data/processed/player_logs.csv", usecols=["PLAYER_NAME", "GAME_DATE", "PTS", "REB", "AST", "MIN"])
act = {(r.PLAYER_NAME, r.GAME_DATE): r for r in L.itertuples()}
rows = []
for fn in sorted(glob.glob(root + "/live_evidence/nba/*.props.jsonl")):
    d = fn.split("/")[-1][:10]
    if not d0 <= d <= d1:
        continue
    seen = {}
    for ln in open(fn):
        r = json.loads(ln)
        for p in r["props"]:
            f = p["f"]
            if f["prop"] in ("player_points", "player_rebounds", "player_assists"):
                seen.setdefault((f["playerName"], f["prop"], r["event_id"]), []).append((r["t"], f["actualSoFar"], f["liveProjection"]))
    for (n, m, e), v in seen.items():
        a = act.get((n, d))
        if a is None:
            continue
        fin = {"player_points": a.PTS, "player_rebounds": a.REB, "player_assists": a.AST}[m]
        v = sorted(v)
        for lab, i in (("first", 0), ("mid", len(v) // 2)):
            t, so, pr = v[i]
            if pr is not None and so is not None:
                rows.append((d, n, m, lab, so, pr, fin, a.MIN))
R = pd.DataFrame(rows, columns=["d", "n", "m", "lab", "so", "proj", "final", "min"])
R["err"] = R.proj - R.final
R.to_csv(out, index=False)
print(R.groupby(["m", "lab"]).err.agg(["size", "mean"]))

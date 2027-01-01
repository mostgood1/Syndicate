"""NBA position-level matchup features as of each play's slate. Reads NO outcome column of the fact table.
usage: python -I scripts/sport_reason_matchup_pos_features_nba.py <facts_props_nba.csv.gz> <player_logs.csv> <rosters_2025-26.csv> <rosters_2026-27.csv> <out.csv>

Position group = first letter of the roster position (G, F, C). For the opponent T, group P and stat S (points, rebounds, assists, threes, steals, blocks or the combo sum):
  allowed(T, P, S) = mean over T's games THIS SEASON before the slate of the total S produced against T by players in group P (needs >= 8 games).
  The 30 teams are ranked on that number on the slate's as-of table. Bottom quarter (rank <= 8 of the teams with >= 8 games; fewest allowed) = tough; top quarter (rank >= n - 7) = soft.
  A play fires OVER against a soft matchup and UNDER against a tough one."""
import sys
import numpy as np
import pandas as pd

STAT = {"player_points": ["PTS"], "player_rebounds": ["REB"], "player_assists": ["AST"], "player_threes": ["FG3M"], "player_steals": ["STL"], "player_blocks": ["BLK"],
        "player_points_rebounds": ["PTS", "REB"], "player_points_assists": ["PTS", "AST"], "player_rebounds_assists": ["REB", "AST"], "player_points_rebounds_assists": ["PTS", "REB", "AST"]}
MIN_GAMES = 8


def main(facts, logs, r1, r2, out):
    lg = pd.read_csv(logs, low_memory=False)
    lg["PLAYER_ID"] = pd.to_numeric(lg["PLAYER_ID"], errors="coerce")
    lg["GAME_DATE"] = lg["GAME_DATE"].astype(str).str[:10]
    lg["OPP"] = lg["MATCHUP"].astype(str).str.split().str[-1]
    for c in ["PTS", "REB", "AST", "FG3M", "STL", "BLK", "MIN"]:
        lg[c] = pd.to_numeric(lg[c], errors="coerce")
    lg = lg[lg["MIN"].fillna(0) > 0]
    ro = pd.concat([pd.read_csv(r1), pd.read_csv(r2)])
    ro["PLAYER_ID"] = pd.to_numeric(ro["PLAYER_ID"], errors="coerce")
    pos = ro.dropna(subset=["PLAYER_ID", "POSITION"]).drop_duplicates("PLAYER_ID", keep="last").set_index("PLAYER_ID")["POSITION"].astype(str).str[0]
    lg["GRP"] = lg["PLAYER_ID"].map(pos)
    print("log rows", len(lg), "without a position", int(lg.GRP.isna().sum()))
    lg = lg[lg.GRP.isin(["G", "F", "C"]) & (lg["SEASON"] == "2026-27")]
    # per (opponent team, game date, group): total of each stat produced against the opponent
    gt = lg.groupby(["OPP", "GAME_DATE", "GRP"])[["PTS", "REB", "AST", "FG3M", "STL", "BLK"]].sum().reset_index()
    d = pd.read_csv(facts, low_memory=False, usecols=["slate", "game_id", "market", "player_id", "opponent", "line_t3h"])
    d["player_id"] = pd.to_numeric(d["player_id"], errors="coerce")
    d["GRP"] = d["player_id"].map(pos)
    res = []
    cache = {}
    for slate in sorted(d.slate.unique()):
        prior = gt[gt.GAME_DATE < slate]
        ng = prior.groupby("OPP").GAME_DATE.nunique()
        cache[slate] = (prior, ng)
    table = {}

    def allowed_table(slate, grp, market):
        key = (slate, grp, market)
        if key not in table:
            prior, ng = cache[slate]
            g = prior[prior.GRP == grp]
            sv = g.assign(v=g[STAT[market]].sum(axis=1)).groupby("OPP")["v"].sum()
            tot = sv / ng.reindex(sv.index)
            ok = ng[ng >= MIN_GAMES].index
            table[key] = tot[tot.index.isin(ok)].dropna()
        return table[key]

    for r in d.itertuples(index=False):
        row = {"mp_rank": np.nan, "mp_n_teams": np.nan, "mp_allowed": np.nan, "mp_dir": 0.0}
        if r.market in STAT and r.GRP in ("G", "F", "C"):
            tot = allowed_table(r.slate, r.GRP, r.market)
            if r.opponent in tot.index and len(tot) >= 20:
                rank = int(tot.rank(method="average")[r.opponent])      # 1 = fewest allowed
                n = len(tot)
                row.update(mp_rank=rank, mp_n_teams=n, mp_allowed=float(tot[r.opponent]), mp_dir=(1.0 if rank >= n - 7 else -1.0 if rank <= 8 else 0.0))
        res.append(row)
    f = pd.concat([d.reset_index(drop=True), pd.DataFrame(res)], axis=1)
    f.to_csv(out, index=False)
    print(len(f), "plays; with a rank", int(f.mp_rank.notna().sum()), "; fires over (soft)", int((f.mp_dir > 0).sum()), "under (tough)", int((f.mp_dir < 0).sum()), "; no position", int(f.GRP.isna().sum()))


if __name__ == "__main__":
    main(*sys.argv[1:6])

"""NBA `history` kind features, built from the player logs as of each play's slate (games on EARLIER dates only). Reads NO outcome column.
usage: python -I scripts/sport_reason_history_features_nba.py <facts_props_nba.csv.gz> <player_logs.csv> <out.csv>

For a play (player, market, slate, line at 3 h):
  stat series = the market's stat (points, rebounds, assists, threes, steals, blocks, or the combo sum) over his logged games before the slate (2025-26 and 2026-27 logs).
  s    = baseline: this season's mean if >= 8 games this season, else the mean of his last 40 games.
  r_N  = mean of his last N games (N = 5, 10, 20), needs n_N = min(N, games) >= 5.
  m_N  = (n_N * r_N + K * s) / (n_N + K), K = 10   (a short sample is pulled toward his level)
  sd   = standard deviation of the stat over his last 20 games (>= 5 games), floored at 0.5.
  z_N  = (m_N - line) / sd            how far the recent rate sits past the line, in his own spread
  vs opponent: his games against tonight's opponent in both logs; n_opp >= 3 required; m_opp = (n_opp * mean_opp + 5 * s) / (n_opp + 5); z_opp = (m_opp - s) / sd."""
import sys
import numpy as np
import pandas as pd

STAT = {"player_points": ["PTS"], "player_rebounds": ["REB"], "player_assists": ["AST"], "player_threes": ["FG3M"], "player_steals": ["STL"], "player_blocks": ["BLK"],
        "player_points_rebounds": ["PTS", "REB"], "player_points_assists": ["PTS", "AST"], "player_rebounds_assists": ["REB", "AST"], "player_points_rebounds_assists": ["PTS", "REB", "AST"]}
K = 10.0
K_OPP = 5.0
MIN_N = 5
MIN_OPP = 3


def load_logs(path):
    d = pd.read_csv(path, low_memory=False)
    d["GAME_DATE"] = d["GAME_DATE"].astype(str).str[:10]
    d["PLAYER_ID"] = pd.to_numeric(d["PLAYER_ID"], errors="coerce").astype("Int64").astype(str)
    d["OPP"] = d["MATCHUP"].astype(str).str.split().str[-1]
    for c in ["PTS", "REB", "AST", "FG3M", "STL", "BLK", "MIN"]:
        d[c] = pd.to_numeric(d[c], errors="coerce")
    d = d[d["MIN"].fillna(0) > 0].sort_values(["PLAYER_ID", "GAME_DATE", "GAME_ID"])
    return {pid: g.reset_index(drop=True) for pid, g in d.groupby("PLAYER_ID", sort=False)}


def features(g, market, slate, line, opp):
    """One play's features from his log `g` (all games) as of `slate`. Returns a dict; missing pieces are NaN, never 0."""
    out = {k: np.nan for k in ("n_prior", "s", "sd", "r5", "r10", "r20", "m5", "m10", "m20", "z5", "z10", "z20", "n_opp", "m_opp", "z_opp")}
    cols = STAT.get(market)
    if cols is None or g is None:
        return out
    prior = g[g["GAME_DATE"] < slate]
    out["n_prior"] = len(prior)
    if len(prior) < MIN_N:
        return out
    x = prior[cols].sum(axis=1, min_count=len(cols)).to_numpy(float)
    ok = ~np.isnan(x)
    prior, x = prior[ok], x[ok]
    if len(x) < MIN_N:
        return out
    season = prior["SEASON"].iloc[-1]
    xs = x[(prior["SEASON"] == season).to_numpy()]
    s = float(xs.mean()) if len(xs) >= 8 else float(x[-40:].mean())
    last20 = x[-20:]
    sd = max(float(last20.std(ddof=1)) if len(last20) >= 2 else 0.5, 0.5)
    out.update(s=s, sd=sd)
    for n in (5, 10, 20):
        use = x[-n:]
        if len(use) >= MIN_N:
            r = float(use.mean())
            m = (len(use) * r + K * s) / (len(use) + K)
            out[f"r{n}"], out[f"m{n}"], out[f"z{n}"] = r, m, (m - line) / sd
    mo = (prior["OPP"] == opp).to_numpy()
    if mo.sum() >= MIN_OPP:
        xo = x[mo]
        m = (len(xo) * float(xo.mean()) + K_OPP * s) / (len(xo) + K_OPP)
        out.update(n_opp=int(mo.sum()), m_opp=m, z_opp=(m - s) / sd)
    else:
        out["n_opp"] = int(mo.sum())
    return out


def main(facts, logs, out):
    d = pd.read_csv(facts, low_memory=False, usecols=["slate", "game_id", "market", "player_id", "player_label", "line_t3h", "opponent", "stat_l5", "stat_l10", "games_prior_total"])
    d["player_id"] = pd.to_numeric(d["player_id"], errors="coerce").astype("Int64").astype(str)
    logs_by = load_logs(logs)
    rows = [features(logs_by.get(r.player_id), r.market, r.slate, float(r.line_t3h), r.opponent) for r in d.itertuples(index=False)]
    f = pd.concat([d.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
    f.to_csv(out, index=False)
    print(len(f), "plays")
    for c in ("z5", "z10", "z20", "z_opp"):
        print(c, "present", int(f[c].notna().sum()), "fires (|z|>=0.25)", int((f[c].abs() >= 0.25).sum()))
    cmp = f[f["stat_l5"].notna() & f["r5"].notna()]
    print("consistency with the table's own stat_l5 (any season, before the slate):", int((abs(cmp.r5 - cmp.stat_l5) < 0.051).sum()), "of", len(cmp))


if __name__ == "__main__":
    main(*sys.argv[1:4])

"""Does how an NBA game is being played (pace so far, the last five minutes, runs, fouls, free throws, turnovers) predict the points still to come
beyond the pregame total, the score and the clock?  Held-out: train 2023-24 and 2024-25, test 2025-26.

  python scripts/nba_live_form_study.py --events DIR (nba_events_<season>.csv.gz) --odds OddsData.sqlite

Checkpoints at 12, 18, 24 (half), 30 and 36 minutes played. Targets: points scored from the checkpoint to the end of the half (checkpoints before the half) and to the end
of regulation. Pregame OU and spread come from OddsData.sqlite, joined to the event log by the final score (unique pairs per season only).
Feature sets: base = pregame OU, spread, minutes played, score so far, margin; form = base + pace ahead of the line, last-5-minute points, net run, fouls,
free-throw attempts, turnovers, players with 4+ fouls. Report: RMSE of each on the test season, and the share of the gain.
"""
import argparse, sqlite3, warnings
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor as H
from sklearn.linear_model import RidgeCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
warnings.filterwarnings("ignore")
CP = (720, 1080, 1440, 1800, 2160)
SEASONS = {"2023_24": ("2023-24", "train"), "2024_25": ("2024-25", "train"), "2025_26": ("odds_2025-26", "test")}


def game_rows(g):
    g = g.sort_values(["period", "seq"]) if "seq" in g else g
    g = g[g.period <= 4]
    se = g.sec_elapsed.values.astype(float); hs = g.home_score.values.astype(float); as_ = g.away_score.values.astype(float)
    tot = hs + as_
    kind = g.kind.values; side = g.side.values
    def at(t):
        i = int(np.searchsorted(se, t, side="right")) - 1
        return max(i, 0)
    end = at(2880); half = at(1440)
    out = []
    for cp in CP:
        i = at(cp); j = at(max(cp - 300, 0))
        k = slice(0, i + 1)
        fouls = (kind[k] == "foul")
        pf = pd.Series(g.p1_id.values[k][fouls]).value_counts()
        # net run: home minus away points in the last 5 minutes
        run = (hs[i] - hs[j]) - (as_[i] - as_[j])
        r = {"cp": cp, "so_far": tot[i], "margin": hs[i] - as_[i], "last5": tot[i] - tot[j], "run": run, "fouls": int(fouls.sum()),
             "fta": int(np.isin(kind[k], ["ft_made", "ft_miss"]).sum()), "tov": int((kind[k] == "turnover").sum()), "foul4": int((pf >= 4).sum()),
             "rest_game": tot[end] - tot[i], "rest_half": (tot[half] - tot[i]) if cp < 1440 else np.nan}
        out.append(r)
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--events", required=True); ap.add_argument("--odds", required=True); a = ap.parse_args()
    c = sqlite3.connect(a.odds)
    rows = []
    for key, (tab, split) in SEASONS.items():
        o = pd.read_sql(f'select Date,Home,Away,OU,Spread,Points,Win_Margin from "{tab}"', c)
        o["hs"] = (o.Points + o.Win_Margin) / 2; o["as"] = (o.Points - o.Win_Margin) / 2
        o = o.drop_duplicates(["hs", "as"], keep=False).set_index(["hs", "as"])
        ev = pd.read_csv(f"{a.events}/nba_events_{key}.csv.gz", usecols=["game_id", "phase", "seq", "period", "sec_elapsed", "kind", "p1_id", "side", "away_score", "home_score"], low_memory=False)
        ev = ev[ev.phase.isin(["reg", "regular"])]
        for gid, g in ev.groupby("game_id"):
            g4 = g[g.period <= 4]
            fin = g4.sort_values("seq").iloc[-1]
            k = (float(fin.home_score), float(fin.away_score))
            if k not in o.index or g4.sec_elapsed.max() < 2870:
                continue
            ln = o.loc[k]
            for r in game_rows(g.sort_values("seq")):
                r.update(game=gid, split=split, ou=float(ln.OU), spread=float(ln.Spread))
                rows.append(r)
    D = pd.DataFrame(rows)
    D["pace_ahead"] = D.so_far - D.ou * D.cp / 2880.0
    D["absmargin"] = D.margin.abs(); D["left"] = 2880 - D.cp
    BASE = ["ou", "spread", "cp", "so_far", "absmargin"]
    FORM = BASE + ["pace_ahead", "last5", "run", "fouls", "fta", "tov", "foul4"]
    print("games", D.game.nunique(), "rows", len(D), "test games", D[D.split == "test"].game.nunique())
    for tgt in ("rest_half", "rest_game"):
        print(f"\n== {tgt}")
        for cp in CP:
            S = D[D.cp == cp].dropna(subset=[tgt])
            if S.empty: continue
            tr, te = S[S.split == "train"], S[S.split == "test"]
            res = {}
            for lab, cols in (("base", BASE), ("form", FORM)):
                m = make_pipeline(StandardScaler(), RidgeCV(alphas=[1, 10, 100, 1000])).fit(tr[cols], tr[tgt])
                res[lab] = float(np.sqrt(((te[tgt] - m.predict(te[cols])) ** 2).mean()))
            sd = float(te[tgt].std())
            print(f"{cp // 60:2d} min played  test n={len(te)}  sd {sd:.2f}  rmse base {res['base']:.3f}  +form {res['form']:.3f}  gain {res['base'] - res['form']:+.3f} ({(res['base'] - res['form']) / res['base'] * 100:+.2f}%)")
    # which form features carry weight at half for the rest of the game
    S = D[(D.cp == 1440)]
    tr = S[S.split == "train"]
    m = make_pipeline(StandardScaler(), RidgeCV(alphas=[10, 100, 1000])).fit(tr[FORM], tr.rest_game)
    print("\nstandardised ridge weights at the half (rest of game):", dict(zip(FORM, m[-1].coef_.round(2))))
    D.to_pickle("nba_form.pkl")


if __name__ == "__main__":
    main()

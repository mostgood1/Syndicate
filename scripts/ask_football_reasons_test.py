"""Do football reasons predict results beyond the DraftKings line? Usage: python scripts/ask_football_reasons_test.py rows.csv [train_through_week]
rows.csv from scripts/ask_under_backtest.py (DK over/under pairs, 2026 weeks 4-15). Reasons, each knowable before kickoff: recent volume trend (targets / carries / attempts last 3 vs last 6),
snap share (last 3) and its trend, target share (last 3), the opponent's defense (what it allowed per game of that stat over its last 6, vs the league), game script (the team's expected margin and
implied team total from the schedule line), and teammates out (the last-6 volume of teammates listed Out or Doubtful that week). Logistic on logit(book) + a reason, fitted on earlier weeks, scored on later ones."""
import os, re, sys, glob, unicodedata
import numpy as np, pandas as pd
from scipy.optimize import minimize

PACK = os.path.expanduser("~/nfl_history_pack")
rows = pd.read_csv(sys.argv[1]); cut = int(sys.argv[2]) if len(sys.argv) > 2 else 9
rows = rows[rows.actual != rows.line].copy(); rows["y"] = (rows.actual > rows.line).astype(float)
def nk(n):
    s = unicodedata.normalize("NFKD", str(n or "")).encode("ascii", "ignore").decode().lower().replace(".", "")
    return re.sub(r"\s+(jr|sr|ii|iii|iv)$", "", re.sub(r"[^a-z ]", "", s)).strip()
cols = ["player_id", "player_display_name", "position", "season", "week", "season_type", "team", "opponent_team", "targets", "target_share", "carries", "attempts", "receptions", "receiving_yards", "rushing_yards", "passing_yards", "passing_tds"]
st = pd.concat([pd.read_csv(f, usecols=lambda c: c in cols) for f in sorted(glob.glob(f"{PACK}/stats_player/stats_player_week_*.csv.gz"))], ignore_index=True)
st = st[(st.season_type == "REG") & (st.season >= 2018)].sort_values(["player_id", "season", "week"]).reset_index(drop=True)
st["nk"] = st.player_display_name.map(nk)
g = st.groupby("player_id")
VOL = {"rec": "targets", "rec_yds": "targets", "car": "carries", "rush_yds": "carries", "att": "attempts", "pass_yds": "attempts", "pass_td": "attempts"}
for c in ("targets", "carries", "attempts", "target_share"):
    st[c + "_m3"] = g[c].transform(lambda s: s.shift().rolling(3, min_periods=2).mean())
    st[c + "_m6"] = g[c].transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
# snaps
sn_all = pd.concat([pd.read_csv(f, usecols=["season", "week", "player", "team", "offense_pct", "game_type"]) for f in sorted(glob.glob(f"{PACK}/snap_counts/snap_counts_*.csv.gz"))], ignore_index=True)
sn = sn_all[sn_all.game_type == "REG"].copy(); sn["nk"] = sn.player.map(nk)
sn_s = sn.sort_values(["nk", "team", "season", "week"])
sg = sn_s.groupby(["nk", "team"]).offense_pct
sn_s["snap_m3"] = sg.transform(lambda s: s.shift().rolling(3, min_periods=2).mean()); sn_s["snap_m6"] = sg.transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
st = st.merge(sn_s[["nk", "team", "season", "week", "snap_m3", "snap_m6"]].drop_duplicates(["nk", "team", "season", "week"]), on=["nk", "team", "season", "week"], how="left")
# opponent defense: what each defense allowed per game (sum over the opposing offense's players), trailing 6 games, as of the week
tg = st.groupby(["opponent_team", "season", "week"])[["receptions", "receiving_yards", "carries", "rushing_yards", "attempts", "passing_yards", "passing_tds"]].sum().reset_index().sort_values(["opponent_team", "season", "week"])
for c in ["receptions", "receiving_yards", "carries", "rushing_yards", "attempts", "passing_yards", "passing_tds"]:
    tg[c + "_allow6"] = tg.groupby("opponent_team")[c].transform(lambda s: s.shift().rolling(6, min_periods=3).mean())
lg_ = tg[tg.season == 2026].groupby("week")[[c + "_allow6" for c in ["receptions", "receiving_yards", "carries", "rushing_yards", "attempts", "passing_yards", "passing_tds"]]].transform("mean")
ALLOW = {"rec": "receptions", "rec_yds": "receiving_yards", "car": "carries", "rush_yds": "rushing_yards", "att": "attempts", "pass_yds": "passing_yards", "pass_td": "passing_tds"}
# script
sch = pd.read_csv(f"{PACK}/schedules/schedules_games.csv.gz", usecols=["season", "week", "game_type", "home_team", "away_team", "spread_line", "total_line"])
sch = sch[(sch.season == 2026) & (sch.game_type == "REG")]
tm = pd.concat([sch.assign(team=sch.home_team, margin=sch.spread_line), sch.assign(team=sch.away_team, margin=-sch.spread_line)])[["week", "team", "margin", "total_line"]]
tm["implied"] = tm.total_line / 2 + tm.margin / 2
# injuries (week-of report): teammates out
inj = pd.read_csv(f"{PACK}/injuries/injuries_2026.csv.gz", usecols=["week", "team", "gsis_id", "report_status", "game_type"])
inj = inj[inj.report_status.isin(["Out", "Doubtful"])][["week", "team", "gsis_id"]].drop_duplicates()
s26 = st[st.season == 2026].copy()
out = []
for r in rows.itertuples():
    out.append((r.date,))
# join rows to the player's feature row
key = s26.drop_duplicates(["nk", "week"]).set_index(["nk", "week"])
rows["nk"] = rows.player.map(nk)
rows = rows.join(key[["player_id", "team", "opponent_team", "targets_m3", "targets_m6", "carries_m3", "carries_m6", "attempts_m3", "attempts_m6", "target_share_m3", "snap_m3", "snap_m6"]], on=["nk", "week"])
rows = rows.dropna(subset=["team", "opponent_team"])
rows["vol3"] = [getattr(r, VOL[r.stat] + "_m3") for r in rows.itertuples()]; rows["vol6"] = [getattr(r, VOL[r.stat] + "_m6") for r in rows.itertuples()]
rows["vol_trend"] = rows.vol3 - rows.vol6
rows["snap_trend"] = rows.snap_m3 - rows.snap_m6
rows = rows.rename(columns={"snap_m3": "snap3", "target_share_m3": "share3"})
# opponent allowed (z vs league that week)
tgi = tg[tg.season == 2026].set_index(["opponent_team", "week"]); lgi = lg_.set_index(tg[tg.season == 2026].set_index(["opponent_team", "week"]).index) if False else None
lgmean = tg[tg.season == 2026].groupby("week")[[c + "_allow6" for c in ALLOW.values()]].mean()
sd = tg[tg.season == 2026][[c + "_allow6" for c in ALLOW.values()]].std()
def allow_z(r):
    c = ALLOW[r.stat] + "_allow6"
    try: return (tgi.loc[(r.opponent_team, r.week), c] - lgmean.loc[r.week, c]) / sd[c]
    except KeyError: return np.nan
rows["opp_allow_z"] = [allow_z(r) for r in rows.itertuples()]
rows = rows.merge(tm.rename(columns={"margin": "team_margin"}), on=["week", "team"], how="left")
# teammates out: sum of last-6 volume of teammates listed Out/Doubtful that week
allw = pd.MultiIndex.from_product([s26.player_id.unique(), range(1, 19)], names=["player_id", "week"])
vol_of = s26.drop_duplicates(["player_id", "week"]).set_index(["player_id", "week"])[["targets_m6", "carries_m6", "attempts_m6"]].reindex(allw).groupby(level=0).ffill()   # a player who missed the week keeps his last known volume
inj_by = inj.groupby(["week", "team"]).gsis_id.apply(list).to_dict()
def vacuum(r):
    tot = 0.0
    for pid in inj_by.get((r.week, r.team), []):
        if pid == r.player_id: continue
        try:
            x = vol_of.loc[(pid, r.week), VOL[r.stat] + "_m6"]
            tot += 0.0 if x != x else float(x)
        except KeyError:
            continue
    return tot
rows["vacuum"] = [vacuum(r) for r in rows.itertuples()]
rows["lg_book"] = np.log(np.clip(rows.book_o, 1e-4, 1 - 1e-4) / (1 - np.clip(rows.book_o, 1e-4, 1 - 1e-4)))
FEATS = ["vol_trend", "snap3", "snap_trend", "share3", "opp_allow_z", "team_margin", "implied", "vacuum"]
sg = lambda z: 1 / (1 + np.exp(-z)); eps = 1e-6
ll = lambda p, y: float(-np.mean(y * np.log(np.clip(p, eps, 1)) + (1 - y) * np.log(np.clip(1 - p, eps, 1))))
def fit(tr, feats, l2=300.0):
    X = np.c_[np.ones(len(tr)), tr.lg_book.values, *[tr[f].values for f in feats]]
    w0 = np.r_[0, 1, np.zeros(len(feats))]
    pen = np.r_[0, 0, np.full(len(feats), l2 / max(1, len(tr)))]
    r = minimize(lambda w: ll(sg(X @ w), tr.y.values) + float(pen @ (w ** 2)), w0, method="BFGS")
    return r.x
def pred(w, te, feats):
    return sg(np.c_[np.ones(len(te)), te.lg_book.values, *[te[f].values for f in feats]] @ w)
GROUPS = {"catches + receiving yards": ("rec", "rec_yds"), "carries + rushing yards": ("car", "rush_yds"), "passing (att, yards, TDs)": ("att", "pass_yds", "pass_td")}
print(f"rows with features: {len(rows)}; train weeks <= {cut}, test weeks > {cut}")
for gname, stats in GROUPS.items():
    d = rows[rows.stat.isin(stats)].copy()
    fs = [f for f in FEATS if f in d.columns and d[f].notna().mean() > 0.6 and not (f in ("share3",) and stats[0] != "rec") and not (f in ("opp_allow_z",) and False)]
    d = d.dropna(subset=fs)
    mu, sdv = d[d.week <= cut][fs].mean(), d[d.week <= cut][fs].std().replace(0, 1)
    d[fs] = (d[fs] - mu) / sdv
    tr, te = d[d.week <= cut], d[d.week > cut]
    base_w = fit(tr, []); base = ll(pred(base_w, te, []), te.y.values)
    full_w = fit(tr, fs); full = ll(pred(full_w, te, fs), te.y.values)
    # bootstrap by event for the test improvement of the full model
    ev = te.event.unique(); rng = np.random.default_rng(1); pb, pf = pred(base_w, te, []), pred(full_w, te, fs)
    imp = []
    for _ in range(300):
        pick = rng.choice(ev, len(ev)); idx = np.concatenate([np.where(te.event.values == e)[0] for e in pick])
        imp.append(ll(pb[idx], te.y.values[idx]) - ll(pf[idx], te.y.values[idx]))
    print(f"\n=== {gname}: train n {len(tr)}, test n {len(te)} (games {te.event.nunique()})")
    print(f"  test log loss: book (recalibrated) {base:.4f}; book + all reasons {full:.4f}; improvement {base - full:+.4f}  [95% {np.percentile(imp, 2.5):+.4f}, {np.percentile(imp, 97.5):+.4f}]")
    print("  one reason at a time (test improvement over the book alone, coefficient in std units on the over side, fitted on train):")
    for f in fs:
        w = fit(tr, [f]); p = pred(w, te, [f])
        imp1 = []
        for _ in range(200):
            pick = rng.choice(ev, len(ev)); idx = np.concatenate([np.where(te.event.values == e)[0] for e in pick])
            imp1.append(ll(pb[idx], te.y.values[idx]) - ll(p[idx], te.y.values[idx]))
        print(f"    {f:12s} coef {w[2]:+.3f}  improvement {base - ll(p, te.y.values):+.5f}  [95% {np.percentile(imp1, 2.5):+.5f}, {np.percentile(imp1, 97.5):+.5f}]")
    # simplest read: when the reason points one way, does the over rate beat the book's number?
    print("  residual (actual over rate minus book's over number) in the test weeks, by quartile of each reason:")
    for f in fs:
        q = pd.qcut(te[f], 4, labels=False, duplicates="drop")
        res = (te.y - te.book_o).groupby(q).agg(["mean", "count"])
        print(f"    {f:12s} " + "  ".join(f"Q{int(i) + 1}: {m * 100:+.1f} pts (n{int(c)})" for i, (m, c) in res.iterrows()))

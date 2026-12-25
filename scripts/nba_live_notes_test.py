#!/usr/bin/env python3
"""Live notes (foul trouble F, short rotation R, early injury I, blowout B) tested on past games. Rules: .syndicate/findings_2026-12-25_nba_data_model_plan.md
(addendum 07:20Z). Two steps, one season at a time (small memory):

    python scripts/nba_live_notes_test.py build 2019_20 ...   # writes ~/nba_universe_legs/livenotes/<season>_<kind>.csv
    python scripts/nba_live_notes_test.py analyze             # fit seasons -> ratios, test seasons -> grades

Order is by DATE (from nba_rest_travel / box files), never by game id: NBA Cup games have the highest ids. Games without a date are dropped and counted.
Expected minutes = the player's last-10 average (carried across seasons by player id; 2025-26 uses ESPN ids so it starts fresh)."""
from __future__ import annotations

import glob
import os
import re
import sys
from collections import defaultdict, deque

import numpy as np
import pandas as pd

H = os.path.expanduser("~/nba_history")
OUT = os.path.expanduser("~/nba_universe_legs/livenotes")
FIT = ["2019_20", "2020_21", "2021_22", "2022_23"]
TEST = ["2023_24", "2024_25"]
EXTRA = ["2025_26"]
REG = 2880.0


def game_dates(season: str) -> dict[int, str]:
    if season in ("2025_26", "2026_27"):
        out = {}
        for f in glob.glob(os.path.expanduser("~/espn_nba_box/box_*.csv")):
            d = pd.read_csv(f, usecols=["date", "game_id"]).drop_duplicates()
            out.update(dict(zip(d.game_id, d.date)))
        return out
    r = pd.read_csv(f"{H}/nba_rest_travel.csv.gz", usecols=["game_id", "date"]).drop_duplicates("game_id")
    return dict(zip(r.game_id, r.date))


def intervals(stints: pd.DataFrame):
    """{(game, team): {player: merged [(start, end)]}} in regulation seconds (contiguous stints, e.g. across a period break, are merged)."""
    out = defaultdict(lambda: defaultdict(list))
    for g, t, s, e, lu in zip(stints.game_id, stints.team, stints.start_sec, stints.end_sec, stints.lineup):
        for p in str(lu).split(";"):
            out[(g, t)][int(p)].append((s, e))
    for k, d in out.items():
        for p, iv in d.items():
            iv.sort(); m = [list(iv[0])]
            for s, e in iv[1:]:
                if s <= m[-1][1]:
                    m[-1][1] = max(m[-1][1], e)
                else:
                    m.append([s, e])
            d[p] = [tuple(x) for x in m]
    return out


def mins_between(iv, a, b):
    return sum(max(0.0, min(e, b) - max(s, a)) for s, e in iv) / 60.0


def build(season: str, state: dict[int, deque]) -> None:
    os.makedirs(OUT, exist_ok=True)
    dates = game_dates(season)
    ev = pd.read_csv(f"{H}/events/nba_events_{season}.csv.gz", usecols=["game_id", "phase", "sec_elapsed", "kind", "team", "side", "p1_id", "away_score", "home_score", "desc"])
    st = pd.read_csv(f"{H}/stints_bulk/stints_{season}.csv.gz", usecols=["game_id", "team", "side", "period", "start_sec", "end_sec", "lineup"])
    reg = set(ev[ev.phase == "reg"].game_id.unique())
    st = st[st.game_id.isin(reg)]; ev = ev[ev.game_id.isin(reg)]
    games = sorted(reg, key=lambda g: (dates.get(g, "9999"), g))
    nodate = [g for g in games if g not in dates]
    games = [g for g in games if g in dates]
    print(season, "regular-season games", len(reg), "no date (dropped)", len(nodate), flush=True)
    iv_all = intervals(st[st.game_id.isin(games)])
    foul = ev[ev.kind == "foul"].copy(); foul["n"] = foul.desc.str.extract(r"\(P(\d+)\.")[0].astype(float)
    foul = foul.dropna(subset=["n"]); fgroups = {g: d for g, d in foul.groupby("game_id")}
    egroups = {g: d[["sec_elapsed", "away_score", "home_score"]] for g, d in ev[ev.kind.isin(["fg_made", "ft"])].groupby("game_id")}
    sides = st.drop_duplicates(["game_id", "team"]).set_index(["game_id", "team"]).side.to_dict()
    first = st[(st.period == 1) & (st.start_sec == 0)].drop_duplicates(["game_id", "team"]).set_index(["game_id", "team"]).lineup.to_dict()
    rows = {"F": [], "R": [], "B": [], "I": []}
    for g in games:
        teams = [k for k in iv_all if k[0] == g]
        meta = {}
        for (gg, tm) in teams:
            ivs = iv_all[(gg, tm)]
            l10 = {p: (np.mean(state[p]) if len(state.get(p, ())) >= 5 else np.nan) for p in ivs}
            meta[tm] = (ivs, l10, {int(x) for x in str(first.get((gg, tm), "")).split(";") if x})
        fg = fgroups.get(g)
        eg = egroups.get(g)
        for tm, (ivs, l10, starters) in meta.items():
            side = sides.get((g, tm))
            lead_ser = None
            if eg is not None:
                s = eg.sort_values("sec_elapsed"); lead_ser = (s.sec_elapsed.to_numpy(), (s.home_score - s.away_score).to_numpy() * (1 if side == "home" else -1))
            def lead_at(t):
                if lead_ser is None or not len(lead_ser[0]):
                    return 0.0
                i = np.searchsorted(lead_ser[0], t, side="right") - 1
                return float(lead_ser[1][i]) if i >= 0 else 0.0
            def fouls_at(p, t):
                if fg is None:
                    return 0
                x = fg[(fg.p1_id == p) & (fg.sec_elapsed <= t)]
                return int(x.n.max()) if len(x) else 0
            def base(p, t):
                return l10[p] * (REG - t) / REG
            def pace(p, t):
                return mins_between(ivs[p], 0, t) * (REG - t) / t if t > 0 else np.nan
            # F: starters' foul triggers
            if fg is not None:
                for p in starters:
                    if p not in l10 or np.isnan(l10[p]):
                        continue
                    x = fg[(fg.p1_id == p)].sort_values("sec_elapsed")
                    trig = None
                    for r in x.itertuples():
                        if (r.n >= 2 and r.n < 3 and r.sec_elapsed <= 720) or (r.n == 3 and r.sec_elapsed < 1440) or (r.n == 4 and r.sec_elapsed < 2160):
                            trig = (int(r.n), float(r.sec_elapsed)); break
                    if trig and trig[1] > 0:
                        k, t = trig
                        rows["F"].append(dict(season=season, game=g, date=dates[g], team=tm, player=p, k=k, t=t, l10=l10[p], base_a=base(p, t), base_b=pace(p, t), actual=mins_between(ivs[p], t, REG)))
            # R: short rotation at halftime
            played4 = [p for p in ivs if mins_between(ivs[p], 0, 1440) >= 4]
            stl = [p for p in starters if p in l10 and not np.isnan(l10[p])]
            if len(played4) <= 8 and len(stl) >= 4:
                rows["R"].append(dict(season=season, game=g, date=dates[g], team=tm, n=len(played4), base_a=sum(l10[p] * 1440 / REG for p in stl), base_b=sum(mins_between(ivs[p], 0, 1440) for p in stl), actual=sum(mins_between(ivs[p], 1440, REG) for p in stl)))
            # B: blowout
            if lead_ser is not None and len(stl) >= 4:
                m = (lead_ser[0] >= 2340) & (np.abs(lead_ser[1]) >= 20)
                if m.any():
                    t = float(lead_ser[0][np.argmax(m)])
                    rows["B"].append(dict(season=season, game=g, date=dates[g], team=tm, t=t, lead=float(lead_ser[1][np.argmax(m)]), base_a=sum(base(p, t) for p in stl), base_b=sum(pace(p, t) for p in stl), actual=sum(mins_between(ivs[p], t, REG) for p in stl)))
            # I: early injury proxy
            elig = [p for p in ivs if not np.isnan(l10[p]) and l10[p] >= 15]
            for p in elig:
                iv = ivs[p]
                for j, (s, e) in enumerate(iv):
                    if e >= 2160 - 300 or e >= REG:
                        break
                    t = e + 300
                    nxt = iv[j + 1][0] if j + 1 < len(iv) else None
                    if nxt is not None and nxt < t:
                        continue
                    if fouls_at(p, t) >= 4 or abs(lead_at(t)) >= 20:
                        break
                    mates = [q for q in elig if q != p]
                    if not mates:
                        break
                    lost = base(p, t); tot = sum(l10[q] for q in mates)
                    for q in mates:
                        rows["I"].append(dict(season=season, game=g, date=dates[g], team=tm, player=p, mate=q, t=t, lost=lost, w=l10[q] / tot, base_a=base(q, t), base_b=pace(q, t), actual=mins_between(ivs[q], t, REG)))
                    break  # first trigger per player
        # update last-10 AFTER the game (date order)
        for (gg, tm), ivs in iv_all.items():
            if gg != g:
                continue
            for p, iv in ivs.items():
                state.setdefault(p, deque(maxlen=10)).append(sum(e - s for s, e in iv) / 60.0)
    for k, v in rows.items():
        pd.DataFrame(v).to_csv(f"{OUT}/{season}_{k}.csv", index=False)
    print(season, {k: len(v) for k, v in rows.items()}, flush=True)


def boot_diff(d, groups, n=1000, q=(0.625, 99.375)):
    rng = np.random.default_rng(0)
    u, inv = np.unique(groups, return_inverse=True)
    sums = np.bincount(inv, weights=d, minlength=len(u)); cnt = np.bincount(inv, minlength=len(u))
    est = []
    for _ in range(n):
        p = rng.integers(0, len(u), len(u)); est.append(sums[p].sum() / cnt[p].sum())
    return np.percentile(est, q)


def grade(df, claim, label, trigger_unit):
    ea = (df.actual - df.base_a).abs(); eb = (df.actual - df.base_b).abs(); ec = (df.actual - claim).abs()
    ok = ~(eb.isna() | ec.isna() | ea.isna())
    df, ea, eb, ec = df[ok], ea[ok], eb[ok], ec[ok]
    if not len(df):
        return f"{label}: no triggers"
    ra = 100 * (ea.mean() - ec.mean()) / ea.mean(); rb = 100 * (eb.mean() - ec.mean()) / eb.mean()
    la = boot_diff((ea - ec).to_numpy(), df.game.to_numpy()); lb = boot_diff((eb - ec).to_numpy(), df.game.to_numpy())
    n, ng = (len(df), df.game.nunique())
    ok = ra >= 10 and rb >= 10 and la[0] > 0 and lb[0] > 0 and n >= 300 and ng >= 100
    verdict = "PASS" if ok else ("not enough to tell" if n < 300 or ng < 100 else "no")
    return (f"{label:<34} triggers {n:>6} games {ng:>5}  MAE: claim {ec.mean():.2f} | A (expected x time left) {ea.mean():.2f} | B (pace) {eb.mean():.2f}"
            f"  vs A {ra:+.1f}% [98.75% diff {la[0]:+.2f},{la[1]:+.2f}]  vs B {rb:+.1f}% [{lb[0]:+.2f},{lb[1]:+.2f}]  -> {verdict}")


def analyze():
    L = lambda ss, k: pd.concat([pd.read_csv(f"{OUT}/{s}_{k}.csv") for s in ss if os.path.exists(f"{OUT}/{s}_{k}.csv")], ignore_index=True)
    coach = pd.read_csv(f"{H}/coaching/nba_coaching_team_game.csv.gz", usecols=["game_id", "team", "n_prior_games", "prior_f2_bench_rate", "prior_f3_bench_rate"])
    for name, seasons in (("TEST 2023-24+2024-25", TEST), ("TEST 2023-24", TEST[:1]), ("TEST 2024-25", TEST[1:]), ):
        print(f"== {name}")
        # F
        f_fit, f = L(FIT, "F"), L(seasons, "F")
        ratio = {k: g.actual.sum() / g.base_a.sum() for k, g in f_fit.groupby("k")}
        if len(f):
            print(grade(f, f.base_a * f.k.map(ratio), "F foul trouble (all)", "player"))
            for k in (2, 3, 4):
                g = f[f.k == k]
                print(grade(g, g.base_a * ratio[k], f"  F foul {k} (labelled extra)", "player"))
            # habit extra on foul 2 and 3
            fm = f.merge(coach.rename(columns={"game_id": "game"}), left_on=["game", "team"], right_on=["game", "team"], how="left")
            ff = f_fit.merge(coach.rename(columns={"game_id": "game"}), on=["game", "team"], how="left")
            for k, col in ((2, "prior_f2_bench_rate"), (3, "prior_f3_bench_rate")):
                tr = ff[(ff.k == k) & (ff.n_prior_games >= 10) & ff[col].notna()]; te = fm[(fm.k == k) & (fm.n_prior_games >= 10) & fm[col].notna()]
                if len(tr) > 50 and len(te):
                    A = np.vstack([np.ones(len(tr)), tr[col]]).T
                    coef = np.linalg.lstsq(A, tr.actual / tr.base_a, rcond=None)[0]
                    claim = te.base_a * (coef[0] + coef[1] * te[col]); base = te.base_a * ratio[k]
                    d = (te.actual - base).abs() - (te.actual - claim).abs()
                    lo, hi = boot_diff(d.to_numpy(), te.game.to_numpy(), q=(2.5, 97.5))
                    print(f"  extra habit, foul {k}: team's own prior bench rate vs league ratio: {len(te)} triggers, MAE habit {(te.actual - claim).abs().mean():.2f} vs league ratio {(te.actual - base).abs().mean():.2f}  (less error {d.mean():+.3f} [{lo:+.3f},{hi:+.3f}], slope {coef[1]:+.2f})")
        # R and B
        for k, lab in (("R", "R short rotation"), ("B", "B blowout")):
            fit, te = L(FIT, k), L(seasons, k)
            if len(te):
                ra = fit.actual.sum() / fit.base_a.sum()
                print(grade(te, te.base_a * ra, lab, "team"))
        # I
        fit, te = L(FIT, "I"), L(seasons, "I")
        if len(te):
            x = (fit.lost * fit.w).to_numpy(); y = (fit.actual - fit.base_a).to_numpy(); alpha = float((x * y).sum() / (x * x).sum())
            te = te.assign(game_trig=te.game.astype(str) + "_" + te.player.astype(str))
            # one trigger = one exiting player; error = mean over his teammates
            te["claim"] = te.base_a + alpha * te.lost * te.w
            g = te.groupby("game_trig").agg(game=("game", "first"), actual=("actual", "mean"), base_a=("base_a", "mean"), base_b=("base_b", "mean"), claim=("claim", "mean"))
            ea = (te.actual - te.base_a).abs().groupby(te.game_trig).mean(); eb = (te.actual - te.base_b).abs().groupby(te.game_trig).mean(); ec = (te.actual - te.claim).abs().groupby(te.game_trig).mean()
            gm = te.groupby("game_trig").game.first(); ok = eb.notna()
            ra = 100 * (ea[ok].mean() - ec[ok].mean()) / ea[ok].mean(); rb = 100 * (eb[ok].mean() - ec[ok].mean()) / eb[ok].mean()
            la = boot_diff((ea - ec)[ok].to_numpy(), gm[ok].to_numpy()); lb = boot_diff((eb - ec)[ok].to_numpy(), gm[ok].to_numpy())
            n, ng = int(ok.sum()), gm[ok].nunique()
            verdict = "PASS" if (ra >= 10 and rb >= 10 and la[0] > 0 and lb[0] > 0 and n >= 300 and ng >= 100) else ("not enough to tell" if n < 300 or ng < 100 else "no")
            print(f"{'I early injury (alpha %.2f)' % alpha:<34} triggers {n:>6} games {ng:>5}  MAE: claim {ec[ok].mean():.2f} | A {ea[ok].mean():.2f} | B {eb[ok].mean():.2f}  vs A {ra:+.1f}% [{la[0]:+.2f},{la[1]:+.2f}]  vs B {rb:+.1f}% [{lb[0]:+.2f},{lb[1]:+.2f}]  -> {verdict}")


if __name__ == "__main__":
    if sys.argv[1] == "build":
        state: dict[int, deque] = {}
        for s in sys.argv[2:]:
            if s == "2025_26":
                state.clear()  # ESPN ids: last-10 starts fresh inside the season
            build(s, state)
    else:
        analyze()

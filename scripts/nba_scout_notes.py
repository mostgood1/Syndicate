#!/usr/bin/env python3
"""Scout test, Grade A: do pre-tip "notes" about minutes come true? Rules: .syndicate/findings_2026-12-25_nba_data_model_plan.md (addenda 06:30Z and 07:00Z).

Notes (all from facts known before tip):  1 minutes shift (|projection - last-10 mean| >= 4), 2 role change, 3 back-to-back / 3 games in 4 nights.
Each is graded on the minutes it claims (and on the points that follow: projected minutes x last-10 points per minute) against two baselines: the
player's season average and his last-10 average. Walk-forward ridge projection; weekly refit; no row is in its own fit.

Memory is small (box scores only, about 150k rows). Usage:  python scripts/nba_scout_notes.py --season 2025-26
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge

sys.path.insert(0, os.path.dirname(__file__))
import nba_leg_model as m  # noqa: E402  (player-name key `nk`)

HOME = os.path.expanduser("~")
BOX = HOME + "/espn_nba_box"
HIST = HOME + "/nba_history"
MIN_BEFORE_TIP = 30  # a report published less than this many minutes before tip is not used
SHIFT = 4.0
FEATS = ["l10", "l5", "season_avg", "last_start", "start_share", "out_min", "out_n", "back_min", "back_n", "b2b", "in34", "home", "l10_x_out", "start_x_out"]


def load_box(since: str = "") -> pd.DataFrame:
    parts = [pd.read_csv(f, usecols=["date", "game_id", "team", "home", "player_name", "starter", "min", "pts", "reb", "ast", "dnp"]) for f in sorted(glob.glob(BOX + "/box_*.csv")) if os.path.basename(f)[4:14] >= since]
    b = pd.concat(parts, ignore_index=True)
    b = b[(b.dnp == 0) & (b["min"] > 0)].copy()
    b["key"] = b.player_name.map(m.nk)
    b["season"] = pd.to_datetime(b.date).map(lambda d: d.year if d.month >= 9 else d.year - 1)
    return b.sort_values(["date", "game_id"]).reset_index(drop=True)


def load_out_snapshot(path: str) -> dict[str, set[str]]:
    """2026-27: the fleet's daily snapshot (date only, no report time). Its date semantics were checked earlier (0 of 5,992 players listed OUT on a date played that day)."""
    r = pd.read_csv(path, usecols=["date", "player", "status"])
    r = r[r.status.str.upper() == "OUT"].copy(); r["key"] = r.player.map(m.nk)
    return {d: set(g.key) for d, g in r.groupby("date")}


def load_out(path: str) -> dict[tuple[str, str], set[str]]:
    """{(date, team) -> set of player keys listed OUT in the last report >= 30 min before tip}. Team codes are the report's own; joined by player below."""
    r = pd.read_csv(path)
    r = r[r.status.str.upper() == "OUT"].copy()
    rep = pd.to_datetime(r.report_et).dt.tz_localize(ZoneInfo("America/New_York"), ambiguous="NaT", nonexistent="NaT").dt.tz_convert("UTC")
    tip = pd.to_datetime(r.tip_utc, utc=True)
    r = r[((tip - rep).dt.total_seconds() / 60) >= MIN_BEFORE_TIP]
    r["key"] = r.player.map(m.nk)
    return {d: set(g.key) for d, g in r.groupby("date")}


def features(b: pd.DataFrame, out_by_date: dict[str, set[str]], rest: pd.DataFrame) -> pd.DataFrame:
    """One row per player-game with pre-tip features only (everything shifted by one game; teammate state is read BEFORE the date's rows update it)."""
    b = b.copy()
    g = b.groupby("key", sort=False)
    b["l10"] = g["min"].transform(lambda s: s.shift().rolling(10, min_periods=5).mean())
    b["l5"] = g["min"].transform(lambda s: s.shift().rolling(5, min_periods=3).mean())
    b["season_avg"] = b.groupby(["key", "season"])["min"].transform(lambda s: s.shift().expanding(min_periods=3).mean())
    b["last_start"] = g["starter"].shift()
    b["start_share"] = g["starter"].transform(lambda s: s.shift().rolling(10, min_periods=5).mean())
    num = g["pts"].transform(lambda s: s.shift().rolling(10, min_periods=5).sum())
    den = g["min"].transform(lambda s: s.shift().rolling(10, min_periods=5).sum())
    b["pm_pts"] = num / den
    for st in ("pts", "reb", "ast"):
        b["a10_" + st] = g[st].transform(lambda s: s.shift().rolling(10, min_periods=5).mean())
        b["pm_" + st] = b["a10_" + st] / b["l10"]
    b["l10_incl"] = g["min"].transform(lambda s: s.rolling(10, min_periods=5).mean())
    cols = {c: np.zeros(len(b)) for c in ("out_min", "out_n", "back_min", "back_n", "core_starter_out", "next_man")}
    last: dict[str, tuple[str, float, str, float]] = {}  # key -> (team, l10_incl, date, start_share_incl)
    prev_out: dict[str, set[str]] = {}
    for date, idx in b.groupby("date", sort=True).indices.items():
        sub = b.iloc[idx]
        outs = out_by_date.get(date, set())
        for t, ti in sub.groupby("team").indices.items():
            rows = idx[ti]
            reg = {k: v for k, v in last.items() if v[0] == t and v[1] >= 15 and (pd.Timestamp(date) - pd.Timestamp(v[2])).days <= 25}
            o = [k for k in reg if k in outs]
            bk = [k for k in prev_out.get(t, set()) if k not in outs and k in last]
            cols["out_min"][rows] = sum(reg[k][1] for k in o); cols["out_n"][rows] = len(o)
            cols["back_min"][rows] = sum(last[k][1] for k in bk); cols["back_n"][rows] = len(bk)
            cols["core_starter_out"][rows] = sum(1 for k in o if reg[k][3] >= 0.5)
            prev_out[t] = set(o)
        for k, t, v, st in zip(sub.key, sub.team, sub.l10_incl, g["starter"].transform(lambda s: s.rolling(10, min_periods=5).mean()).iloc[idx]):
            last[k] = (t, v, date, st)
    for c, v in cols.items():
        b[c] = v
    # back-to-back / 3 games in 4 nights from the box scores' own team schedule (the rest file names teams in full, the box uses codes)
    td = b[["date", "team"]].drop_duplicates().sort_values(["team", "date"]).copy()
    dd = pd.to_datetime(td.date)
    gap1 = dd.groupby(td.team).diff().dt.days
    gap2 = dd.groupby(td.team).diff(2).dt.days
    td["b2b"] = (gap1 == 1).astype(float); td["in34"] = (gap2 <= 3).astype(float)
    b = b.merge(td[["date", "team", "b2b", "in34"]], on=["date", "team"], how="left")
    b["home"] = b.home.astype(float)
    b["l10_x_out"] = b.l10.fillna(0) * b.out_n; b["start_x_out"] = b.start_share.fillna(0) * b.out_min
    return b


def walk_forward(b: pd.DataFrame, start: str, end: str, fit_through_fixed: str | None = None) -> pd.DataFrame:
    """Projected minutes for every player-game in [start, end]. Weekly refit on all earlier rows (target = minutes - last-10 mean).
    With `fit_through_fixed`, ONE fit on rows before that date is used instead."""
    ok = b.dropna(subset=["l10", "l5", "season_avg", "start_share"]).copy()
    ok = ok[ok.l10 >= 12]
    ok["proj"] = np.nan
    days = sorted(d for d in ok.date.unique() if start <= d <= end)
    cur, model = None, None
    for d in days:
        wk = (pd.Timestamp(d) - pd.Timestamp(start)).days // 7
        key = fit_through_fixed or wk
        if key != cur:
            tr = ok[ok.date < (fit_through_fixed or d)]
            model = Ridge(alpha=10.0).fit(tr[FEATS].fillna(0), tr["min"] - tr.l10); cur = key
        m_ = ok.date == d
        ok.loc[m_, "proj"] = ok.loc[m_, "l10"] + model.predict(ok.loc[m_, FEATS].fillna(0))
    return ok[ok.date.isin(days)].copy()


def tag_notes(t: pd.DataFrame) -> pd.DataFrame:
    t = t.copy()
    t["shift"] = t.proj - t.l10
    n1 = t["shift"].abs() >= SHIFT
    n2 = (t.last_start.fillna(0) != (t.start_share >= 0.5).astype(float)) | ((t.core_starter_out > 0) & (t.start_share < 0.5) & (t.l10 >= 15))
    n3 = ((t.b2b > 0) | (t.in34 > 0)) & (t.start_share >= 0.5) & (t.l10 >= 25)
    t["note"] = np.select([n1, n2, n3], ["minutes_shift", "role_change", "rest_load"], default="")
    t["cause"] = np.select([(t.out_n > 0) & (t["shift"] > 0), (t.back_n > 0) & (t["shift"] < 0), t.b2b > 0, t.last_start.fillna(0) != (t.start_share >= 0.5).astype(float)],
                           ["teammate out", "teammate back", "rest", "starter change"], default="other")
    return t[t.note != ""]


def boot(diff: np.ndarray, groups: np.ndarray, n: int = 1000, seed: int = 0) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    u, inv = np.unique(groups, return_inverse=True)
    sums = np.bincount(inv, weights=diff, minlength=len(u)); cnt = np.bincount(inv, minlength=len(u))
    est = []
    for _ in range(n):
        p = rng.integers(0, len(u), len(u)); est.append(sums[p].sum() / cnt[p].sum())
    return tuple(np.percentile(est, [2.5, 97.5]))


def grade_a(notes: pd.DataFrame, label: str) -> list[str]:
    out = []
    for name, d in [("ALL", notes)] + list(notes.groupby("note")):
        if not len(d):
            continue
        e_note = (d["min"] - d.proj).abs(); e_l10 = (d["min"] - d.l10).abs(); e_sea = (d["min"] - d.season_avg).abs()
        diff = (e_l10 - e_note).to_numpy(); lo, hi = boot(diff, d.game_id.to_numpy())
        red = 100 * (e_l10.mean() - e_note.mean()) / e_l10.mean()
        pts_note = (d.pts - d.proj * d.pm_pts).abs(); pts_l10 = (d.pts - d.l10 * d.pm_pts).abs()
        games = d.game_id.nunique()
        ok = red >= 10 and lo > 0 and len(d) >= 300 and games >= 100
        out.append(f"{label:<22}{name:<14} notes {len(d):>5} games {games:>4}  MAE min: note {e_note.mean():.2f} | last10 {e_l10.mean():.2f} | season {e_sea.mean():.2f}"
                   f"  less error than last10 {red:+.1f}% [diff CI {lo:+.2f},{hi:+.2f}]  pts MAE note {pts_note.mean():.2f} vs last10 {pts_l10.mean():.2f}  PASS={ok}")
    return out


MARKETS = {"player_points": ("pts", "a10_pts", "pm_pts"), "player_rebounds": ("reb", "a10_reb", "pm_reb"), "player_assists": ("ast", "a10_ast", "pm_ast")}


def consensus_lines(date: str) -> pd.DataFrame:
    """Per (player key, market): median over books of the main line (the line whose no-vig over chance is nearest 0.5) at the book's LAST capture before
    tip, and the same at its FIRST capture. Needs both sides at the same line and book."""
    path = f"{HOME}/nba_universe_legs/quotes/quotes_{date}.csv"
    if not os.path.exists(path):
        return pd.DataFrame()
    q = pd.read_csv(path, usecols=["commence_time", "captured_at", "book", "market", "player", "line", "side", "price"])
    q = q[q.market.isin(MARKETS) & (q.captured_at < q.commence_time)].copy()
    if q.empty:
        return pd.DataFrame()
    q["imp"] = np.where(q.price < 0, -q.price / (100 - q.price), 100 / (100 + q.price))
    w = q.pivot_table(index=["captured_at", "book", "market", "player", "line"], columns="side", values="imp", aggfunc="last").dropna().reset_index()
    w["nv"] = w["over"] / (w["over"] + w["under"]); w["off"] = (w.nv - 0.5).abs()
    w = w.sort_values("captured_at")
    out = []
    for which in ("last", "first"):
        x = w.groupby(["book", "market", "player"]).apply(lambda d: d.loc[d.captured_at == (d.captured_at.max() if which == "last" else d.captured_at.min())].nsmallest(1, "off"), include_groups=False)
        x = x.reset_index(level=[0, 1, 2]) if "player" not in x.columns else x
        c = x.groupby(["market", "player"]).line.agg(["median", "count"]); c = c[c["count"] >= 2]["median"].rename(which)
        out.append(c)
    r = pd.concat(out, axis=1).dropna().reset_index(); r["key"] = r.player.map(m.nk); r["date"] = date
    return r


def grade_b(notes: pd.DataFrame, label: str) -> list[str]:
    rows = []
    for d, g in notes.groupby("date"):
        cl = consensus_lines(d)
        if cl.empty:
            continue
        for mk, (st, a10, pmc) in MARKETS.items():
            x = g.merge(cl[cl.market == mk], on=["key", "date"])
            if x.empty:
                continue
            claim = (x.proj - x.l10) * x[pmc]
            x = x.assign(claim=claim, share=(x["last"] - x[a10]) / claim, intraday=(x["last"] - x["first"]) / claim, market=mk)
            rows.append(x[abs(x.claim) >= 0.5][["date", "key", "note", "market", "claim", "share", "intraday", "game_id"]])
    out = []
    if not rows:
        return [f"{label}: no notes joined to prop lines"]
    r = pd.concat(rows)
    for name, d in [("ALL", r)] + list(r.groupby("note")):
        ms = d.share.clip(-2, 3)
        lo, hi = boot(ms.to_numpy(), d.game_id.to_numpy())
        out.append(f"{label:<18}{name:<14} lines {len(d):>5} games {d.game_id.nunique():>4}  share of the claimed shift already in the line: mean {ms.mean():.2f} [{lo:.2f},{hi:.2f}] median {ms.median():.2f}"
                   f"  | moved on the day (first to last capture) {d.intraday.clip(-2, 3).mean():.2f}  | room (<0.70): {'yes' if hi < 0.70 else 'no'}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(); ap.add_argument("--season", default="2025-26"); a = ap.parse_args()
    y = int(a.season[:4])
    b = load_box()
    out = load_out(f"{HIST}/nba_injury_reports_{y}_{str(y + 1)[2:]}.csv.gz") if y <= 2025 else load_out_snapshot(f"{HOME}/nba_universe_legs/injuries_2627_snapshot.csv")
    rest = pd.read_csv(f"{HIST}/nba_rest_travel.csv.gz", usecols=["date", "team", "opponent", "is_b2b", "is_3_in_4"])
    f = features(b, out, rest)
    for label, lo, hi, fixed in (("DEV walk-forward", f"{y}-11-01", f"{y}-11-30", None), ("CHECK 12-01..10", f"{y}-12-01", f"{y}-12-10", f"{y}-12-01"),
                                 ("USED 12-11..24", f"{y}-12-11", f"{y}-12-24", f"{y}-12-01")):
        t = walk_forward(f, lo, hi, fixed)
        n = tag_notes(t)
        print(f"-- {label}: {len(t)} player-games scored, {len(n)} notes; cause mix {n.cause.value_counts().to_dict()}", flush=True)
        for line in grade_a(n, label):
            print(line, flush=True)
        if y >= 2026 and not label.startswith("USED"):
            for line in grade_b(n, label):
                print("  B " + line, flush=True)
        if label.startswith("CHECK") or label.startswith("USED"):
            n[["date", "team", "key", "note", "cause", "l10", "season_avg", "proj", "min", "pm_pts", "pts", "game_id"]].to_csv(f"{HOME}/nba_universe_legs/scout_notes_{y}_{label[:5].strip()}.csv", index=False)


if __name__ == "__main__":
    main()

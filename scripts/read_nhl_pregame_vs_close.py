"""Graded read of the NHL pregame sim vs the closing price (ML, total, puck line).

Inputs are COPIES of fleet artifacts (read-only ssh) plus NHL api-web finals:
  --pred-dir   nhl_source/data/processed/predictions_<date>.csv
  --close      concatenated settlement_inputs/closing_lines_<date>.csv rows with sport == nhl (h2h/spreads/totals)
  --finals     json list of {date,start,home,away,hs,as_,lpt} from api-web /v1/score/<date>
Prints coverage first, then per market: sim vs close on the SAME games, game bootstrap CI95 (2000), the blend weight
w* (outcome = close + w*(sim - close); 0 = the close already holds everything), and a chronological hold-out
(w* fit on the earlier half of dates, scored on the later half).
"""
from __future__ import annotations

import argparse
import glob
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd


def nick(name: str) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower().split()[-1]) if name else ""


def am_to_p(price):
    price = np.asarray(price, dtype=float)
    price = np.where(price == 0, np.nan, price)
    return np.where(price < 0, -price / (-price + 100.0), 100.0 / (price + 100.0))


def devig_pair(p1, p2):
    return p1 / (p1 + p2)


def load_finals(path: Path) -> pd.DataFrame:
    f = pd.DataFrame(json.load(open(path)))
    f["hn"], f["an"] = f.home.map(nick), f.away.map(nick)
    # SO credit: the API final adds the shootout goal to the winner; keep both totals.
    f["tot_api"] = f.hs + f.as_
    f["tot_nso"] = f.tot_api - (f.lpt == "SO").astype(int)
    f["margin"] = f.hs - f.as_
    return f


def close_table(path: Path) -> pd.DataFrame:
    c = pd.read_csv(path, low_memory=False)
    c = c[c.market.isin(["h2h", "spreads", "totals"]) & c.closing_bookmaker.notna()].copy()
    c["p"] = am_to_p(c.closing_price)
    rows = {}
    for (ev, d, h, a), g in c.groupby(["event_id", "date", "home_team", "away_team"]):
        rec = dict(date=d, hn=nick(h), an=nick(a), home=h, away=a)
        # ML: per book devig, median across books
        x = g[g.market == "h2h"].pivot_table(index="closing_bookmaker", columns="selection", values="p", aggfunc="last")
        if {"home", "away"} <= set(x.columns):
            x = x.dropna()
            if len(x):
                rec["close_ml_home"] = float(np.median(devig_pair(x.home, x.away)))
                rec["n_ml_books"] = len(x)
        # totals: each book's MAIN line = the line whose over/under are closest to even (alt ladders are in the feed);
        # consensus line = the modal main line, devigged over price per book at that line, median across books.
        t = g[g.market == "totals"].dropna(subset=["line"])
        if len(t):
            wide = t.pivot_table(index=["closing_bookmaker", "line"], columns="selection", values="p", aggfunc="last")
            if {"over", "under"} <= set(wide.columns):
                wide = wide.dropna(subset=["over", "under"]).reset_index()
                wide["gap"] = (wide.over - wide.under).abs()
                main = wide.sort_values("gap").groupby("closing_bookmaker").head(1)
                main = main[main.line.between(4.5, 8.5)]
                if len(main):
                    mode = main.line.round(2).mode().iloc[0]
                    at = main[(main.line - mode).abs() < 1e-9]
                    rec["close_total_line"] = float(mode)
                    rec["close_p_over"] = float(np.median(devig_pair(at.over, at.under)))
                    rec["n_tot_books"] = len(at)
        # puck line +-1.5: the favourite side's -1.5 price devigged against the dog +1.5
        s = g[g.market == "spreads"].dropna(subset=["line"])
        for side in ("home", "away"):
            fav = s[(s.selection == side) & (s.line == -1.5)]
            dog_side = "away" if side == "home" else "home"
            dog = s[(s.selection == dog_side) & (s.line == 1.5)]
            both = fav.groupby("closing_bookmaker").p.last().to_frame("f").join(dog.groupby("closing_bookmaker").p.last().to_frame("d"), how="inner")
            if len(both):
                rec["close_pl_fav"], rec["close_pl_side"] = float(np.median(devig_pair(both.f, both.d))), side
                break
        rows[ev] = rec
    return pd.DataFrame(rows.values())


def load_preds(pred_dir: Path, pattern: str = "predictions_????-??-??.csv") -> pd.DataFrame:
    fr = []
    for f in sorted(glob.glob(str(pred_dir / pattern))):
        d = pd.read_csv(f)
        if d.empty:
            continue
        d["pdate"] = re.search(r"(\d{4}-\d{2}-\d{2})", f).group(1)
        fr.append(d)
    p = pd.concat(fr, ignore_index=True)
    p["hn"], p["an"] = p.home.map(nick), p.away.map(nick)

    def fav_cover(row, side):
        pmf = json.loads(row["settled_margin_pmf"]) if isinstance(row["settled_margin_pmf"], str) else {}
        if side == "home":
            return sum(v for k, v in pmf.items() if int(k) >= 2)
        return sum(v for k, v in pmf.items() if int(k) <= -2)
    p["pmf_home_m15"] = p.apply(lambda r: fav_cover(r, "home"), axis=1)
    p["pmf_away_m15"] = p.apply(lambda r: fav_cover(r, "away"), axis=1)
    return p


def blend_w(sim, close, y):
    x, z = sim - close, y - close
    return float((x * z).sum() / (x * x).sum())


def read(label, sim, close, y, dates, rng, boots=2000, brier=True):
    """sim/close/y 1-D arrays, one row per game."""
    n = len(y)
    if n < 30:
        print(f"{label}: n={n} < 30, no result")
        return
    def one(ix):
        s, c, o = sim[ix], close[ix], y[ix]
        w = blend_w(s, c, o)
        if brier:
            return float(np.mean((s - o) ** 2) - np.mean((c - o) ** 2)), w
        return float(np.mean(abs(s - o) - abs(c - o))), w
    base = one(np.arange(n))
    bs = np.array([one(rng.integers(0, n, n)) for _ in range(boots)])
    ci = lambda k: tuple(round(float(v), 4) for v in np.percentile(bs[:, k], [2.5, 97.5]))
    name = "dBrier" if brier else "dMAE"
    # chronological hold-out: fit w on the earlier half of dates, score the later half
    order = np.argsort(dates, kind="stable")
    cut = order[: n // 2], order[n // 2:]
    w_fit = blend_w(sim[cut[0]], close[cut[0]], y[cut[0]])
    late = cut[1]
    blended = close[late] + w_fit * (sim[late] - close[late])
    if brier:
        hold = float(np.mean((blended - y[late]) ** 2) - np.mean((close[late] - y[late]) ** 2))
    else:
        hold = float(np.mean(abs(blended - y[late]) - abs(close[late] - y[late])))
    print(f"{label}: n={n} {name}(sim-close)={base[0]:+.4f} CI{ci(0)}  w*={base[1]:+.3f} CI{ci(1)}  "
          f"holdout(w fit early={w_fit:+.3f}) {name}(blend-close, late half n={len(late)})={hold:+.4f}")


def merge_all(p, c, f):
    f = f.rename(columns={"date": "fdate"})
    m = p.merge(c, left_on=["pdate", "hn", "an"], right_on=["date", "hn", "an"], how="inner", suffixes=("", "_c"))
    m = m.merge(f[["fdate", "hn", "an", "start", "lpt", "tot_api", "tot_nso", "margin"]],
                left_on=["pdate", "hn", "an"], right_on=["fdate", "hn", "an"], how="inner")
    return m.drop_duplicates(["pdate", "hn", "an"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pred-dir", type=Path, required=True, help="predictions_<date>.csv (REWRITTEN after games)")
    ap.add_argument("--freeze-dir", type=Path, required=True, help="predictions_<date>.period_freeze.csv (first write)")
    ap.add_argument("--close", type=Path, required=True, help="pregame close table from build_nhl_pregame_close_from_quotes")
    ap.add_argument("--finals", type=Path, required=True)
    ap.add_argument("--so-credit", action="store_true", help="grade totals on the API final (shootout goal included)")
    a = ap.parse_args()
    c, f = close_table(a.close), load_finals(a.finals)
    rng = np.random.default_rng(11)

    # ---- A. full season, predictions_<date>.csv: ONLY columns the anchor and the odds cannot reach.
    # p_home_ml / p_home_pl (served) are anchored to odds stored AFTER the game: Brier of those odds is ~0.16. Never graded.
    p = load_preds(a.pred_dir)
    m = merge_all(p, c, f)
    print(f"A coverage: pred rows {len(p)} ({p.pdate.nunique()} dates); close events {len(c)}; finals {len(f)}; "
          f"intersection n={len(m)} games, {m.pdate.nunique()} dates ({m.pdate.min()}..{m.pdate.max()})")
    tot = (m.tot_api if a.so_credit else m.tot_nso).astype(float)
    d = m.pdate.values
    y = (m.margin > 0).astype(float).values
    ok = m.close_ml_home.notna().values
    read("A ML raw (unanchored) vs close", m.p_home_ml_raw.values[ok], m.close_ml_home.values[ok], y[ok], d[ok], rng)
    for nm, sel in (("home fav at close", m.close_ml_home.values >= 0.5), ("home dog at close", m.close_ml_home.values < 0.5)):
        k = ok & sel
        read(f"A ML raw, {nm}", m.p_home_ml_raw.values[k], m.close_ml_home.values[k], y[k], d[k], rng)
    ok = m.close_total_line.notna().values
    read("A TOTAL level (anchor preserves total; sim model_total vs close line)", m.model_total.values[ok],
         m.close_total_line.values[ok], tot.values[ok], d[ok], rng, brier=False)
    print(f"A TOTAL bias vs final: sim {np.mean(m.model_total[ok] - tot[ok]):+.3f}  close {np.mean(m.close_total_line[ok] - tot[ok]):+.3f}")
    for ln in (5.5, 6.0, 6.5):
        k = ok & (m.close_total_line.values == ln)
        read(f"A TOTAL level, close line {ln}", m.model_total.values[k], m.close_total_line.values[k], tot.values[k], d[k], rng, brier=False)

    # ---- B. first-write freeze (pregame vintage): served + raw ML and the home -1.5 puck line
    fz = load_preds(a.freeze_dir, pattern="predictions_????-??-??.period_freeze.csv")
    fz = fz[fz.pdate <= "2026-12-25"]
    if "frozen_at" in fz:
        fz = fz.merge(f.rename(columns={"date": "fdate"})[["fdate", "hn", "an", "start"]], left_on=["pdate", "hn", "an"],
                      right_on=["fdate", "hn", "an"], how="inner")
        fz = fz[pd.to_datetime(fz.frozen_at, utc=True, format="mixed") < pd.to_datetime(fz.start, utc=True)]
    mb = merge_all(fz.drop(columns=[c for c in ("start", "fdate") if c in fz]), c, f)
    print(f"B freeze (frozen_at < puck drop): n={len(mb)} games, {mb.pdate.nunique()} dates")
    yb = (mb.margin > 0).astype(float).values
    ok = mb.close_ml_home.notna().values
    if len(mb):
        fmk = devig_pair(am_to_p(mb.home_ml_odds.values), am_to_p(mb.away_ml_odds.values))
        print(f"B sanity: freeze-odds market Brier={np.nanmean((fmk[ok] - yb[ok]) ** 2):.4f}  true pregame close Brier="
              f"{np.mean((mb.close_ml_home.values[ok] - yb[ok]) ** 2):.4f}  (a clean vintage has these ~equal)")
        for col, nm in (("p_home_ml", "served"), ("p_home_ml_raw", "raw")):
            read(f"B ML {nm} vs close", mb[col].values[ok], mb.close_ml_home.values[ok], yb[ok], mb.pdate.values[ok], rng, boots=2000)
        k = mb.close_pl_side.eq("home").values & mb.close_pl_fav.notna().values
        ypl = (mb.margin >= 2).astype(float).values
        for col, nm in (("p_home_pl_-1.5", "served"), ("p_home_pl_-1.5_raw", "raw")):
            read(f"B PUCK LINE home -1.5 {nm} vs close (home is the -1.5 side)", mb[col].values[k], mb.close_pl_fav.values[k],
                 ypl[k], mb.pdate.values[k], rng)
    print("done")


if __name__ == "__main__":
    main()

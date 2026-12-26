"""NFL live totals: how far the book's line moves after a drive ends, whether it keeps drifting, and whether our number or the book's is right.

Read-only. Inputs: the fleet's per-book quote log (nfl_source/tracking/book_quotes/<date>.jsonl.gz, one file per game day, copied locally) and nflverse 2026
play-by-play (time_of_day gives the real clock time of each play). Writes a JSON summary and prints tables.

  python scripts/nfl_drive_line_move.py --quotes DIR --pbp PBP_2026.csv.gz [--out PATH]

DEFINITIONS (written before the result was read)
  drive end      the wall-clock time_of_day of the drive's last scrimmage play (drives ending the half are dropped).
  class          empty (no points by the offence), fg, td.
  consensus      per segment (full game / first half), the MEDIAN over books of each book's last line (over side) updated within 600 s of the sample time AND
                 observed within 120 s of its own update (fresh when we saw it); at least 3 books.
  move(h)        consensus(end + h) - consensus(end - 10 s).
  residual(h)    final points (full game incl. overtime, or first half) - consensus(end + h). Efficient line => mean 0 whatever the class.
                 Mean < 0 after a drop means the line under-reacted (the under at the NEW line still had value); > 0 means it over-reacted.
  mechanical     where the same move would sit if only the clock and the score changed: live_totals' fair total (score now + average points still to come at this clock).
  agreement      |our chance over - book's no-vig chance over at the consensus line| < 0.05 vs >= 0.05; log loss and hit rate of each side in each.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario import live_totals as LT  # noqa: E402
from syndicate.features.scenario.teams import nfl_abbr_for  # noqa: E402

FIX = {"LAR": "LA", "WSH": "WAS"}
HORIZONS = (15, 30, 45, 60, 90, 120, 180, 300, 600)
FRESH_SEEN, FRESH_UPD = 120.0, 120.0


def ts(s: str) -> float:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def load_pbp(path: str):
    cols = ["game_id", "game_date", "home_team", "away_team", "play_id", "game_half", "game_seconds_remaining", "time_of_day", "fixed_drive", "fixed_drive_result",
            "posteam", "play_type", "total_home_score", "total_away_score", "total_line", "season_type", "yardline_100", "yards_gained"]
    d = pd.read_csv(path, usecols=cols, low_memory=False)
    d = d[(d.season_type == "REG") & d.time_of_day.notna() & d.game_half.isin(["Half1", "Half2"])].copy()
    d["t"] = d.time_of_day.map(ts)
    d = d.sort_values(["game_id", "play_id"])
    games = {}
    for gid, g in d.groupby("game_id"):
        sc = (g.total_home_score + g.total_away_score).values
        h1 = g[g.game_half == "Half1"]
        drives = []
        s = g[g.posteam.notna() & g.fixed_drive.notna() & g.play_type.isin(["pass", "run", "punt", "field_goal", "qb_kneel", "qb_spike"])]
        for k, x in s.groupby("fixed_drive"):
            l = x.iloc[-1]
            f0 = x.iloc[0]
            if l.fixed_drive_result == "End of half":
                continue
            cls = 2 if l.fixed_drive_result == "Touchdown" else 1 if l.fixed_drive_result == "Field goal" else 0
            mk = x.play_type.isin(["pass", "run"])
            drives.append({"nplay": int(mk.sum()), "yds": float(x.yards_gained.fillna(0)[mk].sum()), "ts": float(f0.t), "t": float(l.t), "cls": cls, "half": 1 if l.game_half == "Half1" else 2, "team": l.posteam, "gsr": float(l.game_seconds_remaining)})
        games[gid] = {"home": g.home_team.iloc[0], "away": g.away_team.iloc[0], "date": str(g.game_date.iloc[0]), "total": float(g.total_line.dropna().iloc[0]) if g.total_line.notna().any() else None,
                      "t": g.t.values, "gsr": g.game_seconds_remaining.values, "score": sc, "final": float(sc[-1]),
                      "h1final": float((h1.total_home_score + h1.total_away_score).iloc[-1]) if len(h1) else None, "drives": drives}
    return games


class Book:
    """Per (event, segment): each book's step-function of over-side total line, with the over/under prices at that line."""
    def __init__(self):
        self.b = defaultdict(lambda: {"t": [], "seen": [], "line": [], "over": [], "under": []})

    def add(self, book, upd, seen, line, sel, price):
        s = self.b[book]
        if s["t"] and s["t"][-1] == upd and s["line"][-1] == line:
            s[sel][-1] = price
            return
        s["t"].append(upd); s["seen"].append(seen); s["line"].append(line)
        s["over"].append(price if sel == "over" else None); s["under"].append(price if sel == "under" else None)

    def final(self):
        self.a = {}
        for k, s in self.b.items():
            o = np.argsort(s["t"], kind="stable")
            self.a[k] = {f: [s[f][i] for i in o] for f in s}
            self.a[k]["tt"] = np.array(self.a[k]["t"])
        return self

    def at(self, t: float):
        """[(book, line, over price, under price)] fresh at time t."""
        out = []
        for k, s in self.a.items():
            i = int(np.searchsorted(s["tt"], t, side="right")) - 1
            if i < 0 or t - s["tt"][i] > FRESH_UPD or s["seen"][i] - s["tt"][i] > FRESH_SEEN:
                continue
            out.append((k, s["line"][i], s["over"][i], s["under"][i]))
        return out

    def consensus_after(self, t: float, t_min: float):
        """Median line over books that POSTED a new quote after t_min (and are still fresh at t): a line a bettor could actually have taken after the event."""
        q = []
        for s in self.a.values():
            i = int(np.searchsorted(s["tt"], t, side="right")) - 1
            if i < 0 or s["tt"][i] < t_min or t - s["tt"][i] > FRESH_UPD or s["seen"][i] - s["tt"][i] > FRESH_SEEN:
                continue
            q.append(s["line"][i])
        return float(np.median(q)) if len(q) >= 3 else None

    def p_over_after(self, t: float, t_min: float, line: float):
        ps = []
        for s in self.a.values():
            i = int(np.searchsorted(s["tt"], t, side="right")) - 1
            if i < 0 or s["tt"][i] < t_min or t - s["tt"][i] > FRESH_UPD or s["seen"][i] - s["tt"][i] > FRESH_SEEN:
                continue
            o, u = s["over"][i], s["under"][i]
            if s["line"][i] != line or o is None or u is None:
                continue
            do, du = _dec(o), _dec(u)
            ps.append((1 / do) / (1 / do + 1 / du))
        return float(np.mean(ps)) if len(ps) >= 2 else None

    def first_updates(self, t: float, within: float = 600.0):
        """Seconds from t until each book's next posted change (line or price), for books that change within `within`."""
        out = []
        for s in self.a.values():
            i = int(np.searchsorted(s["tt"], t, side="right"))
            if i < len(s["tt"]) and s["tt"][i] - t <= within:
                out.append(float(s["tt"][i] - t))
        return out

    def consensus(self, t: float):
        q = self.at(t)
        if len(q) < 3:
            return None
        return float(np.median([x[1] for x in q]))

    def p_over(self, t: float, line: float):
        ps = []
        for _, L, o, u in self.at(t):
            if L != line or o is None or u is None:
                continue
            do, du = _dec(o), _dec(u)
            ps.append((1 / do) / (1 / do + 1 / du))
        return float(np.mean(ps)) if len(ps) >= 2 else None


def _dec(p):
    return 1 + (100.0 / -p if p < 0 else p / 100.0)


def load_quotes(qdir: str, games):
    idx = {}
    for gid, g in games.items():
        idx[(g["date"], g["home"])] = gid
    ev = {}
    for f in sorted(glob.glob(str(Path(qdir) / "q_*.jsonl.gz"))):
        for line in gzip.open(f, "rt"):
            r = json.loads(line)
            if r.get("kind") != "game" or r.get("market") != "totals" or r.get("segment") not in ("full", "h1") or r.get("line") is None or r.get("price") is None:
                continue
            if r["selection"] not in ("over", "under"):
                continue
            a = nfl_abbr_for(r["home_team"])
            gid = None
            for dd in (r["date"],):
                gid = idx.get((dd, FIX.get(a, a)))
            if gid is None:
                continue
            if ts(r["captured_at"]) < ts(r["commence_time"]) - 600:
                continue
            e = ev.setdefault((gid, r["segment"]), Book())
            e.add(r["bookmaker"], ts(r["book_updated_at"]), ts(r["captured_at"]), float(r["line"]), r["selection"], r["price"])
    return {k: v.final() for k, v in ev.items()}


def nfl_abbr_for_abbr(a):
    return a


def clock_at(g, t):
    i = int(np.searchsorted(g["t"], t, side="right")) - 1
    i = max(i, 0)
    return float(g["gsr"][i]), float(g["score"][i])


def ci(x, groups, n=1000, seed=0):
    x = np.asarray(x, float); groups = np.asarray(groups)
    u = np.unique(groups)
    if len(x) == 0:
        return (float("nan"),) * 3
    by = {k: x[groups == k] for k in u}
    rng = np.random.default_rng(seed)
    m = []
    for _ in range(n):
        pick = rng.choice(u, len(u))
        v = np.concatenate([by[k] for k in pick])
        m.append(v.mean())
    return float(x.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def fair_row(seg, gs, sc, tot):
    from syndicate.features.live_reader.reader import fair_total
    if tot is None or gs is None or np.isnan(gs):
        return np.nan
    if seg == "h1":
        if gs <= 1800:
            return np.nan
        f = fair_total("h1", gs - 1800, tot, sc)
    else:
        f = fair_total("g", gs, tot, sc)
    return np.nan if f is None else f


def report2(D, out):
    """Anchored at the START of the drive (what Amyn bets before): line at start, line a bettor could take after the drive (books that reposted), the mechanical move, the residual."""
    names = {0: "empty", 1: "field goal", 2: "touchdown"}
    out["start_anchor"] = {}
    for seg in ("full", "h1"):
        S = D[(D.seg == seg)].dropna(subset=["c_start"]).copy()
        base = ci((S.final - S.c_start).values, S.gid.values)
        print(f"\n##### {seg}: anchored at drive START, {S.gid.nunique()} games, {len(S)} drives. All-drive mean (final - line at start) {base[0]:+.2f} [{base[1]:+.2f},{base[2]:+.2f}]  (general bias of the lines this season; classes are read against it)")
        res = {"all_resid_start": [round(v, 2) for v in base]}
        S["f_start"] = [fair_row(seg, g, sc, tt) for g, sc, tt in zip(S.gsr_start, S.sc_start, S.total)]
        for h in (60, 120, 180, 300):
            S[f"f{h}"] = [fair_row(seg, g, sc, tt) for g, sc, tt in zip(S[f"gsr{h}"], S[f"sc{h}"], S.total)]
        for c in (0, 1, 2):
            X = S[S.cls == c]
            r0 = ci((X.final - X.c_start).values, X.gid.values)
            line = {"n": int(len(X)), "final_minus_start_line": [round(v, 2) for v in r0], "after": {}}
            print(f"{names[c]:10s} n={len(X):5d} value of knowing it: final - start line {r0[0]:+.2f} [{r0[1]:+.2f},{r0[2]:+.2f}]  (vs all-drive {base[0]:+.2f})")
            for h in (60, 120, 180, 300):
                Y = X.dropna(subset=[f"p{h}"])
                if len(Y) < 10:
                    continue
                mv = ci((Y[f"p{h}"] - Y.c_start).values, Y.gid.values)
                mech = float(np.nanmean(Y[f"f{h}"] - Y.f_start))
                ex = ci((Y[f"p{h}"] - Y.c_start - (Y[f"f{h}"] - Y.f_start)).values, Y.gid.values)
                rs = ci((Y.final - Y[f"p{h}"]).values, Y.gid.values)
                line["after"][h] = {"n": int(len(Y)), "move": [round(v, 2) for v in mv], "mechanical": round(mech, 2), "excess_move": [round(v, 2) for v in ex], "resid_after": [round(v, 2) for v in rs]}
                print(f"{'':10s} reposted lines @+{h:3d}s n={len(Y):4d}: move {mv[0]:+.2f}  mechanical {mech:+.2f}  excess {ex[0]:+.2f} [{ex[1]:+.2f},{ex[2]:+.2f}]  resid after (final - line) {rs[0]:+.2f} [{rs[1]:+.2f},{rs[2]:+.2f}]")
            res[names[c]] = line
        out["start_anchor"][seg] = res


def report3(D, out):
    """Our number against the book's no-vig chance at the line a bettor could take 120 s after the drive ended; who is right when they differ."""
    out["vs_book"] = {}
    for seg in ("full", "h1"):
        S = D[(D.seg == seg)].dropna(subset=["p120", "pm120"]).copy()
        S = S[S.final != S.p120]
        S["y"] = (S.final > S.p120).astype(float)
        mo = []
        for _, r in S.iterrows():
            gs, sc = r.gsr120, r.sc120
            if seg == "h1":
                T = gs - 1800
                pu = LT.p_under("h1", r.p120, sc, T, r.total) if T > 0 else None
            else:
                pu = LT.p_under("g", r.p120, sc, gs, r.total)
            mo.append(np.nan if pu is None else 1 - pu)
        S["pm_model"] = mo
        S = S.dropna(subset=["pm_model"])
        S["d"] = S.pm_model - S.pm120
        def ll(p, y):
            p = np.clip(p, 0.02, 0.98); return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())
        print(f"\n##### {seg}: our chance of the over vs the book's, {len(S)} spots in {S.gid.nunique()} games, line = reposted consensus at +120 s")
        print(f"log loss: book {ll(S.pm120, S.y):.4f}  ours {ll(S.pm_model, S.y):.4f}  50/50 {ll((S.pm120 + S.pm_model) / 2, S.y):.4f}")
        res = {"n": int(len(S)), "ll_book": ll(S.pm120, S.y), "ll_ours": ll(S.pm_model, S.y), "ll_blend": ll((S.pm120 + S.pm_model) / 2, S.y), "bins": {}}
        for name, m in (("agree (<5pp)", S.d.abs() < 0.05), ("we say over more (>=5pp)", S.d >= 0.05), ("we say under more (<=-5pp)", S.d <= -0.05)):
            X = S[m]
            if len(X) < 8:
                continue
            hit = ci(X.y.values, X.gid.values)
            err_b = float(np.abs(X.pm120 - X.y).mean()); err_o = float(np.abs(X.pm_model - X.y).mean())
            print(f"{name:28s} n={len(X):4d}  over hit {hit[0]:.3f} [{hit[1]:.3f},{hit[2]:.3f}]   book said {X.pm120.mean():.3f}  we said {X.pm_model.mean():.3f}   closer to outcome: book {ll(X.pm120, X.y):.4f} vs ours {ll(X.pm_model, X.y):.4f}")
            res["bins"][name] = {"n": int(len(X)), "over_hit": [round(v, 3) for v in hit], "book": round(float(X.pm120.mean()), 3), "ours": round(float(X.pm_model.mean()), 3), "ll_book": ll(X.pm120, X.y), "ll_ours": ll(X.pm_model, X.y)}
        out["vs_book"][seg] = res


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fresh-upd", type=float, default=120.0)
    ap.add_argument("--quotes", required=True); ap.add_argument("--pbp", required=True); ap.add_argument("--out")
    a = ap.parse_args(argv)
    global FRESH_UPD
    FRESH_UPD = a.fresh_upd
    games = load_pbp(a.pbp)
    # map home abbreviations of pbp to the ledger's: pbp uses LA / WAS; nfl_abbr_for gives LAR / WSH
    quotes = load_quotes(a.quotes, games)
    rows = []
    for (gid, seg), bk in quotes.items():
        g = games[gid]
        final = g["final"] if seg == "full" else g["h1final"]
        if final is None:
            continue
        for d in g["drives"]:
            if seg == "h1" and d["half"] != 1:
                continue
            t0 = d["t"]
            c0 = bk.consensus(t0 - 10)
            if c0 is None:
                continue
            gsr0, sc0 = clock_at(g, t0 - 10)
            cs = bk.consensus(d["ts"] - 10)
            gss, scs = clock_at(g, d["ts"] - 10)
            r = {"c_start": cs, "gsr_start": gss, "sc_start": scs, "gid": gid, "seg": seg, "cls": d["cls"], "t": t0, "c0": c0, "final": final, "gsr0": gsr0, "sc0": sc0, "total": g["total"]}
            for h in HORIZONS:
                c = bk.consensus(t0 + h)
                r[f"c{h}"] = c
                gs, sc = clock_at(g, t0 + h)
                r[f"gsr{h}"], r[f"sc{h}"] = gs, sc
            for h in (60, 120, 180, 300):
                r[f"p{h}"] = bk.consensus_after(t0 + h, t0)
            r["pm120"] = bk.p_over_after(t0 + 120, t0, r["p120"]) if r.get("p120") is not None else None
            fu = bk.first_updates(t0)
            r["first_upd_med"] = float(np.median(fu)) if len(fu) >= 3 else np.nan
            r["n_books_upd"] = len(fu)
            rows.append(r)
    D = pd.DataFrame(rows)
    D.to_pickle(str(Path(a.out or "line_move.json").with_suffix(".pkl")))
    out = {"games": int(D.gid.nunique()), "events": int(len(D))}
    report2(D, out)
    report3(D, out)
    names = {0: "empty", 1: "field goal", 2: "touchdown"}
    for seg in ("full", "h1"):
        S = D[D.seg == seg]
        print(f"\n=== {seg} total: {S.gid.nunique()} games, {len(S)} drive ends with a fresh consensus before and after")
        res = {}
        for c in (0, 1, 2):
            X = S[S.cls == c]
            line = {"n": int(len(X))}
            mv = {}
            for h in HORIZONS:
                Y = X.dropna(subset=[f"c{h}"])
                m, lo, hi = ci((Y[f"c{h}"] - Y.c0).values, Y.gid.values)
                mv[h] = {"n": int(len(Y)), "move": round(m, 2), "lo": round(lo, 2), "hi": round(hi, 2)}
            line["move"] = mv
            # mechanical move: fair total from our tables at the clock/score at each end
            def fair(k, gs, sc, tot):
                if tot is None or np.isnan(gs):
                    return np.nan
                T = gs - 1800 if seg == "h1" and gs > 1800 else (0 if seg == "h1" else gs)
                if seg == "h1" and gs <= 1800:
                    return np.nan
                f = None
                try:
                    from syndicate.features.live_reader.reader import fair_total
                    f = fair_total("h1" if seg == "h1" else "g", T, tot, sc)
                except Exception:  # noqa: BLE001
                    f = None
                return np.nan if f is None else f
            mech = []
            for _, rr in X.iterrows():
                f0 = fair(0, rr.gsr0, rr.sc0, rr.total); f1 = fair(0, rr.gsr60, rr.sc60, rr.total)
                mech.append(f1 - f0)
            mech = np.array(mech)
            line["mechanical_move_60s"] = round(float(np.nanmean(mech)), 2) if np.isfinite(mech).any() else None
            rs = {}
            for h in (30, 60, 120, 300):
                Y = X.dropna(subset=[f"c{h}"])
                m, lo, hi = ci((Y.final - Y[f"c{h}"]).values, Y.gid.values)
                rs[h] = {"n": int(len(Y)), "resid": round(m, 2), "lo": round(lo, 2), "hi": round(hi, 2)}
            line["residual"] = rs
            # drift: later move beyond the first minute
            Y = X.dropna(subset=["c60", "c300"]); m, lo, hi = ci((Y.c300 - Y.c60).values, Y.gid.values)
            line["drift_60_to_300"] = {"n": int(len(Y)), "mean": round(m, 2), "lo": round(lo, 2), "hi": round(hi, 2)}
            res[names[c]] = line
            print(f"{names[c]:10s} n={line['n']:5d}  move@30 {mv[30]['move']:+.2f} [{mv[30]['lo']:+.2f},{mv[30]['hi']:+.2f}]  @60 {mv[60]['move']:+.2f}  @120 {mv[120]['move']:+.2f}  @300 {mv[300]['move']:+.2f}  mech@60 {line['mechanical_move_60s']}")
            print(f"{'':10s} residual (final - line): @30 {rs[30]['resid']:+.2f} [{rs[30]['lo']:+.2f},{rs[30]['hi']:+.2f}]  @60 {rs[60]['resid']:+.2f} [{rs[60]['lo']:+.2f},{rs[60]['hi']:+.2f}]  @120 {rs[120]['resid']:+.2f}  @300 {rs[300]['resid']:+.2f}   drift 60->300 {line['drift_60_to_300']['mean']:+.2f} [{line['drift_60_to_300']['lo']:+.2f},{line['drift_60_to_300']['hi']:+.2f}]")
        # lag: how soon does the line start to move after a touchdown
        T = S[S.cls == 2]
        lag = {h: round(float(np.nanmean(np.abs((T[f'c{h}'] - T.c0).values))), 2) for h in HORIZONS}
        print("touchdown |move| by seconds after the last play:", lag)
        res["td_abs_move_by_seconds"] = lag
        out[seg] = res
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))
    return out


if __name__ == "__main__":
    main()

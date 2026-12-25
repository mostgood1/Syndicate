#!/usr/bin/env python3
"""How fast do NBA prop lines react to injury news? Rules: .syndicate/findings_2026-12-25_nba_data_model_plan.md (addendum 07:05Z). Read-only.

Events = ESPN snapshot rows with status Out and an `espn_status_date` (T) in the window. Named teammates = the scout test's minutes-shift notes caused by a teammate out.
The change-only quote log (`tracking/book_quotes/<date>.jsonl.gz`, read over read-only ssh, ONE day at a time, streamed) gives each book's main line before T and at T+5/15/30/60/120 min.

    ulimit -v 1500000; python scripts/nba_news_reaction.py
"""
from __future__ import annotations

import gzip
import io
import json
import os
import subprocess
import sys
from datetime import timedelta

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import nba_leg_model as m  # noqa: E402
import nba_scout_notes as sc  # noqa: E402

HOME = os.path.expanduser("~")
QLOG = "/home/mostgood/syndicate-prod/data/nba_source/tracking/book_quotes/{d}.jsonl.gz"
MK = {"player_points": ("pts", "a10_pts", "pm_pts"), "player_rebounds": ("reb", "a10_reb", "pm_reb"), "player_assists": ("ast", "a10_ast", "pm_ast")}
LAGS = [5, 15, 30, 60, 120]
START, END = "2026-10-25", "2026-12-24"


def imp(price):
    return -price / (100 - price) if price < 0 else 100 / (100 + price)


def read_day(day: str, keys: set[str]) -> list[dict]:
    """Stream one day's quote log over read-only ssh; keep prop rows of the wanted players only."""
    cmd = ["ssh", "syndicate-ro", f"zcat {QLOG.format(d=day)}"]
    pr = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True, bufsize=1 << 20)
    out = []
    for line in pr.stdout:
        if '"kind":"prop"' not in line or '"segment":"full"' not in line:
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("market") in MK and m.nk(r.get("player_name") or "") in keys and r.get("line") == r.get("line"):
            out.append({k: r.get(k) for k in ("captured_at", "book_updated_at", "bookmaker", "market", "player_name", "line", "selection", "price", "commence_time", "event_id")})
    pr.wait()
    return out


def main_lines(q: pd.DataFrame, t) -> pd.DataFrame:
    """Per (book, market, key): the line whose no-vig over chance is nearest 0.5 as of time t (latest quote per line and side captured at or before t)."""
    x = q[q.cap <= t].sort_values("cap").groupby(["bookmaker", "market", "key", "line", "selection"], as_index=False).last()
    if x.empty:
        return x.assign(line=x.line)
    w = x.pivot_table(index=["bookmaker", "market", "key", "line"], columns="selection", values="price", aggfunc="last").dropna().reset_index()
    if w.empty or "over" not in w or "under" not in w:
        return w.iloc[0:0].assign(line=pd.Series(dtype=float), bookmaker=pd.Series(dtype=object)) if w.empty else w.iloc[0:0].assign(line=pd.Series(dtype=float))
    po, pu = w["over"].map(imp), w["under"].map(imp)
    w["nv"] = po / (po + pu); w["off"] = (w.nv - 0.5).abs()
    return w.sort_values("off").groupby(["bookmaker", "market", "key"], as_index=False).first()


def events_from_log(path: str) -> pd.DataFrame:
    """OUT news = a new/changed Out row for a player not Out in the last 12 h (re-announcements and flaps are dropped); BACK news = a cleared row for a player who was Out,
    not Out-again within 12 h. T = ESPN's `source_updated_at` (BACK rows have none: T = our capture time); C = our capture time."""
    d = pd.read_json(path, lines=True)
    d["C"] = pd.to_datetime(d.captured_at, utc=True, format="ISO8601")
    d["T"] = pd.to_datetime(d.get("source_updated_at"), utc=True, errors="coerce", format="ISO8601").fillna(d.C)
    d["key"] = d.athlete.map(m.nk); d = d.sort_values("C")
    out = []
    for key, g in d.groupby("key"):
        is_out = False; last_out_end = None; out_since = None; rows = list(g.itertuples())
        for i, r in enumerate(rows):
            if r.event in ("new", "changed") and r.status == "Out":
                if not is_out and (last_out_end is None or (r.C - last_out_end) > pd.Timedelta(hours=12)):
                    out.append({"player": r.athlete, "key": key, "T": r.T, "C": r.C, "Tesp": r.T, "kind": "out"})
                if not is_out:
                    out_since = r.C
                is_out = True
            elif r.event == "cleared" and getattr(r, "previous_status", None) == "Out" and is_out:
                is_out = False; last_out_end = r.C
                again = any(x.event in ("new", "changed") and x.status == "Out" and x.C - r.C < pd.Timedelta(hours=12) for x in rows[i + 1:i + 40])
                if not again and out_since is not None and (r.C - out_since) > pd.Timedelta(hours=24):
                    out.append({"player": r.athlete, "key": key, "T": r.C, "C": r.C, "Tesp": pd.NaT, "kind": "back"})
            elif r.event in ("new", "changed") and r.status != "Out":
                if is_out:
                    is_out = False; last_out_end = r.C
    return pd.DataFrame(out)


def main() -> None:
    box = sc.load_box("2025-09-01")
    out = sc.load_out_snapshot(f"{HOME}/nba_universe_legs/injuries_2627_snapshot.csv")
    f = sc.features(box, out, None)
    t = sc.walk_forward(f, START, END)
    SD = {mk: float((f[f.l10 >= 15][st] - f[f.l10 >= 15][a10]).std()) for mk, (st, a10, _p) in MK.items()}
    print("sd of stat around last-10 average (players 15+ min):", {k: round(v, 2) for k, v in SD.items()}, flush=True)
    notes_all = sc.tag_notes(t)
    notes_all = notes_all[notes_all.note == "minutes_shift"]
    LOG = len(sys.argv) > 1 and sys.argv[1] == "log"
    last = box.sort_values("date").groupby("key").agg(team=("team", "last"), l10=("min", lambda s: s.tail(10).mean()))
    if LOG:
        ev_df = events_from_log(f"{HOME}/nba_universe_legs/injury_news_log_2627.jsonl")
    else:
        snap = pd.read_csv(f"{HOME}/injury_snapshots/nba/espn_injuries_2026-12-25.csv")
        snap = snap[snap.status == "Out"].copy(); snap["T"] = pd.to_datetime(snap.espn_status_date, utc=True, errors="coerce")
        snap = snap[(snap["T"] >= START) & (snap["T"] <= pd.Timestamp(END, tz="UTC") + pd.Timedelta(days=1))]
        snap["key"] = snap.player.map(m.nk); snap["C"] = snap["T"]; snap["kind"] = "out"; snap["Tesp"] = snap["T"]; ev_df = snap[["player", "key", "T", "C", "Tesp", "kind"]]
    ev_df = ev_df[(ev_df.C >= START) & (ev_df.C <= pd.Timestamp(END, tz="UTC") + pd.Timedelta(days=1))].join(last, on="key")
    ev_df = ev_df[ev_df.l10 >= 15]
    ev = []
    for r in ev_df.itertuples():
        if r.kind == "out":
            nn = notes_all[(notes_all.cause == "teammate out") & (notes_all["shift"] > 0)]
        else:
            nn = notes_all[(notes_all.cause == "teammate back") & (notes_all["shift"] < 0)]
        d = nn[(nn.team == r.team) & (nn.date >= r.C.strftime("%Y-%m-%d")) & (nn.date <= (r.C + pd.Timedelta(days=2)).strftime("%Y-%m-%d"))]
        if d.empty:
            continue
        ev.append((r, d[d.date == d.date.min()]))
    print(f"events kept: {len(ev)} of {len(ev_df)} (15+ minutes); named teammate notes: {sum(len(d) for _, d in ev)}; out {sum(1 for r, _ in ev if r.kind == 'out')} back {sum(1 for r, _ in ev if r.kind == 'back')}", flush=True)
    results = []
    days_needed = {}
    for r, d0 in ev:
        days_needed.setdefault((min(r.T, r.C) - pd.Timedelta(hours=6)).strftime("%Y-%m-%d"), []).append((r, d0))
    for day, items in sorted(days_needed.items()):
        keys = {k for _, d0 in items for k in d0.key}
        rows = read_day(day, keys) + (read_day((pd.Timestamp(day) + pd.Timedelta(days=1)).strftime("%Y-%m-%d"), keys) if True else [])
        if not rows:
            print(day, "no quote rows", flush=True); continue
        q = pd.DataFrame(rows); q["cap"] = pd.to_datetime(q.captured_at, utc=True, format="ISO8601"); q["bup"] = pd.to_datetime(q.book_updated_at, utc=True, format="ISO8601")
        q["key"] = q.player_name.map(m.nk); q["tip"] = pd.to_datetime(q.commence_time, utc=True, format="ISO8601")
        for r, d0 in items:
            T = r.C  # the clock is OUR capture time (the soonest we could act); ESPN's time is r.Tesp (OUT rows only)
            Tpre = min(r.T, r.C)
            for n in d0.itertuples():
                for mk, (st, a10, pmc) in MK.items():
                    claim = (n.proj - n.l10) * getattr(n, pmc)
                    if not (abs(claim) >= 0.5):
                        continue
                    qq = q[(q.key == n.key) & (q.market == mk)]
                    if qq.empty or (qq.tip.min() <= T):
                        continue
                    pre = main_lines(qq, Tpre)
                    if pre.empty:
                        continue
                    base = getattr(n, a10)
                    rec = {"date": n.date, "game_id": n.game_id, "key": n.key, "market": mk, "claim": claim, "T": T.isoformat(), "event_player": r.player}
                    for book in ("draftkings", "fanatics", "ALL"):
                        sel = (lambda z: z[z.bookmaker == book]) if book != "ALL" else (lambda z: z)
                        p0 = sel(pre)
                        if not p0.empty:
                            rec[f"pre_{book}"] = (p0.line.median() - base) / claim
                        for L in LAGS:
                            pl = sel(main_lines(qq, T + pd.Timedelta(minutes=L)))
                            if not pl.empty:
                                rec[f"L{L}_{book}"] = (pl.line.median() - base) / claim
                    # first move before / after T (book's own time)
                    ml = qq[qq.bup >= Tpre - pd.Timedelta(hours=6)].sort_values("bup")
                    pre_med = pre.line.median()
                    mv = None
                    for tt in sorted(ml.bup.unique()):
                        cur = main_lines(qq[qq.cap <= ml[ml.bup == tt].cap.max()], T + pd.Timedelta(days=9)).line.median()
                        if np.sign(claim) * (cur - pre_med) >= 0.5:
                            mv = (pd.Timestamp(tt) - T).total_seconds() / 60; break
                    mvT = None
                    if mv is not None:
                        mvT = mv  # minutes after our capture time C (computed relative to T = C above)
                        if r.kind == "out" and pd.notna(r.Tesp):
                            mvT = mv + (T - r.Tesp).total_seconds() / 60
                    rec["first_move_min_after_T"] = mv; rec["first_move_min_after_ESPN"] = mvT; rec["kind"] = r.kind
                    # settled bet at the first quote captured after T, on the claim's side, per book
                    after = qq[(qq.cap > T) & (qq.cap < qq.tip)].sort_values("cap")
                    side = "over" if claim > 0 else "under"
                    act = {"pts": n.pts, "reb": None, "ast": None}[st] if st == "pts" else None
                    tip = qq.tip.min(); info = {}
                    for book in ("draftkings", "fanatics"):
                        cl = main_lines(qq[qq.bookmaker == book], tip)
                        fa = [a for a in after[after.selection == side].to_dict("records") if a["bookmaker"] == book]
                        if len(cl) and fa:
                            info[book] = {"bet_line": fa[0]["line"], "bet_price": fa[0]["price"], "close_line": float(cl.line.iloc[0]), "close_nv_over": float(cl.nv.iloc[0])}
                    results.append(rec | {"clv": info, "claim_side": side, "mk": mk, "after_q": after[after.selection == side][["bookmaker", "line", "price", "cap"]].to_dict("records")[:200], "st": st})
        print(day, "rows", len(rows), "records so far", len(results), flush=True)
    if not results:
        print("no records"); return
    # actuals for settlement
    bx = box.set_index(["date", "key"])[["pts", "reb", "ast"]]; bx = bx[~bx.index.duplicated()]
    pd.DataFrame(results).to_json(f"{HOME}/nba_universe_legs/news_cases_{'log' if LOG else 'snap'}.json", orient="records", default_handler=str)
    R = pd.DataFrame(results).sort_values("T").drop_duplicates(["date", "key", "market"], keep="first").reset_index(drop=True)
    print(f"unique teammate lines {len(R)}; out {int((R.kind == 'out').sum())}, back {int((R.kind == 'back').sum())}; games {R.game_id.nunique()}")
    for book in ("draftkings", "fanatics", "ALL"):
        for col in ["pre"] + [f"L{L}" for L in LAGS]:
            c = f"{col}_{book}"
            if c in R:
                v = R[c].dropna().clip(-2, 3)
                lo, hi = sc.boot(v.to_numpy(), R.loc[v.index, "game_id"].to_numpy()) if len(v) > 5 else (np.nan, np.nan)
                print(f"share of claimed shift in the line  {book:<11}{col:<5} n {len(v):>4}  mean {v.mean():.2f} [{lo:.2f},{hi:.2f}] median {v.median():.2f}")
    mv = R.first_move_min_after_T.dropna()
    me = R.first_move_min_after_ESPN.dropna()
    print(f"first move vs ESPN time (OUT rows): n {len(me)}, median {me.median():.0f} min after ESPN's time; before it in {(me < 0).mean() * 100:.0f}%")
    print(f"first move vs OUR capture time: events with a >=0.5 move {len(mv)} of {len(R)} lines; median minutes after T {mv.median():.0f}; moved BEFORE T in {(mv < 0).mean() * 100:.0f}%; within 15 min after in {((mv >= 0) & (mv <= 15)).mean() * 100:.0f}%")
    bets = []
    for r in R.itertuples():
        for book in ("draftkings", "fanatics", "ANY"):
            cand = [a for a in r.after_q if book == "ANY" or a["bookmaker"] == book]
            if not cand:
                continue
            a = cand[0] if book != "ANY" else max(cand[:20], key=lambda z: z["price"] if z["price"] > 0 else 100 / (-z["price"]) * 100)
            act = bx.loc[(r.date, r.key), r.st] if (r.date, r.key) in bx.index else None
            if act is None or act == a["line"]:
                continue
            over = r.claim > 0
            hit = (act > a["line"]) if over else (act < a["line"])
            bets.append({"book": book, "game_id": r.game_id, "hit": float(hit), "be": imp(a["price"]), "price": a["price"]})
    from math import erf, sqrt
    Phi = lambda z: 0.5 * (1 + erf(z / sqrt(2)))
    from statistics import NormalDist
    inv = NormalDist().inv_cdf
    clv = []
    for r in R.itertuples():
        for book, i in (r.clv or {}).items():
            sd = SD[r.mk]; p1 = min(max(i["close_nv_over"], 0.02), 0.98)
            mu = i["close_line"] - sd * inv(1 - p1)           # closing market's implied mean (normal around the stat)
            p_over_at_bet = 1 - Phi((i["bet_line"] - mu) / sd)
            p_side = p_over_at_bet if r.claim_side == "over" else 1 - p_over_at_bet
            clv.append({"book": book, "game_id": r.game_id, "edge": p_side - imp(i["bet_price"]), "line_move": (i["close_line"] - i["bet_line"]) * (1 if r.claim_side == "over" else -1)})
    C = pd.DataFrame(clv)
    for book, g in C.groupby("book"):
        lo, hi = sc.boot(g.edge.to_numpy(), g.game_id.to_numpy())
        print(f"AFTER THE FACT: edge vs the book's own closing no-vig price (line moves converted with a normal of the stat's spread)  {book:<11} bets {len(g):>4} games {g.game_id.nunique():>3}  mean {100 * g.edge.mean():+.1f} pts [{100 * lo:+.1f},{100 * hi:+.1f}]; line moved toward the claim by {g.line_move.mean():+.2f} on average")
    B = pd.DataFrame(bets)
    for book, g in B.groupby("book"):
        d = (g.hit - g.be).to_numpy(); lo, hi = sc.boot(d, g.game_id.to_numpy())
        verdict = "PASS" if (d.mean() >= 0.015 and lo > 0 and len(g) >= 300 and g.game_id.nunique() >= 100) else ("thin" if len(g) < 300 or g.game_id.nunique() < 100 else "no")
        print(f"first quote after the news, claim side  {book:<11} bets {len(g):>4} games {g.game_id.nunique():>3}  hit {g.hit.mean():.3f}  break-even {g.be.mean():.3f}  edge {100 * d.mean():+.1f} pts [{100 * lo:+.1f},{100 * hi:+.1f}]  -> {verdict}")


if __name__ == "__main__":
    main()

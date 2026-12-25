#!/usr/bin/env python3
"""Are LIVE props already priced for foul trouble (F) and blowouts (B)? Rule: findings file addendum 14:50Z. Read-only; one day's quote files at a time.

    ulimit -v 3000000; python scripts/nba_inplay_test.py [D]      # D = assumed feed delay in seconds (default 30)
Writes ~/nba_universe_legs/inplay/cases_D<D>.json (every bet with its quotes, for the by-hand read)."""
from __future__ import annotations

import glob, gzip, json, os, random, sys
from collections import defaultdict
from datetime import timedelta
from statistics import NormalDist

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(__file__))
import nba_leg_model as m  # noqa: E402
import nba_inplay_triggers as tr  # noqa: E402
import nba_scout_notes as sc  # noqa: E402

HOME = os.path.expanduser("~")
IN = f"{HOME}/nba_universe_legs/inplay"
LN = f"{HOME}/nba_universe_legs/livenotes"
MK = {"player_points": "pts", "player_rebounds": "reb", "player_assists": "ast"}
D = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0
FILL_L = 15  # seconds the price must survive (no newer record for the same book/market/player/line/side)


def imp(p):
    return -p / (100 - p) if p < 0 else 100 / (100 + p)


def ratios():
    F = pd.concat([pd.read_csv(f"{LN}/{s}_F.csv") for s in ("2019_20", "2020_21", "2021_22", "2022_23")])
    B = pd.concat([pd.read_csv(f"{LN}/{s}_B.csv") for s in ("2019_20", "2020_21", "2021_22", "2022_23")])
    return {int(k): g.actual.sum() / g.base_a.sum() for k, g in F.groupby("k")}, B.actual.sum() / B.base_a.sum()


def history():
    """Per player key: sorted [(date, min, pts, reb, ast)] from the stored box scores (dates, not ids)."""
    h = defaultdict(list)
    for f in sorted(glob.glob(HOME + "/espn_nba_box/box_*.csv")):
        d = pd.read_csv(f, usecols=["date", "player_name", "min", "pts", "reb", "ast", "dnp"])
        d = d[(d.dnp == 0) & (d["min"] > 0)]
        for r in d.itertuples():
            h[m.nk(r.player_name)].append((r.date, r.min, r.pts, r.reb, r.ast))
    return h


def l10_of(h, key, date):
    x = [r for r in h.get(key, []) if r[0] < date][-10:]
    if len(x) < 5:
        return None
    mins = sum(r[1] for r in x)
    return {"min": mins / len(x), "pts": sum(r[2] for r in x) / mins, "reb": sum(r[3] for r in x) / mins, "ast": sum(r[4] for r in x) / mins}


def actual_of(h, key, date):
    for r in h.get(key, []):
        if r[0] == date:
            return {"pts": r[2], "reb": r[3], "ast": r[4]}
    return None


def stats_so_far(doc, upto_sec):
    """points, rebounds, assists per ESPN athlete id from the plays up to a game second (points = score changes credited to the first participant)."""
    out = defaultdict(lambda: {"pts": 0, "reb": 0, "ast": 0}); prev = 0
    for p in doc["plays"]:
        s = tr.sec_of(p["period"], p["clock"])
        if s is None or s > upto_sec:
            continue
        tot = (p.get("home") or 0) + (p.get("away") or 0)
        if tot > prev and p["ath"] and p["ath"][0]:
            out[p["ath"][0]]["pts"] += tot - prev
            if "assists" in (p.get("text") or "") and len(p["ath"]) > 1 and p["ath"][1]:
                out[p["ath"][1]]["ast"] += 1
        prev = max(prev, tot)
        if "Rebound" in (p.get("type") or "") and p["ath"] and p["ath"][0]:
            out[p["ath"][0]]["reb"] += 1
    return out


def main_line(rows):
    """From one book's in-play rows (latest per line and side as of the capture), the line whose no-vig over chance is nearest 0.5."""
    w = rows.pivot_table(index="line", columns="side", values="price", aggfunc="last")
    if "over" not in w or "under" not in w:
        return None
    w = w.dropna()
    if w.empty:
        return None
    po, pu = w["over"].map(imp), w["under"].map(imp); nv = po / (po + pu)
    ln = (nv - 0.5).abs().idxmin()
    return float(ln), float(w.loc[ln, "over"]), float(w.loc[ln, "under"]), float(nv[ln])


def evaluate(trig, doc, qd, h, ratio_f, ratio_b, controls=False):
    """-> list of bet dicts for one trigger (one per market, per book of interest)."""
    out = []
    date = trig["date"]; names = trig["names"]
    t_sec = trig["sec"]; w0 = trig["wall"] + timedelta(seconds=D)
    if trig["kind"] == "F":
        subjects = [(trig["player"], trig["k"])]
    else:
        subjects = [(x["id"], None) for xs in doc["starters"].values() for x in xs]
    so = stats_so_far(doc, t_sec)
    for pid, k in subjects:
        key = m.nk(names.get(pid) or next((x["name"] for xs in doc["starters"].values() for x in xs if x["id"] == pid), ""))
        base = l10_of(h, key, date)
        if not base:
            continue
        rem = (2880 - t_sec) / 2880
        ratio = ratio_f.get(k, 0.8) if trig["kind"] == "F" else ratio_b
        e_base = {s: base["min"] * rem * base[s] for s in ("pts", "reb", "ast")}
        e_claim = {s: base["min"] * rem * ratio * base[s] for s in ("pts", "reb", "ast")}
        act = actual_of(h, key, date)
        if act is None:
            continue
        qp = qd[(qd.home == trig["home"]) & (qd.key == key)]
        if qp.empty:
            continue
        for mk, st in MK.items():
            qm = qp[(qp.market == mk) & (qp.cap >= w0 + timedelta(seconds=60))].sort_values("cap")
            if qm.empty or (qm.cap.iloc[0] - w0).total_seconds() > 600:
                continue
            row = {"game": trig["game"], "kind": trig["kind"], "control": controls, "player": key, "market": mk, "k": k, "sec": t_sec, "claim_dmin": base["min"] * rem * (ratio - 1)}
            # measure 1: the line a minute after (all books' main line at the first capture >= w0+60)
            first_cap = qm.cap.iloc[0]
            snap = qp[(qp.market == mk) & (qp.cap <= first_cap)]
            lines = []
            for book, g in snap.groupby("book"):
                g = g.sort_values("cap").groupby(["line", "side"], as_index=False).last()
                ml = main_line(g)
                if ml:
                    lines.append(ml[0])
            so_st = so[pid][st] if pid in so else 0
            if lines and (e_claim[st] - e_base[st]) != 0:
                implied_rem = float(np.median(lines)) - so_st
                row["share"] = float(np.clip((implied_rem - e_base[st]) / (e_claim[st] - e_base[st]), -2, 3))
            # measure 2: the first quote captured >= w0+60, claim side = under, its own price, fill test
            for book in ("draftkings", "fanatics", "ANY"):
                cand = qm[(qm.side == "under")] if book == "ANY" else qm[(qm.side == "under") & (qm.book == book)]
                if cand.empty:
                    continue
                q1 = cand.iloc[0]
                later = qp[(qp.market == mk) & (qp.book == q1.book) & (qp.line == q1.line) & (qp.side == "under") & (qp.cap > q1.cap) & (qp.cap <= q1.cap + timedelta(seconds=FILL_L))]
                filled = later.empty
                over_q = qp[(qp.market == mk) & (qp.book == q1.book) & (qp.line == q1.line) & (qp.side == "over") & (qp.cap <= q1.cap)].sort_values("cap")
                hit = float(act[st] < q1.line) if act[st] != q1.line else None
                row[f"bet_{book}"] = {"book": q1.book, "line": float(q1.line), "price": float(q1.price), "cap": str(q1.cap), "filled": bool(filled), "hit": hit, "be": imp(float(q1.price)),
                                      "trigger_wall": str(trig["wall"]), "so_far": so_st, "actual": act[st], "over_price": float(over_q.price.iloc[-1]) if len(over_q) else None}
            out.append(row)
    return out


def main():
    ratio_f, ratio_b = ratios(); h = history()
    print("ratios (remaining minutes vs expected x time left):", {k: round(v, 3) for k, v in ratio_f.items()}, "blowout", round(ratio_b, 3), flush=True)
    trig = tr.load_triggers()
    docs = {}
    by_date = defaultdict(list)
    for t in trig:
        by_date[t["date"]].append(t)
    rng = random.Random(7)
    cases = []
    for date, ts in sorted(by_date.items()):
        qs = []
        for d in (date, (pd.Timestamp(date) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")):
            f = f"{IN}/quotes_{d}.csv"
            if os.path.exists(f):
                qs.append(pd.read_csv(f))
        if not qs:
            continue
        qd = pd.concat(qs); qd["cap"] = pd.to_datetime(qd.captured_at, utc=True, format="ISO8601"); qd["key"] = qd.player.map(m.nk)
        qd = qd.rename(columns={"book": "book"})
        for t in ts:
            doc = docs.get(t["game"]) or json.load(gzip.open(f"{IN}/plays/{t['game']}.json.gz", "rt")); docs[t["game"]] = doc
            cases += evaluate(t, doc, qd, h, ratio_f, ratio_b)
            if t["kind"] == "F":  # control: same game, same minute, starters with no foul trouble (<= 1 foul so far) and not the triggered player
                pf = defaultdict(int)
                for p in doc["plays"]:
                    s = tr.sec_of(p["period"], p["clock"])
                    if s is None or s > t["sec"]:
                        continue
                    ty = p.get("type") or ""
                    if "Foul" in ty and ty not in tr.NOT_PERSONAL and p["ath"] and p["ath"][0]:
                        pf[p["ath"][0]] += 1
                pool = [x["id"] for xs in doc["starters"].values() for x in xs if x["id"] != t["player"] and pf[x["id"]] <= 1]
                for pid in rng.sample(pool, min(2, len(pool))):
                    c = dict(t, player=pid, k=0)
                    cases += evaluate(c, doc, qd, h, {0: 1.0}, 1.0, controls=True)
        docs.clear() if len(docs) > 60 else None
        print(date, "cases", len(cases), flush=True)
    json.dump(cases, open(f"{IN}/cases_D{int(D)}.json", "w"), default=str)
    report(cases)


def report(cases):
    R = pd.DataFrame([{k: v for k, v in c.items() if not k.startswith("bet_")} | {"bk": {b: c.get(f"bet_{b}") for b in ("draftkings", "fanatics", "ANY")}} for c in cases])
    for kind in ("F", "B"):
        for ctrl in (False, True):
            g = R[(R.kind == kind) & (R.control == ctrl)]
            if not len(g):
                continue
            s = g.share.dropna()
            lo, hi = sc.boot(s.to_numpy(), g.loc[s.index, "game"].to_numpy()) if len(s) > 5 else (np.nan, np.nan)
            print(f"[{kind}{' CONTROL (no foul trouble)' if ctrl else ''}] D={int(D)}s lines {len(s)}: share of the claimed stat change in the line 60 s later: mean {s.mean():.2f} [{lo:.2f},{hi:.2f}] median {s.median():.2f}")
            for book in ("draftkings", "fanatics", "ANY"):
                bets = [(r.game, b) for r, b in zip(g.itertuples(), g.bk.map(lambda x: x[book])) if b]
                if not bets:
                    continue
                gone = sum(1 for _, b in bets if not b["filled"])
                fb_all = [(gm, b) for gm, b in bets if b["filled"] and b["hit"] is not None]
                lag = lambda b: (pd.Timestamp(b["cap"]) - pd.Timestamp(b["trigger_wall"])).total_seconds() - D
                for cut, fb in (("rule", fb_all), ("quote within 180 s of trigger+delay (labelled cut)", [(gm, b) for gm, b in fb_all if lag(b) <= 180])):
                    if not fb:
                        continue
                    e = np.array([b["hit"] - b["be"] for _, b in fb]); lo, hi = sc.boot(e, np.array([gm for gm, _ in fb]))
                    n, ng = len(fb), len({gm for gm, _ in fb})
                    ok = e.mean() >= 0.015 and lo > 0 and n >= 150 and ng >= 60
                    print(f"   bet under, first quote 60 s after, {book:<11} [{cut}] median lag {np.median([lag(b) for _, b in fb]):.0f}s offered {len(bets):>4}, gone {gone:>4}, filled {n:>4} games {ng:>3}: hit {np.mean([b['hit'] for _, b in fb]):.3f} break-even {np.mean([b['be'] for _, b in fb]):.3f} edge {100 * e.mean():+.1f} pts [{100 * lo:+.1f},{100 * hi:+.1f}] -> {'PASS' if ok else ('thin' if n < 150 or ng < 60 else 'no')}")
                continue
                e = np.array([b["hit"] - b["be"] for _, b in fb]); lo, hi = sc.boot(e, np.array([gm for gm, _ in fb]))
                n, ng = len(fb), len({gm for gm, _ in fb})
                ok = e.mean() >= 0.015 and lo > 0 and n >= 150 and ng >= 60
                print(f"   bet under, first quote 60 s after, {book:<11} offered {len(bets):>4}, gone by next record {gone:>4}, filled {n:>4} games {ng:>3}: hit {np.mean([b['hit'] for _, b in fb]):.3f} break-even {np.mean([b['be'] for _, b in fb]):.3f} edge {100 * e.mean():+.1f} pts [{100 * lo:+.1f},{100 * hi:+.1f}] -> {'PASS' if ok else ('thin' if n < 150 or ng < 60 else 'no')}")


if __name__ == "__main__":
    main()

"""NBA live totals: does the book's live line under- or over-react to how the game is being played (recent scoring pace, runs, fouls)?

Read-only. Inputs: the fleet's per-book quote log (nba_source/tracking/book_quotes/<date>.jsonl.gz copied locally, see scripts/live_line_series.py) and ESPN's public
play-by-play (each play carries a real wallclock time), cached locally. Stages:
  prep     reduce quote files to live full/h1/q1-q4 totals and fetch + cache the ESPN timelines of the games they cover
  analyse  sample each game every 150 s of live play; at each sample take the fresh consensus line (>= 3 books, each updated within 120 s) and the form of the game
           so far, then ask whether (final - line) is predicted by the form

DEFINITIONS (written before the result was read)
  line           median over books of each fresh book's over-side total line, per segment (full game; first half while it lasts; the current quarter).
  residual       final points in that segment (full: regulation + overtime) - line.     An efficient line has residual mean 0 and no relation to the form.
  form           pace_excess = points in the last 5 game minutes minus what the line implies for 5 minutes ((line - points so far) / minutes left * 5);
                 run = home points minus away points in the last 3 game minutes; margin = |home - away|; fouls_5 = fouls in the last 5 game minutes (ESPN text).
  test           OLS of residual on the form, game-clustered bootstrap CIs; and the gain in out-of-sample RMSE (train on the first 70% of dates, test on the rest).
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEGS = ("full", "h1", "q1", "q2", "q3", "q4")
FRESH_UPD, FRESH_SEEN = 120.0, 120.0


def ts(s: str) -> float:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()


def reduce_file(path: str) -> dict:
    ev: dict = {}
    for line in gzip.open(path, "rt"):
        r = json.loads(line)
        if r.get("kind") != "game" or r.get("market") != "totals" or r.get("segment") not in SEGS or r.get("line") is None or r.get("price") is None:
            continue
        if r["captured_at"] < r["commence_time"]:
            continue
        e = ev.setdefault(r["event_id"], {"home": r["home_team"], "away": r["away_team"], "commence": r["commence_time"], "q": {}})
        k = (r["segment"], r["bookmaker"], ts(r["book_updated_at"]), float(r["line"]))
        d = e["q"].setdefault(k, {"seen": ts(r["captured_at"]), "over": None, "under": None})
        d[r["selection"]] = r["price"]
    return ev


def get(u: str):
    for i in range(3):
        try:
            return json.load(urllib.request.urlopen(u, timeout=25))
        except Exception:  # noqa: BLE001
            time.sleep(2 + i * 3)
    return None


def espn_timeline(eid: str, cache: Path):
    f = cache / f"{eid}.json"
    if f.exists():
        return json.loads(f.read_text())
    s = get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={eid}")
    if not s or not s.get("plays"):
        return None
    pl = []
    for p in s["plays"]:
        if not p.get("wallclock"):
            continue
        try:
            m, sec = str((p.get("clock") or {}).get("displayValue", "0:0")).split(":")[:2] if ":" in str((p.get("clock") or {}).get("displayValue", "")) else (0, float(p["clock"]["displayValue"]))
            left = int(m) * 60 + float(sec)
        except Exception:  # noqa: BLE001
            left = 0.0
        per = int((p.get("period") or {}).get("number") or 0)
        pl.append({"t": ts(p["wallclock"]), "per": per, "left": left, "h": int(p.get("homeScore") or 0), "a": int(p.get("awayScore") or 0), "txt": str(p.get("text", ""))[:60]})
    f.write_text(json.dumps(pl))
    time.sleep(0.4)
    return pl


def prep(qdir: str, cache: Path):
    cache.mkdir(parents=True, exist_ok=True)
    games = {}
    sb_cache: dict = {}
    for f in sorted(glob.glob(str(Path(qdir) / "q_*.jsonl.gz"))):
        ev = reduce_file(f)
        for eid, e in ev.items():
            if len(e["q"]) < 200:
                continue
            ko = datetime.fromisoformat(e["commence"].replace("Z", "+00:00"))
            d = (ko - timedelta(hours=5)).strftime("%Y%m%d")
            if d not in sb_cache:
                sb = get(f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={d}")
                sb_cache[d] = {c["team"]["displayName"]: x["id"] for x in (sb or {}).get("events", []) for c in x["competitions"][0]["competitors"] if c["homeAway"] == "home"}
                time.sleep(0.4)
            espn_id = sb_cache[d].get(e["home"])
            if not espn_id:
                continue
            tl = espn_timeline(espn_id, cache)
            if not tl:
                continue
            games[eid] = {"espn": espn_id, "home": e["home"], "away": e["away"], "commence": e["commence"],
                          "q": [(k[0], k[1], k[2], k[3], v["seen"], v["over"], v["under"]) for k, v in e["q"].items()], "tl": tl}
        print(f, "events", len(ev), "kept so far", len(games), flush=True)
    pd.to_pickle(games, str(cache / "games.pkl"))


def clock_at(tl, t):
    """(elapsed game seconds in regulation or None, home, away, period, seconds left in period) from the last play at or before wall time t."""
    lo, hi = 0, len(tl) - 1
    if t < tl[0]["t"]:
        return None
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if tl[mid]["t"] <= t:
            lo = mid
        else:
            hi = mid - 1
    p = tl[lo]
    per = p["per"]
    el = (per - 1) * 720 + (720 - p["left"]) if per <= 4 else 2880 + (per - 5) * 300 + (300 - p["left"])
    return el, p["h"], p["a"], per, p["left"], lo


def analyse(cache: Path, step: float = 150.0):
    games = pd.read_pickle(str(cache / "games.pkl"))
    rows = []
    for eid, g in games.items():
        tl = g["tl"]
        fin = tl[-1]
        total_final = fin["h"] + fin["a"]
        end = {}
        for q in (1, 2, 3, 4):
            last = [p for p in tl if p["per"] == q]
            end[q] = (last[-1]["h"] + last[-1]["a"]) if last else None
        pts_at = lambda q: end.get(q)  # noqa: E731
        by = {}
        for seg, book, upd, line, seen, o, u in g["q"]:
            by.setdefault((seg, book), []).append((upd, seen, line))
        for v in by.values():
            v.sort()
        arr = {k: (np.array([x[0] for x in v]), v) for k, v in by.items()}
        t0, t1 = tl[0]["t"], tl[-1]["t"]
        t = t0 + 300
        while t < t1:
            c = clock_at(tl, t)
            if c is None:
                t += step; continue
            el, h, a, per, left, i = c
            if el >= 2880 or per > 4:
                t += step; continue
            # segments open now: full always, h1 while per<=2, current quarter
            for seg in ("full", "h1", f"q{per}"):
                if seg == "h1" and per > 2:
                    continue
                lines = []
                for (s2, book), (tt, v) in arr.items():
                    if s2 != seg:
                        continue
                    j = int(np.searchsorted(tt, t, side="right")) - 1
                    if j < 0:
                        continue
                    upd, seen, line = v[j]
                    if t - upd > FRESH_UPD or seen - upd > FRESH_SEEN:
                        continue
                    lines.append(line)
                if len(lines) < 3:
                    continue
                L = float(np.median(lines))
                # points so far in the segment, and final of the segment
                if seg == "full":
                    so_far, fin_seg, seg_start, seg_end = h + a, total_final, 0, 2880
                elif seg == "h1":
                    so_far, fin_seg, seg_start, seg_end = h + a, end[2], 0, 1440
                else:
                    q = per
                    base = end[q - 1] if q > 1 else 0
                    so_far, fin_seg, seg_start, seg_end = h + a - base, (end[q] - base), (q - 1) * 720, q * 720
                if fin_seg is None:
                    continue
                left_s = seg_end - el
                if left_s < 120:
                    continue
                # form
                j5 = clock_at(tl, t - 300 * 1.0)
                def at_el(target):
                    for p in tl:
                        e2 = (p["per"] - 1) * 720 + (720 - p["left"]) if p["per"] <= 4 else 99999
                        if e2 >= target:
                            return p
                    return tl[-1]
                p5 = at_el(max(el - 300, 0)); p3 = at_el(max(el - 180, 0))
                last5 = (h + a) - (p5["h"] + p5["a"])
                implied5 = (L - so_far) / (left_s / 60.0) * 5.0
                run = (h - p3["h"]) - (a - p3["a"])
                f5 = sum(1 for p in tl[max(i - 40, 0): i + 1] if "foul" in p["txt"].lower() and p["t"] >= t - 300)
                rows.append({"gid": eid, "t": t, "seg": seg, "L": L, "so_far": so_far, "left_s": left_s, "final": fin_seg, "pace_excess": last5 - implied5, "run": run,
                             "margin": abs(h - a), "fouls5": f5, "books": len(lines), "date": datetime.fromtimestamp(t).strftime("%Y-%m-%d")})
            t += step
    D = pd.DataFrame(rows)
    D["resid"] = D.final - D.L
    D.to_pickle(str(cache / "samples.pkl"))
    return D


def report(D: pd.DataFrame):
    from sklearn.linear_model import LinearRegression
    out = {}
    for seg in ("full", "h1", "q"):
        S = D[D.seg.str.startswith("q")] if seg == "q" else D[D.seg == seg]
        if len(S) < 200:
            continue
        S = S.copy()
        S["z"] = S.resid / np.sqrt(S.left_s / 2880.0)  # scale so early and late samples weigh alike
        feats = ["pace_excess", "run", "margin", "fouls5"]
        dates = sorted(S.date.unique()); cut = dates[int(len(dates) * 0.7)]
        tr, te = S[S.date < cut], S[S.date >= cut]
        base = float(np.sqrt(((te.resid - tr.resid.mean()) ** 2).mean()))
        m = LinearRegression().fit(tr[feats], tr.resid)
        form = float(np.sqrt(((te.resid - m.predict(te[feats])) ** 2).mean()))
        rng = np.random.default_rng(0); gids = S.gid.unique(); coefs = []
        for _ in range(300):
            pick = rng.choice(gids, len(gids)); X = pd.concat([S[S.gid == g] for g in pick])
            coefs.append(LinearRegression().fit(X[feats], X.resid).coef_)
        coefs = np.array(coefs); full = LinearRegression().fit(S[feats], S.resid)
        print(f"\n=== {seg}: {len(S)} samples, {S.gid.nunique()} games, {S.date.nunique()} dates. mean(final - line) {S.resid.mean():+.2f}")
        print(f"out-of-sample RMSE (test dates from {cut}): constant {base:.3f}  with form {form:.3f}  gain {(base - form) / base * 100:+.2f}%")
        res = {"n": int(len(S)), "games": int(S.gid.nunique()), "mean_resid": round(float(S.resid.mean()), 2), "rmse_const": round(base, 3), "rmse_form": round(form, 3), "coef": {}}
        for k, c, lo, hi in zip(feats, full.coef_, np.percentile(coefs, 2.5, axis=0), np.percentile(coefs, 97.5, axis=0)):
            print(f"  {k:12s} {c:+.3f} points of final-vs-line per unit  [{lo:+.3f}, {hi:+.3f}]")
            res["coef"][k] = [round(float(c), 3), round(float(lo), 3), round(float(hi), 3)]
        out[seg] = res
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("stage", choices=["prep", "analyse"]); ap.add_argument("--quotes", default=str(Path.home() / "ledgers/nba_q"))
    ap.add_argument("--cache", default=str(Path.home() / "ledgers/nba_espn")); a = ap.parse_args()
    cache = Path(a.cache)
    if a.stage == "prep":
        prep(a.quotes, cache)
    else:
        D = analyse(cache); report(D)


if __name__ == "__main__":
    main()

"""Graded read of the NCAAF pregame spread, total and moneyline vs the closing line, 2026 season.

Same shape as `scripts/read_nfl_total_vs_close.py` (NFL, PR 389): paired MAE sim minus close, the blend weight w*
(final = close + w*(sim - close)), game-bootstrap CI95 (2000 resamples), Brier for the moneyline.

Two steps, because the closing quotes sit on the fleet and only a read-only login reaches them:

  extract  stream `tracking/book_quotes/<date>.jsonl.gz` through `ssh syndicate-ro` and keep, per event/book/market,
           the LAST quote captured before kickoff (that is the close).  Output: one json file, nothing else stored.
  grade    join closes to the production pregame sims (`sim_history` snapshots taken before kickoff, else the weekly
           `smartsim2_projections_2026_wk<N>.csv`) and the final scores in `historical_truth/games_2026*.json.gz`.

Copies of the sim CSVs and the games files are pulled with `ssh syndicate-ro "cat ..." > file` into one work directory.
Coverage per family and the intersection are printed before any statistic (CLAUDE.md: data/** in git is a lossy mirror).
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import subprocess
import sys
from collections import defaultdict
from datetime import datetime
from math import erf, sqrt
from pathlib import Path

REMOTE = "/home/mostgood/syndicate-prod/data"
BOOKS = ("draftkings", "pinnacle")


def _ts(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def extract(work: Path, dates: list[str]) -> None:
    closes: dict[str, dict] = {}
    for d in dates:
        for book in BOOKS:
            cmd = (f"zcat {REMOTE}/ncaaf_source/tracking/book_quotes/{d}.jsonl.gz | grep -F '\"segment\":\"full\"'"
                   f" | grep -F '\"bookmaker\":\"{book}\"'")
            p = subprocess.Popen(["ssh", "syndicate-ro", cmd], stdout=subprocess.PIPE, text=True)
            for line in p.stdout:
                try:
                    q = json.loads(line)
                except ValueError:
                    continue
                if q.get("kind") != "game" or q.get("market") not in ("h2h", "spreads", "totals"):
                    continue
                cap, ko = _ts(q.get("captured_at")), _ts(q.get("commence_time"))
                if not cap or not ko or cap >= ko:
                    continue    # pregame only
                key = f"{q['event_id']}|{book}|{q['market']}|{q['selection']}"
                prev = closes.get(key)
                if prev is None or prev["cap"] < q["captured_at"]:
                    closes[key] = {"cap": q["captured_at"], "line": q.get("line"), "price": q.get("price"),
                                   "home": q["home_team"], "away": q["away_team"], "ko": q["commence_time"]}
            p.wait()
        print(f"{d}: {len(closes)} closes", file=sys.stderr, flush=True)
    (work / "closes.json").write_text(json.dumps(closes))


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def _devig(h: float, a: float) -> float:
    def imp(p):
        return 100 / (p + 100) if p > 0 else -p / (-p + 100)
    ih, ia = imp(h), imp(a)
    return ih / (ih + ia)


def grade(work: Path, season: int, boots: int = 2000) -> None:
    import numpy as np
    from syndicate.features.ncaaf.oddsapi_lines import resolve_team

    games = {}
    for f in ("games_2026.json.gz", "games_2026_postseason.json.gz"):
        for g in json.loads(gzip.open(work / f).read()):
            if g.get("completed") and g.get("homePoints") is not None:
                games[int(g["id"])] = g
    by_pair = defaultdict(list)
    for g in games.values():
        by_pair[(_norm(g["homeTeam"]), _norm(g["awayTeam"]))].append(g)
    closes = json.loads((work / "closes.json").read_text())
    # events -> cfbd game, plus the close per book in the CFBD HOME frame
    ev: dict[str, dict] = {}
    unmatched = set()
    for key, c in closes.items():
        eid, book, mk, sel = key.split("|")
        e = ev.setdefault(eid, {"home": c["home"], "away": c["away"], "ko": c["ko"], "q": {}})
        e["q"][(book, mk, sel)] = c
    rows = []
    for eid, e in ev.items():
        h, a = resolve_team(e["home"]), resolve_team(e["away"])
        if not h or not a:
            unmatched.add((e["home"], e["away"]))
            continue
        cands = by_pair.get((_norm(h), _norm(a)), [])
        flipped = False
        if not cands:
            cands, flipped = by_pair.get((_norm(a), _norm(h)), []), True
        ko = _ts(e["ko"])
        cands = [g for g in cands if abs((_ts(g["startDate"]) - ko).total_seconds()) < 36 * 3600]
        if len(cands) != 1:
            unmatched.add((e["home"], e["away"]))
            continue
        g = cands[0]
        rec = {"gid": int(g["id"]), "ko": ko, "week": g["week"], "post": g["seasonType"] == "postseason",
               "neutral": bool(g.get("neutralSite")), "fbs": g["homeClassification"] == "fbs" and g["awayClassification"] == "fbs",
               "fin_m": g["homePoints"] - g["awayPoints"], "fin_t": g["homePoints"] + g["awayPoints"],
               "home": g["homeTeam"], "away": g["awayTeam"]}
        for book in BOOKS:
            q = e["q"]
            sh, ta = q.get((book, "spreads", "home")), q.get((book, "totals", "over"))
            mh, ma = q.get((book, "h2h", "home")), q.get((book, "h2h", "away"))
            if sh and sh["line"] is not None:
                # the book's home line h: home covers when margin + h > 0, so the market's margin is -h
                # (in the CFBD home frame: +h when the book's home team is CFBD's away team)
                rec[f"{book}_m"] = sh["line"] if flipped else -sh["line"]
            if ta and ta["line"] is not None:
                rec[f"{book}_t"] = ta["line"]
            if mh and ma and mh["price"] is not None and ma["price"] is not None:
                p = _devig(mh["price"], ma["price"])
                rec[f"{book}_p"] = 1 - p if flipped else p
        rows.append(rec)
    # production pregame sims, by game id
    sims: dict[int, dict] = {}
    snaps = sorted((work / "sims").glob("*.csv*"))
    for f in snaps:
        m = re.match(r"smartsim2_projections_\d{4}_wk(\d+)(?:\.(\d{8}T\d{6}Z))?\.csv", f.name)
        if not m:
            continue
        stamp = datetime.strptime(m.group(2), "%Y%m%dT%H%M%SZ").replace(tzinfo=_ts("2000-01-01T00:00:00Z").tzinfo) \
            if m.group(2) else None
        op = gzip.open if f.suffix == ".gz" else open
        with op(f, "rt") as fh:
            for r in csv.DictReader(fh):
                sims.setdefault(int(r["game_id"]), []).append((stamp, f.name, r))
    out = []
    cov = defaultdict(int)
    for rec in rows:
        cov["closes matched"] += 1
        cand = sims.get(rec["gid"])
        if not cand:
            continue
        cov["with sim"] += 1
        pre = [c for c in cand if c[0] is not None and c[0] < rec["ko"]]
        if pre:
            stamp, name, r = max(pre, key=lambda c: c[0])
            rec["sim_src"] = "snapshot"
        else:
            undated = [c for c in cand if c[0] is None]
            if not undated:
                continue
            stamp, name, r = undated[0]
            rec["sim_src"] = "weekly csv"
        g = games[rec["gid"]]
        same = _norm(r["home_team"]) == _norm(g["homeTeam"])
        if not same and _norm(r["home_team"]) != _norm(g["awayTeam"]):
            cov["sim team mismatch"] += 1
            continue
        sgn = 1 if same else -1
        rec["sim_m"] = sgn * float(r["margin_mean"])
        rec["sim_t"] = float(r["total_mean"])
        rec["sim_tsd"] = float(r["total_stdev"])
        rec["sim_msd"] = float(r["margin_stdev"])
        rec["sim_p"] = float(r["home_win_rate"]) if same else 1 - float(r["home_win_rate"])
        out.append(rec)
    print(f"COVERAGE: events with a pregame DK/Pinnacle close {len(ev)}; matched to a final {len(rows)}; "
          f"with a pregame sim {len(out)}; unmatched events {len(unmatched)}; {dict(cov)}")
    d = [r for r in out if r["fbs"] and "draftkings_m" in r and "draftkings_t" in r]
    print(f"FBS-vs-FBS with DK spread and total: n={len(d)} (weeks {sorted({r['week'] for r in d})}); "
          f"snapshot-based {sum(r['sim_src'] == 'snapshot' for r in d)}")
    rng = np.random.default_rng(7)

    def mae_w(sim, close, fin, label):
        n = len(sim)
        if n < 30:
            print(f"  {label}: n={n} too few")
            return
        sim, close, fin = (np.asarray(v, float) for v in (sim, close, fin))

        def one(ix):
            a, b, y = sim[ix], close[ix], fin[ix]
            x, z = a - b, y - b
            return np.mean(abs(a - y) - abs(b - y)), (x * z).sum() / max((x * x).sum(), 1e-9)
        base = one(np.arange(n))
        bs = np.array([one(rng.integers(0, n, n)) for _ in range(boots)])
        ci = lambda c: tuple(round(float(v), 2) for v in np.percentile(bs[:, c], [2.5, 97.5]))
        print(f"  {label}: n={n} MAE sim={np.mean(abs(sim - fin)):.2f} close={np.mean(abs(close - fin)):.2f} "
              f"A-B={base[0]:+.2f} {ci(0)}  w*={base[1]:+.2f} {ci(1)}")

    def brier(sub, label, book):
        sub = [r for r in sub if f"{book}_p" in r]
        n = len(sub)
        if n < 30:
            print(f"  {label}: n={n} too few")
            return
        y = np.array([1.0 if r["fin_m"] > 0 else 0.0 for r in sub])
        ps = np.array([r["sim_p"] for r in sub])
        pc = np.array([r[f"{book}_p"] for r in sub])

        def one(ix):
            a, b, t = ps[ix], pc[ix], y[ix]
            x, z = a - b, t - b
            return np.mean((a - t) ** 2 - (b - t) ** 2), (x * z).sum() / max((x * x).sum(), 1e-9)
        base = one(np.arange(n))
        bs = np.array([one(rng.integers(0, n, n)) for _ in range(boots)])
        ci = lambda c: tuple(round(float(v), 4) for v in np.percentile(bs[:, c], [2.5, 97.5]))
        print(f"  {label}: n={n} Brier sim={np.mean((ps - y) ** 2):.4f} close={np.mean((pc - y) ** 2):.4f} "
              f"diff={base[0]:+.4f} {ci(0)}  w*={base[1]:+.2f} {ci(1)}  (sim mean {ps.mean():.3f}, close {pc.mean():.3f}, "
              f"home won {y.mean():.3f})")

    splits = [("ALL FBS", d), ("regular season", [r for r in d if not r["post"]]), ("postseason", [r for r in d if r["post"]]),
              ("neutral site", [r for r in d if r["neutral"]]), ("home site", [r for r in d if not r["neutral"]]),
              ("weeks <=8", [r for r in d if not r["post"] and r["week"] <= 8]),
              ("weeks 9+", [r for r in d if not r["post"] and r["week"] >= 9])]
    for book in BOOKS:
        bk = [r for r in splits[0][1] if f"{book}_m" in r and f"{book}_t" in r]
        if book != "draftkings" and len(bk) < 30:
            continue
        print(f"\n=== close = {book} ===")
        for label, sub in splits:
            sub = [r for r in sub if f"{book}_m" in r and f"{book}_t" in r]
            print(f"[{label}]")
            mae_w([r["sim_m"] for r in sub], [r[f"{book}_m"] for r in sub], [r["fin_m"] for r in sub], "margin")
            mae_w([r["sim_t"] for r in sub], [r[f"{book}_t"] for r in sub], [r["fin_t"] for r in sub], "total ")
            brier(sub, "home win", book)
    (work / "graded_rows.json").write_text(json.dumps([{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()}
                                                      for r in out]))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("--work", type=Path, required=True)
    e.add_argument("--from-date", default="2026-10-01")
    e.add_argument("--to-date", default="2026-12-23")
    g = sub.add_parser("grade")
    g.add_argument("--work", type=Path, required=True)
    g.add_argument("--season", type=int, default=2026)
    a = ap.parse_args()
    if a.cmd == "extract":
        from datetime import date, timedelta
        d0, d1 = date.fromisoformat(a.from_date), date.fromisoformat(a.to_date)
        days = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
        # only the dates the fleet holds a file for
        have = set(re.findall(r"(\d{4}-\d{2}-\d{2})\.jsonl\.gz", subprocess.run(
            ["ssh", "syndicate-ro", f"ls {REMOTE}/ncaaf_source/tracking/book_quotes"], capture_output=True, text=True).stdout))
        extract(a.work, [d for d in days if d in have])
    else:
        grade(a.work, a.season)


if __name__ == "__main__":
    main()

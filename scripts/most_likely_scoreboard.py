"""Scoreboard: of the legs we would have called X%, how many hit, and what a flat 1-unit bet at the listed price returned. Read-only; rule written before the
first result in .syndicate/findings_2026-12-25_nba_data_model_plan.md ("Scoreboard"). Writes syndicate/features/shared/most_likely_scoreboard.json.
Usage: python most_likely_scoreboard.py <snapshots_dir> <box_dir> <teams_csv> <universe_dir> <out.json>"""
from __future__ import annotations

import collections
import glob
import json
import math
import sys
from pathlib import Path
from zoneinfo import ZoneInfo
from datetime import datetime

import numpy as np
import pandas as pd

BANDS = [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 0.9), (0.9, 1.01)]
FAMILY = {"h2h": "Moneyline", "spreads": "Spread (main)", "spreads_alt": "Spread (alternate)", "totals": "Total (main)", "totals_alt": "Total (alternate)"}


def dec(price: float) -> float:
    return 1 + price / 100 if price > 0 else 1 + 100 / -price


def two_way(a: float, b: float) -> float:
    x, y = 1 / dec(a), 1 / dec(b)
    return x / (x + y)


def game_rows(snaps: Path, box: Path, teams: dict[str, str]) -> list[dict]:
    """Pre-tip snapshots (last quote 5+ minutes before tip, from the daily change log) -> settled legs."""
    boxes: dict[str, pd.DataFrame] = {}
    out = []
    for sf in sorted(glob.glob(str(snaps / "*.json"))):
        day = Path(sf).stem
        doc = json.loads(Path(sf).read_text())
        meta = doc["meta"]
        by: dict[tuple, dict] = collections.defaultdict(dict)
        for ev, book, mk, s, line, price, _l, _t in doc["q"]:
            if mk in FAMILY:
                by[(ev, mk, book)][(s, line)] = price
        scores: dict[str, tuple] = {}
        for ev, (home, away, ct) in meta.items():
            tip = datetime.fromisoformat(ct.replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
            d = tip.strftime("%Y-%m-%d")
            if d not in boxes:
                f = box / f"box_{d}.csv"
                boxes[d] = pd.read_csv(f, usecols=["team", "opp", "home", "team_pts", "opp_pts"]).drop_duplicates() if f.exists() else pd.DataFrame()
            b = boxes[d]
            h, a = teams.get(home), teams.get(away)
            if b.empty or not h or not a:
                continue
            r = b[(b.team == h) & (b.opp == a)]
            if len(r):
                scores[ev] = (float(r.team_pts.iloc[0]), float(r.opp_pts.iloc[0]))
        agg: dict[tuple, list] = collections.defaultdict(list)
        quotes: dict[tuple, list] = collections.defaultdict(list)
        for (ev, mk, book), sel in by.items():
            if ev not in scores:
                continue
            for (s, line), price in sel.items():
                opp = {"home": "away", "away": "home", "over": "under", "under": "over"}[s]
                oline = line if (mk.startswith("totals") or mk == "h2h") else (-line if line is not None else None)
                other = sel.get((opp, oline))
                if other is None:
                    continue
                agg[(ev, mk, s, line)].append(two_way(price, other))
                if book in ("draftkings", "fanatics"):
                    quotes[(ev, mk, s, line)].append(price)
        for key, ps in agg.items():
            ev, mk, s, line = key
            if len(ps) < 2 or not quotes.get(key):
                continue
            hp, ap = scores[ev]
            if mk == "h2h":
                win, push = (hp > ap if s == "home" else ap > hp), hp == ap
            elif mk.startswith("spreads"):
                m = (hp + line) - ap if s == "home" else (ap + line) - hp
                win, push = m > 0, m == 0
            else:
                t = hp + ap
                win, push = (t > line if s == "over" else t < line), t == line
            if push:
                continue
            out.append({"sport": "nba", "group": FAMILY[mk], "event": ev, "date": day, "p": float(np.mean(ps)), "y": float(win), "price": max(quotes[key], key=dec),
                        "mk": mk, "s": s, "line": line, "tip": meta[ev][2], "home": meta[ev][0]})
    return out


def prop_rows(udir: Path) -> list[dict]:
    out = []
    for f, sport, ycol in (("universe_legs_2026-11-08_to_12-10.csv", "nba", None), ("final_test_nba_2026-12-11_to_24.csv", "nba", None), ("nfl_univ.csv", "nfl", None),
                           ("final_test_nfl_2026-12-04_to_24.csv", "nfl", None)):
        d = pd.read_csv(udir / f)
        d = d[(d.pm >= 0.5) & d.best.notna()]
        for r in d.itertuples():
            out.append({"sport": sport, "group": f"Props, main line ({sport.upper()})", "event": r.event, "date": r.date, "p": float(r.pm), "y": float(r.y), "price": float(r.best)})
    return out


def boot(rows: pd.DataFrame, fn, n=300) -> list:
    rng = np.random.default_rng(1)
    idx = list(rows.groupby("event").indices.values())
    vals = []
    for _ in range(n):
        pick = np.concatenate([idx[i] for i in rng.integers(0, len(idx), len(idx))])
        vals.append(fn(rows.iloc[pick]))
    return [round(float(np.percentile(vals, 2.5)), 4), round(float(np.percentile(vals, 97.5)), 4)]


def table(df: pd.DataFrame) -> list[dict]:
    out = []
    df = df.assign(dec=[dec(p) for p in df.price])
    df = df.assign(ret=np.where(df.y == 1, df.dec - 1, -1.0))
    for grp, g in df.groupby("group"):
        for lo, hi in BANDS:
            s = g[(g.p >= lo) & (g.p < hi)]
            if not len(s):
                continue
            out.append({"group": grp, "band": [lo, min(hi, 1.0)], "n": int(len(s)), "games": int(s.event.nunique()), "called": round(float(s.p.mean()), 4),
                        "hit": round(float(s.y.mean()), 4), "hit_ci95": boot(s, lambda x: x.y.mean()) if s.event.nunique() > 3 else None,
                        "flat_return": round(float(s.ret.mean()), 4), "flat_return_ci95": boot(s, lambda x: x.ret.mean()) if s.event.nunique() > 3 else None,
                        "avg_price_break_even": round(float((1 / s.dec).mean()), 4), "thin": bool(len(s) < 100)})
    return out


def main(snaps, box, teams_csv, udir, out_path) -> None:
    t = pd.read_csv(teams_csv)[["team", "team_abbr"]].drop_duplicates()
    teams = dict(zip(t.team, t.team_abbr))
    rows = game_rows(Path(snaps), Path(box), teams) + prop_rows(Path(udir))
    df = pd.DataFrame(rows)
    res = {"built_at": datetime.utcnow().isoformat() + "Z", "legs": int(len(df)), "dates": [str(df.date.min()), str(df.date.max())], "rows": table(df),
           "caveats": ["Game markets: the last DraftKings/Fanatics/FanDuel/BetMGM quote at least 5 minutes before tip; chance from books quoting both sides, 2+ books.", "Props: price is the best at any book, not DraftKings or Fanatics.",
                       "Team totals and alternate prop lines are not in this pool yet."], "forward": {"logged_sets": ["data_2026-12-25_most_likely_best_bets.jsonl"], "graded": 0}}
    Path(out_path).write_text(json.dumps(res, separators=(",", ":")))
    for r in res["rows"]:
        print(f"{r['group']:<28} {r['band'][0]:.1f}-{r['band'][1]:.1f} n={r['n']:<6} games={r['games']:<4} called {r['called']:.3f} hit {r['hit']:.3f} {r['hit_ci95']} flat {r['flat_return']:+.3f} {r['flat_return_ci95']}{' THIN' if r['thin'] else ''}")


if __name__ == "__main__":
    main(*sys.argv[1:6])

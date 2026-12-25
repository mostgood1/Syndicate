"""Do NBA similar-games views add anything to RECORDED live total quotes? (rule fixed BEFORE the run, 2026-12-25)

DATA. The fleet's live gameline ledger rows for NBA totals, full game and first half (live score, period and clock from the row's own
state_period / state_clock_seconds, the line, quote age, the market's de-vigged over chance), 2026-11-12 on; finals and pregame totals
from the 2026-27 score timeline and ESPN closing lines (home_spread_close negative = home favoured). The model is trained on the
2019-20..2024-25 score timelines with the offline-only closing-lines file (never shipped) and never sees the game it prices.

DESIGN. One decision per game, segment and checkpoint (first fresh row at or after the checkpoint); fresh = quote age <= 120 s;
checkpoints: 12 and 24 minutes played (full game), 12 minutes (first half, line quoted before halftime). Overtime games dropped.

PRE-REGISTERED RULE (same shape as the NFL rule, written before any result was read). Leans on live NBA totals may be allowed only if, at
EVERY checkpoint with >= 30 games, (a) the 50/50 blend of model and market beats the market alone on log loss by >= 0.003, and (b) among
decisions where the model differs from the market by 5-12 points, the model's side wins >= 3 points more often than the market's
de-vigged chance implies over >= 30 decisions. Otherwise NBA totals stay "our view" with no recommendation.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.similar import Index, similar  # noqa: E402

FRESH = 120.0
LENGTH = 2880
CHECKS = {("full", 720): 720, ("full", 1440): 1440, ("h1", 720): 720}
ABBR = {"Atlanta Hawks": "ATL", "Brooklyn Nets": "BKN", "Boston Celtics": "BOS", "Charlotte Hornets": "CHA", "Chicago Bulls": "CHI", "Cleveland Cavaliers": "CLE",
        "Dallas Mavericks": "DAL", "Denver Nuggets": "DEN", "Detroit Pistons": "DET", "Golden State Warriors": "GSW", "Houston Rockets": "HOU", "Indiana Pacers": "IND",
        "LA Clippers": "LAC", "Los Angeles Clippers": "LAC", "Los Angeles Lakers": "LAL", "Memphis Grizzlies": "MEM", "Miami Heat": "MIA", "Milwaukee Bucks": "MIL",
        "Minnesota Timberwolves": "MIN", "New Orleans Pelicans": "NOP", "New York Knicks": "NYK", "Oklahoma City Thunder": "OKC", "Orlando Magic": "ORL",
        "Philadelphia 76ers": "PHI", "Phoenix Suns": "PHX", "Portland Trail Blazers": "POR", "Sacramento Kings": "SAC", "San Antonio Spurs": "SAS", "Toronto Raptors": "TOR",
        "Utah Jazz": "UTA", "Washington Wizards": "WAS"}


def ll(p, y):
    p = min(max(p, 0.02), 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--train-index", required=True); ap.add_argument("--timeline", required=True); ap.add_argument("--lines", required=True)
    ap.add_argument("--ledger-dir", required=True); ap.add_argument("--out")
    a = ap.parse_args(argv)
    idx = Index.from_json(json.loads(Path(a.train_index).read_text()))
    idx = idx.subset(~np.isnan(idx.total))
    tl = pd.read_csv(a.timeline)
    lines = pd.read_csv(a.lines).set_index("event_id")
    games = {}
    for eid, g in tl.groupby("event_id"):
        if eid not in lines.index or g.sec_elapsed.max() > LENGTH or g.home_score.max() + g.away_score.max() < 150:
            continue
        ln = lines.loc[eid]
        if isinstance(ln, pd.DataFrame):
            ln = ln.iloc[0]
        r0 = g.iloc[0]
        games[(r0.date, r0.home_team, r0.away_team)] = {"final": float(g.home_score.max() + g.away_score.max()), "pre": float(ln.close_total), "tl": g.sort_values("sec_elapsed")}
    rows_by = defaultdict(list)
    for f in sorted(glob.glob(f"{a.ledger_dir}/*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            if r.get("quote_age_seconds") is None or r["quote_age_seconds"] > FRESH or r.get("market_fair_prob_over") is None or r.get("state_period") is None:
                continue
            if r["state_period"] > 4:
                continue
            k = (r["date"], ABBR.get(r["home_team"]), ABBR.get(r["away_team"]), r["segment"])
            rows_by[k].append(r)
    per = {c: [] for c in CHECKS}
    seen_games = set()
    for (date, h, aw, seg), rows in rows_by.items():
        gm = games.get((date, h, aw))
        if gm is None:
            continue
        seen_games.add((date, h, aw))
        rows.sort(key=lambda r: r["recorded_at"])
        tl_ = gm["tl"]
        for (s, cp) in CHECKS:
            if s != seg:
                continue
            for r in rows:
                t = (r["state_period"] - 1) * 720.0 + (720.0 - float(r["state_clock_seconds"]))
                if t < cp:
                    continue
                hs, as_ = int(float(r["home_score"])), int(float(r["away_score"]))
                line = float(r["line"])
                end = LENGTH if seg == "full" else 1440
                tl_end = tl_[tl_.sec_elapsed <= end]
                fin_seg = float(tl_end.home_score.iloc[-1] + tl_end.away_score.iloc[-1]) if seg == "h1" else gm["final"]
                if fin_seg == line:
                    break
                d = similar(idx, t=t, we=end, home_pts=hs, away_pts=as_, pre_total=gm["pre"], beta=1.0)
                p_mod = d.p_over(line - (hs + as_))
                per[(s, cp)].append({"p_mod": p_mod, "p_mkt": float(r["market_fair_prob_over"]), "y": 1.0 if fin_seg > line else 0.0})
                break
    out = {"games_matched": len(seen_games), "train_games": int(len(idx.ids))}
    verdicts = []
    for key, rows in per.items():
        if not rows:
            out[f"{key[0]}_{key[1]}s"] = {"n": 0}
            continue
        pm = np.array([r["p_mod"] for r in rows]); pk = np.array([r["p_mkt"] for r in rows]); y = np.array([r["y"] for r in rows])
        f = lambda p: float(np.mean([ll(x, z) for x, z in zip(p, y)]))
        gap = pm - pk
        sel = (np.abs(gap) >= 0.05) & (np.abs(gap) <= 0.12)
        hit = np.where(gap > 0, y, 1 - y); imp = np.where(gap > 0, pk, 1 - pk)
        res = {"n": len(rows), "log_loss_market": round(f(pk), 4), "log_loss_model": round(f(pm), 4), "log_loss_blend": round(f(0.5 * pm + 0.5 * pk), 4),
               "lean_decisions": int(sel.sum()), "lean_hit_rate": round(float(hit[sel].mean()), 3) if sel.sum() else None, "lean_market_implied": round(float(imp[sel].mean()), 3) if sel.sum() else None}
        a_ok = res["log_loss_market"] - res["log_loss_blend"] >= 0.003
        b_ok = res["lean_decisions"] >= 30 and res["lean_hit_rate"] is not None and res["lean_hit_rate"] - res["lean_market_implied"] >= 0.03
        res["rule_a"], res["rule_b"] = bool(a_ok), bool(b_ok)
        out[f"{key[0]}_{key[1]}s"] = res
        if len(rows) >= 30:
            verdicts.append(a_ok and b_ok)
    out["LEANS_ALLOWED"] = bool(verdicts) and all(verdicts)
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

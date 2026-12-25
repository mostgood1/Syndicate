"""Do similar-games leans add anything to RECORDED live full-game total quotes? (rule fixed BEFORE the run)

DATA. The live gameline ledger rows for NFL full-game totals (live score, line, quote age, the market's own de-vigged
over chance), every date the fleet kept; finals from nflverse play-by-play. The ledger has NO game clock, so the clock is
ESTIMATED from wall time since kickoff (schedule gameday/gametime) and then clipped into the interval the recorded score
allows on the real play-by-play score timeline. Error is a few minutes of game time; stated in the output.

DESIGN. One decision per game per checkpoint (first fresh row after the checkpoint), never more. Checkpoints: estimated
elapsed >= 1200 s and >= 2400 s. Fresh = quote age <= 120 s. The model never sees its own game (leave-one-game-out).
Overtime games are dropped (the index holds regulation only).

PRE-REGISTERED RULE (written before any result was read). The page may issue leans on live NFL totals only if, at BOTH
checkpoints, (a) the 50/50 blend of model and market beats the market alone on log loss by at least 0.005, and (b) among
games where the model differs from the market by 5-12 points, the model's side wins at least 3 points more often than the
market's de-vigged chance implies, over at least 30 games. Otherwise totals stay read-only (no LEAN).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from syndicate.features.scenario.similar import Index, similar  # noqa: E402
from syndicate.features.scenario.teams import nfl_abbr_for  # noqa: E402

FRESH = 120.0
CHECKPOINTS = (1200, 2400)
ABBR_FIX = {"LAR": "LA", "WSH": "WAS"}


def ll(p, y):
    p = min(max(p, 0.02), 0.98)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def wall_to_elapsed(minutes_since_kick: float) -> float:
    """Typical NFL broadcast: ~2.45 wall seconds per game second per half, 13 min halftime."""
    m = minutes_since_kick
    first_half_wall = 76.0
    if m <= first_half_wall:
        return 1800.0 * max(m, 0) / first_half_wall
    if m <= first_half_wall + 13:
        return 1800.0
    return min(3600.0, 1800.0 + 1800.0 * (m - first_half_wall - 13) / 78.0)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--totals-index", required=True)
    ap.add_argument("--ledger-dir", required=True)
    ap.add_argument("--schedule", required=True)
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    idx = Index.from_json(json.loads(Path(a.totals_index).read_text()))
    raw = json.loads(Path(a.totals_index).read_text())["games"]
    meta = {(g["home"], g["away"], g["season"]): i for i, g in enumerate(raw)}
    sched = {}
    for r in csv.DictReader(open(a.schedule)):
        try:
            ko = datetime.strptime(f'{r["gameday"]} {r["gametime"]}', "%Y-%m-%d %H:%M").replace(tzinfo=timezone(timedelta(hours=-5)))
        except Exception:  # noqa: BLE001
            continue
        sched[(r["home_team"], r["away_team"], int(r["season"]), r["gameday"])] = (ko.astimezone(timezone.utc), r)
    games = defaultdict(list)
    for f in sorted(glob.glob(f"{a.ledger_dir}/*.jsonl")):
        for line in open(f):
            r = json.loads(line)
            if r["segment"] != "full" or r.get("home_score") is None or r.get("market_fair_prob_over") is None:
                continue
            if r.get("quote_age_seconds") is None or r["quote_age_seconds"] > FRESH:
                continue
            games[(r["date"], r["home_team"], r["away_team"])].append(r)
    per = {c: [] for c in CHECKPOINTS}
    used = dropped = 0
    for (date, hn, an), rows in games.items():
        h, aw = nfl_abbr_for(hn), nfl_abbr_for(an)
        h, aw = ABBR_FIX.get(h, h), ABBR_FIX.get(aw, aw)
        gi = meta.get((h, aw, 2026))
        s = sched.get((h, aw, 2026, date))
        if gi is None or s is None:
            dropped += 1
            continue
        ko, srow = s
        if idx.h[gi, -1] == idx.a[gi, -1]:
            dropped += 1  # regulation tie: probably overtime
            continue
        final = float(idx.h[gi, -1] + idx.a[gi, -1])
        train = idx.subset(np.arange(len(idx.ids)) != gi)
        pre = float(srow["total_line"]) if srow.get("total_line") else float(idx.total[gi])
        rows.sort(key=lambda r: r["recorded_at"])
        for cp in CHECKPOINTS:
            for r in rows:
                t_wall = datetime.fromisoformat(r["recorded_at"])
                est = wall_to_elapsed((t_wall - ko).total_seconds() / 60.0)
                hs, as_ = int(r["home_score"]), int(r["away_score"])
                # clip into the interval where the real score timeline shows exactly this score
                ok = np.where((idx.h[gi] == hs) & (idx.a[gi] == as_))[0]
                if len(ok) == 0:
                    continue
                lo, hi = ok.min() * 30.0, (ok.max() + 1) * 30.0
                t = float(min(max(est, lo), hi))
                if t < cp:
                    continue
                line = float(r["line"])
                d = similar(train, t=t, we=3600, home_pts=hs, away_pts=as_, pre_total=pre)
                p_mod = d.p_over(line - (hs + as_))
                if final == line:
                    break
                per[cp].append({"g": f"{date} {h}-{aw}", "t": t, "p_mod": p_mod, "p_mkt": float(r["market_fair_prob_over"]), "y": 1.0 if final > line else 0.0})
                used += 1
                break
    out = {"games_with_fresh_rows": len(games), "dropped": dropped, "note": "clock estimated from wall time clipped into the real score timeline"}
    verdicts = []
    for cp, rows in per.items():
        if not rows:
            continue
        pm = np.array([r["p_mod"] for r in rows]); pk = np.array([r["p_mkt"] for r in rows]); y = np.array([r["y"] for r in rows])
        f = lambda p: float(np.mean([ll(x, z) for x, z in zip(p, y)]))
        gap = pm - pk
        sel = (np.abs(gap) >= 0.05) & (np.abs(gap) <= 0.12)
        side_p = np.where(gap > 0, pm, 1 - pm)  # not used for the rule
        mkt_side = np.where(gap > 0, pk, 1 - pk)
        hit = np.where(gap > 0, y, 1 - y)
        n_sel = int(sel.sum())
        res = {"n_games": len(rows), "log_loss_market": round(f(pk), 4), "log_loss_model": round(f(pm), 4), "log_loss_blend": round(f(0.5 * pm + 0.5 * pk), 4),
               "lean_games": n_sel, "lean_hit_rate": round(float(hit[sel].mean()), 3) if n_sel else None,
               "lean_market_implied": round(float(mkt_side[sel].mean()), 3) if n_sel else None}
        a_ok = res["log_loss_market"] - res["log_loss_blend"] >= 0.005
        b_ok = n_sel >= 30 and res["lean_hit_rate"] is not None and (res["lean_hit_rate"] - res["lean_market_implied"]) >= 0.03
        res["rule_a_blend_beats_market_by_0.005"] = bool(a_ok); res["rule_b_lean_beats_market_by_3pts_n30"] = bool(b_ok)
        out[f"checkpoint_{cp}s"] = res
        verdicts.append(a_ok and b_ok)
    out["LEANS_ALLOWED"] = bool(verdicts) and len(verdicts) == len(CHECKPOINTS) and all(verdicts)
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

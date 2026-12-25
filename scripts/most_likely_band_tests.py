"""Rules are in .syndicate/findings_2026-12-25_nba_data_model_plan.md ("Does our sim agree-or-not help inside the 70-80% band?"), written before any result.
Usage: python most_likely_band_tests.py <snapshots_dir> <sims_dir> <box_dir> <teams_csv> [out.json]"""
from __future__ import annotations

import glob
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from most_likely_scoreboard import dec, game_rows  # noqa: E402


def sims_for(sdir: Path) -> dict[tuple, dict]:
    out: dict[tuple, dict] = {}
    for f in glob.glob(str(sdir / "*.json")):
        day = Path(f).stem
        for g in json.loads(Path(f).read_text()):
            if g.get("projected") is None:
                continue
            e = out.setdefault((day, g["event_id"]), {})
            if g["market"] == "totals":
                e["total"] = float(g["projected"])
            elif g["market"] in ("spreads", "h2h") and g.get("side") in ("home", "away"):
                e["margin"] = float(g["projected"]) if g["side"] == "home" else -float(g["projected"])
    return out


def agree(r, sim) -> tuple[float | None, float | None]:
    """(gap in points the sim sits on the leg's side of its line; None if no sim)."""
    if r.mk == "totals_alt":
        if "total" not in sim:
            return None
        return (sim["total"] - r.line) if r.s == "over" else (r.line - sim["total"])
    if "margin" not in sim:
        return None
    m = sim["margin"] if r.s == "home" else -sim["margin"]
    return m + r.line


def boot_diff(a: pd.DataFrame, b: pd.DataFrame, col: str, n=300) -> list:
    rng = np.random.default_rng(1)
    ga, gb = list(a.groupby("event").indices.values()), list(b.groupby("event").indices.values())
    out = []
    for _ in range(n):
        ia = np.concatenate([ga[i] for i in rng.integers(0, len(ga), len(ga))])
        ib = np.concatenate([gb[i] for i in rng.integers(0, len(gb), len(gb))])
        out.append(a[col].values[ia].mean() - b[col].values[ib].mean())
    return [round(float(np.percentile(out, 2.5)), 4), round(float(np.percentile(out, 97.5)), 4)]


def main(snaps, sdir, box, teams_csv, out_path=None) -> None:
    t = pd.read_csv(teams_csv)[["team", "team_abbr"]].drop_duplicates()
    df = pd.DataFrame(game_rows(Path(snaps), Path(box), dict(zip(t.team, t.team_abbr))))
    df["dec"] = [dec(p) for p in df.price]
    df["ret"] = np.where(df.y == 1, df.dec - 1, -1.0)
    sims = sims_for(Path(sdir))
    band = df[df.group.isin(["Spread (alternate)", "Total (alternate)"]) & (df.p >= 0.7) & (df.p < 0.8)].copy()
    gaps = [agree(r, sims.get((r.date, r.event), {})) for r in band.itertuples()]
    band["gap"] = gaps
    sub = band[band.gap.notna()].copy()
    print(f"band legs {len(band)}, with a sim line {len(sub)}, games {sub.event.nunique()}")
    days = sorted(sub.date.unique())
    cut = days[int(len(days) * 0.6)]
    res = {"cut": cut}
    for name, part in (("development", sub[sub.date < cut]), ("check", sub[sub.date >= cut]), ("all", sub)):
        a, d = part[part.gap > 0], part[part.gap <= 0]
        sa = part[part.gap >= 3]
        row = {"legs": len(part), "games": int(part.event.nunique()), "agree": [len(a), round(a.y.mean(), 4), round(a.ret.mean(), 4)], "disagree": [len(d), round(d.y.mean(), 4), round(d.ret.mean(), 4)],
               "hit_gap": round(a.y.mean() - d.y.mean(), 4), "hit_gap_ci95": boot_diff(a, d, "y"), "ret_gap": round(a.ret.mean() - d.ret.mean(), 4), "ret_gap_ci95": boot_diff(a, d, "ret"),
               "strong_agree": [len(sa), round(sa.y.mean(), 4), round(sa.ret.mean(), 4)] if len(sa) else None, "called_agree": round(a.p.mean(), 4), "called_disagree": round(d.p.mean(), 4)}
        res[name] = row
        print(name, json.dumps(row))
    # parlay back-test: per day, band legs (alt spreads/totals 70-80%), one per game, top by called chance then earlier tip
    band = band.sort_values(["date", "p", "tip"], ascending=[True, False, True])
    for k in (2, 3):
        recs = []
        skipped = 0
        for day, g in band.groupby("date", sort=True):
            g = g.drop_duplicates("event")
            if len(g) < k:
                skipped += 1
                continue
            legs = g.iloc[:k]
            win = bool(legs.y.all())
            d = float(np.prod(legs.dec.values))
            recs.append({"date": day, "win": win, "dec": d, "chance": float(np.prod(legs.p.values))})
        r = pd.DataFrame(recs)
        for boost in (0.0, 0.25, 0.5):
            prof = np.where(r.win, (r.dec - 1) * (1 + boost), -1.0)
            run = best = cur = 0
            peak = eq = dd = 0.0
            for x in prof:
                cur = cur + 1 if x < 0 else 0
                best = max(best, cur)
                eq += x
                peak = max(peak, eq)
                dd = max(dd, peak - eq)
            rng = np.random.default_rng(1)
            bs = [prof[rng.integers(0, len(prof), len(prof))].mean() for _ in range(300)]
            row = {"legs": k, "boost": boost, "tickets": len(r), "skipped_days": skipped, "hit": round(float(r.win.mean()), 4), "called_ticket_chance": round(float(r.chance.mean()), 4),
                   "flat_return": round(float(prof.mean()), 4), "return_ci95": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)],
                   "longest_losing_run": int(best), "worst_drawdown_units": round(dd, 2)}
            res.setdefault("parlay", []).append(row)
            print(json.dumps(row))
    # called-chance check and smallest-vig rule (rules in the findings file, "Parlay check at the called chance")
    band["vig"] = 1 / band.dec - band.p
    for label, order in (("highest called chance", ["date", "p", "tip"]), ("smallest vig", ["date", "vig", "tip"])):
        asc = [True, False, True] if label.startswith("highest") else [True, True, True]
        b2 = band.sort_values(order, ascending=asc)
        for k in (2, 3):
            recs = []
            for day, g in b2.groupby("date", sort=True):
                g = g.drop_duplicates("event")
                if len(g) < k:
                    continue
                legs = g.iloc[:k]
                recs.append({"win": bool(legs.y.all()), "dec": float(np.prod(legs.dec.values)), "chance": float(np.prod(legs.p.values)), "vig": float(legs.vig.mean())})
            r = pd.DataFrame(recs)
            for boost in (0.0, 0.25, 0.5):
                ev_called = (r.chance * (1 + (r.dec - 1) * (1 + boost)) - 1).mean()
                prof = np.where(r.win, (r.dec - 1) * (1 + boost), -1.0)
                rng = np.random.default_rng(1)
                bs = [prof[rng.integers(0, len(prof), len(prof))].mean() for _ in range(300)]
                print(json.dumps({"rule": label, "legs": k, "boost": boost, "tickets": len(r), "avg_decimal": round(float(r.dec.mean()), 3), "avg_called_chance": round(float(r.chance.mean()), 4),
                                  "hit": round(float(r.win.mean()), 4), "return_at_called": round(float(ev_called), 4), "realised_return": round(float(prof.mean()), 4),
                                  "realised_ci95": [round(float(np.percentile(bs, 2.5)), 4), round(float(np.percentile(bs, 97.5)), 4)], "avg_leg_vig": round(float(r.vig.mean()), 4)}))
    if out_path:
        Path(out_path).write_text(json.dumps(res))


if __name__ == "__main__":
    main(*sys.argv[1:6])

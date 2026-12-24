"""Replay of the NFL live full-game SPREAD and TOTAL: our recorded number beside the market's, graded on finals.

Record-only, no load: since 12-08 the refresh-worker records the live re-sim's margin and total (`model_margin_mean`,
`model_total_mean`) on every ledger row beside the market's line, even though spreads and totals are withheld from
display (`live_resim_published_no_distribution_for_this_market`). The market's live line is the market's own forecast
of the final margin / total, so the paired question is who is closer to the final score:
    A = |model mean - final|, B = |market line - final|, A-B per row, game-clustered bootstrap CI95.
Time left comes from the evidence log's `live_state` (period, clock) joined by game and nearest time (<= 120 s).
Usage: python scripts/replay_nfl_live_spread_total.py --dir DIR --sched schedules_games.csv
  DIR holds copies of live_gameline_ledger_<date>.jsonl as led_<date>.jsonl and live_evidence/nfl as ev_<date>.jsonl.
Spread `line` is the expected final HOME margin (home-positive; measured: |line-model|=3.1 vs |-line-model|=21.9 over
3,291 rows). Quote age is capped (default 120 s) so a stale line is not scored against a fresh model.
"""
from __future__ import annotations

import argparse
import glob
import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd


def _ts(v: str) -> float:
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()


def load(d: Path, sched: Path, max_quote_age: float) -> pd.DataFrame:
    s = pd.read_csv(sched)
    s = s[(s.season == 2026) & s.home_score.notna()][["gameday", "home_team", "away_team", "home_score", "away_score"]]
    ticks: dict[str, list[tuple[float, int, int]]] = {}
    abbr: dict[str, tuple[str, str]] = {}
    for f in sorted(glob.glob(str(d / "ev_*.jsonl"))):
        for line in open(f):
            r = json.loads(line)
            ls = ((r.get("extra") or {}).get("recordDistributions") or {}).get("live_state") or {}
            if r.get("ok") and ls.get("period") and ls.get("clock_seconds") is not None:
                key = str(r["home_name"]).lower()
                abbr[key] = (r["home"], r["away"])
                left = max(0, 4 - int(ls["period"])) * 900 + int(ls["clock_seconds"]) if int(ls["period"]) <= 4 else 0
                ticks.setdefault(key, []).append((_ts(r["observed_at"]), left, int(ls["period"])))
    out = []
    for f in sorted(glob.glob(str(d / "led_*.jsonl"))):
        day = Path(f).stem.replace("led_", "2026-")
        for line in open(f):
            r = json.loads(line)
            if r["segment"] != "full" or r["market"] not in ("spreads", "totals") or r.get("line") is None:
                continue
            mean = r.get("model_margin_mean") if r["market"] == "spreads" else r.get("model_total_mean")
            hs, as_ = r.get("home_score"), r.get("away_score")
            age = r.get("quote_age_seconds")
            if mean is None or hs in (None, "") or age is None or age > max_quote_age or r.get("game_state") != "live":
                continue
            key = str(r["home_team"]).lower()
            if key not in abbr:
                continue
            t = _ts(r["recorded_at"])
            near = [(abs(x[0] - t), x) for x in ticks.get(key, [])]
            if not near or min(near)[0] > 120:
                continue
            left, period = min(near)[1][1], min(near)[1][2]
            h, a = abbr[key]
            g = s[(s.home_team == h) & (s.away_team == a) & (abs(pd.to_datetime(s.gameday) - pd.to_datetime(day)).dt.days <= 1)]
            if g.empty:
                continue
            fh, fa = float(g.home_score.iloc[0]), float(g.away_score.iloc[0])
            final = (fh - fa) if r["market"] == "spreads" else (fh + fa)
            out.append({"game": f"{h}-{a}-{g.gameday.iloc[0]}", "market": r["market"], "mean": float(mean), "line": float(r["line"]),
                        "final": final, "left_min": left / 60.0, "period": period})
    return pd.DataFrame(out)


def report(df: pd.DataFrame, label: str, rng: np.random.Generator, boots: int = 2000) -> None:
    if df.empty:
        print(f"{label}: n=0")
        return
    games = df.game.unique()
    idx = {g: np.where(df.game.values == g)[0] for g in games}
    d = (abs(df["mean"] - df.final) - abs(df.line - df.final)).values
    x, z = (df["mean"] - df.line).values, (df.final - df.line).values
    def stat(sel):
        i = np.concatenate([idx[g] for g in sel])
        return d[i].mean(), (x[i] * z[i]).sum() / max((x[i] ** 2).sum(), 1e-9)
    base = stat(games)
    bs = np.array([stat(rng.choice(games, len(games))) for _ in range(boots)])
    ci = lambda k: tuple(np.round(np.percentile(bs[:, k], [2.5, 97.5]), 2))
    print(f"{label}: rows={len(df)} games={len(games)} MAE model={abs(df['mean']-df.final).mean():.2f} market={abs(df.line-df.final).mean():.2f} "
          f"A-B={base[0]:+.2f} CI{ci(0)} w*={base[1]:+.2f} CI{ci(1)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, required=True)
    ap.add_argument("--sched", type=Path, required=True)
    ap.add_argument("--max-quote-age", type=float, default=120.0)
    a = ap.parse_args()
    df = load(a.dir, a.sched, a.max_quote_age)
    rng = np.random.default_rng(11)
    for mk in ("spreads", "totals"):
        m = df[df.market == mk]
        report(m, f"{mk} ALL", rng)
        for lo, hi, name in ((30, 61, "30-60 min left"), (15, 30, "15-30"), (5, 15, "5-15"), (0, 5, "0-5")):
            report(m[(m.left_min >= lo) & (m.left_min < hi) if hi < 61 else (m.left_min >= lo)], f"{mk} {name}", rng)


if __name__ == "__main__":
    main()

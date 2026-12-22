"""#836 outcome read: end-game flags by the age of the state they were priced on (live-rail owner, 2026-12-22). Read-only.

Question: are live end-game flags priced on a state older than 30 s worse than the book's no-vig fair than fresh ones? (The rule
`SYNDICATE_LIVE_ENDGAME_FRESHNESS=on` refuses the stale ones; the dev read was +0.174 nats vs Kalshi on 767 line-instants / 85
games.) This is the confirmation from the fleet's own ledgers, which keep the rows because shadow still prices them.

Build the input over the window you want (NBA shown; NHL and NCAAF the same with --sports and their clock below):
    py -3 scripts/live_edge_accuracy.py --ledger-root <data root> --sports nba --start 2026-12-08 --end <day> \
        --cache-dir <espn cache> --flags-out flags.jsonl --json-out acc.json
    py -3 scripts/live_edge_context.py --flags flags.jsonl --cache-dir <espn cache> --sports nba --boot 200 \
        --context-out ctx.jsonl --md-out ctx.md
    py -3 scripts/endgame_freshness_outcome_read.py --context ctx.jsonl --sport nba

End game = the last 5% of regulation (NBA Q4 last 144 s, NHL P3 last 180 s) or overtime. State age = recorded_at -
live_state_as_of. Metric = Brier(model) - Brier(book's no-vig fair) on the flagged side, 95% bootstrap over games (2,000
draws). A positive number is worse than the book. Result 12-22 (NBA, 12-08..12-21): fresh -0.0085 [-0.0346, +0.0191]
76 flags / 26 games; stale +0.0099 [-0.0073, +0.0269] 201 / 62; not significant yet (z ~1.1 on the difference).
"""
from __future__ import annotations

import argparse
import collections
import json
import random
from datetime import datetime
from pathlib import Path

# sport -> (regulation periods, seconds per period); the end game is the last 5% of total regulation seconds
CLOCKS = {"nba": (4, 720), "nhl": (3, 1200), "ncaaf": (4, 900)}
END_SHARE = 0.05
MAX_AGE_S = 30.0


def _t(raw):
    return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))


def in_end_game(sport: str, period, clock) -> bool:
    periods, per_len = CLOCKS[sport]
    if period is None or clock is None:
        return False
    if period > periods:
        return True
    return period == periods and clock <= END_SHARE * periods * per_len


def rows(path: Path, sport: str):
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        if f.get("sport") != sport or f.get("segment") != "full" or f.get("hit") is None:
            continue
        if not in_end_game(sport, f.get("state_period"), f.get("state_clock_seconds")):
            continue
        if not f.get("live_state_as_of") or not f.get("recorded_at"):
            continue
        age = (_t(f["recorded_at"]) - _t(f["live_state_as_of"])).total_seconds()
        pm, pf, h = f["p_model_side"], f["p_fair_side"], 1.0 if f["hit"] else 0.0
        out.append((f.get("espn_event_id") or f["event_id"], age, (pm - h) ** 2 - (pf - h) ** 2))
    return out


def boot(sel, draws=2000, seed=20261222):
    by = collections.defaultdict(list)
    for game, _age, d in sel:
        by[game].append(d)
    keys = list(by)
    if len(keys) < 5:
        return None
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        v = [x for k in rng.choices(keys, k=len(keys)) for x in by[k]]
        means.append(sum(v) / len(v))
    means.sort()
    allv = [x for k in keys for x in by[k]]
    return {"brier_model_minus_fair": round(sum(allv) / len(allv), 4),
            "ci95": [round(means[int(0.025 * draws)], 4), round(means[int(0.975 * draws)], 4)],
            "flags": len(allv), "games": len(keys)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--context", required=True)
    ap.add_argument("--sport", default="nba", choices=sorted(CLOCKS))
    args = ap.parse_args(argv)
    rs = rows(Path(args.context), args.sport)
    print(json.dumps({"sport": args.sport, "end_game_flags": len(rs), "max_age_s": MAX_AGE_S,
                      "fresh": boot([r for r in rs if r[1] <= MAX_AGE_S]),
                      "stale": boot([r for r in rs if r[1] > MAX_AGE_S]), "all": boot(rs)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

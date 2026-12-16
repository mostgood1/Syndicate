#!/usr/bin/env python3
"""MLB rows for the self-tune loop: the live-prop ranking blend (tuning/live_prop_ranking/default.json).

Tunables (read by syndicate/features/mlb/sim_engine/live_prop_ranking.py `_resolve_side_prior`, from the RESOLVED
sub-config, not the file's top level): prior_blend_k and prior_blend_cap. The predictor resolves `props[<prop>]` first and
falls back to `default` (also when the prop's entry is disabled), so a value must be set on `default` AND every `props`
entry; the hooks do that.

EXPORT (read-only on the data root; writes the rows file under it unless --out is given):
    py -3 scripts/self_tune/mlb_rows.py export --root R --end 2026-10-31 [--start 2026-03-26] [--out DIR] [--cache-dir DIR]
  Source: mlb_source/data/live_lens/prop_registry/live_prop_observations_<date>.jsonl and the same under
  mlb_source/source_artifacts/. The FIRST observation per (date, key) (earliest recordedAt) is the decision point.
  y comes from the FINAL box score (statsapi, cached under --cache-dir), never from a mid-game actualSoFar.
  Refusals are counted by reason: prop_unmapped, boxscore_unavailable, player_not_in_boxscore, stat_absent, push, bad_line.
  Row: {game, date, y, prop, row}; `row` is the flattened predictor input. Betting change: no (research only).

PREDICT HOOKS: predict_blend_k / predict_blend_cap -> predict_live_prop_win_probability per row (0.5 when it returns None;
the count is kept in FALLBACKS).
"""
from __future__ import annotations

import argparse
import copy
import glob
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

ROWS_REL = Path("reports/self_tune/rows/mlb_live_prop_ranking.jsonl")
CACHE_REL = Path("reports/self_tune/cache/mlb")
REGISTRY_RELS = (
    Path("mlb_source/data/live_lens/prop_registry"),
    Path("mlb_source/source_artifacts/data/live_lens/prop_registry"),
)
CFG_REL = Path("mlb_source/data/tuning/live_prop_ranking/default.json")

# observation prop -> prop_outcomes.MARKET_STATS key (the stat the box-score readers know)
PROP_MARKET = {
    "hits": "batter_hits",
    "total_bases": "batter_total_bases",
    "rbi": "batter_rbis",
    "runs": "batter_runs_scored",
    "home_runs": "batter_home_runs",
    "hits_runs_rbis": "batter_hits_runs_rbis",
    "strikeouts": "pitcher_strikeouts",
    "outs": "pitcher_outs",
    "earned_runs": "pitcher_earned_runs",
    "hits_allowed": "pitcher_hits_allowed",
    "walks_allowed": "pitcher_walks",
}

FALLBACKS = Counter()
_CFG: dict[str, Any] | None = None


# ----------------------------------------------------------------------------- predict hooks
def set_cfg(cfg: Mapping[str, Any] | None) -> None:
    """Inject (or clear, with None) the config the hooks use; tests call this."""
    global _CFG
    _CFG = copy.deepcopy(dict(cfg)) if cfg is not None else None


def _cfg() -> dict[str, Any]:
    global _CFG
    if _CFG is None:
        root = os.environ.get("SYNDICATE_DATA_ROOT")
        if not root:
            raise RuntimeError("SYNDICATE_DATA_ROOT is not set and no cfg was injected (mlb_rows.set_cfg)")
        _CFG = json.loads((Path(root) / CFG_REL).read_text(encoding="utf-8"))
    return _CFG


def _with_value(key: str, value: float) -> dict[str, Any]:
    cfg = copy.deepcopy(_cfg())
    targets = [cfg, cfg.get("default")] + list((cfg.get("props") or {}).values())
    for sub in targets:
        if isinstance(sub, dict) and (sub is not cfg or key in sub):
            sub[key] = float(value)
    return cfg


def _predict(rows: Sequence[Mapping[str, Any]], key: str, value: float) -> list[float]:
    from syndicate.features.mlb.sim_engine.live_prop_ranking import predict_live_prop_win_probability

    cfg = _with_value(key, value)
    out = []
    for r in rows:
        # side_prior=True: the tunables only act once SYNDICATE_MLB_LIVE_PROP_SIDE_PRIOR is loaded (before the
        # 12-16 reach fix the side prior never applied), so they are scored as they would serve with it on.
        p = predict_live_prop_win_probability(r["row"], cfg, prop_key=r.get("prop"), side_prior=True)
        if p is None:
            FALLBACKS[key] += 1
            p = 0.5
        out.append(float(p))
    return out


def predict_blend_k(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    return _predict(rows, "prior_blend_k", value)


def predict_blend_cap(rows: Sequence[Mapping[str, Any]], value: float) -> list[float]:
    return _predict(rows, "prior_blend_cap", value)


# ----------------------------------------------------------------------------- export
def _ts(text: Any) -> datetime:
    try:
        t = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return datetime.max.replace(tzinfo=timezone.utc)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _file_date(path: str) -> str:
    stem = Path(path).stem.rsplit("_", 3)
    return "-".join(stem[-3:])


def first_observations(root: Path, start: str, end: str) -> dict[tuple[str, str], dict[str, Any]]:
    """(date, key) -> earliest observation across both registry trees."""
    best: dict[tuple[str, str], dict[str, Any]] = {}
    for rel in REGISTRY_RELS:
        for path in sorted(glob.glob(str(root / rel / "live_prop_observations_*.jsonl"))):
            day = _file_date(path)
            if not (start <= day <= end):
                continue
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obs = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(obs, dict) or not obs.get("key"):
                        continue
                    k = (str(obs.get("date") or day)[:10], str(obs["key"]))
                    if k not in best or _ts(obs.get("recordedAt")) < _ts(best[k].get("recordedAt")):
                        best[k] = obs
    return best


def flatten(obs: Mapping[str, Any]) -> dict[str, Any]:
    snap = obs.get("snapshot") if isinstance(obs.get("snapshot"), Mapping) else {}
    gs = obs.get("gameState") if isinstance(obs.get("gameState"), Mapping) else {}
    row = {
        "market": obs.get("market"),
        "prop": obs.get("prop"),
        "selection": snap.get("selection") or obs.get("selection"),
        "team_side": obs.get("teamSide"),
        "market_line": snap.get("marketLine"),
        "odds": snap.get("odds"),
        "live_edge": snap.get("liveEdge"),
        "model_mean": snap.get("modelMean"),
        "actual_so_far": snap.get("actualSoFar"),
        "progress_fraction": gs.get("progressFraction"),
        "inning": gs.get("inning"),
        "outs": gs.get("outs"),
        "gameState": dict(gs),
    }
    if snap.get("modelProbOver") is not None:
        row["model_prob_over"] = snap.get("modelProbOver")
    return row


def export(root: Path, start: str, end: str, out: Path | None = None, cache_dir: Path | None = None,
           fetch: Callable[[str], Any] | None = None) -> dict[str, Any]:
    from syndicate.features.mlb import prop_outcomes

    grader = prop_outcomes.MlbPropGrader(cache_dir=cache_dir or (root / CACHE_REL), fetch=fetch)
    refusals: Counter[str] = Counter()
    rows: list[dict[str, Any]] = []
    for (day, _key), obs in sorted(first_observations(root, start, end).items()):
        market = PROP_MARKET.get(str(obs.get("prop") or "").strip().lower())
        if market is None:
            refusals["prop_unmapped"] += 1
            continue
        row = flatten(obs)
        sel = str(row.get("selection") or "").strip().lower()
        try:
            line = float(row["market_line"])
        except (TypeError, ValueError):
            line = None
        if sel not in {"over", "under"} or line is None:
            refusals["bad_line"] += 1
            continue
        pk = obs.get("gamePk")
        try:
            feed = grader.box_score(pk)
        except Exception:
            feed = None
        if feed is None:
            refusals["boxscore_unavailable"] += 1
            continue
        actual, reason = prop_outcomes.player_actual(market, obs.get("owner"), feed)
        if actual is None:
            refusals[reason or "stat_absent"] += 1
            continue
        result = prop_outcomes.settle_prop(sel, line, actual)
        if result == "push":
            refusals["push"] += 1
            continue
        if result is None:
            refusals["bad_line"] += 1
            continue
        rows.append({"game": str(pk), "date": day, "y": 1 if result == "win" else 0,
                     "prop": str(obs.get("prop")).lower(), "row": row})
    path = (out / ROWS_REL.name) if out else (root / ROWS_REL)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
    tmp.replace(path)
    return {"rows": len(rows), "refusals": dict(refusals), "path": str(path),
            "games": len({r["game"] for r in rows}), "dates": len({r["date"] for r in rows}),
            "fetches": grader.fetches}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--root", required=True, help="data root (SYNDICATE_DATA_ROOT)")
    ex.add_argument("--start", default="2026-03-26")
    ex.add_argument("--end", required=True)
    ex.add_argument("--out", default=None, help="directory for the rows file (default: under the root)")
    ex.add_argument("--cache-dir", default=None, help="box-score cache (default: <root>/reports/self_tune/cache/mlb)")
    args = ap.parse_args(argv)
    print(json.dumps(export(Path(args.root), args.start, args.end, Path(args.out) if args.out else None,
                            Path(args.cache_dir) if args.cache_dir else None)), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

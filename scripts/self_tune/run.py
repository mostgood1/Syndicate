"""Self-tuning loop: refit each DECLARED tunable from graded results, score it against the current value on
held-out games under the registered rule (rule.py), and promote only a candidate that wins beyond noise.
Self-contained plan row 13a (Amyn approved 2026-12-14). DEFAULT-OFF: without --apply nothing is written.

    py -3 scripts/self_tune/run.py list
    py -3 scripts/self_tune/run.py run [--sport mlb] [--data-root R] [--today YYYY-MM-DD] [--json OUT] [--apply]

DECLARATIONS live in scripts/self_tune/tunables/<sport>.json (each sport owner declares its own; MLB is the
reference). One entry per tunable:

  id        "<sport>.<what>"                     unique, never reused
  impact    "display" | "betting"                betting = anything that changes which bets are placed, sized,
                                                 held or exited (CLAUDE.md); when unsure it is betting
  kind      "shrink" | "grid"                    fitter: closed-form shrink k on optimizer sums, or a grid
  data      {"adapter": "optimizer_state", "cells": [...] | "cell_prefix": "..."}
            {"adapter": "rows_jsonl", "path": "<under the data root>", "predict": "module:function"}
  current   {"source": "constant", "value": 1.0} | {"source": "applied", "default": 1.0}
            | {"source": "env", "key": "SYNDICATE_...", "role": "refresh-worker", "default": 1.0}
            | {"source": "file", "path": "<under the data root>", "json_path": "a.b", "default": 1.0}
  bounds    [lo, hi]       grid  [values]      min_step  smallest move worth a promotion
  target    display: {"overlay_key": "..."} (written to reports/self_tune/overlays/<sport>.json, which the
            sport's display reader reads); betting: {"env_key": "SYNDICATE_...", "role": "refresh-worker"}
            or {"file": "<under the data root>", "json_path": "a.b"} for a tuning file the code reads live

PROMOTION, with --apply:
  display  the value is written to the sport overlay at once and recorded in applied.json.
  betting  NOTHING is applied. A kit line goes to reports/self_tune/kit_lines.jsonl for Amyn's LOAD YES in a
           betting-change window; the entry waits as pending_load until the fleet env carries the value.
  Every promotion gets an auto-revert probe: later runs score the forward games (dated after the promotion or the
  load) applied-vs-previous; REVERT restores the previous display value, or writes a revert kit line for betting.
All outputs live under <data root>/reports/self_tune/. Betting change: no (this script loads nothing).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from scripts.self_tune import adapters, rule  # noqa: E402

TUNABLES_DIR = HERE / "tunables"
OUT_REL = Path("reports/self_tune")
STATE_REL = Path("reports/model_scorecard/model_scorecard_optimizer_state.json")
REQUIRED = ("id", "impact", "kind", "data", "current", "target")


# -- declarations ---------------------------------------------------------------------------------------------------
def load_declarations(sport: str | None = None, directory: Path = TUNABLES_DIR) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        if sport and path.stem != sport:
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        for item in doc.get("tunables") or []:
            item = dict(item)
            item.setdefault("sport", path.stem)
            out.append(item)
    return out


def validate(decl: Mapping[str, Any]) -> list[str]:
    errs = [f"missing {k}" for k in REQUIRED if k not in decl]
    if decl.get("impact") not in ("display", "betting"):
        errs.append("impact must be display or betting")
    if decl.get("kind") == "shrink" and (decl.get("data") or {}).get("adapter") != "optimizer_state":
        errs.append("kind shrink needs adapter optimizer_state")
    if decl.get("kind") == "grid" and not decl.get("grid"):
        errs.append("kind grid needs a grid")
    if decl.get("kind") not in ("shrink", "grid"):
        errs.append("kind must be shrink or grid")
    tgt = decl.get("target") or {}
    if decl.get("impact") == "betting" and not (str(tgt.get("env_key") or "").startswith("SYNDICATE_")
                                                or (tgt.get("file") and tgt.get("json_path"))):
        errs.append("betting target needs env_key SYNDICATE_* or file + json_path")
    if decl.get("impact") == "display" and not tgt.get("overlay_key"):
        errs.append("display target needs overlay_key")
    cur = decl.get("current") or {}
    if cur.get("source") == "env" and not str(cur.get("key") or "").startswith("SYNDICATE_"):
        errs.append("current env key must be SYNDICATE_*")
    if cur.get("source") == "file" and not (cur.get("path") and cur.get("json_path")):
        errs.append("current file source needs path + json_path")
    return errs


# -- current value -------------------------------------------------------------------------------------------------
def _fleet_env_value(home: Path, role: str, key: str) -> str | None:
    """Read ONE named SYNDICATE_* key the way the launcher layers it (fleet_env/<role>.json, then
    local_production.env global, then ROLE__KEY). Never returns or prints any other key."""
    value: str | None = None
    try:
        snap = json.loads((home / "fleet_env" / f"{role}.json").read_text(encoding="utf-8"))
        if isinstance(snap, dict) and key in snap:
            value = str(snap[key])
    except (OSError, ValueError):
        pass
    try:
        role_key = role.upper().replace("-", "_") + "__" + key
        for line in (home / "local_production.env").read_text(encoding="utf-8").splitlines():
            name, sep, raw = line.strip().partition("=")
            if sep and name.strip() == key:
                value = raw.strip().strip('"')
            elif sep and name.strip() == role_key:
                value = raw.strip().strip('"')
    except OSError:
        pass
    return value


def _json_path_value(path: Path, json_path: str) -> Any:
    """A dotted key path into a JSON file (e.g. `default.prior_blend_k`); None when absent or unreadable."""
    try:
        node: Any = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for part in json_path.split("."):
        if not isinstance(node, Mapping) or part not in node:
            return None
        node = node[part]
    return node


def current_value(decl: Mapping[str, Any], applied: Mapping[str, Any], home: Path | None,
                  root: Path | None = None) -> float:
    cur = decl["current"]
    src = cur.get("source")
    if src == "constant":
        return float(cur["value"])
    if src == "applied":
        entry = applied.get(decl["id"]) or {}
        if entry.get("status") == "applied":
            return float(entry["value"])
        if entry.get("status") == "reverted":
            return float(entry["previous"])
        return float(cur.get("default", 1.0))
    if src == "env":
        raw = _fleet_env_value(home, str(cur.get("role") or "refresh-worker"), str(cur["key"])) if home else None
        try:
            return float(raw) if raw not in (None, "") else float(cur.get("default", 1.0))
        except ValueError:
            return float(cur.get("default", 1.0))
    if src == "file":
        raw = _json_path_value(root / str(cur["path"]), str(cur["json_path"])) if root else None
        try:
            return float(raw) if raw not in (None, "") else float(cur.get("default", 1.0))
        except (TypeError, ValueError):
            return float(cur.get("default", 1.0))
    raise ValueError(f"unknown current source {src!r}")


# -- evaluation ----------------------------------------------------------------------------------------------------
def games_for(decl: Mapping[str, Any], root: Path, cache: dict[str, Any]) -> list[dict[str, Any]]:
    data = decl["data"]
    if data["adapter"] == "optimizer_state":
        if "state" not in cache:
            path = root / STATE_REL
            cache["state"] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        return adapters.optimizer_state_games(cache["state"], data)
    if data["adapter"] == "rows_jsonl":
        path = root / str(data["path"])
        return adapters.rows_jsonl_games(path, data) if path.exists() else []
    raise ValueError(f"unknown adapter {data['adapter']!r}")


def _score(games: Sequence[Mapping[str, Any]], current: float, candidate: float) -> dict[str, Any]:
    return rule.interval([(g["loss"](current) - g["loss"](candidate), g["rows"]) for g in games])


def evaluate(decl: Mapping[str, Any], games: Sequence[Mapping[str, Any]], current: float,
             today: str) -> dict[str, Any]:
    games = [g for g in games if g["date"] and g["date"] < today]
    fit_dates, held_dates = rule.split_dates(g["date"] for g in games)
    fit = [g for g in games if g["date"] in set(fit_dates)]
    held = [g for g in games if g["date"] in set(held_dates)]
    if decl["kind"] == "shrink":
        candidate = adapters.fit_shrink(fit, decl.get("bounds") or (0.0, 1.0))
    else:
        candidate = adapters.fit_grid(fit, decl["grid"])
    out = {"id": decl["id"], "sport": decl["sport"], "impact": decl["impact"], "current": current,
           "candidate": candidate, "fit_games": len(fit), "fit_dates": len(fit_dates),
           "held_games": len(held), "held_dates": len(held_dates),
           "held_from": held_dates[0] if held_dates else None, "held_to": held_dates[-1] if held_dates else None,
           "rule": rule.RULE_ID, "rule_hash": rule.RULE_HASH}
    if candidate is None:
        out.update(verdict="INSUFFICIENT", why="no fit data", score=None)
        return out
    score = _score(held, current, candidate)
    moved = abs(candidate - current) >= float(decl.get("min_step", 0.02))
    verdict, why = rule.promote_verdict(score, held_dates=len(held_dates), fit_games=len(fit), moved=moved)
    out.update(verdict=verdict, why=why, score=score)
    return out


def probe(entry: Mapping[str, Any], games: Sequence[Mapping[str, Any]], today: str) -> dict[str, Any]:
    start = entry.get("probe_from")
    fwd = [g for g in games if start and start < g["date"] < today]
    score = _score(fwd, float(entry["previous"]), float(entry["value"]))
    verdict, why = rule.probe_verdict(score, forward_dates=len({g["date"] for g in fwd}))
    return {"verdict": verdict, "why": why, "score": score, "from": start, "read": today}


# -- outputs -------------------------------------------------------------------------------------------------------
def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, path)


def _append(path: Path, row: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")


def kit_line(decl: Mapping[str, Any], value: float, was: float, evidence: Mapping[str, Any], *, revert: bool) -> str:
    tgt = decl["target"]
    role = str(tgt.get("role") or "refresh-worker").upper().replace("-", "_")
    s = evidence.get("score") or {}
    verb = "REVERT" if revert else "SELF-TUNE"
    where = (f"<data root>/{tgt['file']} {tgt['json_path']}" if tgt.get("file") else f"{role}__{tgt['env_key']}")
    return (f"{verb} {decl['id']}: set {where}={value:.4g} (was {was:.4g}); "
            f"{'forward' if revert else 'held-out'} gain {s.get('gain') or 0:+.5f} Brier/row "
            f"[{s.get('lo95') or 0:+.5f}, {s.get('hi95') or 0:+.5f}] on {s.get('games')} games, rule "
            f"{rule.RULE_ID}/{rule.RULE_HASH}; betting change yes"
            + ("; a revert may load outside a window" if revert else "; needs Amyn's LOAD YES in a window"))


def apply_results(results: Sequence[Mapping[str, Any]], decls: Mapping[str, Mapping[str, Any]], root: Path,
                  applied: dict[str, Any], today: str, current_by_id: Mapping[str, float]) -> list[str]:
    out_dir = root / OUT_REL
    actions: list[str] = []
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    overlays: dict[str, dict[str, Any]] = {}

    def overlay(sport: str) -> dict[str, Any]:
        if sport not in overlays:
            overlays[sport] = _read_json(out_dir / "overlays" / f"{sport}.json", {"values": {}})
        return overlays[sport]

    for res in results:
        decl = decls[res["id"]]
        entry = applied.get(res["id"]) or {}
        # 1) a pending betting promotion becomes live once the fleet env carries its value; the probe starts then.
        if entry.get("status") == "pending_load" and abs(current_by_id[res["id"]] - float(entry["value"])) < 1e-9:
            entry.update(status="applied", loaded_date=today, probe_from=today)
            actions.append(f"{res['id']}: load seen, probe starts {today}")
        # 2) probe verdicts.
        if entry.get("status") == "applied" and res.get("probe"):
            entry["probe"] = res["probe"]
            if res["probe"]["verdict"] == "REVERT":
                if decl["impact"] == "display":
                    overlay(decl["sport"])["values"][decl["target"]["overlay_key"]] = entry["previous"]
                    entry.update(status="reverted", reverted_date=today)
                    actions.append(f"{res['id']}: REVERTED display value to {entry['previous']}")
                else:
                    line = kit_line(decl, float(entry["previous"]), float(entry["value"]), res["probe"], revert=True)
                    _append(out_dir / "kit_lines.jsonl", {"at": now, "id": res["id"], "line": line, "revert": True})
                    entry.update(status="revert_pending", reverted_date=today)
                    actions.append(line)
            elif res["probe"]["verdict"] == "KEEP":
                entry["status"] = "kept"
        # 3) new promotions (never on top of an unsettled one).
        cooling = False
        if entry.get("reverted_date"):
            since = (dt.date.fromisoformat(today) - dt.date.fromisoformat(entry["reverted_date"])).days
            cooling = since < rule.REVERT_COOLDOWN_DAYS
        if (res.get("verdict") == "PROMOTE" and not cooling
                and entry.get("status") not in ("pending_load", "applied", "revert_pending")):
            value, was = float(res["candidate"]), float(res["current"])
            base = {"value": value, "previous": was, "promoted_date": today, "rule_hash": rule.RULE_HASH,
                    "impact": decl["impact"], "evidence": res.get("score")}
            if decl["impact"] == "display":
                overlay(decl["sport"])["values"][decl["target"]["overlay_key"]] = value
                entry = dict(base, status="applied", probe_from=today)
                actions.append(f"{res['id']}: APPLIED display value {value:.4g} (was {was:.4g})")
            else:
                line = kit_line(decl, value, was, res, revert=False)
                _append(out_dir / "kit_lines.jsonl", {"at": now, "id": res["id"], "line": line, "revert": False})
                entry = dict(base, status="pending_load")
                actions.append(line)
        if entry:
            applied[res["id"]] = entry
    for sport, doc in overlays.items():
        doc.update(generated_at=now, rule=rule.RULE_ID, rule_hash=rule.RULE_HASH)
        _write_json(out_dir / "overlays" / f"{sport}.json", doc)
    _write_json(out_dir / "applied.json", applied)
    for act in actions:
        _append(out_dir / "history.jsonl", {"at": now, "date": today, "action": act})
    return actions


def run(*, root: Path, home: Path | None, sport: str | None, today: str, apply: bool,
        directory: Path = TUNABLES_DIR) -> dict[str, Any]:
    decls = load_declarations(sport, directory)
    bad = {d.get("id", "?"): validate(d) for d in decls if validate(d)}
    applied = _read_json(root / OUT_REL / "applied.json", {})
    cache: dict[str, Any] = {}
    results, current_by_id = [], {}
    for decl in decls:
        if decl.get("id") in bad:
            continue
        cur = current_value(decl, applied, home, root)
        current_by_id[decl["id"]] = cur
        games = games_for(decl, root, cache)
        res = evaluate(decl, games, cur, today)
        entry = applied.get(decl["id"]) or {}
        if entry.get("status") == "applied" and entry.get("probe_from"):
            res["probe"] = probe(entry, games, today)
        results.append(res)
    report = {"generated_at": dt.datetime.now(dt.timezone.utc).isoformat(), "today": today, "rule": rule.RULE,
              "rule_hash": rule.RULE_HASH, "invalid": bad, "results": results, "applied": apply}
    if apply:
        report["actions"] = apply_results(results, {d["id"]: d for d in decls if d.get("id") not in bad},
                                          root, applied, today, current_by_id)
        _write_json(root / OUT_REL / "decisions" / f"{today}.json", report)
    return report


def _fmt(res: Mapping[str, Any]) -> str:
    s = res.get("score") or {}
    cand = "-" if res.get("candidate") is None else f"{res['candidate']:.4g}"
    gain = "" if not s or s.get("gain") is None else (
        f" gain {s['gain']:+.5f} [{(s.get('lo95') or 0):+.5f}, {(s.get('hi95') or 0):+.5f}]")
    probe_txt = f"  probe {res['probe']['verdict']}" if res.get("probe") else ""
    return (f"  {res['verdict']:12s} {res['id']:44s} {res['impact']:7s} cur {res['current']:.4g} cand {cand} "
            f"fit {res['fit_games']}g held {res['held_games']}g/{res['held_dates']}d{gain}  ({res['why']}){probe_txt}")


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("list", "run"))
    ap.add_argument("--sport")
    ap.add_argument("--data-root", default=os.environ.get("SYNDICATE_DATA_ROOT") or str(REPO / "data"))
    ap.add_argument("--home", default=os.environ.get("SYNDICATE_LOCAL_HOME") or str(Path.home() / "syndicate-prod"),
                    help="fleet home, for reading a betting tunable's current env value")
    ap.add_argument("--today", default=dt.date.today().isoformat(), help="first date NOT scored")
    ap.add_argument("--json", type=Path)
    ap.add_argument("--apply", action="store_true", help="write promotions, kit lines and probes (default: report only)")
    args = ap.parse_args(argv)
    decls = load_declarations(args.sport)
    if args.command == "list":
        for d in decls:
            errs = validate(d)
            print(f"  {d.get('id')}  {d.get('impact')}  {d.get('kind')}  {'INVALID: ' + '; '.join(errs) if errs else 'ok'}")
        return 3 if any(validate(d) for d in decls) else 0
    home = Path(args.home) if args.home and Path(args.home).exists() else None
    report = run(root=Path(args.data_root), home=home, sport=args.sport, today=args.today, apply=args.apply)
    print(f"self-tune {args.today}  rule {rule.RULE_ID}/{rule.RULE_HASH}  {'APPLY' if args.apply else 'report only'}")
    for res in report["results"]:
        print(_fmt(res))
    for tid, errs in report["invalid"].items():
        print(f"  INVALID      {tid}: {'; '.join(errs)}")
    for act in report.get("actions") or []:
        print(f"  ACTION {act}")
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return 3 if report["invalid"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

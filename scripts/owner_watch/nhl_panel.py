r"""Owner Watch: the NHL area's own panel (owner lane nhl-owner, 2026-12-02).

Amyn, 12-02: "add/optimize these ops dashboards to provide necessary information to each owner". The builder already
shows NHL's live edge context, nightly accuracy, edge-accuracy cells (graded once PR #137's finals source lands) and
the owner block's owed lines. What it does not show is what the NHL owner reads by hand today:

  1. LIVE MODEL COVERAGE: the share of live NHL game-minutes that carried a live model (a `live_resim` lane), and
     why the rest did not (intermission, budget, ...). This is todo #875's metric (lane nhl-live-lane-flicker), and
     the same reconstruction as `scripts/nhl_live_lane_coverage.py`, which this module imports from the checkout.
  2. PREGAME LINE PRICING: today's NHL game lines on the served Layer 1 board, priced vs not. An unpriced line carries
     `projection.edge_unavailable_reason`; the two known causes are todo #751's (hockeysim prices only the home -1.5
     puck line, and only its own anchored total).

Install: copy this file into C:\SyndicateProd\owner_watch (README "Owner panel slots"); no builder hook.

READ-ONLY. It reads `live_evidence/nhl/<date>.jsonl` under the fleet data root (results cached by size and mtime in
`cache/nhl_coverage.json`, so a closed slate is parsed once) and GETs `/api/board/layer1?sport=nhl` from the fleet's
web role, the same read a browser makes. It prices, stakes and places nothing. Betting change: no.
"""
from __future__ import annotations

import collections
import datetime as dt
import html
import importlib.util
import json
import os
import urllib.request
from pathlib import Path
from typing import Any, Callable

E = html.escape
DEFAULT_REPO = r"C:\Users\tempadmin\Coding\Syndicate"
APP = "http://127.0.0.1:10000"
SLATES = 7
NEEDS = ("Is the NHL live model on for the whole game (live model coverage, #875), which pregame NHL lines the model "
         "cannot price (#751), and the live edge, accuracy and owed readings below.")
FEEDS = [("NHL player box-score log", "nhl_source/source_artifacts/data/raw/player_game_stats.csv", 30)]


def _coverage_fn(repo: str) -> Callable[..., dict[str, Any]] | None:
    path = Path(repo) / "scripts" / "nhl_live_lane_coverage.py"
    if not path.exists():
        return None
    spec = importlib.util.spec_from_file_location("nhl_live_lane_coverage_ow", path)
    if spec is None or spec.loader is None:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "coverage", None)


def coverage_rows(root: str, repo: str, out_dir: Path) -> tuple[list[dict[str, Any]], str | None]:
    """Coverage per slate for the newest SLATES evidence files, newest first."""
    base = Path(root) / "live_evidence" / "nhl"
    try:
        files = sorted(p for p in base.glob("20??-??-??.jsonl"))[-SLATES:][::-1]
    except OSError as exc:
        return [], f"cannot list {base}: {exc}"
    if not files:
        return [], f"no evidence files under {base}"
    fn = _coverage_fn(repo)
    if fn is None:
        return [], f"scripts/nhl_live_lane_coverage.py not found under {repo}"
    cache_path = out_dir / "cache" / "nhl_coverage.json"
    try:
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    rows, changed = [], False
    for p in files:
        try:
            st = p.stat()
        except OSError:
            continue
        key = f"{st.st_size}:{int(st.st_mtime)}"
        hit = cache.get(p.stem)
        if not hit or hit.get("key") != key:
            with p.open(encoding="utf-8") as fh:
                res = fn(json.loads(line) for line in fh if line.strip())
            hit = {"key": key, "res": res}
            cache[p.stem] = hit
            changed = True
        rows.append({"date": p.stem, "mtime": st.st_mtime, **hit["res"]})
    if changed:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            keep = {r["date"] for r in rows}
            cache_path.write_text(json.dumps({k: v for k, v in cache.items() if k in keep}), encoding="utf-8")
        except OSError:
            pass
    return rows, None


def _why_unpriced(reason: str) -> str:
    r = reason.lower()
    if "puckline" in r or "puck line" in r:
        return "away -1.5 puck line (#751)"
    if "priced only" in r and "over" in r:
        return "total off the anchored line (#751)"
    return "other"


def pregame_lines(timeout: float = 10.0) -> tuple[list[dict[str, Any]], dict[str, Any], str | None]:
    try:
        with urllib.request.urlopen(APP + "/api/board/layer1?sport=nhl", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 -- any failure is one red line, never a made-up number
        return [], {}, f"/api/board/layer1?sport=nhl: {type(exc).__name__}: {exc}"
    out = []
    for g in data.get("games") or []:
        for row in g.get("rows") or []:
            if row.get("kind") != "game":
                continue
            proj = row.get("projection") if isinstance(row.get("projection"), dict) else {}
            reason = str(proj.get("edge_unavailable_reason") or "")
            priced = proj.get("model_prob_over") is not None
            out.append({
                "game": g.get("matchup") or f"{g.get('away_team')} @ {g.get('home_team')}",
                "state": g.get("state"), "market": row.get("market"), "segment": row.get("segment"),
                "line": row.get("line"), "priced": priced,
                "why": "" if priced else (_why_unpriced(reason) if reason else ("no model projection" if not proj
                                                                                   else "other")),
                "reason": reason,
                "skill": ((proj.get("model_skill") or {}).get("state") if isinstance(proj.get("model_skill"), dict)
                          else None),
            })
    meta = {"date": data.get("date"), "generated_at": data.get("generated_at"),
            "games": len(data.get("games") or [])}
    return out, meta, None


def _pct(x: Any) -> str:
    return "-" if x is None else f"{100 * float(x):.1f}%"


def render(ctx: dict[str, Any], out_dir: Path, ct_str: Callable[..., str]) -> str:
    root = str(ctx.get("root"))
    repo = str(ctx.get("repo") or DEFAULT_REPO)
    parts = ["<h4>NHL owner checks <span class='mute'>owner lane nhl-owner; read-only</span></h4>"]

    # 1. Live model coverage (#875)
    rows, err = coverage_rows(root, repo, Path(out_dir))
    if err:
        parts.append(f"<p class='bad'>Live model coverage: {E(err)}</p>")
    else:
        body = []
        for r in rows:
            share = r.get("with_model_share")
            mins = r.get("minutes") or {}
            sh = r.get("share") or {}
            why = ", ".join(f"{E(k)} {_pct(v)}" for k, v in sh.items()
                            if k not in ("live_resim", "intermission_resumed") and v)[:300]
            gap = int(r.get("gap_after_resim") or 0)
            cls = "good" if share is not None and share >= 0.9 else ("bad" if share is not None and share < 0.7
                                                                      else "")
            body.append(
                f"<tr><td>{E(r['date'])}</td><td>{int(r.get('games_live') or 0)}</td>"
                f"<td>{float(r.get('live_minutes') or 0):,.0f}</td><td class='{cls}'>{_pct(share)}</td>"
                f"<td>{float(mins.get('intermission_resumed') or 0):,.0f}</td>"
                f"<td class='small'>{why or '-'}</td>"
                f"<td class='{'bad' if gap else 'mute'}'>{gap}</td></tr>")
        parts.append(
            "<h4>Live model coverage <span class='mute'>share of live NHL game-minutes with a live model "
            "(live_evidence/nhl, scripts/nhl_live_lane_coverage.py); todo #875 loads in the 12-08 window and is read "
            "on the first slate with 7+ games against its pre-registered prediction "
            "(findings_2026-11-29 nhl live lane flicker, section 5)</span></h4>"
            "<table class='narrow'><thead><tr><th>slate</th><th>games</th><th>live min</th><th>with a model</th>"
            "<th>intermission resumed (min)</th><th>without a model, why</th><th>gap_after_resim</th></tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table>"
            "<p class='note'>green &ge; 90%, red &lt; 70%. gap_after_resim &gt; 0 means the reconstruction cannot be "
            "trusted for that slate. Intermission-resumed minutes stay 0 until #875 loads.</p>")

    # 2. Pregame line pricing (#751)
    lines, meta, err = pregame_lines()
    if err:
        parts.append(f"<p class='bad'>Pregame line pricing: {E(err)}</p>")
    elif not lines:
        parts.append(f"<p class='mute'>Pregame line pricing: no NHL game lines on the board for "
                     f"{E(str(meta.get('date') or 'today'))}.</p>")
    else:
        unpriced = [x for x in lines if not x["priced"]]
        why = collections.Counter(x["why"] for x in unpriced)
        skill = collections.Counter(x["skill"] or "?" for x in lines)
        body = "".join(
            f"<tr><td>{E(str(x['game']))}</td><td>{E(str(x['state'] or ''))}</td><td>{E(str(x['market']))}</td>"
            f"<td>{E('' if x['line'] is None else str(x['line']))}</td>"
            f"<td class='{'good' if x['priced'] else 'bad'}'>{'priced' if x['priced'] else 'no model price'}</td>"
            f"<td class='small'>{E(x['why'])}</td></tr>"
            for x in sorted(lines, key=lambda x: (x["priced"], str(x["game"]), str(x["market"]))))
        parts.append(
            f"<h4>Pregame NHL line pricing <span class='mute'>served Layer 1 board, {E(str(meta.get('date')))}, "
            f"{meta.get('games')} games; {len(unpriced)} of {len(lines)} game lines carry no model probability"
            f"{': ' + E(', '.join(f'{k} {v}' for k, v in why.most_common())) if why else ''}. A fix changes which "
            f"lines the model can bet (betting change, window). Model skill on these rows: "
            f"{E(', '.join(f'{k} {v}' for k, v in skill.most_common()))}</span></h4>"
            "<table class='narrow'><thead><tr><th>game</th><th>state</th><th>market</th><th>line</th><th>model</th>"
            f"<th>why not</th></tr></thead><tbody>{body}</tbody></table>"
            "<p class='note'>Spread lines are in the home frame: -1.5 is away -1.5 / home +1.5. Live NHL totals and puck "
            "lines are display-only by design (nhl/live_resim.py: no NHL live totals or puck-line estimator has been "
            "graded), so the live table's 'no dist' total gap is expected.</p>")
    return "".join(parts)

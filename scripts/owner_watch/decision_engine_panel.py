"""Owner Watch panel for the decision-engine area (owner lane syndicate-decision-engine).

A compact summary of what the owner checks first. The full detail is on the Engine Watch tab. It reads only
Engine Watch's own JSON output (`C:\\SyndicateProd\\engine_watch\\out\\*.json`, rebuilt hourly), so it costs
milliseconds and never touches the fleet. Read-only; betting change: no.

Shows:
  * paper track (#738) distance to the next registered look, per strategy (P1 -> L1 400/100, P2 -> L2 800/200);
  * the newest day's suggested-set forks from the DecisionRecord shadow (D3): F3 = the board suggests a side its own
    sim opposes, F1 = suggested but negative net at that venue's own price;
  * any engine feed Engine Watch marks not ok.
"""
from __future__ import annotations

import html
import json
import os
import time

ENGINE_OUT = r"C:\SyndicateProd\engine_watch\out"
NEEDS = ("Engine Watch owner view: distance to the paper track's next look, DecisionRecord agreement and the "
         "F1/F3 suggested-set forks, engine feed ages; gates and the fix queue on the Engine tab.")
LOOKS = {"P1": (400, 100, "L1"), "P2": (800, 200, "L2")}


def _rows(name: str) -> list[dict]:
    try:
        with open(os.path.join(ENGINE_OUT, f"{name}.json"), encoding="utf-8") as fh:
            return json.load(fh).get("rows") or []
    except (OSError, ValueError):
        return []


def _fmt(v, spec: str) -> str:
    return "n/a" if v is None else format(v, spec)


def render(ctx, out_dir=None, ct_str=None) -> str:
    E = html.escape
    parts = ["<div class='de-panel'><h4>Decision engine: check first</h4>"]
    path = os.path.join(ENGINE_OUT, "paper_nightly.json")
    if os.path.exists(path):
        age_h = (time.time() - os.path.getmtime(path)) / 3600
        if age_h > 2.5:
            parts.append(f"<p class='bad'>Engine Watch output is {age_h:.1f} h old (hourly task SyndicateEngineWatch).</p>")
    last = {}
    for r in _rows("paper_nightly"):
        last[r.get("strategy")] = r
    items = []
    for s, (n_need, g_need, look) in LOOKS.items():
        r = last.get(s)
        if not r:
            continue
        short = max(0, n_need - int(r.get("graded") or 0))
        due = short == 0 and int(r.get("games") or 0) >= g_need
        items.append(f"<li><b>{s}</b> {E(str(r.get('date')))}: {r.get('graded')} graded / {r.get('games')} games, "
                     f"CLV {_fmt(r.get('clv_pct'), '+.2f')}% (z {_fmt(r.get('z'), '.2f')}); "
                     f"{look} at {n_need} / {g_need}: {'<b>due</b>' if due else f'{short} graded short'}</li>")
    parts.append("<p>Paper track (#738), next registered look:</p><ul>" + ("".join(items) or "<li>no nightly read</li>")
                 + "</ul>")
    forks = _rows("decision_forks")
    if forks:
        f = forks[-1]
        parts.append(f"<p>Suggested-set forks, {E(str(f.get('date')))} latest build ({f.get('suggested_rows')} suggested): "
                     f"sim opposes the side <b>{E(str(f.get('F3_sim_opposes')))}</b>; negative net at the venue's own "
                     f"price Kalshi <b>{E(str(f.get('F1_neg_kalshi')))}</b>, Polymarket "
                     f"<b>{E(str(f.get('F1_neg_polymarket')))}</b>.</p>")
    bad = [r for r in _rows("owner_feeds") if r.get("state") != "ok"]
    if bad:
        parts.append("<p class='bad'>Engine feeds needing attention: "
                     + ", ".join(f"{E(r['feed'])} ({E(r['state'])})" for r in bad) + "</p>")
    parts.append("<p>Full detail: the Engine tab (#engine).</p></div>")
    return "".join(parts)

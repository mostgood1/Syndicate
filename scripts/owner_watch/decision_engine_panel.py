"""Owner Watch panel for the decision-engine area (owner lane syndicate-decision-engine).

A compact summary of what the owner checks first. The full detail is on the Engine Watch tab. It reads only
Engine Watch's own JSON output (`C:\\SyndicateProd\\engine_watch\\out\\*.json`, rebuilt hourly), so it costs
milliseconds and never touches the fleet. Read-only; betting change: no.

Shows:
  * paper track (#738) distance to the next registered look, per strategy (L1 400/100, L2 800/200, L3 1200/300,
    counted from the nightly's `look_taken` rows);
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
# The prereg's registered looks, in order (prereg 8d16ab07 section 7). The NEXT look is the one after the last
# `look_taken` row in paper_nightly (2026-12-08 fix: P2 took L1 11-16 and L2 12-04, and the panel kept saying L2 due).
LOOK_SEQ = ((400, 100, "L1"), (800, 200, "L2"), (1200, 300, "L3"))
STRATEGIES = ("P1", "P2")


def _rows(name: str) -> list[dict]:
    try:
        with open(os.path.join(ENGINE_OUT, f"{name}.json"), encoding="utf-8") as fh:
            return json.load(fh).get("rows") or []
    except (OSError, ValueError):
        return []


def _fmt(v, spec: str) -> str:
    return "n/a" if v is None else format(v, spec)


def _weekly_section() -> str:
    """The Monday read's numbers (scripts/decision_policy_weekly_read.py), only when its JSON exists."""
    try:
        with open(os.path.join(ENGINE_OUT, "paper_weekly.json"), encoding="utf-8") as fh:
            w = json.load(fh)
    except (OSError, ValueError):
        return ""
    E = html.escape
    items = []
    for r in (w.get("looks") or {}).get("new_look_rows") or []:
        items.append(f"<li><b>NEW LOOK {E(str(r.get('strategy')))} {E(str(r.get('look')))} {E(str(r.get('date')))}: "
                     f"n {E(str(r.get('n')))} / {E(str(r.get('games')))} games, z {E(str(r.get('z')))} vs "
                     f"{E(str(r.get('boundary')))}, pass {E(str(r.get('pass')))}</b></li>")
    for name, s in (w.get("strategies") or {}).items():
        nl = s.get("next_look") or {}
        proj = (nl.get("projection") or {}).get("date")
        nxt = (f"next {E(str(nl.get('look')))} at {E(str(nl.get('need_n')))} / {E(str(nl.get('need_games')))}"
               f", projection {E(str(proj))}" if nl.get("look") else E(str(nl.get("status") or "comparator")))
        items.append(f"<li><b>{E(str(name))}</b>: {E(str(s.get('sharp_n')))} sharp-graded / "
                     f"{E(str(s.get('sharp_games')))} games, CLV {_fmt(s.get('clv_mean_pct'), '+.2f')}% "
                     f"(z {_fmt(s.get('z'), '.2f')}); {nxt}</li>")
    return (f"<p>Weekly read {E(str(w.get('date')))} (generated {E(str(w.get('generated_at')))}):</p><ul>"
            + "".join(items) + "</ul>")


def render(ctx, out_dir=None, ct_str=None) -> str:
    E = html.escape
    parts = ["<div class='de-panel'><h4>Decision engine: check first</h4>"]
    path = os.path.join(ENGINE_OUT, "paper_nightly.json")
    if os.path.exists(path):
        age_h = (time.time() - os.path.getmtime(path)) / 3600
        if age_h > 2.5:
            parts.append(f"<p class='bad'>Engine Watch output is {age_h:.1f} h old (hourly task SyndicateEngineWatch).</p>")
    last, taken = {}, {}
    for r in _rows("paper_nightly"):
        last[r.get("strategy")] = r
        if r.get("look") == "look_taken":
            taken[r.get("strategy")] = taken.get(r.get("strategy"), 0) + 1
    items = []
    for s in STRATEGIES:
        r = last.get(s)
        if not r:
            continue
        done = taken.get(s, 0)
        if done >= len(LOOK_SEQ):
            items.append(f"<li><b>{s}</b>: all {len(LOOK_SEQ)} registered looks taken</li>")
            continue
        n_need, g_need, look = LOOK_SEQ[done]
        short = max(0, n_need - int(r.get("graded") or 0))
        due = short == 0 and int(r.get("games") or 0) >= g_need
        items.append(f"<li><b>{s}</b> {E(str(r.get('date')))}: {r.get('graded')} graded / {r.get('games')} games, "
                     f"CLV {_fmt(r.get('clv_pct'), '+.2f')}% (z {_fmt(r.get('z'), '.2f')}); "
                     f"{look} at {n_need} / {g_need}: {'<b>due</b>' if due else f'{short} graded short'}</li>")
    parts.append("<p>Paper track (#738), next registered look:</p><ul>" + ("".join(items) or "<li>no nightly read</li>")
                 + "</ul>")
    parts.append(_weekly_section())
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

"""Is our live number more accurate than the market's at some points of a game, beyond the size of the gap?  (any sport)

Input: the graded flags of `live_edge_accuracy.py --flags-out F --min-edge-pp 0 --max-quote-age 100000` (every first sighting, the side the model
prefers, with `progress` = fraction of regulation elapsed, `hit`, `p_model_side`, `p_fair_side`, `edge_pp`, `quote_age_seconds`, `recorded_at`,
`live_state_as_of`). Read-only. Nothing is loaded. SEE the pre-registration block below: cells and splits are fixed BEFORE scoring.

FIXED BEFORE SCORING (change = a new registration):
  population  full segment; markets totals/spreads/h2h (family totals/spread/h2h); regulation only; state age (recorded_at - live_state_as_of) <= STATE_MAX_S and
              quote age <= QUOTE_MAX_S, so a "time effect" cannot be a stale score or a stale quote (the stale rows are reported as their own stratum, never mixed in).
  time        minutes left in regulation = (1 - progress) x regulation minutes, blocks of --block-min (default 4; 40/48-min games ~10-12 blocks).
  gap         |edge_pp| bands 3-6, 6-10, 10+.
  statistics  per cell: n flags, games, hit - fair (pp), Brier skill = 1 - Brier(model side)/Brier(fair side), ROI at the no-vig FAIR price = mean(hit/fair - 1)
              (the flags carry no shown price, so ROI at the shown price is NOT computed here). Cluster-robust (by game) se, normal z.
  discovery   dates sorted; the first half of the distinct dates is DISCOVERY, the second half CONFIRMATION.
  multiplicity  Benjamini-Hochberg (q = 0.10) over all discovery cells with n >= MIN_N; a PATTERN = passes BH in discovery AND same sign with one-sided p < 0.10 in confirmation.
  forward     the registered forward cells (B1F, S2F, from 2026-12-22) are NOT read: pass --end before 2026-12-22 for those sports; the script refuses a later --end for ncaab/wncaab.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

REG_MIN = {"nba": 48, "wnba": 40, "ncaab": 40, "wncaab": 40, "nfl": 60, "ncaaf": 60, "nhl": 60, "soccer": 90, "mlb": None}
STATE_MAX_S, QUOTE_MAX_S, MIN_N, BH_Q = 120.0, 30.0, 40, 0.10
GAPS = ((3, 6), (6, 10), (10, 1e9))
FORWARD_FROM = "2026-12-22"


def _at(raw):
    try:
        d = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except Exception:  # noqa: BLE001
        return None


def load(path, sport, start, end, block_min):
    reg = REG_MIN[sport]
    rows = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        f = json.loads(line)
        if f.get("sport") != sport or f.get("segment") != "full" or f.get("hit") is None or not (start <= str(f.get("date")) <= end):
            continue
        if f.get("phase") == "ot" or f.get("progress") is None or f.get("p_fair_side") is None or f.get("p_model_side") is None:
            continue
        rec, asof = _at(f.get("recorded_at")), _at(f.get("live_state_as_of"))
        sage = None if rec is None or asof is None else (rec - asof).total_seconds()
        left = (1.0 - float(f["progress"])) * reg
        edge = abs(float(f["edge_pp"]))
        gap = next((i for i, (lo, hi) in enumerate(GAPS) if lo <= edge < hi), None)
        if gap is None:
            continue
        y, pm, pf = (1.0 if f["hit"] else 0.0), float(f["p_model_side"]), float(f["p_fair_side"])
        rows.append({"game": f.get("espn_event_id") or f.get("event_id"), "date": str(f["date"]), "market": f.get("family") or f.get("market"),
                     "block": int(min(left, reg - 1e-9) // block_min), "gap": gap, "sage": sage, "qage": f.get("quote_age_seconds"),
                     "hf": y - pf, "bd": (pm - y) ** 2 - (pf - y) ** 2, "bf": (pf - y) ** 2, "roi": (y / pf - 1.0) if pf > 0 else None})
    return rows


def cluster(rows, key):
    """ratio estimator mean(key) with game-clustered se."""
    g = defaultdict(lambda: [0.0, 0])
    for r in rows:
        v = r[key]
        if v is None:
            continue
        g[r["game"]][0] += v
        g[r["game"]][1] += 1
    n = sum(c for _, c in g.values())
    if n == 0:
        return None, None, 0, 0
    m = sum(s for s, _ in g.values()) / n
    se = math.sqrt(sum((s - m * c) ** 2 for s, c in g.values())) / n
    return m, se, n, len(g)


def pnorm(z):
    return 0.5 * math.erfc(-z / math.sqrt(2))


def cell(rows):
    m, se, n, games = cluster(rows, "hf")
    if not n:
        return None
    bd, bse, _, _ = cluster(rows, "bd")
    bf = sum(r["bf"] for r in rows) / len(rows)
    roi, rse, _, _ = cluster(rows, "roi")
    z = m / se if se else 0.0
    return {"n": n, "games": games, "hit_minus_fair_pp": 100 * m, "se_pp": 100 * se, "z": z, "p_one_sided": 1 - pnorm(z),
            "brier_skill": -bd / bf if bf else None, "brier_diff": bd, "brier_z": (bd / bse) if bse else None,
            "roi_at_fair": roi, "roi_se": rse}


def bh(pvals, q):
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    k = 0
    for rank, i in enumerate(order, 1):
        if pvals[i] <= q * rank / len(pvals):
            k = rank
    return {order[j] for j in range(k)}


def run(rows, block_min, reg):
    dates = sorted({r["date"] for r in rows})
    cut = dates[len(dates) // 2] if dates else ""
    disc, conf = [r for r in rows if r["date"] < cut], [r for r in rows if r["date"] >= cut]
    out = {"dates": [dates[0], dates[-1]] if dates else [], "confirmation_from": cut, "cells": [], "patterns": []}
    keys = sorted({(r["market"], r["block"], r["gap"]) for r in rows})
    cells = []
    for mk, b, gp in keys:
        d = cell([r for r in disc if (r["market"], r["block"], r["gap"]) == (mk, b, gp)])
        c = cell([r for r in conf if (r["market"], r["block"], r["gap"]) == (mk, b, gp)])
        if d and d["n"] >= MIN_N:
            cells.append({"market": mk, "minutes_left": [b * block_min, (b + 1) * block_min], "gap_band": GAPS[gp], "discovery": d, "confirmation": c})
    passed = bh([c["discovery"]["p_one_sided"] for c in cells], BH_Q) if cells else set()
    for i, c in enumerate(cells):
        c["bh_pass_discovery"] = i in passed
        cf = c["confirmation"]
        c["pattern"] = bool(i in passed and cf and cf["hit_minus_fair_pp"] > 0 and cf["p_one_sided"] < 0.10)
        if c["pattern"]:
            out["patterns"].append(c)
    out["cells"], out["n_cells_tested"] = cells, len(cells)
    # the plain time profile the user reads: market x minutes-left block, all gaps pooled, both halves
    prof = []
    for mk in sorted({r["market"] for r in rows}):
        for b in sorted({r["block"] for r in rows if r["market"] == mk}, reverse=True):
            sel = [r for r in rows if r["market"] == mk and r["block"] == b]
            c = cell(sel)
            if c and c["n"] >= MIN_N:
                prof.append({"market": mk, "minutes_left": [b * block_min, (b + 1) * block_min], **c})
    out["profile"] = prof
    # the one-line time test per market: first half of regulation vs second half, same fresh population (no cells, no multiplicity)
    half = []
    for mk in sorted({r["market"] for r in rows}):
        e = cell([r for r in rows if r["market"] == mk and (r["block"] + 0.5) * block_min >= reg / 2])
        l = cell([r for r in rows if r["market"] == mk and (r["block"] + 0.5) * block_min < reg / 2])
        if e and l:
            se = math.hypot(e["se_pp"], l["se_pp"])
            d = e["hit_minus_fair_pp"] - l["hit_minus_fair_pp"]
            half.append({"market": mk, "early_pp": e["hit_minus_fair_pp"], "early_n": e["n"], "late_pp": l["hit_minus_fair_pp"], "late_n": l["n"],
                         "early_minus_late_pp": d, "z": d / se if se else 0.0})
    out["halves"] = half
    return out


def md(sport, res, stale):
    L = [f"# {sport}: live accuracy by minutes left (fresh state <= {STATE_MAX_S:.0f} s, quote <= {QUOTE_MAX_S:.0f} s)", "",
         f"Dates {res['dates']}; confirmation from {res['confirmation_from']}; {res['n_cells_tested']} discovery cells tested (BH q={BH_Q}); patterns confirmed: {len(res['patterns'])}.", "",
         "| market | min left | flags | games | hit-fair pp | se | Brier skill | ROI at fair |", "|---|---|---|---|---|---|---|---|"]
    for p in res["profile"]:
        L.append(f"| {p['market']} | {p['minutes_left'][0]}-{p['minutes_left'][1]} | {p['n']} | {p['games']} | {p['hit_minus_fair_pp']:+.1f} | {p['se_pp']:.1f} | "
                 f"{'' if p['brier_skill'] is None else format(p['brier_skill'], '+.3f')} | {'' if p['roi_at_fair'] is None else format(100 * p['roi_at_fair'], '+.1f') + '%'} |")
    L += ["", "First half vs second half of regulation (pooled gaps; |z| < 2 = no time effect to speak of):", "",
          "| market | first half hit-fair | n | second half | n | early - late | z |", "|---|---|---|---|---|---|---|"]
    L += [f"| {h['market']} | {h['early_pp']:+.1f} | {h['early_n']} | {h['late_pp']:+.1f} | {h['late_n']} | {h['early_minus_late_pp']:+.1f} | {h['z']:+.1f} |" for h in res.get("halves", [])]
    L += ["", "Patterns (BH-passed in discovery, same sign and one-sided p < 0.10 in confirmation):"]
    L += [f"- {c['market']} {c['minutes_left']} min left, gap {c['gap_band']}: discovery {c['discovery']['hit_minus_fair_pp']:+.1f} pp (n {c['discovery']['n']}), "
          f"confirmation {c['confirmation']['hit_minus_fair_pp']:+.1f} pp (n {c['confirmation']['n']})" for c in res["patterns"]] or ["- none: no time effect survives the multiplicity and confirmation rules."]
    if stale:
        L += ["", f"Stale stratum (state age > {STATE_MAX_S:.0f} s or quote age > {QUOTE_MAX_S:.0f} s), same blocks, recorded for contrast only:", "",
              "| market | min left | flags | hit-fair pp | Brier skill |", "|---|---|---|---|---|"]
        L += [f"| {p['market']} | {p['minutes_left'][0]}-{p['minutes_left'][1]} | {p['n']} | {p['hit_minus_fair_pp']:+.1f} | {'' if p['brier_skill'] is None else format(p['brier_skill'], '+.3f')} |" for p in stale]
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--flags", required=True); ap.add_argument("--sport", required=True, choices=sorted(REG_MIN))
    ap.add_argument("--start", required=True); ap.add_argument("--end", required=True)
    ap.add_argument("--block-min", type=float, default=4.0); ap.add_argument("--json-out"); ap.add_argument("--md-out")
    a = ap.parse_args(argv)
    if a.sport in ("ncaab", "wncaab") and a.end >= FORWARD_FROM:
        raise SystemExit(f"REFUSED: --end {a.end} reaches the registered forward cells (from {FORWARD_FROM}); use --end 2026-12-21 or earlier.")
    if REG_MIN[a.sport] is None:
        raise SystemExit("no regulation length for this sport")
    rows = load(a.flags, a.sport, a.start, a.end, a.block_min)
    fresh = [r for r in rows if r["sage"] is not None and r["sage"] <= STATE_MAX_S and r["qage"] is not None and r["qage"] <= QUOTE_MAX_S]
    stale = [r for r in rows if r not in fresh]
    res = run(fresh, a.block_min, REG_MIN[a.sport])
    sres = run(stale, a.block_min, REG_MIN[a.sport])["profile"] if stale else []
    res["counts"] = {"all": len(rows), "fresh": len(fresh), "stale": len(stale)}
    text = md(a.sport, res, sres)
    print(text)
    if a.json_out:
        Path(a.json_out).write_text(json.dumps({"fresh": res, "stale_profile": sres}, indent=1, default=str), encoding="utf-8")
    if a.md_out:
        Path(a.md_out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

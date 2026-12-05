"""Live-rail owner's panel for Owner Watch (lane layer2-rail-monitor, area live-rail; Amyn 12-02 "add/optimize these
ops dashboards to provide necessary information to each owner"). READ-ONLY: it reads the rail monitor's reading rows
(C:\\SyndicateProd\\railmon\\dash\\rows_<D>.jsonl) and the edge-accuracy tracker's output already in this page's inputs\\.
It prices, stakes and places nothing. Betting change: no.

What the live-rail owner needs, and where each piece comes from:
  1. RAIL NOW  -- the newest rail-monitor reading (live games, flags shown / false / missed / held, quote age, board
     wall, overlay gaps, constant drift). Each reading is the served page's own rail code, run by the always-on task.
  2. LAST 7 DAYS -- per day: readings, peak live games, flags false / missed / held summed over readings, board
     builds over 300 s. A non-zero false or missed is the thing to open the findings file for.
  3. GAP-SIZE MATRIX -- sport x market x model-vs-line gap: hit minus fair (does the flag beat the line?) and hit
     minus model (how over-confident the model is). Over-confidence that grows with the gap is selection, the case
     for #847's per-cell k (shrink toward fair) instead of a flat recalibration.
  4. SHOWN vs NOT SHOWN -- the same, split by whether the rail page actually showed the flag.
  5. PER-CELL k -- the fitted shrink per sport x market x gap, once inputs\\live_rail_cell_k_latest.json exists.

Auto-imported by build_owner_watch under the README's panel-slot contract (render, FEEDS, NEEDS); never hook the builder.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import os
from pathlib import Path
from typing import Any

NEEDS = ("Is the rail right now (false / missed / held flags, quote age, board wall, drift), how the last week ran, "
         "and which gap sizes the model can be trusted at per sport and market (the per-cell k).")
# The rail serves every in-season sport, so every live ledger (the builder already lists Rail Watch + NBA/NCAAB).
FEEDS = [("WNCAAB live ledger", "wncaab_source/data/live_gameline_ledger/*.jsonl", 30),
         ("NHL live ledger", "nhl_source/data/live_gameline_ledger/*.jsonl", 30),
         ("NFL live ledger", "nfl_source/data/live_gameline_ledger/*.jsonl", 24 * 8),
         ("NCAAF live ledger", "ncaaf_source/data/live_gameline_ledger/*.jsonl", 24 * 8),
         ("Soccer live ledger (paper)", "soccer_source/data/live_gameline_ledger/*.jsonl", 30),
         ("edge accuracy (graded flags)", "{out_dir}/inputs/live_edge_accuracy_latest.json", 48),
         ("per-cell gap k (research)", "{out_dir}/inputs/live_rail_cell_k_latest.json", None)]

RAILMON_ROWS = r"C:\SyndicateProd\railmon\dash\rows_*.jsonl"
CELL_K_INPUT = r"{out_dir}\inputs\live_rail_cell_k_latest.json"
GAP_BUCKETS = ("3-5pp", "5-8pp", "8-12pp", "12pp+")
SPORT_LABEL = {"nba": "NBA", "wnba": "WNBA", "ncaab": "NCAAB", "wncaab": "WNCAAB", "nfl": "NFL", "ncaaf": "NCAAF",
               "nhl": "NHL", "soccer": "Soccer"}
E = html.escape

STYLE = """
.rr-grid{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0}
.rr-tile{border:1px solid var(--line);border-radius:8px;padding:6px 10px;min-width:118px}
.rr-tile b{display:block;font-size:18px}.rr-tile.bad{border-color:var(--bad)}.rr-tile.bad b{color:var(--bad)}
.rr-tile.warn{border-color:var(--warn)}.rr-tile.warn b{color:var(--warn)}
.warn{color:var(--warn)}td.rr-c{white-space:nowrap}td.rr-c .m{font-size:11px;color:var(--mute)}
"""


def _num(x: Any, nd: int = 1) -> str:
    return f"{x:.{nd}f}" if isinstance(x, (int, float)) else "-"


def _read_rows(path: str) -> list[dict[str, Any]]:
    out = []
    try:
        with open(path, "rb") as fh:
            for raw in fh:
                try:
                    out.append(json.loads(raw))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def _ct(ts: str | None, ct_str) -> str:
    if not ts:
        return "-"
    try:
        return ct_str(dt.datetime.fromisoformat(str(ts).replace("Z", "+00:00")), "%m-%d %I:%M %p")
    except ValueError:
        return str(ts)


def _tile(label: str, value: Any, cls: str = "", tip: str = "") -> str:
    return (f"<div class='rr-tile {cls}' title='{E(tip)}'><span class='mute small'>{E(label)}</span>"
            f"<b>{E(str(value))}</b></div>")


def rail_now(ct_str) -> str:
    files = sorted(glob.glob(RAILMON_ROWS))
    if not files:
        return "<h4>Rail now</h4><p class='mute'>No rail-monitor readings found (C:\\SyndicateProd\\railmon\\dash).</p>"
    rows = _read_rows(files[-1])
    if not rows:
        return "<h4>Rail now</h4><p class='mute'>Newest readings file is empty.</p>"
    r = rows[-1]
    age_min = None
    try:
        at = dt.datetime.fromisoformat(str(r.get("at")).replace("Z", "+00:00"))
        age_min = (dt.datetime.now(dt.timezone.utc) - at).total_seconds() / 60
    except ValueError:
        pass
    drift = r.get("constant_drift") or []
    held = r.get("flags_held")
    tiles = [
        _tile("live games", r.get("live_games", "-")),
        _tile("flags shown", r.get("flags_shown", "-")),
        _tile("false flags", r.get("flags_false", "-"), "bad" if r.get("flags_false") else "",
              "a flag the page shows that the rule says it should not"),
        _tile("missed flags", r.get("flags_missed", "-"), "bad" if r.get("flags_missed") else "",
              "a qualifying row the page does not show (held rows excluded)"),
        _tile("held (stale)", "-" if held is None else held, "", "rows that would flag but carry live_stale_hold"),
        _tile("dark rows", r.get("dark_rows", "-"), "warn" if r.get("dark_rows") else ""),
        _tile("quote age p50", f"{_num(r.get('priced_age_p50_s'), 0)} s"),
        _tile("board wall med/max", f"{_num(r.get('board_wall_median_s'), 0)}/{_num(r.get('board_wall_max_s'), 0)} s",
              "warn" if (r.get("board_over_300") or 0) > 0 else "", "board builds over 300 s miss the cadence"),
        _tile("overlay gaps >360 s", r.get("overlay_gaps_over_360", "-"),
              "warn" if r.get("overlay_gaps_over_360") else ""),
        _tile("constant drift", len(drift) if isinstance(drift, list) else drift, "bad" if drift else "",
              "the probe's flag limits differ from the served page's: " + json.dumps(drift)[:200]),
    ]
    stale = age_min is not None and age_min > 60
    head = (f"<h4>Rail now <span class='mute'>reading {E(str(r.get('label') or r.get('n')))} at "
            f"{E(_ct(r.get('at'), ct_str))}, fleet {E(str(r.get('fleet_head') or '-'))}"
            f"{' &middot; <span class=warn>no reading for ' + format(age_min / 60, '.1f') + ' h (the monitor runs ~10:30 AM to ~1:30 AM CST)</span>' if stale else ''}"
            "</span></h4>")
    return head + f"<div class='rr-grid'>{''.join(tiles)}</div>"


def last_days(n: int = 7) -> str:
    files = sorted(glob.glob(RAILMON_ROWS))[-n:][::-1]
    body = []
    for p in files:
        rows = _read_rows(p)
        if not rows:
            continue
        day = os.path.basename(p)[5:15]
        s = lambda k: sum(int(x.get(k) or 0) for x in rows)  # noqa: E731
        held = [x.get("flags_held") for x in rows if x.get("flags_held") is not None]
        f, m = s("flags_false"), s("flags_missed")
        body.append(f"<tr><td>{E(day)}</td><td>{len(rows)}</td><td>{max(int(x.get('live_games') or 0) for x in rows)}</td>"
                    f"<td>{s('flags_shown'):,}</td><td class='{'bad' if f else ''}'>{f}</td>"
                    f"<td class='{'bad' if m else ''}'>{m}</td><td>{sum(held) if held else '-'}</td>"
                    f"<td class='{'bad' if s('board_over_300') else ''}'>{s('board_over_300')}</td></tr>")
    if not body:
        return ""
    return ("<h4>Last 7 days of readings <span class='mute'>summed over each day's readings (a flag seen in two "
            "readings counts twice); graded closes are in the findings files and the Rail Watch tab</span></h4>"
            "<table class='narrow'><thead><tr><th>day (UTC file)</th><th>readings</th><th>peak live games</th>"
            "<th>flags shown</th><th>false</th><th>missed</th><th>held</th><th>board &gt;300 s</th></tr></thead>"
            f"<tbody>{''.join(body)}</tbody></table><p class='note'>Before the 12-02 probe fix (2ebd50f09) a stale-held "
            "row counted as missed and the probe's quote-age limit was 300 s, not the page's 180 s: replayed, 11-30's "
            "38 and 12-01's 77 missed are 0 (20 and 47 held). Held is counted apart from 12-02 on.</p>")


def _cell(c: dict[str, Any] | None) -> str:
    if not c or c.get("status") != "MEASURED":
        n = (c or {}).get("n")
        return f"<td class='mute'>{'n ' + str(n) if n else '-'}</td>"
    ci = c.get("hit_minus_fair_pp_ci") or [None, None]
    cls = "good" if isinstance(ci[0], (int, float)) and ci[0] > 0 else (
        "bad" if isinstance(ci[1], (int, float)) and ci[1] < 0 else "")
    tip = (f"n {c.get('n')} flags / {c.get('games')} games; hit {_num((c.get('hit_rate') or 0) * 100)}% vs fair "
           f"{_num((c.get('mean_fair') or 0) * 100)}% vs model {_num((c.get('mean_model') or 0) * 100)}%; "
           f"hit-fair CI [{_num(ci[0])}, {_num(ci[1])}]; hit-model CI {c.get('hit_minus_model_pp_ci')}; "
           f"{c.get('verdict')}, {c.get('calibration')}")
    return (f"<td class='rr-c' title='{E(tip)}'><span class='{cls}'>{_num(c.get('hit_minus_fair_pp'))}</span>"
            f" <span class='m'>/ {_num(c.get('hit_minus_model_pp'))} &middot; n {c.get('n')}</span></td>")


def gap_matrix(edge: dict[str, Any] | None, src: str | None) -> str:
    rep = (edge or {}).get("report") or {}
    cells = rep.get("sport_market_edge") or {}
    shown = rep.get("rail_shown") or {}
    if not cells:
        return "<h4>Gap-size matrix</h4><p class='mute'>No edge-accuracy output in inputs\\ yet.</p>"
    keys = sorted({" | ".join(k.split(" | ")[:3]) for k in cells})
    body = []
    for k in keys:
        sp, mkt, seg = k.split(" | ")
        tds = "".join(_cell(cells.get(f"{k} | {b}")) for b in GAP_BUCKETS)
        tds += _cell(shown.get(f"{k} | shown")) + _cell(shown.get(f"{k} | not_shown"))
        body.append(f"<tr><td>{E(SPORT_LABEL.get(sp, sp))}</td><td>{E(mkt)}{'' if seg == 'full' else ' ' + E(seg)}</td>"
                    f"{tds}</tr>")
    meta = (edge or {}).get("meta") or {}
    return ("<h4>Flags by model-vs-line gap <span class='mute'>hit minus fair / hit minus model, pp &middot; "
            f"{E(str(meta.get('start')))} to {E(str(meta.get('end')))}, first sighting per line, graded against finals "
            f"&middot; {E(os.path.basename(src or ''))}</span></h4><div class='scroll'><table class='narrow'><thead><tr>"
            "<th>sport</th><th>market</th>" + "".join(f"<th>{E(b)}</th>" for b in GAP_BUCKETS)
            + f"<th>shown on rail</th><th>not shown</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>"
            "<p class='note'>First number: does the flag beat the line (green = whole 95% interval above 0). Second: "
            "hit rate minus the model's own probability; a value that grows more negative with the gap means the "
            "biggest disagreements are the least trustworthy, which a per-cell shrink toward fair (k) corrects. "
            "Hover a cell for the intervals. Cells are leads: many are read at once.</p>")


def cell_k(out_dir: Path) -> str:
    p = Path(CELL_K_INPUT.format(out_dir=str(out_dir)))
    if not p.exists():
        return ("<h4>Per-cell shrink k</h4><p class='mute'>Not fitted yet. Lane layer2-rail-monitor is fitting #847's "
                "per-cell k (sport x market x gap) on the graded live rows; it lands here as "
                "inputs\\live_rail_cell_k_latest.json. Any load is a betting change for a window.</p>")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return f"<h4>Per-cell shrink k</h4><p class='bad'>Unreadable: {E(type(exc).__name__)}</p>"
    rows = d.get("cells") or []
    body = "".join(
        f"<tr><td>{E(str(c.get('sport')))}</td><td>{E(str(c.get('market')))}</td><td>{E(str(c.get('gap')))}</td>"
        f"<td>{_num(c.get('k'), 2)}</td><td class='mute'>[{_num((c.get('k_ci') or [None])[0], 2)}, "
        f"{_num((c.get('k_ci') or [None, None])[1], 2)}]</td><td>{c.get('n', '-')}</td>"
        f"<td>{_num(c.get('brier_gain_held_out'), 4)}</td></tr>" for c in rows)
    meta = d.get("meta") or {}
    return (f"<h4>Per-cell shrink k <span class='mute'>{E(str(meta.get('fit_window', '')))} &middot; held out "
            f"{E(str(meta.get('held_out', '')))} &middot; status {E(str(meta.get('status', 'research, not loaded')))}"
            "</span></h4><div class='scroll'><table class='narrow'><thead><tr><th>sport</th><th>market</th><th>gap</th>"
            "<th>k</th><th>95% CI</th><th>rows</th><th>held-out Brier gain</th></tr></thead>"
            f"<tbody>{body}</tbody></table></div><p class='note'>k = share of the model-minus-fair gap kept "
            "(1 = trust the model, 0 = use the line).</p>")


def render(ctx: dict[str, Any], out_dir: Path, ct_str) -> str:
    parts = [f"<style>{STYLE}</style>"]
    for fn in (lambda: rail_now(ct_str), last_days, lambda: gap_matrix(ctx.get("edge"), ctx.get("edge_src")),
               lambda: cell_k(out_dir)):
        try:
            parts.append(fn())
        except Exception as exc:  # noqa: BLE001 - one bad section must not blank the page
            parts.append(f"<p class='bad'>live-rail section failed: {E(type(exc).__name__)}: {E(str(exc)[:200])}</p>")
    return "".join(parts)

"""Execution owner's panel for Owner Watch (lane portfolio-monitor, area execution; Amyn 12-02 "add/optimize these
ops dashboards to provide necessary information to each owner"). READ-ONLY: it reads Portfolio Watch's own reading
rows (C:\\SyndicateProd\\portfolio_watch\\readings\\readings.jsonl, one per :04/:34 probe of the fleet) and
.syndicate/lanes.md from the repo checkout. It prices, stakes and places nothing. Betting change: no.

Portfolio Watch (hub tab #portfolio) is the full page. This panel is the owner's 30-second answer to four questions:
  1. IS THE MONEY PATH SAFE RIGHT NOW? armed / kill switch / worker state age, unknown submits, unreconciled orders,
     failed or rejected orders, resting orders past their age, late settlements, and the reading's own age (a reading
     older than 75 min is itself the alarm: the probe stopped, so every other tile is old).
  2. WHAT DID THE BOOK DO TODAY? board suggested -> sized -> positions with the top refusals, and per venue: live
     ticks, placed / filled / failed, the plan's rows in -> placeable -> positions, and cap use.
  3. IS IT WORKING? ROI with its 95% lower bound for yesterday / 7 d / 30 d, net CLV with its standard error, the
     scale-up gate's clock (events since the last betting change, of 800) and which gate conditions fail.
  4. WHAT DOES THE OWNER OWE, AND WHEN? each open execution child lane's next dated step, and the execution items
     queued for the next betting-change window, each marked DONE once its line is on the lane (lanes.md).
Plus a 24 h strip: readings taken, readings with an anomaly, and the worst value of each money-path count.

Auto-imported by build_owner_watch.py (the panel-module contract, scripts/owner_watch/README.md); no builder hook.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
from pathlib import Path
from typing import Any

NEEDS = ("Money path now (armed, kill switch, unknown submits, unreconciled, rejects, late settlements), today's "
         "funnel and venues, ROI / CLV / the scale-up gate, and what the owner owes by date. Full page: Portfolio Watch.")
READINGS = r"C:\SyndicateProd\portfolio_watch\readings\readings.jsonl"
READING_STALE_MIN = 75          # the probe runs at :04 and :34; two missed runs is an alarm
TAIL_BYTES = 3_000_000          # ~48+ readings; each record is ~30-60 KB
E = html.escape

# What the execution owner owes, by date (CST). `done` is a regex searched in the named lane's block of lanes.md:
# once it matches (anchored at a line start, so prose that merely MENTIONS the marker does not count), or the lane
# is CLOSED, the row shows DONE. Keep in step with the lanes' own blocks; the owner edits this list.
OWED: list[dict[str, str]] = [
    {"when": "2026-12-07 14:00", "lane": "portfolio-monitor",
     "what": "#830 C3 (NCAAB ride the run) and C4r (WNCAAB home live ML) HOLD: the user's decision (from closed lane live-bet-timing-forward)",
     "done": r"(?m)^\s*-\s*\**(?:DECIDED|DECISION)[^\n]*(?:C3|C4r)"},
    {"when": "2027-01-13", "lane": "portfolio-monitor",
     "what": "#830 C4 NFL longer-window re-run (INSUFFICIENT at 27 games)",
     "done": r"(?m)^\s*-\s*\**[^\n]*C4 NFL[^\n]*(?:HOLDS|FAILS|NOT CONFIRMED)"},
    {"when": "2026-12-05", "lane": "past-date-chips-latency",
     "what": "busy-slate reading (that lane owns it; execution only checks it landed)",
     "done": r"(?m)^\s*-\s*\**[^\n]*(?:12-05|SATURDAY)[^\n]*READING"},
    {"when": "2026-12-06", "lane": "clv-fair-close",
     "what": "Polymarket fair-close share at n >= 10, bar >= 60% (py -3 C:\\tmp\\pfmon\\clvload\\marks_reading.py "
             "<label> 2026-11-27T23:02:03Z)",
     "done": r"(?m)^\s*-\s*\**(?:STATUS [^:]*: )?GOAL(?: VERDICT[^:]*)?:?\**:? \**MET",
     "missed": r"(?m)^\s*-\s*\**READING 2026-12-[0-9]{2}[^\n]*BELOW the 60% bar"},
    {"when": "2026-12-07 12:30", "lane": "hold-value-exits",
     "what": "#856 shadow 12-07 GRADE (tasks hold-value-shadow-grade-1207 + backup 4:30 PM); gates 12-08 item L",
     "done": r"(?m)^\s*-?\s*\**12-07 GRADE(?! SCHEDULED)"},
    {"when": "2026-12-07", "lane": "polymarket-stale-cancel",
     "what": "12-08 summary (the daily review writes it), then the user's 12-07 2 PM LOAD YES/NO for `on`",
     "done": r"(?m)^\s*-\s*\**(?:12-07 )?LOAD (?:YES|NO)\b"},
    {"when": "2026-12-07 14:00", "lane": "live-stake-step-up",
     "what": "12-08 batch item S (2x live stake + in-play $3 -> $5): needs the user's 12-07 LOAD YES",
     "done": r"(?m)^\s*-\s*\**(?:12-07 )?LOAD (?:YES|NO)\b"},
    {"when": "2026-12-08 02:15", "lane": "portfolio-monitor",
     "what": "12-08 betting-change window (task window-batch-load-1208): execution items L, S, the stale cancel and T (college C3/C4r PAPER)",
     "done": r"(?m)^\s*-\s*\**(?:12-08 )?(?:WINDOW )?(?:BATCH )?LOADED 2026-12-08"},
    {"when": "2026-12-08 22:00", "lane": "portfolio-monitor",
     "what": "after the 12-08 load: first college WOULD_ENTER line (item T paper) and in-play Kalshi rows carry venue_quote_at_submit "
             "(fix d7d622774; was 0 of 18)",
     "done": r"(?m)^\s*-\s*\**(?:READING|READINGS) 2026-12-0[89][^\n]*(?:WOULD_ENTER|quote)"},
    {"when": "2026-12-05", "lane": "portfolio-monitor",
     "what": "Kalshi maker pilot re-judge at the 30th timed fill (30th filled 12-04, NCAAF SDSU-BSU, settles 12-04 night; "
             "refresh pilot_rows.json, then C:\\tmp\\maker_rejudge2 paths6.py + summ6.py)",
     "done": r"(?m)^\s*-\s*\**[^\n]*maker pilot re-judge[^\n]*VERDICT"},
    {"when": "2026-12-21", "lane": "portfolio-monitor",
     "what": "#830 C3/C4r PAPER falsification read (>= 30 games per rule, 300 s markout after fee, settled P&L) before any 12-22 live LOAD YES",
     "done": r"(?m)^\s*-\s*\**[^\n]*C3[^\n]*PAPER[^\n]*(?:HOLDS|FAILS|PASS|FAIL)"},
    {"when": "2026-12-17", "lane": "clv-fair-close",
     "what": "forward falsification at n >= 100 covered same-book marks (quoted-minus-fair gap, overround range)",
     "done": r"(?m)^\s*-\s*\**[^\n]*FALSIFICATION[^\n]*(?:HOLDS|FAILS|PASS|FAIL)"},
]


def _tail_readings(path: str, max_bytes: int = TAIL_BYTES) -> list[dict[str, Any]]:
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            fh.seek(max(0, size - max_bytes))
            raw = fh.read()
    except OSError:
        return []
    out = []
    for line in raw.splitlines()[1 if size > max_bytes else 0:]:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _ts(s: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _tile(label: str, value: Any, state: str = "", tip: str = "") -> str:
    t = f" title='{E(tip)}'" if tip else ""
    return f"<div class='rr-tile {state}'{t}><b>{E(str(value))}</b><span class='mute small'>{E(label)}</span></div>"


def _pct(x: Any, nd: int = 1) -> str:
    return "-" if x is None else f"{float(x):+.{nd}f}%"


def _pp(x: Any) -> str:
    return "-" if x is None else f"{float(x):+.2f}"


def _lane_blocks(lanes_md: str) -> dict[str, str]:
    blocks: dict[str, str] = {}
    for b in re.split(r"(?m)^(?=### )", lanes_md):
        m = re.match(r"### ([a-z0-9][a-z0-9-]*) ", b)
        if m:
            blocks[m.group(1)] = b
    return blocks


def _money_path(r: dict[str, Any], age_min: float) -> str:
    b, led, od, st = r.get("banner", {}), r.get("ledger", {}), r.get("orders_today", {}), r.get("settlement", {})
    tiles = [
        _tile("reading age", f"{age_min:.0f} min", "bad" if age_min > READING_STALE_MIN else "",
              "Portfolio Watch probes at :04 and :34; older than 75 min means the probe stopped"),
        _tile("mode / armed", f"{b.get('execution_mode', '?')} / {'armed' if b.get('live_armed') else 'NOT armed'}",
              "" if b.get("live_armed") else "warn"),
        _tile("kill switch", "ENGAGED" if b.get("kill_switch_engaged") else "clear",
              "bad" if b.get("kill_switch_engaged") else "", f"source: {b.get('kill_switch_source')}"),
        _tile("worker state age", f"{b.get('state_age_s', '?')} s", "bad" if b.get("state_stale") else "",
              f"stale after {b.get('stale_after_s')} s; recorded by {b.get('state_recorded_by')}"),
        _tile("unknown submits", led.get("unknown_submits", "?"), "bad" if led.get("unknown_submits") else ""),
        _tile("unreconciled", f"{led.get('unreconciled', '?')} ({len(led.get('unreconciled_overdue_keys') or [])} overdue)",
              "bad" if led.get("unreconciled_overdue_keys") else ("warn" if led.get("unreconciled") else "")),
        _tile("failed / rejected today", od.get("failed_or_rejected", "?"),
              "warn" if od.get("failed_or_rejected") else "",
              f"rate {od.get('failed_or_rejected_rate')} of {od.get('orders')} orders"),
        _tile("resting overdue", len(od.get("resting_overdue") or []), "warn" if od.get("resting_overdue") else "",
              f"{od.get('resting', 0)} resting"),
        _tile("late settlements", st.get("late", "?"), "warn" if st.get("late") else "",
              f"{st.get('started_unsettled', 0)} started and unsettled; lag {st.get('lag_h')} h"),
        _tile("grade conflicts", led.get("grade_conflicts", "?"), "bad" if led.get("grade_conflicts") else ""),
    ]
    err = [f"{k}: {led.get(k)}" for k in ("ledger_error", "settlement_error") if led.get(k)]
    anom = r.get("anomalies") or []
    extra = ""
    if err or anom:
        extra = ("<ul class='small'>" + "".join(f"<li class='bad'>{E(x)}</li>" for x in err)
                 + "".join(f"<li>{E(str(x))}</li>" for x in anom) + "</ul>")
    return (f"<h4>Money path now <span class='mute'>Portfolio Watch reading {E(str(r.get('label', '')))}</span></h4>"
            f"<div class='rr-grid'>{''.join(tiles)}</div>{extra}")


def _strip_24h(rows: list[dict[str, Any]], now: dt.datetime) -> str:
    day = [r for r in rows if (_ts(r.get("at")) or now) >= now - dt.timedelta(hours=24)]
    if not day:
        return "<p class='bad'>No Portfolio Watch reading in the last 24 h.</p>"
    with_anom = sum(1 for r in day if r.get("anomalies"))

    def worst(f) -> int:
        vals = []
        for r in day:
            try:
                vals.append(int(f(r) or 0))
            except (TypeError, ValueError):
                pass
        return max(vals) if vals else 0
    kill = sum(1 for r in day if r.get("banner", {}).get("kill_switch_engaged"))
    unarmed = sum(1 for r in day if not r.get("banner", {}).get("live_armed"))
    stale = sum(1 for r in day if r.get("banner", {}).get("state_stale"))
    cells = [("readings", len(day), ""), ("with an anomaly", with_anom, "warn" if with_anom else ""),
             ("kill switch on", kill, "bad" if kill else ""), ("not armed", unarmed, "warn" if unarmed else ""),
             ("worker state stale", stale, "bad" if stale else ""),
             ("max unknown submits", worst(lambda r: r.get("ledger", {}).get("unknown_submits")), ""),
             ("max unreconciled", worst(lambda r: r.get("ledger", {}).get("unreconciled")), ""),
             ("max failed/rejected", worst(lambda r: r.get("orders_today", {}).get("failed_or_rejected")), ""),
             ("max late settlements", worst(lambda r: r.get("settlement", {}).get("late")), "")]
    for i, (k, v, s) in enumerate(cells):
        if not s and k.startswith("max") and v:
            cells[i] = (k, v, "bad" if "unknown" in k else "warn")
    return ("<h4>Last 24 h <span class='mute'>counts over every reading; a reading is one probe</span></h4>"
            f"<div class='rr-grid'>{''.join(_tile(k, v, s) for k, v, s in cells)}</div>")


def _today(r: dict[str, Any]) -> str:
    p, ex, cap = r.get("plan", {}), r.get("execution", {}), r.get("cap_use", {})
    ref = sorted((p.get("refusals") or {}).items(), key=lambda kv: -kv[1])[:3]
    ref_txt = ", ".join(f"{k} {v}" for k, v in ref) or "none"
    funnel = (f"<p>Board <b>{p.get('board_rows', '?')}</b> rows &rarr; suggested <b>{p.get('suggested', '?')}</b> "
              f"&rarr; sized <b>{p.get('sized', '?')}</b> &rarr; positions <b>{p.get('positions', '?')}</b> "
              f"<span class='mute'>(plan {p.get('age_min', '?')} min old; ceiling used {p.get('ceiling_used_pct', '?')}%; "
              f"top refusals: {E(ref_txt)})</span></p>")
    venues = sorted(set((ex.get("live_ticks") or {}) | (ex.get("plans") or {}) | cap))
    rows = []
    for v in venues:
        t = (ex.get("live_ticks") or {}).get(v) or {}
        pl = (ex.get("plans") or {}).get(v) or {}
        c = cap.get(v) or {}
        cap_txt = (f"${(c.get('dollars') or 0):.2f} of ${(c.get('cap_dollars') or 0):.2f} ({(c.get('dollars_pct') or 0):.0f}%)"
                   if c else "-")
        failed = t.get("failed") or 0
        rows.append(f"<tr><td>{E(v)}</td><td>{t.get('ticks', '-')}</td><td>{t.get('placed', '-')}</td>"
                    f"<td>{t.get('filled', '-')}</td><td class='{'bad' if failed else ''}'>{t.get('failed', '-')}</td>"
                    f"<td>{pl.get('rows_in', '-')} &rarr; {pl.get('placeable_in', '-')} &rarr; {pl.get('positions', '-')}</td>"
                    f"<td>{E(cap_txt)}</td></tr>")
    tbl = ("<table class='narrow'><thead><tr><th>venue</th><th>live ticks</th><th>placed</th><th>filled</th>"
           "<th>failed</th><th>plan rows &rarr; placeable &rarr; positions</th><th>cap used today</th></tr></thead>"
           f"<tbody>{''.join(rows)}</tbody></table>") if rows else ""
    od = r.get("orders_today", {})
    return (f"<h4>Today <span class='mute'>{od.get('orders', 0)} orders so far</span></h4>{funnel}"
            f"<div class='scroll'>{tbl}</div>")


def _results(r: dict[str, Any]) -> str:
    perf, gate = r.get("performance", {}), r.get("gate", {})
    rows = []
    for k in ("yesterday", "last 7", "last 30", "all"):
        w = (perf.get("windows") or {}).get(k)
        if not w:
            continue
        roi, lo = w.get("roi_pct"), w.get("roi_lo95_pct")
        rows.append(f"<tr><td>{E(k)}</td><td>{w.get('bets')}</td><td>{w.get('events')}</td>"
                    f"<td class='{'good' if (roi or 0) > 0 else 'bad'}'>{_pct(roi, 2)}</td>"
                    f"<td class='mute'>{_pct(lo, 2)}</td></tr>")
    clv = []
    for k in ("last 7", "last 30"):
        c = (perf.get("clv") or {}).get(k)
        if c:
            clv.append(f"{k}: net {_pp(c.get('clv_net_pp'))} pp &plusmn; {c.get('clv_net_se_pp')} "
                       f"(gross {_pp(c.get('clv_gross_pp'))}, {c.get('bets')} bets)")
    ck = gate.get("clock") or {}
    fails = [c.get("name", "") + ": " + str(c.get("reading", "")) for c in gate.get("conditions") or []
             if not c.get("pass")]
    gate_txt = (f"<p>Scale-up gate: <b>{ck.get('events', '?')}</b> of {ck.get('need', 800)} independent events since "
                f"{E(str(ck.get('change_id', '?')))} <span class='mute'>({E(str(ck.get('what', ''))[:110])})</span>"
                f"{' &middot; <b class=bad>a betting change is PENDING: the count is 0</b>' if ck.get('pending') else ''}"
                f"{' &middot; ' + str(ck.get('unclassified')) + ' unclassified loads' if ck.get('unclassified') else ''}"
                f"</p>")
    fail_txt = ("<ul class='small'>" + "".join(f"<li>{E(x)}</li>" for x in fails) + "</ul>") if fails else ""
    sig = perf.get("signals") or []
    sig_txt = ("<p class='small mute'>Signals beyond noise: " + E("; ".join(str(s) for s in sig[:3])) + "</p>") if sig else ""
    return ("<h4>Is it working <span class='mute'>live ROI, 95% lower bound, by settled day</span></h4>"
            "<table class='narrow'><thead><tr><th>window</th><th>bets</th><th>events</th><th>ROI</th><th>lo95</th>"
            f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
            f"<p class='small'>CLV {' &middot; '.join(clv) or 'not read'}</p>{gate_txt}{fail_txt}{sig_txt}")


ROLLUP = r"C:\SyndicateProd\portfolio_watch\history\daily_rollup.json"
PERFORMANCE = r"C:\SyndicateProd\portfolio_watch\page\performance.json"
CENSUS = r"C:\SyndicateProd\venue_census\history.jsonl"
TREND_DAYS = 14


def _load_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _band(roi: Any, lo: Any, hi: Any) -> str:
    """ROI with its 95% range; coloured only when the range excludes 0 (beyond noise)."""
    if roi is None:
        return "<td class='mute'>-</td>"
    cls = "bad" if (hi is not None and hi < 0) else "good" if (lo is not None and lo > 0) else ""
    rng = f" <span class='mute'>[{_pct(lo, 1)}, {_pct(hi, 1)}]</span>" if lo is not None and hi is not None else ""
    return f"<td class='{cls}'>{_pct(roi, 1)}{rng}</td>"


def _learning() -> str:
    """What the daily learning review used to write by hand (lane portfolio-monitor; moved here in the 12-14 credit
    cut): the day-by-day rollup with the rolling 7 d / 30 d ROI and their ranges, fees and net CLV, the 30-day slices
    whose 95% range excludes 0, and the venue census's last verdicts. A weekly read reads THIS, not the raw files."""
    out = ["<h4>Learning <span class='mute'>daily rollup, last 14 settled days; coloured = 95% range excludes 0</span></h4>"]
    roll = _load_json(ROLLUP)
    rows = [r for r in ((roll or {}).get("rows") or []) if isinstance(r, dict)][-TREND_DAYS:]
    if not rows:
        out.append(f"<p class='bad'>No daily rollup at {E(ROLLUP)}.</p>")
    else:
        body = []
        for r in reversed(rows):
            clv = r.get("r30_clv_net_pp")
            body.append(
                f"<tr><td>{E(str(r.get('date')))}{' <span class=mute>partial</span>' if r.get('partial') else ''}</td>"
                f"<td>{r.get('bets') or 0} / {r.get('events') or 0}</td>{_band(r.get('roi_pct'), r.get('roi_lo95'), r.get('roi_hi95'))}"
                f"{_band(r.get('r7_roi_pct'), r.get('r7_roi_lo95'), r.get('r7_roi_hi95'))}"
                f"{_band(r.get('r30_roi_pct'), r.get('r30_roi_lo95'), r.get('r30_roi_hi95'))}"
                f"<td>{_pct(r.get('r30_fee_pct'), 1)}</td><td>{_pp(clv) if clv is not None else '-'}</td>"
                f"<td>{r.get('orders') if r.get('orders') is not None else '-'}</td>"
                f"<td>{r.get('anomalies') if r.get('anomalies') is not None else '-'}</td></tr>")
        out.append("<table class='narrow'><thead><tr><th>day</th><th>bets / events</th><th>day ROI</th><th>7 d</th>"
                   "<th>30 d</th><th>30 d fees</th><th>30 d net CLV pp</th><th>orders</th><th>anomalies</th></tr></thead>"
                   f"<tbody>{''.join(body)}</tbody></table>")
    perf = _load_json(PERFORMANCE)
    sig = []
    for r in ((perf or {}).get("rows") or []):
        lo, hi = r.get("roi_lo95_pct"), r.get("roi_hi95_pct")
        if str(r.get("group", "")).startswith("30d") and lo is not None and hi is not None and (hi < 0 or lo > 0):
            sig.append(f"{r.get('group')[4:]} {r.get('key')}: {_pct(r.get('roi_pct'), 1)} [{_pct(lo, 1)}, {_pct(hi, 1)}] "
                       f"on {r.get('events')} events")
    out.append("<p class='small'>30-day slices beyond noise: " + (E("; ".join(sig)) if sig else "none") + "</p>")
    try:
        with open(CENSUS, encoding="utf-8") as fh:
            cen = [json.loads(x) for x in fh.read().splitlines()[-7:] if x.strip()]
    except (OSError, ValueError):
        cen = []
    if cen:
        last = cen[-1]
        cls = "good" if last.get("verdict") in ("CLEAR", "PAUSED") else "bad"
        out.append(f"<p class='small'>Venue order census (task SyndicateVenueCensus, 9 AM): <b class='{cls}'>"
                   f"{E(str(last.get('verdict')))}</b> at {E(str(last.get('at')))} &middot; last {len(cen)}: "
                   + E(" ".join(str(c.get("verdict", "?"))[:1] for c in cen))
                   + " <span class='mute'>(PAUSED = both venues refused only by the live taker pause; full report "
                   "C:\\SyndicateProd\\venue_census\\latest.txt)</span></p>")
    else:
        out.append("<p class='small mute'>Venue order census: no run recorded yet.</p>")
    return "".join(out)


def _owed(lanes_md: str, now_ct: dt.datetime) -> str:
    blocks = _lane_blocks(lanes_md)
    rows = []
    for o in sorted(OWED, key=lambda x: x["when"]):
        blk = blocks.get(o["lane"], "")
        head = blk.split("\n", 1)[0]
        closed = " — CLOSED" in head or " - CLOSED" in head
        done = closed or bool(re.search(o["done"], blk))
        # A reading that came in and missed its bar is an ANSWER (goal not met), not an overdue reading.
        missed = (not done) and bool(o.get("missed")) and bool(re.search(o["missed"], blk))
        try:
            when = dt.datetime.strptime(o["when"], "%Y-%m-%d %H:%M" if " " in o["when"] else "%Y-%m-%d")
        except ValueError:
            when = None
        overdue = (not done) and (not missed) and when is not None and when < now_ct.replace(tzinfo=None) - dt.timedelta(hours=6)
        state = ("<span class='good'>DONE</span>" if done else
                 "<span class='warn'>READ: goal missed</span>" if missed else
                 "<span class='bad'>OVERDUE</span>" if overdue else
                 ("<span class='bad'>lane missing</span>" if not blk else "<span class='mute'>owed</span>"))
        rows.append(f"<tr><td>{E(o['when'])}</td><td>{E(o['lane'])}{' <span class=mute>(closed)</span>' if closed else ''}"
                    f"</td><td style='white-space:normal'>{E(o['what'])}</td><td>{state}</td></tr>")
    return ("<h4>Owed by the execution owner <span class='mute'>CST; DONE once the line is on the lane in lanes.md"
            "</span></h4><table><thead><tr><th>when</th><th>lane</th><th>what</th><th>state</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table>"
            "<p class='note'>Betting changes load only in a betting-change window, on the user's own LOAD YES.</p>")


STYLE = """
.rr-grid{display:flex;flex-wrap:wrap;gap:8px;margin:6px 0}
.rr-tile{border:1px solid var(--line);border-radius:8px;padding:6px 10px;min-width:118px}
.rr-tile b{display:block;font-size:18px}.rr-tile.bad{border-color:var(--bad)}.rr-tile.bad b{color:var(--bad)}
.rr-tile.warn{border-color:var(--warn)}.rr-tile.warn b{color:var(--warn)}
"""


def render(ctx: dict[str, Any], out_dir: Path, ct_str) -> str:  # noqa: ARG001 (signature shared with live_rail_panel)
    now = ctx["now"]
    parts = [f"<style>{STYLE}</style>"]
    rows = _tail_readings(READINGS)
    if not rows:
        parts.append(f"<p class='bad'>No Portfolio Watch readings at {E(READINGS)}.</p>")
    else:
        r = rows[-1]
        at = _ts(r.get("at")) or now
        age = (now - at).total_seconds() / 60
        parts += [_money_path(r, age), _strip_24h(rows, now), _today(r), _results(r)]
    parts.append(_learning())
    try:
        lanes_md = (Path(ctx.get("repo") or r"C:\Users\tempadmin\Coding\Syndicate") / ".syndicate" / "lanes.md"
                    ).read_text(encoding="utf-8", errors="replace")
        ct = now - dt.timedelta(hours=6)  # CST; the owed dates are written in CST (no DST in Dec-Mar)
        parts.append(_owed(lanes_md, ct))
    except OSError as exc:
        parts.append(f"<p class='bad'>lanes.md unreadable: {E(type(exc).__name__)}</p>")
    return "".join(parts)

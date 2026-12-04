"""Owner Watch panel for area `evaluation` (owner lane product-optimization-program).

Read-only. Called by build_owner_watch.py's panel hook as `render(data_root, now_utc) -> html fragment`.
Prices, stakes and places nothing. Betting change: no.

What the evaluation owner needs at a glance, every 5 minutes, without opening four JSON files:
  1. Did last night's scorecard run, grade and settle cleanly (generated_at, graded / pending games, settler errors)?
  2. Are the overlays the board reads about to expire (edge-shrink, cell calibration #847, bucket skill)?
  3. Per sport: model Brier minus market, over-confident cells, published and staked ROI against what was promised.
  4. The staked (paper) slices that drive the optimizer's reads: model vs market-only, books bands.
  5. Verdict changes overnight and the 7-day graded coverage + ungraded reasons.
  6. Live money from Portfolio Watch (the number the program's levers are measured against).
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
from typing import Any

E = html.escape
SC = "reports/model_scorecard/"
PERF = r"C:\SyndicateProd\portfolio_watch\page\performance.json"
FAIR_TIER = "reports/evaluation/fair_tier_live.json"
FAIR_TIER_RUN = "/mnt/c/Users/tempadmin/Coding/Syndicate/scripts/evaluation_feeds/fair_tier_feed.py"
FAIR_TIER_STAMP = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".fair_tier_started")


def _maybe_refresh_fair_tier(built_mtime: float | None) -> None:
    """FALLBACK ONLY: the supervisor job `evaluation-fair-tier` (13:50Z) owns this feed. If the file is over 30 h old
    (job not loaded yet, or it failed), start the feed once, detached at nice 19, at most once per 24 h. Never waits."""
    import subprocess
    import time
    now = time.time()
    if built_mtime and now - built_mtime < 30 * 3600:
        return
    try:
        if now - os.path.getmtime(FAIR_TIER_STAMP) < 24 * 3600:
            return
    except OSError:
        pass
    try:
        open(FAIR_TIER_STAMP, "w").close()
        # Python directly, not run.sh: the primary tree checks .sh out with CRLF, which bash rejects.
        subprocess.Popen(["wsl", "-d", "Ubuntu-24.04", "--", "setsid", "nice", "-n", "19", "env",
                          "PYTHONPATH=/home/amyn/Syndicate", "SYNDICATE_REFRESH_STATE_BACKEND=keyvalue",
                          "SYNDICATE_REFRESH_STATE_URL=redis://127.0.0.1:6379/0",
                          "SYNDICATE_REPORTS_ROOT=/home/amyn/syndicate-prod/data/reports",
                          "SYNDICATE_DATA_ROOT=/home/amyn/syndicate-prod/data",
                          "/home/amyn/.venvs/syndicate/bin/python", FAIR_TIER_RUN],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except OSError:
        pass


def _load(path: str) -> tuple[Any, float | None]:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh), os.path.getmtime(path)
    except (OSError, ValueError):
        return None, None


def _ct(ts: dt.datetime | None) -> str:
    if ts is None:
        return "?"
    # CST all winter; the hub's own helper handles DST, this panel only shows Dec-Mar times closely enough.
    y = ts.year
    def nth_sunday(month: int, n: int) -> dt.datetime:
        d = dt.datetime(y, month, 1, tzinfo=dt.timezone.utc)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    dst = nth_sunday(3, 2) + dt.timedelta(hours=8) <= ts < nth_sunday(11, 1) + dt.timedelta(hours=7)
    return (ts + dt.timedelta(hours=-5 if dst else -6)).strftime("%m-%d %I:%M %p") + (" CDT" if dst else " CST")


def _iso(s: Any) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def _pct(x: Any, nd: int = 1) -> str:
    return "-" if x is None else f"{x * 100:+.{nd}f}%"


def _ci(lo: Any, hi: Any) -> str:
    return "" if lo is None or hi is None else f"[{lo * 100:+.1f}, {hi * 100:+.1f}]"


def _cls(x: Any) -> str:
    return "" if x is None else ("good" if x > 0 else "bad")


def _dot(ok: bool) -> str:
    return f"<span class='dot {'ok' if ok else 'stale'}'></span>"


def render(data_root: str, now: dt.datetime) -> str:
    root = data_root.rstrip("/\\") + "/"
    sc, _ = _load(root + SC + "model_scorecard_latest.json")
    opt, _ = _load(root + SC + "model_scorecard_optimizer.json")
    cal, _ = _load(root + SC + "model_cell_calibration.json")
    ovl, _ = _load(root + SC + "model_scorecard_optimizer_overlay.json")
    bsk, _ = _load(root + SC + "measured_bucket_skill_overlay.json")
    perf, perf_m = _load(PERF)
    out: list[str] = []

    # 1. run health ---------------------------------------------------------------------------------------------
    if not sc:
        return "<p class='bad'>model_scorecard_latest.json unreadable: the nightly scorecard did not publish.</p>"
    gen = _iso(sc.get("generated_at"))
    age_h = (now - gen).total_seconds() / 3600 if gen else None
    st, run = sc.get("state") or {}, sc.get("run") or {}
    settlers = run.get("settlers") or {}
    errs = {k: v for k, v in (settlers.get("errors") or {}).items() if v}
    unavailable = settlers.get("unavailable") or {}
    grading = run.get("grading") or {}
    ok_run = age_h is not None and age_h < 30 and not errs and not unavailable
    out.append(
        f"<h4>{_dot(ok_run)}Nightly scorecard <span class='mute'>built {E(_ct(gen))} "
        f"({age_h:.0f} h ago) &middot; {st.get('graded_games', '?')} games graded all-time, "
        f"{grading.get('committed_final', '?')} newly final last night, {st.get('pending_games', '?')} pending "
        f"&middot; settler errors: {E(json.dumps(errs) if errs else 'none')}"
        f"{' &middot; UNAVAILABLE ' + E(json.dumps(unavailable)) if unavailable else ''}</span></h4>")

    # 2. overlays the board reads ---------------------------------------------------------------------------------
    rows = []
    for label, d, n_desc in (
            ("optimizer edge-shrink", ovl, lambda d: f"{len(d.get('edge_shrink') or {})} shrink, "
                                                  f"{len(d.get('stake_scale') or {})} stake-scale"),
            ("cell calibration #847", cal, lambda d: (lambda c: f"{sum(1 for v in c.values() if (v.get('k') or 1) < 1)} "
                                                      f"cells shrunk (k<1), {len(d.get('diagnostics') or [])} "
                                                      "diagnostic-only")(d.get('cells') or {})),
            ("measured bucket skill", bsk, lambda d: f"{d.get('buckets_validated', '?')} validated of "
                                                  f"{d.get('buckets_tested', '?')}")):
        if not d:
            rows.append(f"<tr><td>{_dot(False)}{E(label)}</td><td colspan=3 class='bad'>unreadable</td></tr>")
            continue
        exp = _iso(d.get("expires_at"))
        left_h = (exp - now).total_seconds() / 3600 if exp else None
        ok = left_h is not None and left_h > 24
        rows.append(f"<tr><td>{_dot(ok)}{E(label)}</td><td>{E(n_desc(d))}</td>"
                    f"<td>{E(_ct(_iso(d.get('generated_at'))))}</td>"
                    f"<td class='{'' if ok else 'bad'}'>{E(_ct(exp))}"
                    f"{'' if left_h is None else f' ({left_h:.0f} h left)'}</td></tr>")
    out.append("<h4>Overlays the board reads <span class='mute'>an expired overlay silently drops out of "
               "ranking; red under 24 h left</span></h4><table class='narrow'><thead><tr><th>overlay</th>"
               f"<th>content</th><th>built</th><th>expires</th></tr></thead><tbody>{''.join(rows)}</tbody></table>")

    # 3. per sport ----------------------------------------------------------------------------------------------
    if opt:
        win = opt.get("window") or {}
        cov7 = ((sc.get("windows") or {}).get("7d") or {}).get("coverage") or {}
        g7 = cov7.get("by_sport") or {}
        rows = []
        for sp, b in sorted((opt.get("by_sport") or {}).items()):
            bd = b.get("model_brier_minus_market")
            rec, stk = b.get("recommended") or {}, b.get("staked") or {}
            rows.append(
                f"<tr><td>{E(sp)}</td><td>{b.get('games', '-')}</td><td>{(g7.get(sp) or {}).get('games', '-')}</td>"
                f"<td class='{'' if bd is None else ('good' if bd < 0 else 'bad')}'>"
                f"{'-' if bd is None else f'{bd:+.4f}'}</td>"
                f"<td>{b.get('cells', '-')} ({b.get('cells_overconfident', '-')})</td>"
                f"<td class='{_cls(rec.get('roi'))}'>{_pct(rec.get('roi'))}</td>"
                f"<td>{_pct(rec.get('predicted_ev'))}</td>"
                f"<td>{stk.get('bets', 0)}</td><td class='{_cls(stk.get('roi'))}'>{_pct(stk.get('roi'))}</td>"
                f"<td>{_pct(stk.get('predicted_ev'))}</td>"
                f"<td class='{_cls(stk.get('realised_minus_predicted'))}'>"
                f"{_pct(stk.get('realised_minus_predicted'))}</td></tr>")
        out.append(
            f"<h4>Per sport, {win.get('days', 28)} d to {E(str(opt.get('today', '')))} <span class='mute'>"
            f"{win.get('games', '?')} graded games over {win.get('dates', '?')} dates. Brier: negative = model beats "
            "the market. Published = shortlist rows; staked = the paper portfolio, flat 1u, vs the EV it was "
            "admitted on.</span></h4><div class='scroll'><table class='narrow'><thead><tr><th>sport</th>"
            "<th>games 28d</th><th>games 7d</th><th>model Brier - market</th><th>cells (overconf.)</th>"
            "<th>published ROI</th><th>published model EV</th><th>staked bets</th><th>staked ROI</th>"
            "<th>staked pred. EV</th><th>realised - predicted</th></tr></thead>"
            f"<tbody>{''.join(rows)}</tbody></table></div>")

        # 4. staked slices
        ss = opt.get("staked_summary") or {}
        order = ["all", "model", "market_only", "books1-2", "books3-4", "books5-7", "books8+"]
        rows = "".join(
            f"<tr><td>{E(k)}</td><td>{ss[k].get('bets', 0)}</td><td class='{_cls(ss[k].get('roi'))}'>"
            f"{_pct(ss[k].get('roi'))}</td><td>{_pct(ss[k].get('predicted_ev'))}</td>"
            f"<td class='{_cls(ss[k].get('realised_minus_predicted'))}'>{_pct(ss[k].get('realised_minus_predicted'))}"
            "</td></tr>" for k in order if k in ss and ss[k].get("bets"))
        out.append("<h4>Staked slices <span class='mute'>where admitted EV over-promises (realised - predicted "
                   "&lt; 0) is where the edge is being given back</span></h4><table class='narrow'><thead><tr>"
                   "<th>slice</th><th>bets</th><th>ROI</th><th>predicted EV</th><th>realised - predicted</th></tr>"
                   f"</thead><tbody>{rows}</tbody></table>")

    # 5. verdict changes + ungraded reasons -------------------------------------------------------------------------
    w28 = (sc.get("windows") or {}).get("28d") or {}
    vc = w28.get("verdict_changes") or []
    vb = (sc.get("buckets") or {}).get("verdicts") or {}
    li = "".join(f"<li>{E(c.get('cell', ''))}: {E(str(c.get('from')))} &rarr; "
                 f"<b class='{'good' if c.get('to') == 'beats_market' or c.get('from') == 'loses_to_market' else 'bad'}'>"
                 f"{E(str(c.get('to')))}</b></li>" for c in vc[:15])
    out.append(f"<h4>Verdict changes overnight <span class='mute'>{len(vc)} cells; buckets now "
               f"{vb.get('beats_market', 0)} beat / {vb.get('parity', 0)} parity / {vb.get('loses_to_market', 0)} lose "
               f"/ {vb.get('insufficient', 0)} insufficient</span></h4>"
               + (f"<ul class='feeds'>{li}</ul>" if li else "<p class='mute'>none</p>"))
    ug = ((sc.get("windows") or {}).get("7d") or {}).get("coverage", {}).get("ungraded_by_sport") or {}
    if ug:
        rows = "".join(f"<tr><td>{E(sp)}</td><td>{sum(v.values())}</td><td class='why'>"
                       f"{E(', '.join(f'{k} {n}' for k, n in sorted(v.items(), key=lambda x: -x[1])))}</td></tr>"
                       for sp, v in sorted(ug.items()))
        out.append("<h4>Ungraded rows, 7 d <span class='mute'>pushes and DNP voids are expected; anything else is a "
                   "grading gap (e.g. final_score_unparseable, no_chip_match)</span></h4><table class='narrow'><thead>"
                   f"<tr><th>sport</th><th>rows</th><th>reasons</th></tr></thead><tbody>{rows}</tbody></table>")

    # 6. live money -------------------------------------------------------------------------------------------------
    if perf:
        sel = [r for r in perf.get("rows", []) if r.get("group") in ("window", "30d venue", "30d sport")]
        rows = "".join(
            f"<tr><td>{E(r['group'])}</td><td>{E(str(r['key']))}</td><td>{r.get('bets')}</td><td>{r.get('events')}</td>"
            f"<td class='{_cls(r.get('roi_pct'))}'>{r.get('roi_pct'):+.2f}%</td>"
            f"<td class='mute'>[{r.get('roi_lo95_pct'):+.1f}, {r.get('roi_hi95_pct'):+.1f}]</td>"
            f"<td>{r.get('win_pct')}% vs {r.get('breakeven_win_pct')}%</td></tr>"
            for r in sel if r.get("roi_pct") is not None)
        built = _ct(dt.datetime.fromtimestamp(perf_m, dt.timezone.utc)) if perf_m else "?"
        out.append(f"<h4>Live money (Portfolio Watch) <span class='mute'>performance.json built {E(built)}; the bar "
                   "every program lever is graded against</span></h4><div class='scroll'><table class='narrow'><thead>"
                   "<tr><th>group</th><th>slice</th><th>bets</th><th>events</th><th>ROI</th><th>95% CI</th>"
                   f"<th>win vs break-even</th></tr></thead><tbody>{rows}</tbody></table></div>")
    # 7. live ROI by fair tier (findings §14) -------------------------------------------------------------------------
    ft, ft_m = _load(root + FAIR_TIER)
    _maybe_refresh_fair_tier(ft_m)
    if ft:
        sel = sorted(ft.get("rows") or [], key=lambda r: (r["sport"] != "all", r["sport"], r["tier"]))
        rows = "".join(
            f"<tr><td>{E(r['sport'])}</td><td>{E(r['tier'])}</td><td>{r.get('bets')}</td><td>{r.get('events')}</td>"
            f"<td>${r.get('stake', 0):.0f}</td><td class='{_cls(r.get('roi'))}'>{_pct(r.get('roi'))}</td>"
            f"<td class='mute'>{_ci(r.get('lo'), r.get('hi'))}</td>"
            f"<td>{'-' if r.get('claimed_ev_pct') is None else format(r['claimed_ev_pct'], '+.2f') + '%'}</td>"
            f"<td>{_pct(r.get('fees_share'))}</td></tr>"
            for r in sel if r.get("bets", 0) >= 10)
        out.append(f"<h4>Live pregame game lines by fair tier <span class='mute'>{ft.get('orders')} orders since "
                   f"{E(str(ft.get('window_start')))}, {ft.get('unjoined')} not joined; built "
                   f"{E(_ct(_iso(ft.get('generated_at'))))}. The fair every EV is measured against: sharp_anchor = "
                   "Pinnacle's own pair, consensus = median of books. ROI below claimed EV less fees is the "
                   "over-statement (§13/§14). Slices under 10 bets hidden.</span></h4><div class='scroll'><table "
                   "class='narrow'><thead><tr><th>sport</th><th>fair tier</th><th>bets</th><th>events</th><th>stake</th>"
                   "<th>ROI</th><th>95% CI</th><th>claimed EV</th><th>fees</th></tr></thead>"
                   f"<tbody>{rows}</tbody></table></div>")
    else:
        out.append("<p class='mute'>Fair-tier feed not built yet (reports/evaluation/fair_tier_live.json).</p>")
    out.append("<p class='mute small'>Sources: data/reports/model_scorecard/{model_scorecard_latest, "
               "model_scorecard_optimizer, model_scorecard_optimizer_overlay, model_cell_calibration, "
               "measured_bucket_skill_overlay}.json; Portfolio Watch page/performance.json. Panel: "
               "C:\\SyndicateProd\\owner_watch\\evaluation_panel_impl.py.</p>")
    return "".join(out)

r"""Owner Watch: the football area's own panel (owner lane football-owner, 2026-12-02).

Amyn, 12-02: "add/optimize these ops dashboards to provide necessary information to each owner". The generic
panel shows three feeds and the live tables; what the football owner checks every day is the PREGAME pipeline for the
current week (is this week's sim, prop sim and odds snapshot there, and fresh?), the engines' input checklist
(`sim_input_report`, the model-engine standard), NCAAF's published model-skill verdict, and the dated readings and
decisions the owner block owes. This module renders that block in the football area's Owner Watch slot
(`scripts/owner_watch/README.md`, "Owner panel slots"): install by copying it, with `football_watch.json`, into
C:\SyndicateProd\owner_watch; no builder hook.

READ-ONLY. It reads small JSON files and file mtimes under the fleet data root, `leads.md` from the repo checkout and
`football_watch.json` (the owner's dated list, kept beside this file and refreshed by the owner lane). Every read is
guarded: a missing or malformed input renders as "missing", never as a made-up number. Betting change: no.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable

E = html.escape
DEFAULT_REPO = r"C:\Users\tempadmin\Coding\Syndicate"

# (label, path pattern under the data root, stale after N hours or None, weekly?) -- `{s}` = season, `{w}` = the
# sport's current week. A weekly artifact is also checked for being THIS week's file, since a fresh file for an old
# week is the failure the mtime alone hides.
NFL_STAGES: list[tuple[str, str, float | None, bool]] = [
    ("game sim (smartsim2 projections)", "nfl_source/smartsim2_projections_{s}_wk{w}.csv", 24 * 8, True),
    ("team ratings", "nfl_source/smartsim2_ratings_{s}_wk{w}.json", 24 * 8, True),
    ("segment distributions", "nfl_source/smartsim2_segment_distributions_{s}_wk{w}.json", 24 * 8, True),
    ("prop sim", "nfl_source/nfl_prop_projections_{s}_wk{w}.json", 36, True),
    ("prop odds snapshot", "nfl_source/oddsapi_player_props_{s}_wk{w}.csv", 6, True),
    ("game lines (daily)", "nfl_source/real_betting_lines_{d}.json", 30, False),
    ("book quotes heartbeat", "nfl_source/tracking/book_quotes_heartbeat/*.jsonl", 6, False),
    ("injuries (nflverse)", "nfl_source/tracking/nflverse/injuries/injuries_{s}.csv", 30, False),
    ("depth chart snapshot", "nfl_source/source_artifacts/data/processed/depth/depth_{s}_snapshot.csv", 30, False),
    ("live prop capture", "nfl_source/live_prop_capture/*.jsonl", 24 * 8, False),
    ("nightly live accuracy", "nfl_source/data/live_gameline_accuracy/*.jsonl", 24 * 8, False),
]
NCAAF_STAGES: list[tuple[str, str, float | None, bool]] = [
    ("game sim (smartsim2 projections)", "ncaaf_source/data/smartsim2_projections_{s}_wk{w}.csv", 24 * 8, True),
    ("segment distributions", "ncaaf_source/data/smartsim2_segment_distributions_{s}_wk{w}.json", 24 * 8, True),
    ("in-season rating blend", "ncaaf_source/historical_truth/sp_ratings_inseason_blend_{s}.json", 24 * 8, False),
    ("week state", "ncaaf_source/data/week_state/ncaaf_week_state_{s}.json", 24 * 8, False),
    ("recommendation summary", "ncaaf_source/data/recommendations_summary/week_{w}.json", 30, True),
    ("prop sim", "ncaaf_source/data/ncaaf_prop_projections_{s}_wk{w}.json", 36, True),
    ("prop odds snapshot", "ncaaf_source/data/processed/oddsapi_player_props_{s}_wk{w}.csv", 6, True),
    ("book quotes heartbeat", "ncaaf_source/tracking/book_quotes_heartbeat/*.jsonl", 6, False),
    ("results (games cache)", "ncaaf_source/historical_truth/games_{s}.json.gz", 24 * 8, False),
    ("nightly live accuracy", "ncaaf_source/data/live_gameline_accuracy/*.jsonl", 24 * 8, False),
]
SIM_INPUT_REPORT = "{sport}_source/source_artifacts/data/sim_input_report/sim_input_report_*.json"
WATCH_FILE = "football_watch.json"
# The edge-accuracy thread's football play-by-play context (`scripts/live_edge_context_football.py`, PR #137): graded
# MODEL != LINE flags by game situation at the flag, as `report["<sport>|<family>|<feature>|<bucket>"]` cells. It is a
# backfill graded against finals, so it covers finished slates only; games live now are not in it.
FOOTBALL_CONTEXT = "inputs/live_edge_context_football_latest.json"

# Owner Watch slot extras (README "Owner panel slots"): joined to the area's feed list and needs-attention summary.
NEEDS = ("NFL/NCAAF: this week's pregame pipeline (sim, prop sim, odds) fresh and for the right week; the engines' "
         "unfed inputs; NCAAF's published model skill; live state and model-vs-line flags; nightly accuracy; and the "
         "dated readings and decisions the owner lane owes.")
FEEDS: list[tuple[str, str, float | None]] = [
    ("NFL game sim", "nfl_source/smartsim2_projections_*_wk*.csv", 24 * 8),
    ("NFL prop sim", "nfl_source/nfl_prop_projections_*_wk*.json", 36),
    ("NFL prop odds snapshot", "nfl_source/oddsapi_player_props_*_wk*.csv", 6),
    # The NFL game sim (team EPA) and prop sim (target share) read this; the refresh-worker refetches it daily
    # (NFL_PBP_FETCH_ENABLE_REFRESH_WORKER_AUTORUN). Self-contained plan row 18. Ages out after the Super Bowl.
    ("NFL play-by-play (EPA, targets)", "nfl_source/tracking/nflverse/pbp/pbp_*.csv", 36),
    ("NCAAF game sim", "ncaaf_source/data/smartsim2_projections_*_wk*.csv", 24 * 8),
    ("NCAAF prop odds snapshot", "ncaaf_source/data/processed/oddsapi_player_props_*_wk*.csv", 6),
    ("NCAAF nightly accuracy", "ncaaf_source/data/live_gameline_accuracy/*.jsonl", 24 * 8),
]
# Model fields that only a live re-sim sets (the game's state at the resume point). A pregame entrypoint is expected
# not to feed them, so they are listed but not counted as a gap.
LIVE_STATE_PREFIX = "initial_"
# Unfed fields that are KNOWN and deliberate, with where the reason is written down. Listed apart, not counted red.
KNOWN_UNFED = {
    "pace_seconds_per_play": "#457: engine default 24.0; feeding real pace moved NCAAF totals further from truth "
                             "(scripts/calibrate_ncaaf_drive_structure.py), the calibrated profile absorbs it",
}


def _load_json(path: str) -> Any:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _newest(root: str, pattern: str) -> tuple[str | None, float | None]:
    best, best_m = None, None
    if "{d}" in pattern:
        # A dated daily file in a big directory: stat today's and the two days before by name (a glob there lists
        # the whole directory over the WSL share, ~6 s measured 12-02).
        today = dt.datetime.now(dt.timezone.utc).date()
        paths = [os.path.join(root, pattern.replace("{d}", (today - dt.timedelta(days=k)).strftime("%Y_%m_%d")))
                 for k in range(3)]
    else:
        paths = glob.glob(os.path.join(root, pattern))
    for p in paths:
        try:
            m = os.stat(p).st_mtime
        except OSError:
            continue
        if best_m is None or m > best_m:
            best, best_m = p, m
    return best, best_m


def _age(h: float | None) -> str:
    if h is None:
        return "-"
    if h < 1:
        return f"{h * 60:.0f} min"
    if h < 48:
        return f"{h:.1f} h"
    return f"{h / 24:.1f} d"


def season_state(root: str, now: dt.datetime) -> dict[str, Any]:
    """NFL week from current_week.json; NCAAF current week = the lowest week with an unplayed game."""
    out: dict[str, Any] = {"season": now.year if now.month >= 3 else now.year - 1}
    cw = _load_json(os.path.join(root, "nfl_source", "current_week.json")) or {}
    out["nfl_week"] = cw.get("week")
    out["season"] = cw.get("season") or out["season"]
    ws = _load_json(os.path.join(root, "ncaaf_source", "data", "week_state",
                                 f"ncaaf_week_state_{out['season']}.json")) or {}
    weeks = ws.get("weeks") or {}
    open_weeks = sorted(int(k) for k, v in weeks.items() if (v or {}).get("unplayed"))
    out["ncaaf_week"] = open_weeks[0] if open_weeks else None
    out["ncaaf_open"] = [(w, weeks[str(w)].get("unplayed"), (ws.get("unplayed_kickoffs") or {}).get(str(w), {}).get("last"))
                         for w in open_weeks]
    out["ncaaf_last_done"] = max((int(k) for k, v in weeks.items()
                                  if (v or {}).get("games") and not (v or {}).get("unplayed")), default=None)
    out["ncaaf_week_state_at"] = ws.get("generated_at")
    return out


def stage_rows(root: str, stages: list[tuple[str, str, float | None, bool]], season: Any, week: Any,
               now_ts: float) -> list[dict[str, Any]]:
    rows = []
    for label, pat, stale_h, weekly in stages:
        r: dict[str, Any] = {"label": label, "weekly": weekly}
        if weekly and week is None:
            r.update(state="missing", note="current week unknown")
            rows.append(r)
            continue
        path, m = _newest(root, pat.replace("{s}", str(season)).replace("{w}", str(week)))
        if path is None and weekly:
            # This week's file is absent: say which week the newest one is for.
            prev, pm = _newest(root, pat.replace("{s}", str(season)).replace("{w}", "*"))
            wk = re.search(r"(?:wk|week_)(\d+)", os.path.basename(prev or ""))
            r.update(state="missing", mtime=pm, age_h=((now_ts - pm) / 3600) if pm else None,
                     note=f"no wk{week} file; newest is wk{wk.group(1)}" if wk else f"no wk{week} file")
        elif path is None:
            r.update(state="missing", note="no file")
        else:
            age = (now_ts - m) / 3600
            r.update(state="stale" if (stale_h is not None and age > stale_h) else "ok", age_h=age, mtime=m,
                     stale_h=stale_h,
                     note=os.path.basename(path) + (f" (stale after {_age(stale_h)})" if stale_h else ""))
        rows.append(r)
    return rows


def sim_inputs(root: str) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """Production entrypoints from the newest sim_input_report (NFL and NCAAF share one report)."""
    seen: dict[str, dict[str, Any]] = {}
    newest_at, newest_file = None, None
    for sport in ("nfl", "ncaaf"):
        path, _ = _newest(root, SIM_INPUT_REPORT.format(sport=sport))
        d = _load_json(path) if path else None
        if not isinstance(d, dict):
            continue
        at = d.get("generated_at")
        if at and (newest_at is None or at > newest_at):
            newest_at, newest_file = at, os.path.basename(path)
        for ep in d.get("entrypoints") or []:
            if isinstance(ep, dict) and ep.get("kind") == "production" and ep.get("entrypoint"):
                seen.setdefault(ep["entrypoint"], ep)
    return list(seen.values()), newest_at, newest_file


def watch_items(here: Path, out_dir: Path) -> tuple[list[dict[str, Any]], str | None]:
    for p in (out_dir / "inputs" / WATCH_FILE, here / WATCH_FILE):
        d = _load_json(str(p))
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            return d["items"], d.get("updated")
    return [], None


def open_leads(repo: str) -> list[str]:
    try:
        text = (Path(repo) / ".syndicate" / "leads.md").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    return [ln for ln in text.splitlines() if ln.startswith("- [ ]") and "area:football" in ln]


def _parse_due(s: Any) -> dt.datetime | None:
    try:
        d = dt.datetime.fromisoformat(str(s))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


CACHE_NAME = "football_panel.json"
CACHE_MAX_AGE_S = 600          # the detached refresh runs at most this often
REFRESH_LOCK_MAX_AGE_S = 300   # a refresh lock older than this is a dead child's


def collect(root: str) -> dict[str, Any]:
    """Every fleet read the panel needs (~2-3 s over the WSL share). Runs in a detached child, never in the build."""
    now = dt.datetime.now(dt.timezone.utc)
    ss = season_state(root, now)
    eps, at, fname = sim_inputs(root)
    wk = ss["ncaaf_week"]
    summ = _load_json(os.path.join(root, "ncaaf_source", "data", "recommendations_summary", f"week_{wk}.json"))         if wk else None
    return {"collected_at": now.timestamp(), "season": ss,
            "nfl_rows": stage_rows(root, NFL_STAGES, ss["season"], ss["nfl_week"], now.timestamp()),
            "ncaaf_rows": stage_rows(root, NCAAF_STAGES, ss["season"], ss["ncaaf_week"], now.timestamp()),
            "sim_inputs": [eps, at, fname], "ncaaf_summary": summ if isinstance(summ, dict) else None}


def refresh_cache(root: str, out_dir: Path) -> None:
    cache = out_dir / "cache" / CACHE_NAME
    cache.parent.mkdir(parents=True, exist_ok=True)
    data = collect(root)
    tmp = cache.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, cache)


def _maybe_spawn_refresh(root: str, out_dir: Path, cache_mtime: float | None) -> None:
    """Start one detached refresh when the cache is older than CACHE_MAX_AGE_S. The build never waits for it."""
    if cache_mtime is not None and time.time() - cache_mtime < CACHE_MAX_AGE_S:
        return
    lock = out_dir / "cache" / (CACHE_NAME + ".lock")
    try:
        if lock.exists() and time.time() - lock.stat().st_mtime < REFRESH_LOCK_MAX_AGE_S:
            return
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(str(os.getpid()), encoding="utf-8")
        flags = 0
        if os.name == "nt":
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
        subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "--refresh", "--root", root,
                          "--out-dir", str(out_dir)], creationflags=flags, close_fds=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        pass


def context_table(out_dir: Path, now_ts: float) -> str:
    path = out_dir / FOOTBALL_CONTEXT
    try:
        age_h = (now_ts - path.stat().st_mtime) / 3600
        rep = (json.loads(path.read_text(encoding="utf-8")) or {}).get("report") or {}
    except (OSError, ValueError, AttributeError):
        return ("<h4>Football flags by game situation</h4><p class='mute'>Not published yet "
                f"({E(FOOTBALL_CONTEXT)}, from the edge-accuracy thread).</p>")
    rows, quiet = [], 0
    for key, s in sorted(rep.items()):
        if not isinstance(s, dict):
            continue
        ci = s.get("hit_minus_fair_pp_ci")
        if not (isinstance(ci, (list, tuple)) and len(ci) == 2) or ci[0] <= 0 <= ci[1]:
            quiet += 1
            continue
        sport, fam, feat, bucket = (key.split("|") + ["", "", "", ""])[:4]
        v = s.get("hit_minus_fair_pp")
        rows.append(f"<tr><td>{E(sport.upper())}</td><td>{E(fam)}</td><td>{E(feat)}</td><td>{E(bucket)}</td>"
                    f"<td>{s.get('n', '')}</td><td>{s.get('games', '')}</td>"
                    f"<td class='{'good' if (v or 0) > 0 else 'bad'}'>{v:+.1f} [{ci[0]:+.1f}, {ci[1]:+.1f}]</td>"
                    f"<td class='mute'>{(s.get('hit_minus_model_pp') or 0):+.1f}</td></tr>")
    body = "".join(rows) or "<tr><td colspan='8' class='mute'>no cell's interval excludes zero</td></tr>"
    return ("<h4>Football flags by game situation <span class='mute'>graded MODEL &ne; LINE flags, finished slates "
            f"only; cells whose 95% interval excludes zero ({quiet} more cells show no difference); positive = the "
            f"flag is WITH the condition; file {_age(age_h)} old. Pre-registered for bowls: NCAAF spreads backing the "
            "trailing / out-gained team (+13.6 [+7.0, +20.4] on 11-18..12-01)</span></h4><div class='scroll'>"
            "<table class='narrow'><thead><tr><th>sport</th><th>market</th><th>feature</th><th>bucket</th><th>flags</th>"
            "<th>games</th><th>hit - fair pp</th><th>hit - model</th></tr></thead><tbody>" + body + "</tbody></table></div>")


def render(ctx: dict[str, Any], out_dir: Path, ct_str: Callable[..., str]) -> str:
    root, now = ctx["root"], ctx["now"]
    now_ts = now.timestamp()
    cache = out_dir / "cache" / CACHE_NAME
    try:
        cache_mtime: float | None = cache.stat().st_mtime
        data = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache_mtime, data = None, None
    _maybe_spawn_refresh(root, out_dir, cache_mtime)
    if not isinstance(data, dict):
        return ("<h4>Football owner checks</h4><p class='mute'>Collecting the football pipeline in the background; it "
                "shows at the next build.</p>")
    ss = data["season"]
    parts: list[str] = []

    # --- season clock
    ncaaf_bits = "; ".join(
        f"wk{w}: {n} unplayed, last kickoff {E(ct_str(_parse_due(last)) if _parse_due(last) else '?')}"
        for w, n, last in ss["ncaaf_open"]) or "no unplayed games (season over or week state missing)"
    parts.append(
        "<h4>Football owner checks <span class='mute'>from the fleet disk; owner lane football-owner</span></h4>"
        f"<p class='small'><b>NFL</b> {E(str(ss['season']))} week {E(str(ss['nfl_week'] or '?'))} "
        f"(current_week.json) &middot; <b>NCAAF</b> week {E(str(ss['ncaaf_week'] or '-'))} "
        f"(last completed wk{E(str(ss['ncaaf_last_done'] or '?'))}): {ncaaf_bits}</p>")

    # --- pregame pipeline for the current week
    def table(sport: str, stages: str, week: Any) -> str:
        rows = data[stages]
        for r in rows:  # ages are re-read against this build's clock, not the collection's
            if r.get("mtime") is not None:
                r["age_h"] = (now_ts - r["mtime"]) / 3600
                if r["state"] in ("ok", "stale") and r.get("stale_h") is not None:
                    r["state"] = "stale" if r["age_h"] > r["stale_h"] else "ok"
        bad = sum(1 for r in rows if r["state"] != "ok")
        body = "".join(
            f"<tr><td><span class='dot {r['state']}'></span>{E(r['label'])}</td><td>{_age(r.get('age_h'))}</td>"
            f"<td class='mute'>{E(r.get('note', ''))}</td></tr>" for r in rows)
        return (f"<h4>{sport} pregame pipeline, week {E(str(week or '?'))} <span class='mute'>{len(rows) - bad} of "
                f"{len(rows)} fresh; a weekly file must be THIS week's</span></h4><table class='narrow'><thead><tr>"
                f"<th>stage</th><th>age</th><th>file</th></tr></thead><tbody>{body}</tbody></table>")

    parts.append(table("NFL", "nfl_rows", ss["nfl_week"]))
    parts.append(table("NCAAF", "ncaaf_rows", ss["ncaaf_week"]))

    # --- engine input checklist (model_engine_standard.md)
    eps, at, fname = data.get("sim_inputs") or [[], None, None]
    if eps:
        def row(ep: dict[str, Any]) -> str:
            miss = [str(f) for f in ep.get("missing_model_fields") or []]
            gap = [f for f in miss if not f.startswith(LIVE_STATE_PREFIX) and f not in KNOWN_UNFED]
            known = [f for f in miss if f in KNOWN_UNFED]
            live = len(miss) - len(gap) - len(known)
            known_txt = "; ".join(f"{f} ({KNOWN_UNFED[f]})" for f in known)
            return (f"<tr><td>{E(os.path.basename(ep['entrypoint']))}</td><td>{E(str(ep.get('verdict', '')))}</td>"
                    f"<td class='{'bad' if gap else 'good'}'>{len(gap)}</td><td class='small'>{E(', '.join(gap))}"
                    f"</td><td class='mute small'>{E(known_txt) or '-'}</td><td class='mute'>{live}</td></tr>")

        body = "".join(row(ep) for ep in sorted(eps, key=lambda e: e["entrypoint"]))
        at_d = _parse_due(at)
        parts.append(
            "<h4>Engine input checklist <span class='mute'>production entrypoints in the worker's sim_input_report "
            f"({E(fname or '')}, {E(ct_str(at_d) if at_d else '?')}); unfed = model fields the entrypoint never "
            "feeds; known = unfed on purpose, with the reason; live-state fields (initial_*) are set only by a live "
            "re-sim and counted apart</span></h4>"
            "<table class='narrow'><thead><tr><th>entrypoint</th><th>verdict</th><th>unfed</th><th>fields</th>"
            f"<th>known</th><th>live-state</th></tr></thead><tbody>{body}"
            "</tbody></table>")
    else:
        parts.append("<p class='bad'>Engine input checklist: no sim_input_report found for NFL or NCAAF.</p>")

    # --- NCAAF published model skill for the week
    wk = ss["ncaaf_week"]
    summ = _load_json(os.path.join(root, "ncaaf_source", "data", "recommendations_summary", f"week_{wk}.json")) \
        if wk else None
    if isinstance(summ, dict):
        skill = "".join(f"<tr><td>{E(str(s.get('market', '')))}</td><td class='small'>{E(str(s.get('verdict', '')))}"
                        "</td></tr>" for s in summ.get("model_skill") or [] if isinstance(s, dict))
        parts.append(
            f"<h4>NCAAF week {E(str(wk))} model skill as published <span class='mute'>recommendations_summary, "
            f"{E(str(summ.get('generated_utc', '?')))}; {summ.get('games_with_prices', '?')} of "
            f"{summ.get('games_in_week', '?')} games priced</span></h4><table class='narrow'><thead><tr><th>market"
            f"</th><th>verdict</th></tr></thead><tbody>{skill}</tbody></table>")

    # --- graded flags by game situation (edge-accuracy thread)
    parts.append(context_table(out_dir, now_ts))

    # --- dated readings and decisions the owner block owes
    items, updated = watch_items(Path(__file__).resolve().parent, out_dir)
    if items:
        rows = []
        for it in sorted(items, key=lambda i: str(i.get("due") or "9999")):
            due = _parse_due(it.get("due"))
            done = str(it.get("status", "")).lower() in ("done", "closed")
            late = bool(due and due < now and not done)
            cls = "mute" if done else ("bad" if late else "")
            rows.append(f"<tr class='{cls}'><td>{E(ct_str(due) if due else str(it.get('due') or 'open'))}</td>"
                        f"<td>{E(str(it.get('kind', '')))}</td><td>{E(str(it.get('item', '')))}</td>"
                        f"<td class='small'>{E(str(it.get('detail', '')))}</td>"
                        f"<td>{'OVERDUE' if late else E(str(it.get('status', 'open')))}</td></tr>")
        parts.append(
            f"<h4>Owed readings and decisions <span class='mute'>{WATCH_FILE}, kept by the owner lane; updated "
            f"{E(str(updated or '?'))}; red = past due and still open</span></h4><table class='narrow'><thead><tr>"
            "<th>due (CT)</th><th>kind</th><th>item</th><th>what</th><th>status</th></tr></thead><tbody>"
            f"{''.join(rows)}</tbody></table>")

    # --- leads routed to the area
    leads = open_leads(str(ctx.get("repo") or os.environ.get("OWNER_WATCH_REPO", DEFAULT_REPO)))
    if leads:
        li = "".join(f"<li class='small'>{E(re.sub(r'[*`]', '', ln[6:])[:260])}&hellip;</li>" for ln in leads)
        parts.append(f"<h4>Open leads routed to football <span class='mute'>{len(leads)} unchecked in leads.md"
                     f"</span></h4><ul>{li}</ul>")
    got = ct_str(dt.datetime.fromtimestamp(data["collected_at"], dt.timezone.utc))
    parts.append(f"<p class='mute small'>Pipeline data collected {E(got)} by a background refresh (at most every "
                 f"{CACHE_MAX_AGE_S // 60} min); ages above are as of this build.</p>")
    return "".join(parts)


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Refresh the football panel's cache (run detached by render()).")
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--root", required=True)
    ap.add_argument("--out-dir", required=True)
    a = ap.parse_args()
    lock = Path(a.out_dir) / "cache" / (CACHE_NAME + ".lock")
    try:
        refresh_cache(a.root, Path(a.out_dir))
    finally:
        try:
            lock.unlink()
        except OSError:
            pass

"""Owner Watch panel for area `cheat-sheets` (owner lane `cheat-sheets`).

READ-ONLY. Loaded by build_owner_watch.py (`render(ctx, out_dir, ct_str) -> str`); returns an HTML fragment placed in
the area's section, under the builder's own daily-review table and cross-sport tickets. It reads small JSON files from
the fleet data root and one constant from the fleet checkout, prices / stakes / places nothing, and nothing it writes
is read by the fleet. Betting change: no.

What the cheat-sheets owner needs that the builder does not already show:
  1. TODAY'S SHEETS per sport (`cheatsheets/<sport>/<date>.json`, today and tomorrow in Central time): built when, on
     which section-rules version (vs `SECTION_RULES` in the fleet checkout), games, prop groups the board offered vs
     the previous sheet (a collapsed board read, as in the 11-30 DNS outage, shows as a drop), groups built, rows,
     groups locked, game lines, picks and when the picks were last refreshed.
  2. THE RECONCILE per sport for the last 7 slates: `<date>.reconciled.json` and `<date>.postmortem.jsonl` written,
     and the share of the sheet's props graded (`counts.props_graded / counts.props`, the daily review's measure). A slate with a sheet but no reconcile is red.
  3. AGAINST THE CLOSE (`cheatsheets/scorecard/latest.json` `close_pooled`): each featured section's bets since the
     pre-registered start, with EV shown, the fair's move, EV at the close with its interval, and the verdict. Retired
     sections follow as readings. Plus the scorecard's record check.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import os
import re
from pathlib import Path
from typing import Any

E = html.escape

NEEDS = ("Today's sheets per sport (built, rules version, board read vs the last sheet, locks, picks refresh), the "
         "reconcile for the last 7 slates with the share of props graded, and each featured section against the close; "
         "plus the daily review's records and flags and the cross-sport tickets.")

SPORTS = ("nba", "nhl", "ncaab", "soccer", "nfl", "ncaaf", "wnba", "mlb")
LABEL = {"nba": "NBA", "nhl": "NHL", "ncaab": "NCAAB", "soccer": "Soccer", "nfl": "NFL", "ncaaf": "NCAAF",
         "wnba": "WNBA", "mlb": "MLB"}
SECTION_LABEL = {"featured": "All featured picks", "picks": "Syndicate picks", "price_plays": "Price plays",
                 "sim_edge": "Sim vs the line", "value": "Value at the best price", "hot_streaks": "Hot streaks",
                 "hot_form": "Hot form, one-sided", "consistency": "Consistency", "matchup_spots": "Matchups",
                 "pvp_batters": "Batter vs pitcher", "pvp_pitchers": "Pitcher vs lineup",
                 "pvp_skaters": "Skater vs goalie", "pvp_goalies": "Goalie vs this team",
                 "pvp_scorers": "Defender matchups", "pvp_receivers": "Defenders on his targets",
                 "pvp_qbs": "QB vs this secondary", "lines_value": "Game lines: value"}
OUT_OF_SEASON_DAYS = 7     # newest sheet older than this: the sport is out of season, shown as one line
BOARD_DROP = 0.5           # board prop groups below half the previous sheet's: flagged (collapsed board read)
STALE_SHEET_H = 26.0       # today's sheet older than this is stale (the own-day build runs every morning)
RECONCILE_DAYS = 7


def _ct_offset(now: dt.datetime) -> int:
    def nth_sunday(month: int, n: int) -> dt.date:
        d = dt.date(now.year, month, 1)
        d += dt.timedelta(days=(6 - d.weekday()) % 7)
        return d + dt.timedelta(weeks=n - 1)
    return -5 if nth_sunday(3, 2) <= now.date() < nth_sunday(11, 1) else -6


def _ct_date(now: dt.datetime, days: int = 0) -> str:
    return (now + dt.timedelta(hours=_ct_offset(now), days=days)).strftime("%Y-%m-%d")


def _parse(s: Any) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _ago(t: dt.datetime | None, now: dt.datetime) -> str:
    if t is None:
        return "-"
    h = (now - t).total_seconds() / 3600
    return f"{h * 60:.0f} min ago" if h < 1 else (f"{h:.1f} h ago" if h < 48 else f"{h / 24:.0f} d ago")


def _load(path: str) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _sheet_dates(root: str, sport: str) -> list[str]:
    out = []
    for p in glob.glob(f"{root}/cheatsheets/{sport}/*.json"):
        b = os.path.basename(p)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", b):
            out.append(b[:10])
    return sorted(out)


def _postmortem(path: str) -> list[dict[str, Any]]:
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def expected_rules(root: str) -> int | None:
    """SECTION_RULES in the fleet checkout (`~/Syndicate`, beside `~/syndicate-prod/data`): what a sheet built now
    should carry."""
    try:
        src = (Path(root).parents[1] / "Syndicate" / "syndicate" / "features" / "shared" / "cheat_sheets.py").read_text(
            encoding="utf-8", errors="replace")
    except (OSError, IndexError):
        return None
    m = re.search(r"^SECTION_RULES\s*=\s*(\d+)", src, re.M)
    return int(m.group(1)) if m else None


def sheet_summary(d: dict[str, Any]) -> dict[str, Any]:
    secs = d.get("sections") if isinstance(d.get("sections"), dict) else {}
    rows = d.get("rows")
    return {"generated_at": _parse(d.get("generated_at")), "rules": d.get("section_rules"),
            "games": len(d.get("games") or []), "board": d.get("groups_on_board"), "built": d.get("groups_built"),
            "rows": len(rows) if isinstance(rows, list) else rows, "locked": len(d.get("primary_lock") or {}),
            "lines": len(d.get("game_lines") or []), "picks": len(d.get("picks") or []),
            "picks_at": _parse(d.get("picks_refreshed_at")), "build_s": d.get("build_seconds"),
            "featured_rows": sum(len(v) for k, v in secs.items() if isinstance(v, list) and k in SECTION_LABEL)}


_SUMMARY_CACHE: dict[str, Any] = {}   # path -> (mtime, summary); filled from / saved to out_dir\cache by render()


def sheet_at(root: str, sport: str, date: str) -> dict[str, Any] | None:
    """The sheet's summary, re-read only when the file changed (a sheet is 0.1-1.5 MB over the WSL share)."""
    path = f"{root}/cheatsheets/{sport}/{date}.json"
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    hit = _SUMMARY_CACHE.get(path)
    if hit and hit[0] == mtime:
        return dict(hit[1], generated_at=_parse(hit[1]["generated_at"]), picks_at=_parse(hit[1]["picks_at"]))
    d = _load(path)
    if not isinstance(d, dict):
        return None
    summ = sheet_summary(d)
    _SUMMARY_CACHE[path] = (mtime, dict(summ, generated_at=d.get("generated_at"), picks_at=d.get("picks_refreshed_at")))
    return summ


def sheets_table(root: str, now: dt.datetime) -> str:
    want = expected_rules(root)
    today, tomorrow = _ct_date(now), _ct_date(now, 1)
    rows, idle = [], []
    for sp in SPORTS:
        dates = _sheet_dates(root, sp)
        if not dates:
            continue
        newest = dates[-1]
        if (dt.date.fromisoformat(today) - dt.date.fromisoformat(newest)).days > OUT_OF_SEASON_DAYS:
            idle.append(f"{LABEL.get(sp, sp)} (last sheet {newest[5:]})")
            continue
        shown = [x for x in dates if x in (today, tomorrow)]
        if not shown:
            rows.append(f"<tr><td>{E(LABEL.get(sp, sp))}</td><td colspan='11' class='mute'>no sheet for "
                        f"{today[5:]} (newest {newest[5:]}; normal on a day without games)</td></tr>")
            continue
        for date in shown:
            s = sheet_at(root, sp, date)
            if s is None:
                rows.append(f"<tr><td>{E(LABEL.get(sp, sp))}</td><td>{date[5:]}</td>"
                            f"<td colspan='10' class='bad'>unreadable</td></tr>")
                continue
            prior = [x for x in dates if x < date]
            p = sheet_at(root, sp, prior[-1]) if prior else None
            flags = []
            if want is not None and s["rules"] != want:
                flags.append(f"rules v{s['rules']}, code is v{want}")
            # Per game: slates differ in size (NHL 3 games on 12-02 vs 9 on 12-01). Only a sheet with games can collapse.
            per = (s["board"] or 0) / s["games"] if s["games"] else None
            pper = (p["board"] or 0) / p["games"] if p and p["games"] else None
            if per is not None and pper and pper >= 5 and per < BOARD_DROP * pper:
                flags.append(f"board read {per:.0f} groups a game vs {pper:.0f} on {prior[-1][5:]}: collapsed?")
            if not s["games"] and date == today:
                flags.append("no games on the sheet")
            if s["board"] and not s["locked"] and date == today:
                flags.append("nothing locked")
            age_h = (now - s["generated_at"]).total_seconds() / 3600 if s["generated_at"] else None
            if date == today and (age_h is None or age_h > STALE_SHEET_H):
                flags.append("stale build")
            cls = "bad" if flags else "good"
            board = f"{s['board']}" + (f" <span class='mute'>({p['board']} on {p['games']} games)</span>" if p else "")
            rows.append(
                f"<tr><td>{E(LABEL.get(sp, sp))}</td><td>{date[5:]}</td>"
                f"<td title='{E(str(s['generated_at']))}'>{_ago(s['generated_at'], now)}</td>"
                f"<td class='{'bad' if want is not None and s['rules'] != want else ''}'>v{s['rules']}</td>"
                f"<td>{s['games']}</td><td>{board}</td><td>{s['built']}</td><td>{s['rows']}</td>"
                f"<td>{s['locked']}</td><td>{s['lines']}</td>"
                f"<td>{s['picks']} <span class='mute'>{_ago(s['picks_at'], now)}</span></td>"
                f"<td class='{cls}'>{E('; '.join(flags) or 'ok')}</td></tr>")
    head = ("<h4>Today's sheets <span class='mute'>Central-time slate dates "
            f"{today[5:]} and {tomorrow[5:]}; rules in the fleet code: v{want if want is not None else '?'}; "
            "board = prop groups the board offered (the previous sheet's in brackets; a drop is judged per game); built = groups kept; "
            "locked = groups locked on the primary side</span></h4>")
    if not rows:
        body = "<p class='mute'>No sport has a sheet in the last week.</p>"
    else:
        body = ("<div class='scroll'><table><thead><tr><th>sport</th><th>slate</th><th>built</th><th>rules</th>"
                "<th>games</th><th>board</th><th>built</th><th>rows</th><th>locked</th><th>game lines</th>"
                f"<th>picks (refreshed)</th><th>check</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>")
    tail = f"<p class='note'>Out of season: {E(', '.join(idle))}.</p>" if idle else ""
    return head + body + tail


def reconcile_table(root: str, now: dt.datetime) -> str:
    today = _ct_date(now)
    days = [_ct_date(now, -i) for i in range(RECONCILE_DAYS, 0, -1)]
    rows = []
    for sp in SPORTS:
        dates = set(_sheet_dates(root, sp))
        if not dates & set(days):
            continue
        cells = []
        for d in days:
            if d not in dates:
                cells.append("<td class='mute'>-</td>")
                continue
            rec = _load(f"{root}/cheatsheets/{sp}/{d}.reconciled.json")
            pm = os.path.exists(f"{root}/cheatsheets/{sp}/{d}.postmortem.jsonl")
            if not isinstance(rec, dict):
                late = d == _ct_date(now, -1)
                cells.append(f"<td class='{'mute' if late and now.hour < 14 else 'bad'}' "
                             f"title='no reconciled file'>{'due' if late and now.hour < 14 else 'missing'}</td>")
                continue
            at = _parse(rec.get("reconciled_at"))
            bets = _postmortem(f"{root}/cheatsheets/{sp}/{d}.postmortem.jsonl") if pm else []
            # The reconcile's own counts, the daily review's measure ("245 of 249 props"): props graded of the sheet's.
            c = rec.get("counts") or {}
            n_props, n_graded = int(c.get("props") or 0), int(c.get("props_graded") or 0)
            share = (100.0 * n_graded / n_props) if n_props else None
            tip = (f"reconciled {at:%m-%d %H:%MZ}" if at else "reconciled") +                 (f"; {n_graded} of {n_props} props graded, {c.get('props_valued', '?')} with the actual stat, "
                 f"{len(rec.get('void') or {})} void; {len(rec.get('lines') or {})} game lines; "
                 f"{len(bets)} featured bets in the postmortem" if pm else "; NO postmortem")
            # Red means work left undone: a prop neither graded nor void with a stated reason ("open"), or no
            # postmortem. A void (did not play, not in the box score) is a book rule, not a reconcile gap: soccer
            # graded 72-82% on 11-27..11-30 with 0 open, every other prop void with its reason.
            n_void = len(rec.get("void") or {})
            n_open = max(0, n_props - n_graded - n_void)
            tip += f"; {n_open} open (no result, no reason)"
            cls = "bad" if not pm or n_open else ("good" if share is None or share >= 95 else "")
            text = ("none" if pm else "!pm") if share is None else f"{share:.0f}%"
            cells.append(f"<td class='{cls}' title='{E(tip)}'>{text}{f' &middot; {n_open} open' if n_open else ''}</td>")
        rows.append(f"<tr><td>{E(LABEL.get(sp, sp))}</td>{''.join(cells)}</tr>")
    if not rows:
        return ""
    return ("<h4>Reconcile, last 7 slates <span class='mute'>share of the sheet's props graded (the reconcile's own counts, as the daily review reads them; hover for the "
            "time, counts and void reasons). Red = props left OPEN (no result and no stated void reason) or no postmortem; "
            "a void is a book rule, not a gap; 'none' = a game-lines-only sheet; '!pm' = no postmortem; 'due' = yesterday's, "
            f"which the morning reconcile writes (today {today[5:]})</span></h4><div class='scroll'><table><thead><tr>"
            "<th>sport</th>" + "".join(f"<th>{d[5:]}</th>" for d in days)
            + f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")


def _ci(c: dict[str, Any], key: str, ci_key: str, unit: str = "") -> str:
    v = c.get(key)
    if v is None:
        return "-"
    ci = c.get(ci_key)
    return f"{v:+.2f}{unit}" + (f" <span class='mute'>[{ci[0]:+.2f}, {ci[1]:+.2f}]</span>" if ci else "")


def close_table(root: str, now: dt.datetime) -> str:
    sc = _load(f"{root}/cheatsheets/scorecard/latest.json")
    if not isinstance(sc, dict):
        return "<p class='bad'>No season scorecard on the fleet (cheatsheets/scorecard/latest.json).</p>"
    at = _parse(sc.get("generated_at"))
    rc = sc.get("record_check") or {}
    check = (f"record check {rc.get('matched')}/{rc.get('checked')}"
             + (f", {len(rc.get('mismatches') or [])} mismatches" if rc.get("mismatches") else "")) if rc else "no record check"
    rc_cls = "good" if rc and rc.get("matched") == rc.get("checked") and not rc.get("mismatches") else "bad"
    head = (f"<h4>Against the close <span class='mute'>season scorecard written {_ago(at, now)}; "
            f"<span class='{rc_cls}'>{E(check)}</span></span></h4>")
    pooled = sc.get("close_pooled")
    if not pooled:
        return head + ("<p class='mute'>This scorecard has no close table: it was written by code from before closing-"
                       "line grading loaded (fleet ff 12-02 08:09 AM CST). The next daily run fills it.</p>")
    rows = []
    for c in pooled.get("rows") or []:
        v = str(c.get("verdict") or "")
        retired = c.get("retired")
        cls = "mute" if retired else ("good" if v.startswith("beats") else ("bad" if v.startswith("trails") else ""))
        label = SECTION_LABEL.get(c.get("section"), c.get("section"))
        rows.append(f"<tr class='{'mute' if retired else ''}'><td>{E(str(label))}"
                    f"{' <span class=small>(retired ' + E(str(retired)[5:]) + ')</span>' if retired else ''}</td>"
                    f"<td>{c.get('with_close')} of {c.get('n')}</td><td>{c.get('games')}</td>"
                    f"<td>{_ci(c, 'ev_shown_pct', '', '%')}</td><td>{_ci(c, 'move_pts', 'move_ci')}</td>"
                    f"<td>{_ci(c, 'ev_close_pct', 'ev_close_ci', '%')}</td>"
                    f"<td>{_ci(c, 'hit_vs_close_pts', 'hit_vs_close_ci')}</td>"
                    f"<td class='{cls}'>{E(('reading: ' if retired else '') + v)}</td></tr>")
    return (head + f"<p class='note'>Each section's featured bets since {E(str(pooled.get('from') or ''))}, all sports. "
            "EV at the close = the closing no-vig fair x the counted price, minus 1; beats / trails = its interval over "
            "games excludes 0. Featured sections are the pre-registered decision cells; retired ones are readings.</p>"
            "<div class='scroll'><table><thead><tr><th>section</th><th>bets with a close</th><th>games</th>"
            "<th>EV shown</th><th>fair's move (pts)</th><th>EV at the close</th><th>hits vs close (pts)</th>"
            f"<th>verdict</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>")


def render(ctx: dict[str, Any], out_dir: Path | None = None, ct_str: Any = None) -> str:
    root = ctx["root"]
    now = ctx.get("now") or dt.datetime.now(dt.timezone.utc)
    cache = Path(out_dir or ctx.get("out_dir") or ".") / "cache" / "cheat_sheets_panel.json"
    if not _SUMMARY_CACHE:
        loaded = _load(str(cache))
        if isinstance(loaded, dict):
            _SUMMARY_CACHE.update({k: tuple(v) for k, v in loaded.items()})
    parts = []
    for fn in (sheets_table, reconcile_table, close_table):
        try:
            parts.append(fn(root, now))
        except Exception as exc:  # noqa: BLE001 -- one table failing must not hide the others
            parts.append(f"<p class='bad'>{E(fn.__name__)} failed: {E(type(exc).__name__)}: {E(str(exc)[:200])}</p>")
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(_SUMMARY_CACHE), encoding="utf-8")
    except OSError:
        pass
    return "".join(parts)

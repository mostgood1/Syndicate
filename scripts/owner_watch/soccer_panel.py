"""Owner Watch panel for area `soccer` (owner lane `soccer-owner`).

READ-ONLY. build_owner_watch.py imports this module and appends `render(ctx, out_dir, ct_str)`'s HTML fragment to the
soccer section. It reads the fleet data root over the WSL share and writes only its own cache file under
`<out_dir>/cache/`. Nothing on the fleet reads it. Soccer is paper-only. Betting change: no.

What the soccer owner needs that the builder's shared soccer section does not show:
  1. The Understat gate (todo #845). The 12-08 window loads the Understat-outage splice only if understat.com is still
     down at batch time. Source: `soccer_source/_understat_status.json` (the fleet's own probe).
  2. Pregame props per league: the newest dated file in `soccer_source/<league>/props/` and the age of that file.
     The cup competitions (UCL, UEL, UECL) publish around their matchdays, so an old file there is not a fault.
  3. The pooled live accuracy over the slates the builder already reads (`ctx["acc"]["soccer"]`, newest 7), weighted
     by each slate's row count. One number answers "is the live model better than the market lately".
  4. Day-roll losses. Live soccer pricing for slate D stops at the 06:00Z roll (midnight CST), and a match still in
     play then can get no more rows (lead 2026-11-29: DAL @ POR from 12:03 AM). For each recent slate: matches whose
     last row in D's ledger is `game_state == live` within 10 min of the roll, and whether that match shows up again
     in D+1's ledger after the roll.

COST. The props listing is cached for 30 min (13 directories over the WSL share took ~7 s on 12-02). A day-roll
result is cached per slate and kept once D+1's ledger exists. Only the last rows of D and the first rows of D+1 are
read, not whole files.
"""
from __future__ import annotations

import datetime as dt
import glob
import html
import json
import os
import re
import time
from pathlib import Path
from typing import Any

E = html.escape

NEEDS = ("Soccer is paper-only. Watch the live model against the market (pooled accuracy), the feeds behind pregame "
         "props per league, the Understat gate for the 12-08 splice (#845), and matches that lose live pricing at "
         "the midnight CST day roll.")

FEEDS = [
    ("Understat probe", "soccer_source/_understat_status.json", 3),
]

LEAGUES = [
    ("epl", "EPL", False), ("la_liga", "La Liga", False), ("serie_a", "Serie A", False),
    ("bundesliga", "Bundesliga", False), ("ligue_1", "Ligue 1", False), ("championship", "Championship", False),
    ("eredivisie", "Eredivisie", False), ("primeira_liga", "Primeira Liga", False),
    ("belgian_pro_league", "Belgian Pro League", False), ("mls", "MLS", False),
    ("ucl", "Champions League", True), ("uel", "Europa League", True), ("uecl", "Conference League", True),
]
PROPS_STALE_H = 30.0
PROPS_CACHE_S = 30 * 60
ROLL_WINDOW_S = 10 * 60          # "in play at the roll" = a live row within this long before 06:00Z
NEXT_SLATE_LOOK_S = 90 * 60      # how far into D+1 to look for the match again
DAYROLL_SLATES = 7
DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def _parse(s: Any) -> dt.datetime | None:
    if not isinstance(s, str) or not s:
        return None
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def _age(hours: float | None) -> str:
    if hours is None:
        return "-"
    if hours < 1:
        return f"{hours * 60:.0f} min"
    if hours < 48:
        return f"{hours:.1f} h"
    return f"{hours / 24:.0f} d"


def _load_cache(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_cache(path: Path, data: dict[str, Any]) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass


# 1. Understat gate ------------------------------------------------------------------------------------------------

def understat_block(root: str, now: dt.datetime, ct_str: Any) -> str:
    path = f"{root}/soccer_source/_understat_status.json"
    try:
        st = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return (f"<h4>Understat gate (#845)</h4><p class='bad'>Could not read {E(path)}: "
                f"{E(type(exc).__name__)}</p>")
    state = str(st.get("state") or "unknown")
    since = _parse(st.get("down_since"))
    probe = _parse(st.get("last_probe_at"))
    ok_at = _parse(st.get("last_ok_at"))
    probe_age = (now - probe).total_seconds() / 3600 if probe else None
    cls = "bad" if state == "down" else ("good" if state in ("up", "ok") else "warn")
    bits = [f"<b class='{cls}'>{E(state)}</b>"]
    if state == "down" and since:
        bits.append(f"since {E(ct_str(since))} ({_age((now - since).total_seconds() / 3600)})")
    if ok_at:
        bits.append(f"last OK {E(ct_str(ok_at))}")
    probe_cls = "warn" if probe_age is None or probe_age > 3 else "mute"
    bits.append(f"<span class='{probe_cls}'>last probe {E(ct_str(probe) if probe else '-')} "
                f"({_age(probe_age)} ago, {st.get('probes', '-')} probes)</span>")
    reason = st.get("last_reason")
    if reason:
        bits.append(f"<span class='mute'>reason {E(str(reason))}</span>")
    verdict = ("the 12-08 splice WOULD load (Understat still down)" if state == "down"
               else "the 12-08 splice would NOT load (Understat is not down)")
    return ("<h4>Understat gate (#845) <span class='mute'>the 12-08 window loads the splice only if Understat is "
            "still down at batch time</span></h4>"
            f"<p>{' &middot; '.join(bits)}</p><p>Read now: {E(verdict)}. Re-read owed 12-05 or 12-06.</p>")


# 2. Pregame props per league --------------------------------------------------------------------------------------

def _scan_league(root: str, slug: str) -> dict[str, Any]:
    d = f"{root}/soccer_source/{slug}/props"
    best_date, best_name, n = None, None, 0
    try:
        with os.scandir(d) as it:
            for e in it:
                n += 1
                m = DATE_RE.search(e.name)
                if m and (best_date is None or m.group(1) > best_date or
                          (m.group(1) == best_date and e.name > (best_name or ""))):
                    best_date, best_name = m.group(1), e.name
    except OSError as exc:
        return {"error": type(exc).__name__}
    mtime = None
    if best_name:
        try:
            mtime = os.path.getmtime(f"{d}/{best_name}")
        except OSError:
            pass
    return {"files": n, "newest_date": best_date, "newest_name": best_name, "mtime": mtime}


def props_block(root: str, now: dt.datetime, cache_dir: Path) -> str:
    cpath = cache_dir / "soccer_panel_props.json"
    cache = _load_cache(cpath)
    if not cache.get("at") or time.time() - cache["at"] > PROPS_CACHE_S or cache.get("root") != root:
        cache = {"at": time.time(), "root": root, "leagues": {slug: _scan_league(root, slug) for slug, _, _ in LEAGUES}}
        _save_cache(cpath, cache)
    rows, stale = [], 0
    for slug, label, cup in LEAGUES:
        r = cache["leagues"].get(slug) or {}
        if r.get("error"):
            rows.append(f"<tr><td>{E(label)}</td><td class='bad' colspan='3'>unreadable: {E(r['error'])}</td></tr>")
            stale += 1
            continue
        age_h = (now.timestamp() - r["mtime"]) / 3600 if r.get("mtime") else None
        if age_h is None:
            cls = "bad"
        elif age_h <= PROPS_STALE_H:
            cls = "good"
        else:
            cls = "mute" if cup else "warn"
        if cls in ("bad", "warn"):
            stale += 1
        note = " <span class='mute'>(matchday-driven)</span>" if cup else ""
        rows.append(f"<tr><td>{E(label)}{note}</td><td>{E(r.get('newest_date') or '-')}</td>"
                    f"<td class='{cls}'>{_age(age_h)}</td><td>{r.get('files', '-')}</td></tr>")
    head = (f"<h4>Pregame props per league <span class='mute'>newest dated file in soccer_source/&lt;league&gt;/props; "
            f"amber = older than {PROPS_STALE_H:.0f} h (cups are matchday-driven); listing cached "
            f"{PROPS_CACHE_S // 60} min, read {_age((time.time() - cache['at']) / 3600)} ago</span></h4>")
    summary = (f"<p class='{'warn' if stale else 'good'}'>{stale} of {len(LEAGUES)} league feeds need a look.</p>")
    return (head + summary + "<table class='narrow'><thead><tr><th>league</th><th>newest slate</th>"
            "<th>file age</th><th>files</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


# 3. Pooled live accuracy ------------------------------------------------------------------------------------------

def pooled_block(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "<p class='mute'>Pooled live accuracy: no nightly rows.</p>"

    def pool(key: str) -> tuple[float | None, int, int, int]:
        num, den, worse, k = 0.0, 0, 0, 0
        for r in rows:
            x = r.get(key) or {}
            v = x.get("model_minus_market_brier")
            n = (x.get("model") or {}).get("n")
            if isinstance(v, (int, float)) and isinstance(n, int) and n > 0:
                num += v * n
                den += n
                k += 1
                worse += v > 0
        return (num / den if den else None), den, worse, k

    def cell(key: str) -> str:
        v, n, worse, k = pool(key)
        if v is None:
            return "<td class='mute'>-</td>"
        return (f"<td class='{'good' if v < 0 else 'bad'}'>{v:+.4f} <span class='mute'>n {n:,}; market better on "
                f"{worse} of {k} slates</span></td>")

    dates = [str(r.get("date")) for r in rows if r.get("date")]
    span = f"{min(dates)} to {max(dates)}" if dates else "-"
    games = sum(r.get("games_with_outcome") or 0 for r in rows)
    return ("<h4>Pooled live accuracy <span class='mute'>the slates above, weighted by rows; model minus market "
            "Brier, negative = model better</span></h4><table class='narrow'><thead><tr><th>slates</th>"
            "<th>games</th><th>all rows</th><th>priceable only</th></tr></thead><tbody>"
            f"<tr><td>{len(rows)} ({E(span)})</td><td>{games}</td>{cell('all_records')}{cell('priceable_only')}</tr>"
            "</tbody></table>")


# 4. Day-roll losses -----------------------------------------------------------------------------------------------

def _ledger_files(root: str) -> dict[str, str]:
    out = {}
    for p in glob.glob(f"{root}/soccer_source/data/live_gameline_ledger/live_gameline_ledger_*.jsonl"):
        m = DATE_RE.search(os.path.basename(p))
        if m:
            out[m.group(1)] = p
    return out


def _tail_rows_after(path: str, cutoff: dt.datetime) -> list[dict[str, Any]]:
    """Rows recorded at or after `cutoff`, reading from the end of the file and widening until a row before it."""
    size = os.path.getsize(path)
    for want in (500_000, 2_000_000, 8_000_000, 32_000_000):
        start = max(0, size - want)
        with open(path, "rb") as f:
            f.seek(start)
            lines = f.read().splitlines()
        if start:
            lines = lines[1:]
        rows, reached = [], start == 0
        for ln in lines:
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            t = _parse(r.get("recorded_at"))
            if t is None:
                continue
            if t < cutoff:
                reached = True
                continue
            rows.append(r)
        if reached:
            return rows
    return rows


def _head_game_first_seen(path: str, games: set[str], until: dt.datetime) -> dict[str, str]:
    """First recorded_at of each wanted game in the head of D+1's ledger, up to `until`."""
    seen: dict[str, str] = {}
    read = 0
    with open(path, "rb") as f:
        for ln in f:
            read += len(ln)
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            t = _parse(r.get("recorded_at"))
            if t is not None and t > until:
                break
            g = str(r.get("game_pk") or "")
            if g in games and g not in seen:
                seen[g] = r.get("recorded_at")
                if len(seen) == len(games):
                    break
            if read > 64_000_000:
                break
    return seen


def _dayroll_slate(day: str, path: str, next_path: str | None) -> dict[str, Any]:
    roll = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc) + dt.timedelta(days=1, hours=6)
    last: dict[str, dict[str, Any]] = {}
    for r in _tail_rows_after(path, roll - dt.timedelta(seconds=ROLL_WINDOW_S)):
        g = str(r.get("game_pk") or "")
        if g:
            last[g] = r  # file order is append order: the last one wins
    cands = {g: r for g, r in last.items() if r.get("game_state") == "live"}
    seen = (_head_game_first_seen(next_path, set(cands), roll + dt.timedelta(seconds=NEXT_SLATE_LOOK_S))
            if next_path and cands else {})
    games = []
    for g, r in sorted(cands.items(), key=lambda kv: str(kv[1].get("home_team"))):
        games.append({"game_pk": g, "away": r.get("away_team"), "home": r.get("home_team"),
                      "score": f"{r.get('away_score', '-')}-{r.get('home_score', '-')}",
                      "last_row": r.get("recorded_at"), "next_seen": seen.get(g)})
    return {"roll": roll.isoformat(), "games": games, "next_slate_read": bool(next_path)}


def dayroll_block(root: str, now: dt.datetime, cache_dir: Path, ct_str: Any) -> str:
    files = _ledger_files(root)
    days = sorted(files)[-DAYROLL_SLATES:]
    cpath = cache_dir / "soccer_panel_dayroll.json"
    cache = _load_cache(cpath)
    out_rows, total_lost, total_live = [], 0, 0
    changed = False
    for day in days:
        roll = dt.datetime.fromisoformat(day).replace(tzinfo=dt.timezone.utc) + dt.timedelta(days=1, hours=6)
        if now < roll:
            continue  # this slate has not rolled yet
        nxt = (dt.date.fromisoformat(day) + dt.timedelta(days=1)).isoformat()
        next_path = files.get(nxt)
        try:
            key = f"{os.path.getsize(files[day])}:{os.path.getsize(next_path) if next_path else 'none'}"
        except OSError:
            continue
        hit = cache.get(day)
        final = bool(hit and hit.get("final"))
        if not hit or (not final and hit.get("key") != key):
            try:
                res = _dayroll_slate(day, files[day], next_path)
            except OSError as exc:
                out_rows.append(f"<tr><td>{E(day)}</td><td class='bad' colspan='3'>{E(type(exc).__name__)}</td></tr>")
                continue
            res["key"] = key
            # Final once D+1's ledger exists and its look-ahead window has passed.
            res["final"] = bool(next_path) and now > roll + dt.timedelta(seconds=NEXT_SLATE_LOOK_S)
            cache[day] = hit = res
            changed = True
        live = hit.get("games") or []
        lost = [g for g in live if not g.get("next_seen")]
        total_live += len(live)
        total_lost += len(lost)
        names = "; ".join(f"{g.get('away')} @ {g.get('home')} {g.get('score')}" for g in lost) or "-"
        back = [g for g in live if g.get("next_seen")]
        back_txt = ", ".join(f"{g.get('home')} back at {ct_str(_parse(g['next_seen']))}" for g in back)
        out_rows.append(f"<tr><td>{E(day)}</td><td>{len(live)}</td>"
                        f"<td class='{'bad' if lost else 'good'}'>{len(lost)}</td>"
                        f"<td>{E(names)}{' <span class=mute>(' + E(back_txt) + ')</span>' if back_txt else ''}</td></tr>")
    if changed:
        cache = {d: v for d, v in cache.items() if d in days}
        _save_cache(cpath, cache)
    if not out_rows:
        return "<p class='mute'>Day-roll losses: no rolled soccer slate in the ledger window.</p>"
    return ("<h4>Day-roll losses <span class='mute'>matches still live within 10 min of the 06:00Z roll (midnight "
            "CST) that got no row in the next slate's ledger within 90 min; lead 2026-11-29</span></h4>"
            f"<p class='{'bad' if total_lost else 'good'}'>{total_lost} of {total_live} matches live at the roll lost "
            "live pricing across these slates.</p>"
            "<table class='narrow'><thead><tr><th>slate</th><th>live at roll</th><th>lost</th><th>matches lost"
            "</th></tr></thead><tbody>" + "".join(reversed(out_rows)) + "</tbody></table>")


# Entry point ------------------------------------------------------------------------------------------------------

def render(ctx: dict[str, Any], out_dir: Path, ct_str: Any) -> str:
    root = ctx["root"]
    now = ctx.get("now") or dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)
    cache_dir = Path(out_dir) / "cache"
    parts = []
    for name, fn in (("Understat gate", lambda: understat_block(root, now, ct_str)),
                     ("pooled accuracy", lambda: pooled_block((ctx.get("acc") or {}).get("soccer") or [])),
                     ("day-roll losses", lambda: dayroll_block(root, now, cache_dir, ct_str)),
                     ("props per league", lambda: props_block(root, now, cache_dir))):
        try:
            parts.append(fn())
        except Exception as exc:  # noqa: BLE001 -- one failing block must not hide the others
            parts.append(f"<p class='bad'>soccer {E(name)} failed: {E(type(exc).__name__)}: {E(str(exc)[:200])}</p>")
    return "".join(parts)
